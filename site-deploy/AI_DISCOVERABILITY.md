# Search and AI discovery

This document describes how search engines and AI agents read terento.app. Access to a page
never guarantees that it is indexed or cited.

## Pages

`site/metadata.json` holds the titles, descriptions, canonical addresses, language versions
and share data of every indexed page. `scripts/normalize-site-metadata.py` writes them into
the pages. Canonical addresses use HTTPS, `terento.app` and a slash at the end, without
query parameters. Map styles is one page per language; its preview areas are not separate
pages. Legal, Privacy and the error page are `noindex`.

The text of a page is in its HTML: product facts, provider cards, questions, instructions
and compatibility cards. JavaScript only refreshes and filters it. Do not add thin pages per
device or provider.

`scripts/generate-sitemap.py` writes `site/sitemap.xml`. `lastmod` comes from content
changes in Git, not from the time of generation. The sitemap address is registered in Google
Search Console and does not need a new submission after a deployment.

## Crawlers

`site/robots.txt` allows public pages for every crawler and excludes private, API, preview
and test paths. A crawler follows only its most specific group, so a new group must repeat
the exclusions. Robots rules are not access control: private pages need authentication.
Legal and Privacy must stay readable, because the crawler has to see `noindex`.

| Agent | Purpose | Access |
| --- | --- | --- |
| Googlebot, Bingbot | Search | Allowed |
| Googlebot-Image | Image search | Allowed, except device drawings with an empty screen |
| OAI-SearchBot, Claude-SearchBot | AI search | Allowed |
| ChatGPT-User, Claude-User | A page opened for a person | Allowed |
| GPTBot, ClaudeBot, Google-Extended | Model training | Allowed |

`Content-Signal: ai-train=yes, search=yes, ai-input=yes` states the same preference in the
[proposed vocabulary](https://datatracker.ietf.org/doc/draft-romm-aipref-contentsignals/).

Vendor rules: [OpenAI](https://developers.openai.com/api/docs/bots),
[Anthropic](https://privacy.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler),
[Google](https://developers.google.com/search/docs/crawling-indexing/googlebot).

## Structured data

`scripts/normalize-structured-data.py` writes the application facts of Home and Download from
the release manifest and the visible questions. Do not add reviews or ratings that do not
exist. `scripts/validate-structured-data.py` checks every page.

The 15 section names of the Troubleshooting guide are the same in every language, because
the app links to them. The generator rejects a language that differs.

## Files for agents

| Address | Content |
| --- | --- |
| `/llms.txt` | Page index, generated from the metadata |
| `/.well-known/api-catalog` | [RFC 9727](https://www.rfc-editor.org/rfc/rfc9727) catalog of the public API |
| `/openapi.json` | OpenAPI description of the public reads |
| `/.well-known/agent-skills/` | A skill that explains how to read the map catalog |
| `/.well-known/ard.json`, `/.well-known/ai-catalog.json` | One resource manifest under two names |
| `/.well-known/security.txt` | Contact for security reports. Renew `Expires` before 2027-11-01 |

- The index of agent skills holds the SHA-256 of each `SKILL.md`. Update it when the skill
  changes.
- Keep the API catalog, OpenAPI routes and [API guide](../backend/catalog-api/docs/api.md)
  the same.
- These files describe public reads only. They never give permission to write to a device.
- The home page also has a `Link` header with these addresses, set in Cloudflare.
- JSON files are readable but `noindex`.

## Analytics

`site/privacy-consent.js` keeps UTM parameters in links to other pages and downloads.
Referrers and UTM values can be missing or false, so they do not prove the source of a visit.

## Checks

```sh
python3 scripts/generate-llms.py --write
Tests/run-site-tests.sh
```

After a deployment, [isitagentready.com](https://isitagentready.com) can check the live files.
