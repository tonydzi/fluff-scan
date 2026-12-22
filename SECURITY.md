# Security policy

## Reporting a vulnerability

Please report security issues privately through a GitHub security advisory:
open https://github.com/tonydzi/fluff-scan/security/advisories/new
(repository tab **Security** -> **Report a vulnerability**). Do not open a public issue for a vulnerability.
You should get a first answer within 7 days.

## What this tool touches

- **Network:** none. The scanner makes no network calls and imports no networking module.
- **Credentials:** none. It reads no API keys, tokens or passwords and needs no account.
- **Files:** it reads the one text file you name (or stdin) and prints a report to stdout. It writes no files.
  `tools/make_icon.py` writes one PNG to the path you give it (default `assets/icon.png`).
- **Input handling:** the text is matched against fixed regular expressions. It is never executed, evaluated
  or sent anywhere. URLs and code inside the text are blanked out before matching and are never opened.

Relevant reports include, for example: a crafted input that makes the scanner run for an unreasonable time
(regular expression backtracking), write a file, or execute code.

## Supported versions

Only the latest commit on `main` is supported.
