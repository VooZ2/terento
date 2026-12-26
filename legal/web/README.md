# Website legal notices

The current notice sources are `LEGAL-PAGE-{EN,DE,FR,PL,CS,IT}.md` and
`PRIVACY-PAGE-{EN,DE,FR,PL,CS,IT}.md`.

After editing a source, run:

```sh
python3 scripts/build-legal-pages.py
python3 scripts/normalize-public-shell.py
python3 scripts/build-legal-pages.py --check
Tests/run-release-legal-content-tests.sh
Tests/run-site-tests.sh
```

The renderer preserves the shared page shell and produces localized section
navigation. The site generator parity suite covers both legal pages.

The notices describe what the app, the web installer and the website do. Change
them together with that behavior.
