# Catalog API

Base address: `https://api.terento.app`

Payload schemas and fixtures are in [contracts](../../../contracts/README.md). The
meaning of each number is in the
[statistics contract](../../../contracts/STATISTICS_CONTRACT.md). The layout of the
Admin pages is in [Admin behavior](admin-behavior-contract.md).

## Rules for all routes

- Responses have `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `Strict-Transport-Security` and `X-Frame-Options: DENY`. Responses that are not HTML
  also have `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`.
  Admin pages have their own policy with a nonce.
- Event routes need `Content-Type: application/json`. Unknown fields give `400`, a
  wrong type `415` and a body that is too large `413`.
- An event ID is stored once: `201` for a new record and `200` for a repeated one.
- A timestamp needs a time zone and cannot be before 2026-08-01.
- The raw body and the client address are not stored. Limits are counted per client
  address in memory, and a request over the limit gets `429`.
- No route serves provider map files.

## Public routes

| Route | Returns | Cache |
| --- | --- | --- |
| `GET /health` | `200` when the database and its migrations are usable, else `503` | `no-store` |
| `GET /maps/catalog.json`, `/maps/catalog-v3.json` to `/maps/catalog-v8.json` | [Map catalog](#map-catalog) | `no-store` |
| `GET /maps/previews/manifest.json` | Places and layers of the Map styles page | 5 minutes |
| `GET /assets/previews/<release>/<area>/<style>/<z>/<x>/<y>.webp` | One preview tile | Immutable |
| `GET /devices/catalog.json` | [Device catalog](#device-catalog) | 5 minutes, `304` |
| `GET /devices/installation-policy.json` | [Installation policy](../../../contracts/INSTALLATION_AUTHORIZATION.md) | `no-store` |
| `GET /assets/devices/<asset>.webp` | An approved device image | Immutable |
| `GET /compatibility/public/models.json` | [Public compatibility](#public-compatibility) for the website | 1 minute on the server |
| `GET /compatibility/public/top-models.json` | The same for the app | 1 minute on the server |

### Map catalog

The route decides which providers a client sees
([versions](../../../contracts/README.md#map-catalog-versions)). A provider that was
never `ACTIVE` is in no catalog.

A catalog lists maps that can be installed. It leaves out `RU` regions, Crimea and maps
whose required IMG is larger than 4 GiB minus one byte. Other blocked maps stay in the
list with `downloadBlockReason` on the provider or the package:

| Value | Meaning |
| --- | --- |
| `PROVIDER_DOWN` | The provider's downloads do not answer |
| `PROVIDER_PAUSED` | The provider is paused in Admin |
| `PROVIDER_RATE_LIMITED` | The provider asked to wait |
| `STATUS_STALE` | The last check is too old |
| `ADMIN_DISABLED` | Downloads of this map are off in Admin |
| `PACKAGE_UNAVAILABLE` | The map has no validated file |

Fields with a special meaning:

- `sourceURL` and `sourceUrl` are always the provider's own address.
- `downloadSizeBytes` is the size of the download. `installSizeBytes` and the
  `sizeBytes` of an artifact are the size of the final IMG. Null means unknown. The
  `sizeBytes` of a map is the download size, for old clients.
- `version` is the year, the month and sometimes the day. Clients compare it to find
  updates. `release` is the label for people.
- An artifact has the `kind` `main` or `contours`. Only `main` is required.
- `sourceProof` binds a file to its address, `ETag`, sizes, title and map ID, plus the
  provider's checksum if there is one. The app checks the file against it.
- `conflictGroup` names maps that share a map ID and cannot be on one device.
- `updatedAt`, `ETag` and `Last-Modified` depend only on the providers in that catalog.

Every response is a fresh `200`, also for a conditional request, because availability
changes with time.

For a local test of a provider that is not active, a Debug app build adds
`?preview=<provider>` to v6, v7 or v8. The server accepts only the IDs in
`CATALOG_PREVIEW_PROVIDERS`, and their maps stay blocked.

### Device catalog

`catalogVersion: 2` lists Garmin models with `id`, `family`, `model`,
`canonicalModel`, `variant`, `caseSizeMm`, `displayType`, `screenTechnology`,
`solar`, `inReach`, `partNumber`, `productURL` and `active`. Null means unknown. A
model in the list is not a claim that Terento supports it. Models that Garmin no
longer sells stay in the list.

`asset` is an approved Terento image (`AVAILABLE`) or `MISSING`. `sourceAsset` is an
official Garmin image address on `res.garmin.com`, which the Mac loads itself. Without
both, clients show the neutral Terento image. Clients show the text in `legal` with
Garmin images. An image never means support or a partnership.

### Public compatibility

Both routes return `404` unless `PUBLIC_COMPATIBILITY_STATS_ENABLED=true`. They list
only models that an administrator published. `limit` can be 1 to 500.

- `successfulInstallations` counts app and web installer results.
  `appSuccessfulInstallations` and `webSuccessfulInstallations` are the parts.
- `evidenceStatus` uses only app results: `TESTING` for 0, `TESTED` for 1 or 2,
  `SUPPORTED` for 3 or 4, and `VERIFIED` from 5. It is not a write permission and not a
  support badge.
- `models.json` also has a display name, the variant and an image. It can list a model
  that has web results only. Its `compatibilityIdentity` is then null.
- Clients match the exact variant. They never use a model of another size.

## Event routes

| Route | Body limit | Per minute | Contract |
| --- | --- | --- | --- |
| `POST /compatibility/events` | 16 KiB | 300 | [Contracts](../../../contracts/README.md#event-rules) |
| `POST /map-events` | 8 KiB | 600 | [Contracts](../../../contracts/README.md#event-rules) |
| `POST /app-funnel/events` | 4 KiB | 120 | [First run](../../../contracts/APP_FUNNEL_CONTRACT.md) |
| `POST /support/reports` | 64 KiB | 10, and 30 in 24 hours | [Support reports](../../../contracts/SUPPORT_REPORT_CONTRACT.md) |

**Compatibility events** report the result of each map on a device. An install and an
update use the same route. An update has `operationKind: "update"` and
`oldMapPreserved`, and is stored in `map_update_diagnostic`. `phaseOutcome` is
`SUCCEEDED`, `FAILED` or `NOT_STARTED`. The provider must be in the server's list of
accepted sources, or be `custom` for an imported map. There is no public delete route.

**Map events** report downloads, installs and updates of catalog maps:

- `DOWNLOAD_STARTED`, `DOWNLOAD_PROCESSING`, `DOWNLOAD_SUCCEEDED`, `DOWNLOAD_FAILED`,
  `DOWNLOAD_CANCELLED`, `DOWNLOAD_INTERRUPTED`
- `INSTALL_SUCCEEDED`, `INSTALL_FAILED`
- `MAP_UPDATE_SUCCEEDED`, `MAP_UPDATE_FAILED`

`acquisitionId` and `componentKind` belong together and connect the phases of one
download. `acquisitionPurpose` is `install` or `update`. `failureReason` is allowed only
with `DOWNLOAD_FAILED`. The accepted values are in `map-event.schema.json`. A `mapId`
that the catalog does not know yet is kept as `reported_map_id`.

**Support reports** answer with `{"reference":"TR-XXXXXX","status":…}`. A conflict with
another report's reference gives `409`.

## Server routes

These routes need `Authorization: Bearer` with their own secret. Without the setting
they always answer `401`.

| Route | Secret | Use |
| --- | --- | --- |
| `POST /internal/web-installer/events`, `/relay-jobs` | `WEB_INSTALLER_INGEST_SECRET` | [Web installer records](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md) |
| `POST /internal/operations/observations` | `OPERATIONS_INGEST_SECRET` | Results of reviewed GitHub workflows |
| `GET /internal/operations/report-context` | `OPERATIONS_INGEST_SECRET` | Provider status for the weekly report |
| `GET` and `POST /internal/attention` | `ADMIN_READ_TOKEN_SHA256` holds the digest | Operator agent |

### Operator agent

The token reads open work and Admin pages as text, and can make three kinds of review
decisions. It is not an Admin login. Changing or removing the digest revokes it.

`GET /internal/attention` (12 per minute) returns `schemaVersion: 1` with the sections
`counts`, `identityConflicts`, `installationProblems`, `updateProblems`, `plannedFixes`,
`supportReports`, `modelSources`, `systemChecks` and `watchSideFailures`. A section that
cannot be read is `{"available": false}`. `plannedFixes` has one item per planned result
(`kind`, `diagnosticId`, `version`, `note`), while its count is in operations.

`GET /internal/attention?page=/admin/...` (60 per minute) returns one Admin page as
text with its links, or the JSON of an Admin JSON route. `page` must be URL-encoded.
Sign-in, account, static files and downloads are refused with
`400 page_not_readable`.

All text passes the same filter as issue reports. It removes email addresses, device
IDs, secrets and local paths. Reading changes nothing.

`POST /internal/attention` (10 per minute) accepts exactly one action:

| `action` | Other fields |
| --- | --- |
| `plan_installation_diagnostic` | `diagnosticId`, `version`, `note` |
| `resolve_installation_diagnostic` | `diagnosticId`, `reason`, `note` |
| `reopen_installation_diagnostic` | `diagnosticId`, `note` |
| `plan_update_diagnostic` | `diagnosticId`, `version`, `note` |
| `resolve_update_diagnostic` | `diagnosticId`, `reason`, `note` |
| `reopen_update_diagnostic` | `diagnosticId`, `note` |
| `review_model_source` | `mappingId`, `status` (`APPROVED` or `REJECTED`), `note` |

- `diagnosticId` is one exact key from the read. An installation key has the form
  `result:<operation UUID>:<index>`.
- `version` is an app version `X.Y.Z`. The `note` of a plan says what the fix solves, and
  a new plan replaces the earlier one. Only an active failure can be planned.
- `reason` is `NOT_TERENTO_ISSUE` or `FIXED`.
- `note` has 1 to 486 characters and is stored as `Claude agent: <note>`.
- The agent can reopen only its own resolution and change only its own code review. Any
  other gives `409 not_agent_resolution` or `409 not_agent_decision`.
- The action runs the same change and audit as Admin. It never changes a result, a
  statistic, a permission or public compatibility, and deletes nothing.

## Admin

Admin has its own sign-in. The first account is created once at `/admin/setup` with the
bootstrap secret. Passwords use salted PBKDF2-SHA256. Sessions and CSRF values are
stored as hashes, and cookies are `Secure`, `HttpOnly` and `SameSite=Strict`. Ten failed
sign-ins from one address in 15 minutes block further attempts. A new password signs out
all other sessions.

Pages are `no-store` and `noindex`. Without a session, pages redirect to
`/admin/login` and JSON routes answer `401`. Every `POST` needs the CSRF token and writes
an audit record. A form error is an HTML page, a JSON route answers with JSON, and a
storage failure is `503`.

Most pages accept `period` (`today`, `24h`, `7d`, `30d`, `all`) and `timeZone`. Without a
zone, the cookie `terento_admin_tz` is used, then UTC.

| Page | Content |
| --- | --- |
| `/admin` | Dashboard |
| `/admin/first-run`, `/admin/app-funnel.json` | First run |
| `/admin/web-installer`, `.json`, `.csv` | Web installer |
| `/admin/web-visits` | Website, Google Search and App Store tabs |
| `/admin/installations`, `/admin/diagnostics?identity=…` | Results per model and their history |
| `/admin/devices`, `/admin/devices/<id>`, `/admin/devices.json` | Device catalog and evidence |
| `/admin/device-identification` | Model sources |
| `/admin/map-statistics`, `/admin/map-statistics.json` | Maps |
| `/admin/providers`, `/admin/providers.json`, `/admin/providers/<id>` | Providers |
| `/admin/providers/<id>.json` | One provider, with its preview layers and their last problem |
| `/admin/update-diagnostics` | Update reports |
| `/admin/support-reports`, `/admin/support-reports/<reference>` | Support reports |
| `/admin/review/identity`, `/planned`, `/github-issues`, `/missing-reports` | Review queues |
| `/admin/system-health` | Health |
| `/admin/inventory-metrics.json` | Read times per model |
| `/admin/test-data` | Local test data and its removal |
| `/admin/account` | Password |

### Admin actions

| Route | Effect |
| --- | --- |
| `POST /admin/diagnostics/plan`, `/resolve`, `/reopen`, `/issue` | Review an installation result |
| `POST /admin/diagnostics/identity`, `/identity-source` | Assign the model or correct a reported value |
| `POST /admin/update-diagnostics/plan`, `/resolve`, `/reopen`, `/issue` | Review an update report |
| `POST /admin/support-reports/handle`, `/reopen`, `/issue` | Review a support report |
| `POST /admin/review/missing-diagnostics/dismiss`, `/undo` | Hide a failed map event without a device report |
| `POST /admin/devices/public-compatibility` | Publish or withdraw a model |
| `POST /admin/devices/identity-mapping` | Approve or reject a code link |
| `POST /admin/devices/support`, `/authorization` | Internal support note. It gives no write permission |
| `POST /admin/test-data/purge` | Delete local test data |

A review action never changes the original result. A linked issue must be `#1` or
higher. The server reads linked issues from GitHub and resolves the diagnostic when the
issue is closed.

