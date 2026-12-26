# Website deployment

`.github/workflows/deploy-site.yml` publishes `site/` after a change on `main`:

1. `publish-vps-images.yml` runs the site, release and legal checks and publishes one image.
   The image is Caddy with `Caddyfile` and `site/`.
2. The deploy job sends the image digest and the revision to the server over SSH. The
   server's deploy helper starts the image, checks it and returns to the previous image if
   the check fails.
3. The job compares the live update manifest, the changed pages and the compatibility
   snapshot with the published files.

The workflow accepts only `main`. A tag does not deploy the site. The deploy account can run
only this one command. Cloudflare provides DNS, HTTPS and the edge cache.

The job reads its credentials from the GitHub environment `rukas-site`. No secret is in the
repository, the image or the logs.

## Serving rules

- `/updates/macos-arm64.json` is never cached, so that the app sees a new version at once.
- Other assets are cached for seven days. A CSS or JavaScript change needs a new cache
  version in `scripts/normalize-public-shell.py`.
- `/assets/fonts/*.woff2` can be loaded by `https://api.terento.app` and no other origin.
- `/index.html` redirects to the folder address.
- A page address with `Accept: text/markdown` returns the Markdown version of the page.
- The live check accepts only one difference in a page: the e-mail protection that
  [Cloudflare](https://developers.cloudflare.com/waf/tools/scrape-shield/email-address-obfuscation/)
  adds.

## Generated pages

Pages are static HTML in six languages. Change the generator or its source in
`scripts/templates/`, then regenerate all languages. Never edit generated HTML.

| Generator | Output |
| --- | --- |
| `normalize-home-ia.py` | Home |
| `build-guide-pages.py` | Guides and Troubleshooting |
| `build-compatibility-pages.py` | Compatibility and the counts on Home |
| `build-map-style-pages.py`, `build-about-pages.py`, `build-legal-pages.py` | Their pages |
| `normalize-release-pages.py` | Version facts on Download |
| `normalize-public-shell.py` | Navigation, footer and cache versions |
| `build-markdown-pages.py`, `generate-llms.py`, `generate-sitemap.py` | Markdown pages, `llms.txt`, sitemap |

`Tests/run-site-tests.sh` checks that the output matches its source.

## Compatibility snapshot

`refresh-compatibility-snapshot.yml` reads the public API every six hours. When facts change,
it updates the snapshot and its pages in a pull request from
`terento/compatibility-snapshot-refresh`, waits for the checks, merges and starts one
deployment. Without a change it makes no commit. A failed check leaves the pull request open.
The page also refreshes itself from the API and keeps the snapshot if that fails.

## IndexNow

After a deployment, `scripts/submit-indexnow.py` notifies IndexNow about changed pages.
`.github/indexnow/site-state.json` holds what was already sent, and the workflow updates it
in a pull request. The key is only on the server and in the GitHub environment. The file
`/etc/terento/deployment/site/indexnow-key.txt` has the mode `0444` and is mounted
read-only. A failed notification does not fail the deployment.

## Admin address check

`scripts/infra/check-admin-boundary.py` checks from outside that `/admin/login` is the
sign-in page and that every other Admin page redirects to it.
`Tests/admin-access-boundary-tests.py` tests the check.

Search and AI crawler rules are in [AI_DISCOVERABILITY.md](AI_DISCOVERABILITY.md).
