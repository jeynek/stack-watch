# stack-watch

Codzienny watch upstreamowych wersji dla forkowego stacka Home Assistant armv7 (`jeynek`).

- Workflow: `.github/workflows/watch.yml` — cron 05:15 UTC + `workflow_dispatch`.
- Skrypt: `check.py` — porównuje nasze wersje (`jeynek/operating-system/armv7/version/stable.json`
  oraz `config.yaml` dodatków) z najnowszymi release'ami upstreamu.
- Wynik publikowany jako JSON na gałęzi `data` (jeden commit, force-push co dzień):

  https://raw.githubusercontent.com/jeynek/stack-watch/data/latest.json

- Pole `security: true` + `security_reasons` oznacza, że w opisie release'a upstreamu
  znaleziono słowa związane z bezpieczeństwem (CVE, security, vulnerability, exploit, XSS itp.).
- `warnings` zawiera np. informację, że nowy Core wymaga nowszego Pythona niż nasza baza.

Workflow niczego nie buduje ani nie publikuje obrazów — tylko raportuje.