### Provider actions

All routes start with `/admin/providers/<id>`.

| Route | Body | Effect |
| --- | --- | --- |
| `POST /state` | `{"status":"ACTIVE"}`, `PAUSED` or `RETIRED`, and `reason` | Change the state |
| `POST /retire` | `{}` | Retire the provider and keep its history |
| `POST /check` | `{}` | Check the provider's health |
| `POST /collect` | `{}` | Collect the catalog |
| `POST /rechecks` | `{}` or `{"packageId":…}` | Check broken files again. `GET` shows the jobs |
| `POST /health-schedule` | `{"intervalHours":1}`, 6 or 24 | Change how often health is checked |
| `POST /downloads` | `{"packageId":…,"enabled":false,"reason":…}` | Turn downloads of one map on or off |
| `POST /previews` | `{"enabled":true}` | Turn Map styles previews on or off |
| `GET /health`, `/runs`, `/audit` | | Latest checks, collections and changes |

- `ACTIVE` needs a healthy last check and a complete collection in which every required
  file is validated. Otherwise the answer is `409 provider_activation_blocked`.
- One operation per provider runs at a time. A second one gets `provider_busy`.
- A retired provider answers `409 provider_retired`.
- Health is checked every hour by default. A health check samples up to eight source
  addresses. `429` stops the check and starts a waiting time.

