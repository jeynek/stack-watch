#!/usr/bin/env python3
"""Deterministic Telegram notifier for stack-watch security updates.

Reads the JSON report produced by check.py, compares actionable security items
(update_available AND security) against previously notified items, and sends a
single plain-text Telegram message via curl only for new/changed items.
No LLM calls, no third-party Python dependencies.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone


def load_state(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("notified"), dict):
            return {"updated_at": data.get("updated_at"), "notified": dict(data["notified"])}
    except (OSError, ValueError):
        pass
    return {"updated_at": None, "notified": {}}


def write_state(path: str, state: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")


def item_key(item: dict) -> str:
    reasons = sorted({str(r).lower() for r in (item.get("security_reasons") or [])})
    component = str(item.get("component") or "")
    ours = str(item.get("ours") or "")
    upstream = str(item.get("upstream") or "")
    return f"{component}|{ours}|{upstream}|{'+'.join(reasons)}"


def build_message(report: dict, items: list[dict]) -> str:
    generated_at = report.get("generated_at") or "unknown"
    lines = [f"Stack watch — {generated_at}"]
    for it in items:
        component = it.get("component") or "?"
        ours = it.get("ours") or "?"
        upstream = it.get("upstream") or "?"
        reasons = it.get("security_reasons") or []
        lines.append(f"• {component}: {ours} → {upstream}")
        if reasons:
            lines.append(f"  powód: {', '.join(str(r) for r in reasons)}")
        url = it.get("url")
        if url:
            lines.append(f"  {url}")
    return "\n".join(lines)


def send_telegram(token: str, chat_id: str, text: str) -> tuple[bool, str]:
    cmd = [
        "curl",
        "-sS",
        "-m",
        "25",
        "-X",
        "POST",
        f"https://api.telegram.org/bot{token}/sendMessage",
        "--data-urlencode",
        f"chat_id={chat_id}",
        "--data-urlencode",
        f"text={text}",
        "--data-urlencode",
        "disable_web_page_preview=true",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=35, check=False)
    except (OSError, subprocess.TimeoutExpired) as err:
        return False, str(err).replace(token, "[REDACTED]")

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    sanitized_err = (err or out).replace(token, "[REDACTED]")
    if proc.returncode != 0:
        return False, f"curl exit {proc.returncode}: {sanitized_err[:300]}"
    try:
        resp = json.loads(out)
    except ValueError:
        return False, f"invalid Telegram response: {out.replace(token, '[REDACTED]')[:300]}"
    if not resp.get("ok"):
        return False, f"Telegram API error: {str(resp)[:300].replace(token, '[REDACTED]')}"
    return True, ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="/tmp/latest.json")
    parser.add_argument("--state-in", default="/tmp/notified.prev.json")
    parser.add_argument("--state-out", default="/tmp/notified.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        with open(args.report, "r", encoding="utf-8") as f:
            report = json.load(f)
    except (OSError, ValueError) as err:
        print(f"notify: cannot read report {args.report}: {err}", file=sys.stderr)
        return 1

    prev = load_state(args.state_in)
    notified = dict(prev.get("notified") or {})
    items = report.get("items") if isinstance(report.get("items"), list) else []

    candidates = [
        it
        for it in items
        if isinstance(it, dict) and it.get("update_available") and it.get("security")
    ]
    new_items: list[tuple[str, dict]] = []
    for it in candidates:
        key = item_key(it)
        if key not in notified:
            new_items.append((key, it))

    if not new_items:
        print("notify: no new security-relevant items; skipping Telegram")
        write_state(args.state_out, prev)
        return 0

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    text = build_message(report, [it for _, it in new_items])

    if args.dry_run:
        print(f"notify: DRY-RUN would send Telegram message ({len(new_items)} new item(s)):")
        print(text)
        token = token or "dry-run"
        chat_id = chat_id or "dry-run"
    elif not token or not chat_id:
        print(
            "notify: TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID not configured; "
            "skipping Telegram and leaving notification state unchanged"
        )
        # Do not mark items as notified when delivery is not configured.
        write_state(args.state_out, prev)
        return 0
    else:
        ok, error = send_telegram(token, chat_id, text)
        if not ok:
            print(f"notify: Telegram send failed: {error}", file=sys.stderr)
            # Keep previous state so the item is retried on the next run.
            write_state(args.state_out, prev)
            return 1
        print(f"notify: sent Telegram notification for {len(new_items)} new security item(s)")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for key, it in new_items:
        notified[key] = {
            "component": it.get("component"),
            "ours": it.get("ours"),
            "upstream": it.get("upstream"),
            "security_reasons": it.get("security_reasons") or [],
            "first_notified_at": now,
            "last_notified_at": now,
        }
    state = {"updated_at": now, "notified": notified}
    write_state(args.state_out, state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
