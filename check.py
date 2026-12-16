#!/usr/bin/env python3
"""Watch upstream Home Assistant stack versions vs jeynek armv7 forks.

Prints a JSON report to stdout. Nothing is built or published here.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

from packaging.version import InvalidVersion, Version

GH_TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
UA = "jeynek-stack-watch"
OUR_BASE_PYTHON = "3.14.11"  # ghcr.io/jeynek/armv7-base-python:3.14-alpine3.24

SECURITY_RE = re.compile(
    r"(?i)\b("
    r"security|cve-\d{4}-\d{3,}|vulnerab\w*|exploit|"
    r"remote code execution|rce|xss|csrf|sql injection|command injection|"
    r"path traversal|privilege escalation|auth(?:entication|orization)? bypass|"
    r"denial of service|critical"
    r")\b"
)

REPOS = {
    # our config sources (raw)
    "our_json": "https://raw.githubusercontent.com/jeynek/operating-system/armv7/version/stable.json",
    "our_mosquitto": "https://raw.githubusercontent.com/jeynek/addons/master/mosquitto/config.yaml",
    "our_dnsmasq": "https://raw.githubusercontent.com/jeynek/addons/master/dnsmasq/config.yaml",
    "our_ssh": "https://raw.githubusercontent.com/jeynek/app-ssh/main/ssh/config.yaml",
}

# upstream release repos
UPSTREAM = {
    "core": "home-assistant/core",
    "supervisor": "home-assistant/supervisor",
    "os": "home-assistant/operating-system",
    "plugin:cli": "home-assistant/plugin-cli",
    "plugin:dns": "home-assistant/plugin-dns",
    "plugin:multicast": "home-assistant/plugin-multicast",
    "plugin:observer": "home-assistant/plugin-observer",
    "plugin:audio": "home-assistant/plugin-audio",
    "addon:mosquitto": "home-assistant/app-mosquitto",
    "addon:dnsmasq": "home-assistant/app-dnsmasq",
    "addon:ssh": "hassio-addons/app-ssh",
}


def fetch(url: str, timeout: int = 30) -> bytes:
    headers = {"User-Agent": UA}
    if GH_TOKEN and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {GH_TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_json(url: str):
    return json.loads(fetch(url))


def fetch_text(url: str) -> str:
    return fetch(url).decode("utf-8", errors="replace")


def parse_yaml_version(text: str) -> str | None:
    m = re.search(r"(?m)^version:\s*['\"]?([^\s'\"]+)", text)
    return m.group(1) if m else None


def gh_release(repo: str):
    try:
        return fetch_json(f"https://api.github.com/repos/{repo}/releases/latest")
    except Exception as err:  # pylint: disable=broad-except
        return {"_error": str(err)}


def clean_notes(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[#*`>]", "", text)
    text = re.sub(r"\n{2,}", "\n", text).strip()
    return text[:800]


def security_matches(text: str) -> list[str]:
    if not text:
        return []
    found = []
    for m in SECURITY_RE.finditer(text):
        val = m.group(1).lower()
        if val not in found:
            found.append(val)
    return found


def norm_ver(v: str | None) -> str:
    if not v:
        return ""
    return v.strip().lstrip("v")


def is_newer(upstream: str | None, ours: str | None) -> bool:
    if not upstream:
        return False
    if not ours:
        return True
    up = norm_ver(upstream)
    ou = norm_ver(ours)
    # our OS builds from a tag are suffixed .dev<build>, same code as the tag
    if ou.startswith(up + ".dev"):
        return False
    try:
        return Version(up) > Version(ou)
    except InvalidVersion:
        return up != ou


def min_python_from_spec(spec: str | None) -> str | None:
    if not spec:
        return None
    m = re.search(r">=\s*(\d+)\.(\d+)(?:\.(\d+))?", spec)
    if not m:
        return None
    return f"{m.group(1)}.{m.group(2)}.{m.group(3) or '0'}"


def main() -> int:
    warnings: list[str] = []
    items: list[dict] = []

    # ---- our current versions ----
    try:
        our = fetch_json(REPOS["our_json"])
    except Exception as err:  # pylint: disable=broad-except
        print(json.dumps({"error": f"cannot fetch our version JSON: {err}"}))
        return 1
    our_versions = {
        "core": our.get("homeassistant", {}).get("raspberrypi3"),
        "supervisor": our.get("supervisor"),
        "os": our.get("hassos", {}).get("rpi3"),
        "plugin:cli": our.get("cli"),
        "plugin:dns": our.get("dns"),
        "plugin:multicast": our.get("multicast"),
        "plugin:observer": our.get("observer"),
        "plugin:audio": our.get("audio"),
    }
    for key, url in (
        ("addon:mosquitto", REPOS["our_mosquitto"]),
        ("addon:dnsmasq", REPOS["our_dnsmasq"]),
        ("addon:ssh", REPOS["our_ssh"]),
    ):
        try:
            our_versions[key] = parse_yaml_version(fetch_text(url))
        except Exception as err:  # pylint: disable=broad-except
            our_versions[key] = None
            warnings.append(f"cannot read our version for {key}: {err}")

    # ---- upstream ----
    for key, repo in UPSTREAM.items():
        rel = gh_release(repo)
        if "_error" in rel:
            warnings.append(f"{key}: upstream check failed: {rel['_error']}")
            continue
        upstream_ver = rel.get("tag_name")
        ours = our_versions.get(key)
        body = rel.get("body") or ""
        name = rel.get("name") or ""
        text = f"{name}\n{body}"
        reasons = security_matches(text)
        item = {
            "component": key,
            "upstream_repo": repo,
            "ours": ours,
            "upstream": upstream_ver,
            "update_available": is_newer(upstream_ver, ours),
            "security": bool(reasons),
            "security_reasons": reasons,
            "published_at": rel.get("published_at"),
            "url": rel.get("html_url"),
            "notes_excerpt": clean_notes(body)[:600],
        }
        if key == "core":
            python_req = None
            try:
                pyproject = fetch_text(
                    f"https://raw.githubusercontent.com/home-assistant/core/{upstream_ver}/pyproject.toml"
                )
                m = re.search(r'(?m)^requires-python\s*=\s*"([^"]+)"', pyproject)
                if m:
                    python_req = m.group(1)
            except Exception as err:  # pylint: disable=broad-except
                warnings.append(f"core: cannot read requires-python: {err}")
            item["python_requirement"] = python_req
            min_py = min_python_from_spec(python_req)
            if min_py:
                base = tuple(int(x) for x in OUR_BASE_PYTHON.split("."))
                need = tuple(int(x) for x in min_py.split("."))
                if need > base:
                    warnings.append(
                        f"core requires Python {python_req} (min {min_py}); our base is {OUR_BASE_PYTHON} -> new base image needed"
                    )
        items.append(item)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "our_version_source": REPOS["our_json"],
        "summary": {
            "items": len(items),
            "updates_available": sum(1 for i in items if i["update_available"]),
            "security_relevant": sum(
                1 for i in items if i["security"] and i["update_available"]
            ),
        },
        "items": items,
        "warnings": warnings,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