### Maps statistics

`GET /admin/map-statistics.json` accepts `provider`, `map`, `region`, `dateFrom`,
`dateTo`, `period`, `timeZone`, `source` (`all`, `app`, `appstore` or `web`),
`eventType`, `outcome`, `detailPage` and `detailPageSize` (25 or 50).

- `rows` is the whole population. Each row is a group of events. `operation_count` is
  the number to use.
- `summary` has the totals of the period and `allTimeSummary` the totals of all time.
  `trend` and `bucket` are for the charts.
- `detailRows` is one page of the event list. It has app reports only.
- `linkage` shows how many map results have a device report. Use the `freshMap*` fields.
  The other fields count operations.

### Website, Google and App Store numbers

The Web visits page loads its numbers from `GET /admin/api/umami`, `/admin/api/gsc` and
`/admin/api/app-store`. They always answer `200`. Each block has its own state: `ok`,
`stale` with the last good value, `unavailable` or `hidden`.

| Source | Settings | Refresh |
| --- | --- | --- |
| Umami, read-only key | `UMAMI_BASE_URL`, `UMAMI_WEBSITE_ID`, `UMAMI_API_KEY` | 15-minute cache |
| Google Search Console, service account | `GSC_SERVICE_ACCOUNT_JSON`, `GSC_PROPERTY` | 1-hour cache |
| App Store Connect, Sales and Reports key | `ASC_ISSUER_ID`, `ASC_KEY_ID`, `ASC_PRIVATE_KEY` | Hourly, by the scheduler |

