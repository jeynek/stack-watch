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

## Powiadomienia Telegram (deterministyczne, bez LLM)

Workflow po wygenerowaniu raportu uruchamia `notify.py`, który wysyła wiadomość na
Telegram przez `curl` wyłącznie dla nowych/zmienionych pozycji security-relevant
(`security: true` ORAZ `update_available: true`). Nie wymaga modelu językowego.

- Sekrety repozytorium: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Brak sekretów =
  notifier kończy się sukcesem bez wysyłki i bez oznaczania pozycji jako wysłane.
- Stan deduplikacji: `notified.json` na gałęzi `data` (obok `latest.json`). Klucz to
  `component | ours | upstream | posortowane security_reasons`; ponowna wysyłka
  następuje tylko gdy pojawi się nowy klucz (nowa wersja lub nowy powód security).
- Błąd wysyłki nie zmienia stanu — pozycja zostanie ponowiona przy następnym biegu.

Workflow niczego nie buduje ani nie publikuje obrazów — tylko raportuje i powiadamia.
