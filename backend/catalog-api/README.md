# Terento catalog service

This service is the server side of Terento. It has the map and device catalogs,
the installation policy, compatibility evidence, diagnostics, statistics and the
Admin site. It stores metadata only: provider map files are downloaded by the
person's Mac from the provider, never from Terento. The one job that reads whole
maps is the [preview renderer](#map-style-previews), which deletes each file after
drawing it.

| Topic | Document |
| --- | --- |
| Routes and payloads | [API](docs/api.md) |
| Deployment, migrations, limits, previews in production | [Operations](docs/operations.md) |
| Database tables | [Schema](docs/schema.md) |
| Garmin device catalog | [Device API](docs/device-api.md) |
| Admin pages | [Admin behavior](docs/admin-behavior-contract.md) |
| Statistics populations and formulas | [Statistics](../../contracts/STATISTICS_CONTRACT.md) |
| Who may write a map to a device | [Installation authorization](../../contracts/INSTALLATION_AUTHORIZATION.md) |
| Payload schemas and fixtures | [Contracts](../../contracts/README.md) |

## Local development

Python 3.12 or 3.13 and PostgreSQL are required.

```sh
cd backend/catalog-api
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
export DATABASE_URL='postgresql://terento_catalog:password@localhost:5432/terento_catalog'
export ADMIN_BOOTSTRAP_SECRET='use-a-long-random-one-time-secret'
terento-catalog-migrate
terento-catalog-collect
CATALOG_HOST=127.0.0.1 terento-catalog-api
```

The API listens on `http://127.0.0.1:8000`. The bootstrap secret creates the first
Admin account once.

Tests, from the repository root:

```sh
python -m pip install -e 'backend/catalog-api[test]'
Tests/run-backend-tests.sh
```

They need Node.js (`TERENTO_NODE_BIN` if it is not on `PATH`). The PostgreSQL
read-model tests also need PGlite. Install it outside the repository with
`npm install --no-save --ignore-scripts @electric-sql/pglite@0.5.8` and set
`PGLITE_MODULE_PATH` to its `node_modules/@electric-sql/pglite` folder. Without it
those tests are skipped locally and fail in CI.

## Commands

| Command | Use |
| --- | --- |
| `terento-catalog-api` | API and Admin |
| `terento-catalog-schedule` | Scheduler |
| `terento-catalog-migrate` | Apply pending migrations |
| `terento-catalog-collect` | Collect all provider catalogs once |
| `terento-catalog-collect-devices` | Collect the Garmin device catalog once |
| `terento-catalog-backfill-sizes` | Measure missing install sizes. `--dry-run` writes nothing |
| `terento-catalog-collect-github-downloads` | Read GitHub release download counts once |
| `terento-catalog-asset` | Prepare, review and approve device images |
| `terento-catalog-app-store` | One-time request for Apple reports. Dry run without `--apply` |
| `python -m terento_catalog.identity_registry` | Import, audit and resolve device identifiers |

## Configuration

`DATABASE_URL` is required. Everything else has a safe default. The complete list
and the validation are in `src/terento_catalog/config.py`.

| Variable | Use |
| --- | --- |
| `CATALOG_HOST`, `CATALOG_PORT` | Listen address, default `0.0.0.0:8000` |
| `CATALOG_TRUSTED_PROXIES` | Proxies whose `X-Forwarded-For` is trusted ([limits](docs/operations.md#client-address-and-limits)) |
| `COLLECTOR_SCHEDULE_UTC` | Nightly collection, default `03:00` |
| `TERENTO_ASSET_ROOT` | Device images and preview tiles |
| `PUBLIC_COMPATIBILITY_STATS_ENABLED` | Turns the public compatibility lists on |
| `OPERATIONS_INGEST_SECRET` | Lets CI send deployment observations |
| `WEB_INSTALLER_INGEST_SECRET` | Lets the web installer server send its records |
| `ADMIN_READ_TOKEN_SHA256` | Digest of the read-only operator token |
| `UMAMI_*`, `GSC_*`, `ASC_*` | Optional website, Google Search and App Store numbers in Admin |

Secrets stay on the server. They never reach a browser or a log.

## Provider catalogs

Each provider has a reviewed adapter with its own source, license, identity and
artifact rules. The scheduler runs every adapter each night as a separate phase, so
one failure keeps that provider's last good catalog and does not stop the others. A
failed provider is tried once more after six hours, unless its page may be read only
once a day.

| Provider | Adapter |
| --- | --- |
| Freizeitkarte | `collectors/freizeitkarte/` |
| OpenTopoMap | `provider_catalog.py`, `contour_source.py` |
| MapRando | `maprando.py` |
| BBBike | `bbbike.py` |
| OSMapaPL | `osmapa.py` |
| OpenFietsMap | `openfietsmap.py` |
| Lucky Maps | `luckymaps.py` |
| T-MZ | `tmz.py` |

Rules for every adapter:

- Read only provider pages and small byte ranges of a map: the ZIP directory or the
  IMG header. Do not download the map.
- A package is listed only when its name, date, region and IMG identity agree. A
  package that does not agree is left out until the provider publishes a consistent
  file.
- Do not guess a size, date or checksum. `downloadSizeBytes` is the network size and
  `installSizeBytes` the final IMG size. An unknown size is not zero.
- A complete successful collection retires only packages that disappeared from that
  provider. Installed maps are not affected.
- Geography tables give names and countries. They are not a list of allowed
  packages.
- Deploying an adapter does not activate the provider. Activation is an Admin
  action.

Public catalogs list only installable maps. They omit every `RU` region and Crimea
(`UA` with `CRIMEA`), and any package whose required IMG is larger than 4 GiB minus
one byte, the FAT32 limit. An optional file above the limit is dropped without
hiding its main map. The database keeps the rows.

Provider health is about availability. A reachable website and catalog are
`HEALTHY`, stale metadata is `DEGRADED`, and an unreachable checked file is `DOWN`.
A field that was not checked is `UNKNOWN`.

## Garmin device catalog

Every Monday the scheduler reads Garmin's official watch and cycling categories.
Product pages give text facts such as part numbers and specifications. Images are
not fetched.

A model that three complete collections in a row do not find is retired from
retail. It stays active, so its Maps value still decides installation. An incomplete
collection does not count.

The device catalog is not a compatibility list. A device in it is not a claim that
it was tested or is supported.

Device images are optional. Only an approved image under
`https://api.terento.app/assets/devices/` is served:

```sh
terento-catalog-asset prepare --device-model-id garmin-fenix-8-47-amoled \
  --scope EXACT_VARIANT --storage-key devices/garmin/fenix-8-47-amoled.webp \
  --source /path/to/normalized.webp \
  --source-type OFFICIAL_PRODUCT_MEDIA --attribution-required
terento-catalog-asset approve --device-model-id garmin-fenix-8-47-amoled \
  --scope EXACT_VARIANT --storage-key devices/garmin/fenix-8-47-amoled.webp \
  --version 1 --source-type OFFICIAL_PRODUCT_MEDIA --attribution-required
```

`prepare` keeps the image private. `approve` publishes it.

## Model identification

A report can name a model in several ways: MTP name, XML name, XML code (`006-B…`),
USB code and retail code (`010-…`). The service checks model and variant, case size,
screen, XML code and USB code against the catalog. `identity_assessment.py` owns the
rules.

A report is assigned automatically in two cases:

- `EXACT`: one candidate without a conflict, and all five checks match.
- `SINGLE_MATCH`: the rules leave one candidate without a conflict, every reported
  name matches it, and no pending link of a reported code points elsewhere.

Rules for `SINGLE_MATCH`:

- A reported Solar or inReach word prefers rows with that feature. A reported size
  prefers rows that state it.
- Reviewed aliases (`GENERATION_LABEL_BASE_MODEL_ALIASES`) can match, unless a real
  catalog row has the alias name.
- A name that several generations report (`AMBIGUOUS_REPORTED_BASE_MODELS`, for
  example `epix`) never decides between them alone.
- For models that always name their features (`SELF_NAMED_FEATURES`), the plain name
  prefers the row without the feature.
- A code alone, or `canonicalDeviceId` alone, never assigns a model.

Everything else waits in Identity review for a decision with a reason. A conflict with
a reviewed part number or USB code cannot be overridden there; any other conflict needs
a manual assignment with a written reason. The scheduler repeats the rule for waiting reports at
start and after each collection.

An unknown fact is not a negative fact. Original values, assessments and decisions
are append-only. A correction is a separate record. Approving a code link does not
reassign a report, allow an installation or publish a model.

```sh
python -m terento_catalog.identity_registry import garmin connect-iq.json
python -m terento_catalog.identity_registry import usb music-players.h
python -m terento_catalog.identity_registry specifications /path/to/product-pages
python -m terento_catalog.identity_registry audit
python -m terento_catalog.identity_registry auto-resolve
```

The commands write nothing without `--apply`. An import adds links as pending. A
stored link is never added twice. Keep the upstream license notices when you
distribute a snapshot. Raw snapshots are not in this repository.

## Map style previews

The scheduler's `map-preview-renderer` draws the tiles of the public Map styles page
for the places in `contracts/map-preview-areas.json`. It runs only with
`MAP_PREVIEW_ENABLED=true` and only for providers switched on in Admin.

In its window it finds layers that are missing, failed, outdated or old. For each one
it picks a package by country and region hints, downloads it without redirects except
those the adapter allows, checks that the map covers the place, draws WebP tiles and
deletes the download. Finished layers are published as a release under
`<TERENTO_ASSET_ROOT>/previews/releases/<id>`. The two newest releases stay.

| Variable | Default | Use |
| --- | --- | --- |
| `MAP_PREVIEW_ENABLED` | `false` | Start the renderer |
| `MAP_PREVIEW_WINDOW_UTC` | `00:00-06:00` | Window. Equal start and end means all day |
| `MAP_PREVIEW_REFRESH_DAYS` | `90` | Redraw after this many days |
| `MAP_PREVIEW_PUBLISH_MINUTES` | `30` | Shortest time between two releases in a window |
| `MAP_PREVIEW_RENDER_JOBS` | `1` | Tiles drawn in parallel, 1 to 16 |
| `MAP_PREVIEW_MAX_TOTAL_BYTES` | `28000000000` | Disk space that all releases may use |
| `MAP_PREVIEW_MAX_SOURCE_BYTES` | `5368709120` | Largest map to download |
| `MAP_PREVIEW_MIN_FREE_BYTES` | `35000000000` | Free space that must remain |
| `TERENTO_PREVIEW_WORK_DIR` | `/var/lib/terento/preview-work` | Temporary downloads |
| `TERENTO_PREVIEW_RENDERER` | `/usr/local/bin/terento-preview-render` | Renderer program |
| `TERENTO_PUBLIC_API_URL` | `https://api.terento.app` | Base of the tile addresses |

`terento-preview-render` in `renderer/` is built from an unmodified, pinned part of
GPXSee (GPL-3.0). Build it with Qt 6:
`cmake -S renderer -B build && cmake --build build`.

## Other scheduled work

- GitHub release downloads: every hour, only the `.dmg` and `.zip` counts and the
  release identity.
- Linked GitHub issues: a closed linked issue resolves its diagnostics, normally
  within 15 minutes. Reopening an issue does not reopen the diagnostic.
- Raw events are deleted after 24 months.
- `/health` only reads. It checks the migration list and the diagnostic tables and
  answers `503` when storage is missing or incompatible.