Redirects are refused, so a key never goes to another host. Logs contain a reason, and
never a key, an address or a response. Without settings the block says so and the rest
of Admin works.

Apple's report request is created once with an Admin key:
`terento-catalog-app-store request` shows the current state, and `--apply` creates it.
The Admin key is used for that run only and is not stored.

## Provider adapters

Each adapter module documents its source, accepted files and proof. The common limits:

- Only the reviewed host and path shape are accepted. BBBike, OSMapaPL, OpenFietsMap,
  Lucky Maps and T-MZ requests refuse every redirect. File requests to the other providers
  may be redirected only within the same host. The download for a map preview also
  refuses redirects, except one Lucky Maps redirect to the same file name.
  If a transfer ends early, it continues from the last byte of the same file.
- Byte-range answers must be `206` with the exact range, a strong `ETag` and
  `Last-Modified`, and must stay the same between two requests.
- `403`, `429` and `5xx` stop the collection. The last good catalog stays.
- A file that fails validation is not offered. If the map was known before, it stays in
  the list as `UNAVAILABLE` without a proof.

| Provider | First catalog | Collection reads |
| --- | --- | --- |
| Freizeitkarte | v1 | Release page, region pages, ZIP directory |
| OpenTopoMap | v1 | Country pages, ZIP directory, contour files |
| MapRando | v3 | Directory page, IMG header |
| BBBike | v4 | Region pages, README, ZIP directory |
| OSMapaPL | v5 | Index page, start and end of each ZIP |
| OpenFietsMap | v6 | Folder lists, start and end of each ZIP |
| Lucky Maps | v7 | The author's JSON index, IMG header and product data |
| T-MZ | v8 | One page, start and end of each ZIP, once a day |

Each package in the catalog carries the provider's attribution, license and source link. The
terms are on [terento.app/legal](https://terento.app/legal/).
