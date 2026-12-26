> Behavioral requirements and release acceptance criteria:
> [Admin behavior contract](admin-behavior-contract.md). Route descriptions below
> describe implementation; known gaps are not a waiver of that contract.

# Catalog API contract

Every API response carries `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer`, `Strict-Transport-Security: max-age=31536000`
and `X-Frame-Options: DENY`. Non-HTML responses also carry
`Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`; Admin
HTML pages send only their own nonce-based CSP.

## Local provider recovery and update diagnostic additions — 2026-10-02

Requires additive migrations `064_provider_rechecks_update_diagnostics.sql` and
`065_update_diagnostic_review.sql`.
This describes the local implementation, not deployed route availability.

- `POST /admin/providers/{id}/rechecks`: authenticated and CSRF protected;
  body `{}` selects failed/unavailable artifacts, or `{ "packageId": "..." }`
  selects one provider-owned, non-retired package. Returns `{ "jobId": ... }`.
  A retired provider returns `409 provider_retired`.
  The same active scope reuses its queued/running job. Another active scope
  returns provider-busy; recent completed checks return an explicit cooldown
  with the earliest retry time.
- `GET /admin/providers/{id}/rechecks`: authenticated, no-store/noindex;
  returns `{ "jobs": [...] }`, the latest ten jobs, including state, results
  and any retry-not-before time. States are `QUEUED`, `RUNNING`, `SUCCEEDED`,
  `FAILED`, `INTERRUPTED`. The existing scheduler runs the persistent queue.
- `GET /admin/update-diagnostics`: authenticated HTML, no-store/noindex.
  Optional `outcome=succeeded|failed|not_started`, exact catalog `deviceId`,
  `lifecycle=ACTIVE|RESOLVED` and nonnegative `offset` paginate 50 reports.
  `eventId` accepts a map-update statistics UUID; `diagnosticId` accepts a
  diagnostic UUID. These identifiers are mutually exclusive and cannot be
  combined with list filters or pagination. The list page (`Update reports`)
  adds report totals for the list scope (`total`, `succeeded`, `failed`,
  `not_started`, `open_failed` raw report rows for the `deviceId`/`lifecycle`
  scope, independent of `outcome` and `offset`); a failed totals query leaves
  the list usable with unavailable tiles.
  Invalid filters return 400 as an HTML page; unavailable storage returns 503. No matching
  or ambiguous diagnostic renders an explicit availability message.
- `POST /admin/update-diagnostics/issue|plan|resolve|reopen`: authenticated,
  CSRF-protected form actions targeting one `diagnostic_id` UUID. Issue actions
  link a validated repository issue number (`#1` or higher; `#0` is `400`) or
  unlink it; they do not create
  GitHub issues. Resolve requires a `resolution_reason` (`FIXED`,
  `NOT_TERENTO_ISSUE` or `OTHER`) and accepts
  an optional note up to 2,000 characters. Plan requires `planned_version`
  (`X.Y.Z`) and `planned_note` (what it fixes, up to 500 characters), or
  `plan_action=remove`, and accepts only an active failed report. A missing report returns 404, invalid
  input 400. Reopen of an active report and resolve of a resolved report are
  no-op successes (redirect, no write, no audit). Review changes are audited
  without changing original outcome facts. Closed linked GitHub issues resolve
  active reports during the existing synchronization job; reopening remains an
  explicit admin action.

Exact-model device detail includes separate reported update counters and
paginated update history (`updateOutcome`, `updateOffset`, `updateLifecycle`).
New update intake uses the server's existing identity assessment to attach an
exact catalog model and variant; client identity claims alone are insufficient.
Historical reports without an assessment remain unassigned. Counters follow
the independent diagnostic population and conflict exclusions in
`contracts/STATISTICS_CONTRACT.md`; they never change installation statistics.

`POST /compatibility/events` accepts an additive schema-v4 update report:
`operationKind: "update"` plus required Boolean `oldMapPreserved`; existing
operation ID, provider, region, stage, write-started fact and closed update
failure code carry the result. `phaseOutcome` is `SUCCEEDED`, `FAILED` or
`NOT_STARTED`. The backend stores these in `map_update_diagnostic`, never in
installation evidence or compatibility aggregates. An absent discriminator
retains the existing installation contract. `oldMapPreserved` is invalid on
an installation report; unreviewed update codes are rejected.

Update reports use the existing diagnostic sharing preference and delivery controller, while
map-use statistics retain their independent preference. Update diagnostics are
pruned after 24 months by the existing evidence-retention task. No new raw logs,
paths, serial numbers or manifests are transmitted. Exact correlation requires
one matching operation/provider/region and outcome. Region matching lowercases
both values because map-use intake lowercases canonical region codes; no name
aliases or timestamp-based inference
or historical reconstruction is performed. See ADR0033 and the shared app/API
release contract for deployment order.

Base URL in production:

```text
https://api.terento.app
```

The map and device catalog routes are public read-only metadata. Compatibility
evidence and map-operation statistics are separate data boundaries: the former
is an explicit product-purpose sharing flow, while the latter accepts only
privacy-minimised map operation events from registered providers. Compatibility evidence is
accepted for the explicit currently enabled and reviewed provider set plus the
separate `custom` local-IMG source label. Custom
events use literal `custom` region and release labels so no local filename,
hash-derived identity, or provider claim is uploaded. Provider installation
evidence can be linked to map-operation events by a shared operation ID when
both default-on diagnostics streams are enabled; users can disable either
stream from the app's Diagnostics window. Custom events do not create a provider
map-statistics event; eligible custom fresh results can still be projected into the
private map-statistics read model without a guessed catalog package or country.
Provider controls and statistics are private
authenticated admin routes. No route serves map binaries.

## `POST /compatibility/events`

Accepts at most 16 KiB of allowlisted schema-version-1 through schema-version-4 JSON under the client’s
default-on privacy-minimised diagnostics policy. Event UUIDs are idempotent. Unknown fields, local paths, malformed
payloads, providers/sources outside the current compatibility-evidence allowlist, and
privacy-prohibited data are rejected. A `timestamp` without a timezone, or
earlier than 2026-08-01T00:00:00Z (before any Terento client existed), is
rejected with `400`; every released client sends UTC. A future client time is
stored as reported (see `contracts/STATISTICS_CONTRACT.md`). The compatibility evidence source
allowlist is explicit and remains separate from the provider-neutral map
catalog; a new reviewed provider must be added to that allowlist and pass the
normal review before its compatibility events are accepted. `custom` is a
fixed local-IMG source label, not a provider, and only accepts literal
`custom` region and release values. New schema-version-4 clients do not send
deletion credentials; schema versions 1–3 remain readable for backward
compatibility. The body must be `Content-Type: application/json` (`415`
otherwise; every released client sends it). The endpoint is rate limited to 300
well-formed reports per client address per minute (derived behind the trusted
reverse proxy; `413`/`415` requests are not counted) and stores allowlisted columns in
the separate compatibility table. The original JSON body is not retained.
New clients do not send a post-install
confirmation signal; legacy `userConfirmed` fields are tolerated only for
backward compatibility with older beta clients. Upload failure never changes
the macOS installation result.

Version 2 events may include an exact `compatibilityIdentity`, `variant`,
`caseSizeMm`, privacy-safe `displayType`, and `canonicalDeviceId`, plus
optional `reconnectVerified` and `mapVisibleAfterReconnect` observations.
Older beta clients remain accepted when the newer identity fields are absent;
such model-only evidence must not be matched to a sibling exact variant.
Reconnect is never required for any compatibility status. The canonical
aggregate groups by `canonicalDeviceId` when available and uses exact
`compatibilityIdentity` only as the fallback for older uncanonicalized events.
It then uses the successful shared installation count: `TESTING` for zero successful installations on
recognized map-capable evidence, `TESTED` for 1–2, `SUPPORTED` for 3–4, and
`VERIFIED` for 5 or more. Failed reports, opt-out local installs, and duplicate
event IDs do not increase the successful count. Firmware variation, physical
device count, operator review, reconnect, and map visibility are retained only
as optional evidence dimensions and do not promote a status.

Version 3 groups all map results from one Install press under a random
`operationId`; each result is identified by `mapResultIndex` plus package/map,
provider/region and selected-component facts. The exact app release/build plus
controlled failure stage/code, write/remote-object/cleanup booleans, and a
coarse transfer progress bucket are recorded. It may also record the sanitized
raw MTP model label and one allowlisted identity-source category
(`MTP_SERIAL`, `GARMIN_UNIT_ID`, or `UNAVAILABLE`) without the identifier value.
It never accepts raw native messages, local paths, object IDs, manifests,
hashes, serials, Unit IDs, or local watch keys. Selected maps not reached after
an earlier failure use `NOT_STARTED`. Download, extraction, source-validation,
and preflight failures remain visible in private operation detail but do not
enter fresh-install attempts or compatibility rates when `writeStarted=false`.
A current missing write fact is unknown and is not guessed. Compatibility
thresholds count distinct verified per-result successes, not child component
rows; optional contours remain part of the main-map result. Legacy events remain
one operation each.

Schema version 4 keeps the structured diagnostics contract while removing the
per-event deletion token. Uploaded compatibility events are immutable through
the public API; `DELETE /compatibility/events` returns `405 Method Not Allowed`.
The authenticated `/admin` GET views project the same
persisted compatibility columns and remain schema-version agnostic: v4 uses
the existing model, variant, firmware, operation, outcome, and failure fields.
Admin workflow metadata is extended separately by migration 040 and is not
part of the public or native event contract.

`GET /health` is read-only and does not run retention. Compatibility events
older than 24 months are pruned by the catalog scheduler, not by a health
request. The production scheduler is configured for 03:00 UTC daily; with
that schedule, cleanup may lag by up to 24 hours, which is accepted behavior.
The candidate scheduler implementation documenting this behavior has not
been deployed to production.

If a provider's collection fails in the nightly cycle, the scheduler collects
only the failed providers once more 6 hours later. The normal cooldown and
provider lock still apply. Providers whose source may be read once a day
(`tmz`) are never retried. A second failure keeps the previous snapshot and
waits for the next nightly cycle.

### Optional v4 failure context: server-first acceptance

The additive server contract accepts optional top-level `failureContext` and
`originalFailureContext` only on version 4, including explicit null values.
In v4, omitted and explicitly null values both mean unavailable and normalize
to absence. Non-null objects have the same closed,
nonrecursive shape, with optional nested `protection`; the exact enums,
required fields and numeric bounds are defined in the
[shared event contract](../../../contracts/README.md#structured-installation-failure-context).
Versions 1–3 remain accepted unchanged without these fields; existing v4 clients
may omit them or send null. Null-as-absent requires no schema v5 or additional
migration; persistence uses SQL NULL, not JSONB `null`. This server-first change does not implement app emission or
comparator version 2 and does not establish deployment.

Each non-null context object requires boundary, classification source and device presence.
Only allowlisted enums, bounded integers, and the documented nullable target
booleans are accepted. Native namespace/code must occur together, with a signed
32-bit code and no boolean-to-integer coercion. Unknown nested properties and
privacy-prohibited values are rejected; allowing a structured object is not an
exemption from the existing privacy checks or the 16 KiB request limit.

Cleanup failure retains its terminal cleanup context separately from the
unchanged originating context. A successful main-map outcome does not by itself
forbid context for a failed optional component: it requires explicit
`componentKind=contours`, `optionalComponentSelected=true` and
`optionalComponentOutcome=FAILED`, with boundary checked against
`optionalComponentFailureStage`. Aggregate `cleanupSucceeded` may refer to
another component and cannot alone invalidate that context. A non-null original context
requires a non-null terminal context object with boundary `cleanup`; an absent
or null terminal context is insufficient. Component kinds must match
when both are supplied, and original protection is checked against its own
boundary. Reject either context field on versions 1–3, even when null, before
null normalization or any legacy validation early return. Intake checks consistency where the
reported fields establish it and preserves legacy requests without context.
Context does not change statistical populations, event idempotency, sharing,
retention or device-operation authority. Missing or explicitly null fields remain
unavailable in authenticated diagnostics and generated issue reports.

### Optional `inventoryMetrics` and `GET /admin/inventory-metrics.json`

Schema-version-4 events may carry the optional `inventoryMetrics` object
defined in `contracts/compatibility-event.schema.json` (`scope` `FULL|GARMIN`,
pre-write object count and duration, optional post-write count and duration;
unknown nested keys and out-of-range values are `400 invalid_inventory_metrics`).
Installation reports store it in `inventory_metrics` and show it in the Admin
installation report Technical details; update reports keep it in their stored
payload. `GET /admin/inventory-metrics.json` (admin session) returns, per exact
model identity and scope, the non-local report count, median/p90 pre-write
duration and object count, and the last report time. Diagnostics only; never
an input to counts.

## `GET https://api.terento.app/admin`

Returns the authenticated operator Dashboard. The default period is the last 24
hours; `?period=today`, `?period=7d`, `?period=30d`, and `?period=all` are also
supported, and an unknown value falls back to the default. `today` runs from
midnight in `?timeZone=` (the selected Admin time zone; unknown is UTC) until
now, with hourly trends. Without `?timeZone=` the page uses the zone that the
Admin time-zone script saves in the `terento_admin_tz` cookie (`Path=/admin;
SameSite=Strict; Secure`; an absent or unknown value is UTC), so navigation
links render in the operator's zone once; the script reloads the content only
when the browser zone differs from the zone the page was rendered in
(`data-time-zone` on the period form). Every period-scoped section (chart totals and
trends, Activity, First run and App downloads) uses the same window.

There is no summary tile row. The Downloads and Installs chart cards come
first; the number row carries the period totals (successful, failed, success
rate and the change against `previous`, the same values one period earlier),
the cards only the chart and a legend naming its series without counts (all-time
totals are on Maps). The payload still carries the
period purpose breakdown (`downloadPurposes`: install, update, unknown), which
the Dashboard does not render. Needs attention covers unresolved work across all dates in
rows (zero-count rows are omitted) read only from `admin_review_summary()`, the
open failed update count (`open_failed_update_count()`, section `failedUpdates`)
and the open
public support-report count (`support_report_open_count()`), plus one System
checks row only when the overview's system health snapshot (the same
`operational_health_snapshot()` data Health renders) has failed or degraded
checks other than the provider Catalogs check; it links to
`/admin/system-health?status=FAILED` (or `WARNING` when none failed), a
client-side query the Health status filter honours, and one Providers row only
when an active provider has a problem. Maps unknown is not rendered there; an
unavailable query shows
`—` and `Unavailable`. The Identity review row links to `/admin/review/identity`. App downloads is the separate Terento `.dmg` and `.zip`
cumulative-counter trend and is omitted without usable data. Activity is bounded
and internally scrollable: the newest rows of the period, selected by the same
effective time as the totals (receipt time for a client clock more than 10
minutes ahead), with unfinished acquisitions (download started or processing
without an outcome) left out before the bound. Generic rows have no Maps link
unless an exact event/detail destination exists.

`admin_overview` reads every section independently (map snapshot, GitHub
downloads, providers, system health, previous period, failed updates, support
reports); it reads no first-run funnel,
compatibility snapshot, all-time map totals, Maps unknown count or missing-report
rows, which the Dashboard does not render;
one failing read model is logged and renders that card as unavailable while the
page returns 200. The review summary query runs only for `/admin`.

Activity presents installation/update status followed by one context row:
map/region, provider (except Custom .img), and a catalog-assessed model and
variant when an exact diagnostic relationship exists. Missing or ambiguous
identity is omitted. This display enrichment does not alter event populations,
installation/update counters or compatibility evidence.
Retained, agreeing update diagnostics with `NOT_STARTED` and `writeStarted=false`
also appear as “Update not started”, with the authored reason and an
exact diagnostic-detail link. Their history remains visible after review is
resolved. Conflicting outcome, model, write or reason reports remain unclassified;
no device identity is guessed. These read-only Activity rows do not increment
update failures or fresh-install counters and do not manufacture map events.

Map/package reconciliation requires shared operation, provider, and exact or
unambiguous package-region identity. Operation ID alone is not a unique map.
Historical acquisition failures remain activity and Maps evidence. A failure
with `write_started=false` is not projected as `INSTALL_FAILED` or a fresh
installation attempt. Existing explicit map events and eligible fallback rows
are deduplicated by logical map result. A diagnostic-only fallback result keeps
its reported region but an unknown package, map name, map type, canonical region
and country: provider + region never establishes a package, so it counts in
fresh totals but not in Popular maps or All maps, and a later catalog change
cannot rewrite its history. Maps Countries reads its country from the reviewed
provider region codes (`country_scope` in the private Maps rows: a country code,
`several`, or null).

A map install failure without a matching device diagnostic is counted in Needs
attention (Missing reports) across all dates and is keyed by the immutable event
ID. `GET /admin/review/missing-reports?offset=N` lists every task, 50 per page,
from `Database.missing_diagnostic_failures()` with the same predicate and total
as the count; an invalid offset returns an HTML 400 page. Authenticated,
CSRF-protected dismiss and undo routes change only operator review state and its
audit; with `return_to=/admin/review/missing-reports` they redirect back to the
list (any other value returns to `/admin`). An exact event link opens collapsed Maps Event detail without changing
aggregate statistics. Compatibility evidence remains the source for exact-device
facts and actionable diagnostic work.

App download counter history keeps `.dmg` and `.zip` separate. The first valid
snapshot is a baseline; unchanged counters are observed zero; missing snapshots
are unknown. Counter decreases or confirmed population changes are discontinuity.
Gap and period-boundary increases are retained as uncertain intervals, and
aggregated partial buckets stay marked partial. Buckets follow the map trend rule
(today and 24h hourly, 7d daily, 30d weekly, all time adaptive by observed span). A failed GitHub read does not
erase the last successful observation or timestamp.

Authenticated HTML routes answer errors with an HTML page inside the admin
chrome (400 invalid link, 404 not found, 503 unavailable); JSON routes
(`*.json`, provider JSON resources and `/admin/providers/{id}/rechecks`) keep JSON
errors, and the recheck status route now returns `503
provider_rechecks_unavailable` instead of dropping the connection. Every
`POST /admin*` (forms and provider JSON actions, including the session lookup)
that hits a storage failure without a more specific error returns JSON `503
{"error":"admin_unavailable"}` instead of dropping the connection; existing
`400`/`303` answers are unchanged. Admin form fields containing a NUL character
are rejected with `400 invalid_form`. Inline
scripts carry the CSP nonce only at their template sites through a per-process
unguessable placeholder; the assembled body is never post-processed for
`<script>`. Open pages check freshness every two minutes while visible and once
when the tab becomes visible again, by re-reading their own URL and comparing
`data-admin-revisions`; revisions hash only displayed data, never request-time
values or observation clocks (`docs/admin-behavior-contract.md`, Freshness
notice).

Production `/admin*` is protected by the application's native admin session and
CSRF checks; Cloudflare Access and the origin assertion guard were removed by
owner decision on 2026-10-12. The first administrator can be created only once through `/admin/setup`
with the environment bootstrap secret. Passwords use salted PBKDF2-SHA256;
opaque session and CSRF values are stored only as SHA-256 hashes. Login and
setup allow 10 failed attempts per client address per 15 minutes; each attempt
is counted before the password check and cleared by a success, and an unknown
username is checked against a fixed hash so it takes as long as a wrong
password. Changing the password on `/admin/account` signs out every other
session of that administrator in the same transaction. Cookies are
Secure, HttpOnly, SameSite=Strict. Authenticated Admin responses are no-store and
noindex, except two content-versioned static assets: signed-in pages link the
Admin stylesheet `/admin/map-assets/admin.<hash>.css`, and Maps loads the world
map as `/admin/map-assets/world-map.<hash>.js` (`<hash>` = the first 16 hex
digits of the content SHA-256, so a change is a new URL). Both are served
behind the same session and CSRF checks as the other map assets with
`Cache-Control: private, max-age=31536000, immutable`. The sign-in and setup
pages keep the same CSS inline because that route needs a session. The stylesheet source is
`src/terento_catalog/static/admin/admin.css` (package data), behind the generated
brand tokens.

## `GET https://api.terento.app/admin/first-run`

Returns the authenticated First run page: the full app first-run funnel
(journey tiles, Sessions over time, the per-stage outcome tables, Waiting
models and App versions) for `?period=` (`today`, `24h`, `7d`, `30d`, `all`; default and
fallback `24h`) in `?timeZone=` (absent: the `terento_admin_tz` cookie, as on
`/admin`; unknown is UTC). It reads the same
`app_funnel()` read model as `/admin/app-funnel.json`; a failed read renders the
card as unavailable while the page returns 200. It does not run the review
summary query.

## `GET https://api.terento.app/admin/web-installer` and `GET /admin/web-installer.json`

The authenticated Web installer page and its JSON read model for `?period=`
(`today`, `24h`, `7d`, `30d`, `all`; default and fallback `7d`) in `?timeZone=`.
The read model (`schemaVersion`, `period`, `timeZone`, `since`, `until`,
`population`, `testRecords` {`count`, `last`}, `watch`, `server`) follows
[`WEB_INSTALLER_STATISTICS_CONTRACT.md`](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md);
test records are excluded from `watch` and `server`. A failed read renders the
page as unavailable (200) and the JSON as `503 web_installer_unavailable`.
The Dashboard overview adds the sections `web` (the same chart row shape as the
app trend, from web records only) for the charts' Web switch, `app` and
`appStore` (the same shape for the directly downloaded app and the Mac App
Store build, without `recentActivity`; `data` stays both parts) and `all` (app and
web per bucket of the app trend, their totals and the newest app and web
results as `recentActivity`, web rows with `source: "web"`) for the All view.
The Maps statistics read model adds web rows (`source: "web"`) to `rows`, its
summaries and trend; `detailRows` stay app reports only.

## `GET https://api.terento.app/admin/web-visits` and `GET /admin/api/umami`

The authenticated Web visits page shows one source per tab: `?view=` absent or
`website` (Umami), `google` or `app-store` (below); any other value is the
website. It renders at once with every block loading and the website tab
then reads `GET /admin/api/umami?period=&timeZone=` (periods as the Dashboard;
without `period` the shared Admin period from cookie `terento_admin_period`,
else `7d`; an unknown zone is UTC). `GET /admin/website-stats` answers `303` to
`/admin/web-visits` with the same query. The JSON route needs the same Admin
session and CSRF cookie as the pages; without them it is
`401 {"error":"unauthorized"}`, never a login redirect. Both are no-store and
noindex. The answer is `schemaVersion: 1`, `configured`, `period`, `timeZone`,
`startAt`/`endAt` (Umami milliseconds; All time starts 2026-08-20), `blocks`
(`visitors`, `downloads`, `referrers` (`{rows, total}`: platforms merged, top
10, and the visitor sum of all referrers), `entries`, `countries` (every
country, ISO 3166-1 alpha-2 codes, `""` for unknown), `vitals` (`lcp`, `inp`,
`cls`, `fcp`, `ttfb` p75 and `count`), `errors`, `previousErrors`, `events` and
`previousEvents` (`[{name, count}]`, at most 50), `eventSeries` (`{unit,
series}`: `download-click` and `web-installer-done` counts per
local `YYYY-MM-DD`, or `YYYY-MM-DD HH` for Today and Last 24 hours), `mapPage` (`stats` for paths containing
`/map-styles/`, every language), `mapCompare` (`map-compare` event stats),
`mapCountries` (top 10 countries of those paths), `mapChanges` and `mapAreas`
(`[{name, count}]`: `map-compare` events per `change` and `area` value, from
Umami `event-data/values`), each
`{state, fetchedAt, data}`, or `null` when Umami is not configured) and `html`
(the rendered blocks). It is always `200`; Umami failures are block states,
not route errors.

The server reads Umami 3.5 with `UMAMI_BASE_URL` (HTTPS origin),
`UMAMI_WEBSITE_ID` and `UMAMI_API_KEY` (a view-only user's key, sent only as
`Authorization: Bearer`). One request per block, in parallel, 10 s limit:
`/stats` (with its `comparison`, the previous period of the same length),
`/events/stats?event=download-click`, `/metrics?type=referrer&limit=500`,
`/metrics?type=entry&limit=5`, `/metrics?type=country&limit=500`,
`/performance/stats`, `/errors?pageSize=100` and `/errors?pageSize=100` for
the previous period of the same length, `/metrics?type=event&limit=50` for the
period and the previous period and `/events/series?unit=day|hour&timezone=<Admin
zone>`. The map's shapes are
`GET /admin/map-assets/visits-map.<hash>.svg` (Admin session, immutable). Each block result is cached for 15
minutes per (block, period, time zone); a 400 or 404 answer is cached as
`hidden` the same way. With `last=1` (the page's first read) blocks older than
15 minutes but younger than a day (Today: of the same local day) answer at
once from the cache with their own `fetchedAt`, one background read refreshes
them and `refreshing` is `true`; a request without `last` that comes during
that read waits for it instead of asking Umami again. Without a usable result
`last=1` waits like a plain request; `refreshing` is otherwise `false`.
States: `ok`; `stale` (Umami failed,
the last good result and its `fetchedAt`); `unavailable` (failed with nothing
cached); `hidden` (Umami answered 400 or 404). Redirects are refused, so the
key never goes to another address. Logs name the block and a reason (`HTTP
503`, `timeout`, `not JSON`, `connection failed (…)`), never the key, URL or
query. An incomplete or invalid setting disables the page's data (logged by
setting name only) without stopping the API.

Health and `GET /internal/attention` carry an `Umami` check when the settings
exist: a `/stats` read of the last hour at most every five minutes, Failed with
the HTTP status or reason when Umami does not answer, Healthy otherwise.

## `GET /admin/api/gsc`

The Web visits page's Google Search tab (`/admin/web-visits?view=google`)
renders as a skeleton and then reads `GET /admin/api/gsc?period=` with its own period, `7d`, `30d` or `all`
(default and any other value `30d`); the shared Admin period and its cookie
never change it (owner 2026-11-14), and Search Console has no time zone. The route needs the same Admin session and CSRF
cookie as the pages; without them it is `401 {"error":"unauthorized"}`. It is
no-store, noindex and always `200`. The answer is `schemaVersion: 1`,
`configured`, `period`, `startDate`/`endDate` and `previousStartDate`
(Pacific Time dates, as Search Console counts days), `blocks` (`totals`,
`previousTotals`, `dates`, `queries`, `pages`, each `{state, fetchedAt,
data}`, or `null` when Search Console is not configured) and `html` (the
rendered blocks).

The server signs in with google-auth (`google.oauth2.service_account`, scope
`webmasters.readonly`) from `GSC_SERVICE_ACCOUNT_JSON` (the JSON itself or a
path to a secret file) and queries `GSC_PROPERTY` (`sc-domain:terento.app`)
with `POST searchAnalytics/query` and `{startDate, endDate, type:"web"}`, in
parallel, 10 s limit: by `date` for the period with `dataState:"all"` (with
`firstIncompleteDate` from the metadata; only the trend shows preliminary
days), by `date` for the previous period and top `query` (`rowLimit: 100`)
and top `page` with `dataState:"final"`. `totals` (`clicks`, `impressions`,
`ctr`, `position`, `days`) are computed from the final days only, the days
before `firstIncompleteDate` (position weighted by impressions, as Search
Console averages a property), and `previousTotals` from the same number of
days just before the period (owner 2026-11-14). Last 7
days, Last 30 days and All time (486 days, Search Console's 16 months) are
whole Pacific Time days ending today, so the newest preliminary days show.
Each read is cached for one hour per (block, period). States: `ok`; `stale` (Search Console failed, the last good result
and its `fetchedAt`); `unavailable` (failed with nothing cached). An HTTP 403
is logged only as `GSC 403`; other failures log the block and a reason, never
the key, token, URL or response body. Without `GSC_SERVICE_ACCOUNT_JSON` the
block shows `Search Console unavailable.` and the rest of Admin works.

## `GET /admin/api/app-store`

The Web visits page's App Store tab (`/admin/web-visits?view=app-store`)
renders as a skeleton and then reads
`GET /admin/api/app-store?period=` with its own period, `7d`, `30d` or `all`
(default and any other value `30d`); the shared Admin period and its cookie
never change it. The route needs the same Admin session and CSRF cookie as the
pages; without them it is `401 {"error":"unauthorized"}` (checked after every
API deploy by `scripts/infra/check-admin-boundary.py`). It is no-store,
noindex and always `200`, and it reads only the database: no key, token or
Apple request is involved. The answer is `schemaVersion: 1`, `configured`,
`period`, `state` (`not_set_up`, `waiting`, `ok`, `stale`, `unavailable`),
`startDate`/`endDate`/`previousStartDate` (Apple's report dates),
`updatedAt` (last good read of Apple), `lastAttemptAt`, `data` (`totals` and
`previousTotals` with `impressions` (as App Store Connect shows them: the
report's impressions plus product page views), `product_page_views`,
`first_time_downloads`, `redownloads`, `updates` and `conversion` (first-time
downloads ÷ product page views), `days` and `sources` (the same impressions
rule; no updates), `campaigns` (groups Facebook `fb-*`,
Reddit `rd-*`, Site `site-*`, Other, each with its campaigns), `dayCount`;
`null` without data; `campaigns` is not rendered) and `html` (the rendered
blocks).
The period ends on the last day Apple has reported for both reports (one day
before the newest processed processing date), so Last 7 days are seven
reported days and the change compares as many days just before them.

Apple's numbers come from the App Store Connect Analytics Reports API
(`asc_stats.py`). The scheduler (`terento-catalog-scheduler`, worker
`app-store-stats`) reads Apple once an hour when `ASC_ISSUER_ID`,
`ASC_KEY_ID` and `ASC_PRIVATE_KEY` are set: a Sales and Reports team key
(Issuer ID, Key ID, and the `.p8` key as PEM, its base64 body on one line or
the path of a secret file; `ASC_APP_ID` defaults to `6828556832`). It signs
an ES256 JWT (`aud` `appstoreconnect-v1`, 10 minutes, renewed early), sends it
only to `https://api.appstoreconnect.apple.com` (redirects are refused; pages
follow `links.next` only on that host) and downloads Apple's report files from
their presigned HTTPS addresses without `Authorization` (redirects only to
HTTPS, never with the token). Each request has a 10 s limit and a response cap
(2 MiB JSON, 32 MiB per gzip file, 256 MiB unpacked). It lists the app's
report requests (`ONGOING` and a `ONE_TIME_SNAPSHOT` for history), their
`App Store Discovery and Engagement` and `App Downloads` reports (Standard;
Detailed only for campaigns, since only Detailed has the Campaign column and
Apple leaves out its small rows), and their `DAILY` instances, oldest
processing date first. Every instance is processed once (its id is
recorded); its gzip TSV segments are checked against Apple's MD5, read by
column name (unknown columns are ignored) and stored as daily aggregates in
`app_store_daily_metric` (migration 095): impressions and product page views
(Event `Impression` and `Page view` on Page Type `Product page`), first-time
downloads and redownloads (Download Type `First-time download` and
`Redownload`), by day, source type, campaign, territory and device. Updates
(Download Type `Manual update` plus `Auto-update`, Standard only) go to
`app_store_daily_update` (migration 101) and are never added to downloads;
restores are not counted. An instance read by an older parser
(`app_store_report_instance.parse_version` below the current one) is read
again while Apple still lists it. A newer processing date replaces a day of the
same report (Apple: never merge one date across instances); an older one
leaves it. Rows hold no person, device or account identifier. A failure logs
only `ASC <reason>` (an HTTP status or a fixed reason), never the key, token,
URL or body; the stored numbers stay and the block shows them as `stale`.

The report request needs an Admin key once. `terento-catalog-app-store
request` (in the API image) shows what exists and changes nothing; with
`--apply --admin-key-id <KEYID>` and the Admin `.p8` on standard input
(`--admin-key-stdin`) or `--admin-key-file` it creates the missing `ONGOING`
request (and the history snapshot unless `--no-history`) and prints `created`
or `already existed`. The Admin key is used for that run only and never
stored; the server keeps only the Sales and Reports key. `status` prints the
stored sync state and `fetch` reads Apple once. Without the settings the
block shows `App Store statistics are not set up.` and the rest of Admin
works.

## `POST /internal/web-installer/events` and `POST /internal/web-installer/relay-jobs`

Web installer page events and relay jobs, forwarded by the web installer
server only; meaning, fields and limits are owned by
[`WEB_INSTALLER_STATISTICS_CONTRACT.md`](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md).
Requests require `Authorization: Bearer` with the separately configured
`WEB_INSTALLER_INGEST_SECRET` (the operations secret is not accepted; without
the setting every request is `401`), JSON of at most 4 KiB (`413`, `415`),
and allow 1200 requests per client address per minute (`429`). Unknown fields
or values are `400` with a short code; `201` stored, `200` duplicate `id`.
Responses are no-store and noindex. The routes store normalized columns only,
never the body or the client address.

## `GET https://api.terento.app/admin/installations`

Returns the authenticated all-time model installation evidence view. Its summary
tiles are Attempts, Successful, Failed, Success rate (all time) and Open problems
(now), without scope chips under the numbers. `Failed`
includes resolved historical failures. `Open problems` counts installs
(operations) with an active, nonlocal, non-excluded failed diagnostic that is not a
provider download/pre-install or watch-side failure, is not planned for an app
version and has no linked GitHub issue — the
Dashboard Needs attention `Installation problems` predicate and unit, read from
`Database.installation_problem_counts()`. Each operation is attributed to one
identity, the KPI is the sum of the rendered rows, and an identity with an open
problem stays listed even with zero attempts. Positive Failed values use the
shared danger styling.

`source` (`all`, the default, `app`, `appstore` or `web`; any other value is
All) selects the population: app evidence (`compatibility_model_statistics`;
`app` is the directly downloaded app, the total minus the appended
`app_store_*` columns with the `direct_last_*` times, and `appstore` the Mac
App Store build, its `app_store_*` columns, per
[`STATISTICS_CONTRACT.md`](../../../contracts/STATISTICS_CONTRACT.md) App and
App Store; each lists only identities with a result of that part and takes that
part of Open problems, Identity review and `Watch not reported`), counted web
installs (`Database.web_installer_installation_rows()`: the
`web_installer_map_result` install results per catalog model, and per reported
watch text while the watch matches no single model), or both summed per row.
Evidence, Open problems and Identity review stay app-only.

The page supports All, Failed, Open problems, Identity review and Successful
quick filters (also as `?state=identity-pending`) plus sorting and search. When
an identity is pending, `Review identities` and each row's Identity review badge
link to `/admin/review/identity` (the badge with the identity anchor). True no-evidence omits metrics, filters, table,
and pagination. Filtered-empty preserves the active controls and clear action.
Pagination appears only for multiple pages. Known exact models group by canonical
ID; unresolved identities remain visible. A reported identity with no catalog
model, only stops before write and no open problem is listed in the one
`Model not identified` row (link to
`/admin/diagnostics?identity=…&identity_scope=unresolved` with its `N not
started` count; all counts 0, nothing added to the tiles). Historical catalog
provenance is presentation only and changes no status or count.

## `GET https://api.terento.app/admin/diagnostics?identity=...`

Returns an authenticated, no-store/noindex diagnostic drill-down for one exact
compatibility identity. Dashboard links add the internal `canonical_device_id`
query parameter when available, so harmless formatting differences in legacy
identity labels remain in one model history; identity text remains the fallback
for records without a canonical link. Links for records without a canonical
device also add the internal `identity_scope=unresolved` parameter. That scope
prevents a pending record from being redirected to a canonical device that
happens to use the same textual identity and limits the drill-down to
uncanonicalized operations. Assigning a canonical Garmin device redirects to
that exact device history after the audited identity update. The page shows an
Installs card (Attempts, Successful, Failed, Open problems, Evidence pill; no
scope chips), a `Review all pending identities` link, and an Installation
history with quick filters (All, Failed, Open problems, Identity review,
Resolved, With issue, Successful; `?state=` preselects one) over the columns
Date, Map, Result, GitHub issue, Review and Action, covering active and
resolved history. Review shows `Open`, `Planned · X.Y.Z`, `In progress` (linked
issue) or `Resolved`; a watch-side failure has no review state. A URL fragment `#diagnostic-detail-…` opens that result's
dialog. An Inspect action opens the
detail dialog with the separate evidence/lifecycle summary, Plan/Resolve/Reopen,
auditable identity selector, GitHub issue link/create actions, and collapsed
technical fields. Successful normal evidence remains historical evidence and
does not appear as an open problem. Identity-pending success is a separate
state from Failed. This is an additive admin-only route and does not alter any
native, public, or existing device API contract.

## `GET https://api.terento.app/admin/review/identity`

Returns the authenticated, no-store/noindex Identity review queue, the
Dashboard Needs attention Identity review destination. It reads only existing
service methods: `compatibility_diagnostic_summary()` (open problems and
`identity_pending` per identity, counted in SQL by
`Database.identity_pending_counts()`, the SQL twin of `_identity_is_pending`;
`/admin/installations` uses the same summary) names the reported
identities with `identity_pending > 0`, one `compatibility_identity_details("ACTIVE",
identity=[…])` read supplies the active operations of all of them (local-test and
statistics-excluded rows are already excluded), and `admin_devices()` supplies
the catalog picker. Items are install operations with at least one result that
`_identity_is_pending` keeps, newest first, grouped by reported identity with an
`#identity-<hash>` anchor. Each pending result carries the unchanged identity
form (`csrf_token`, `operation_key`, `return_to=/admin/review/identity`,
`canonical_device_model_id`, `identity_action`) posting to
`POST /admin/diagnostics/identity`; an assignment still redirects to the
device page, which the queue's script does not follow, and the other identity
actions accept `/admin/review/identity` as `return_to`. Repeating a result's
identical latest identity decision succeeds without a second audit record.
A failed read renders
an Unavailable card inside the admin chrome. No write route, form field or
schema changes.

## `GET https://api.terento.app/admin/review/github-issues`

Returns the authenticated active GitHub issue queue. Linked installation work is
listed once per installation operation; linked update work is listed per exact
diagnostic UUID and opens update detail directly. Each entry shows its device,
map/region, result, review state and last activity. The GitHub badge uses those
same scopes and excludes local-test, planned and resolved reports. Linking an active diagnostic automatically
sets it to `In progress`, unless it is planned. The diagnostic remains active and the issue remains in this
queue until the read-only GitHub synchronizer observes the issue as closed;
closure then moves the diagnostic to resolved history.

## `GET https://api.terento.app/admin/review/planned`

Returns the authenticated list of planned fixes: one row per installation
operation whose failed results are all decided and at least one is planned, and
one per planned update report, with its app version, device, map/region, result,
what the fix solves and last activity. `POST /admin/diagnostics/plan`
(`operation_key`, `planned_version`, `planned_note`, or `plan_action=remove`)
plans the active failed results of that exact scope; `404` when it has none and
`400 invalid_diagnostic_plan` for a wrong version or note.

The device detail history keeps the exact model/variant scope, supports All,
Successful, Failed, Open problems, and Resolved errors filters, and uses a
25/50-row presentation page. The provider detail primary health disclosure
shows the newest observation even when stale; its compact history (Technical
details → Health checks) contains at most 10 previous checks from the last 30
days, so the newest row is not repeated.

## `GET https://api.terento.app/admin/glossary`

Removed (owner decision 2026-10-06). An authenticated request, with or without
a trailing slash, answers `303 See Other` to `/admin`; without a valid admin
session it redirects to `/admin/login` like every other Admin page. Admin has
no glossary page or Tools menu item.

## `GET https://api.terento.app/admin/devices`

Returns the authenticated Garmin catalog and device-evidence workspace. `Maps`,
`Install policy`, and `Evidence` are separate. Maps exposes the stored nullable
`device_model.map_capable`; NULL remains Unknown. Install policy is the derived
write decision from active/catalog capability facts. Evidence contains observed
installation history and cannot override the stored Maps fact or authorize a
write.

`GET https://api.terento.app/admin/devices.json` returns the same additive data
for Admin tooling. It is no-store/noindex and joins evidence through
`canonical_device_model_id`. It is not a public or native device contract.

The list is dense and paginated. A device link opens a detail page with catalog
facts, Maps, Install policy, Evidence, separate public-compatibility and support
metadata, collapsed Administration, and secondary Technical details. Empty
history omits unusable controls. Summary and Installation history may be side by
side at suitable desktop widths and stack on narrow layouts.

The internal payload field remains `installationAuthorization`; the visible
label is `Install policy`. Pending, Approved, and Blocked derive from the exact
catalog row's `active` and stored `map_capable` values. The native resolver still
evaluates every plausible active variant. `support_status`, observed capability,
public compatibility, and install counts never grant native write permission.

CSRF-protected `POST /admin/devices/authorization` (and legacy
`/admin/devices/support`) updates only support metadata and its audit; it cannot
change Install policy. `POST /admin/devices/public-compatibility` explicitly
publishes or withdraws an eligible exact model and is independently audited.
Neither mutation changes installation evidence or native authorization.

The primary navigation has no duplicate Review item. Dashboard Needs attention
is the queue entry point. Missing-diagnostic dismiss/undo changes only the exact
operator review state. Diagnostic plan/resolve/reopen changes review state only;
planned fixes and exact-model assignment retain their existing bounded,
audited actions.

## `GET /compatibility/public/top-models.json`

Prepared for a later public TOP-models widget. The route returns 404 unless
`PUBLIC_COMPATIBILITY_STATS_ENABLED=true`. Even then, it includes only model
rows that an operator has separately marked `APPROVED` and enabled for public
statistics. Results are ordered by successful installation count and include
attempted, successful, failed, canonical model, exact identity, case size,
display type, canonical device-catalog ID, map-capability, last-evidence, and
canonical-status fields; firmware and raw event records are omitted. All
four canonical statuses may be public after review. The native macOS client
continues to use this existing route. The public website uses the additive
`/compatibility/public/models.json` projection below. The endpoint remains
default-disabled and the page shows no public evidence when the flag or
approved aggregate data is absent. Both projections are
recomputed at most once a minute in each API process (one full result per projection, sliced to `limit`), so a public
change can take up to a minute to appear.

Both projections count web installer results with app results (owner decision
2026-10-11; [`WEB_INSTALLER_STATISTICS_CONTRACT.md`](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md)):
`attemptedInstallations`, `successfulInstallations`, `failedInstallations`,
`successRate` and `lastSuccessfulInstallation` are app + web, and the additive
`appSuccessfulInstallations` and `webSuccessfulInstallations` give each part.
`evidenceStatus` and `reconnectVerifiedInstallations` stay app-only, and a
model with web results only is not listed.

The response's `evidenceStatus` is the authoritative public status for the
exact `compatibilityIdentity`. It is one of `TESTING`, `TESTED`, `SUPPORTED`,
or `VERIFIED`; non-map devices are not represented by a compatibility status.
`canonicalModel`, `caseSizeMm`, `displayType`, `variant`, and
`canonicalDeviceId` identify the exact reviewed catalog variant. Clients must
not fall back from a sized row to a model-only or sibling-size row. The native macOS client
refreshes this endpoint after device discovery, stores only a bounded
exact-identity cache for offline presentation, and uses a neutral unavailable
UI when neither a current response nor a recent cached canonical result is
available. A transport/install registry or write-safety decision must not
change `evidenceStatus`.

The production website and native macOS client request `limit=500` before
performing exact-identity matching. Clients must not rely on the route's
smaller default result page to represent the complete reviewed catalog.

The reviewed Garmin `091e:51b8` hardware identity is associated separately
with `garmin-fenix-8-47-amoled` and may therefore match that exact public row
when MTP omits the display token. This is reviewed identity evidence, not an
inference from case size or artwork. An unreviewed 47 mm identity without
display evidence must not match either the AMOLED or Solar row, including via
the native offline cache.

## `GET /compatibility/public/models.json`

Additive evidence-first projection for the public Compatibility page. It uses
the same default-disabled flag and `APPROVED`/`public_statistics_enabled`
review gate as the existing route, but it is a separate contract so the
website does not need to join the retail device catalog. Historical evidence
rows can therefore appear even when Garmin no longer lists that model in its
current retail category. The response contains exact identity, evidence
counts, `evidenceStatus`, family/variant display metadata, and an `image`
object. `model` is the resolved catalog row's name (`model · variant`); only a
row without a catalog model uses the reviewed display name, because a review is
keyed by the reported identity, which two generations can share (`EPIX`).
A catalog model with counted web installer successes and no app identity is
listed once the operator publishes it (owner decision 2026-12-05, migration
102): `compatibilityIdentity` is null, the app parts are 0 and `evidenceStatus`
stays app-only (`TESTING` or null). After its first app install the model's app
row replaces it under the same publication decision. `top-models.json` stays
app-only. `image` follows controlled Terento asset → allowlisted Garmin
`garmin-source` URL → the neutral Terento `fallback` image at
`https://terento.app/assets/generic-garmin-watch.png` (with a cache-busting
version query in emitted URLs). The fallback is
presentation-only and does not indicate a model match or compatibility.

This endpoint does not expose `supportStatus`, operator review decisions,
transport profiles, write authorization, Unit IDs, or raw event data. The
website uses only `evidenceStatus` for its compatibility badge. Existing
native/web clients are not required to call this endpoint, and
`/devices/catalog.json` remains unchanged.

## `GET /health`

Returns HTTP 200 when the service can reach PostgreSQL:

```json
{"status":"ok"}
```

Returns HTTP 503 and `{"status":"error"}` when the database is unavailable.
Responses use `Cache-Control: no-store`.

## `GET /maps/catalog.json`

Returns an additive provider-neutral catalog. `schemaVersion: 2` identifies the
new provider/package/artifact fields, while `catalogVersion: 1`, the legacy map
fields, and `sourceURL` remain for existing macOS clients. The response
contains the validated packages known to enabled or paused prebuilt adapters,
except packages withheld by the russia/Crimea acquisition policy and packages
whose required IMG exceeds the FAT32 file limit of 4 GiB − 1 byte (owner rule
2026-10-10: lists show only installable maps); an optional artifact above that
limit is dropped alone. Other blocked packages stay listed with
`downloadBlockReason`. The collector
keeps original provider download URLs and never downloads or proxies map
packages through Terento.

```json
{
  "schemaVersion": 2,
  "catalogVersion": 1,
  "updatedAt": "2026-08-21T06:27:14Z",
  "providers": [
    {
      "id": "freizeitkarte",
      "name": "Freizeitkarte",
      "adapterId": "freizeitkarte",
      "status": "ACTIVE",
      "health": "HEALTHY",
      "website": "https://www.freizeitkarte-osm.de/garmin/en/mitteleuropa.html",
      "attribution": "Map data © OpenStreetMap contributors; produced map © FZK project",
      "licenseURL": "https://www.freizeitkarte-osm.de/garmin/en/imprint.html",
      "licenseInformation": "...",
      "maps": [
        {
          "id": "freizeitkarte-deu",
          "region": "DEU",
          "name": "Germany",
          "country": "Germany",
          "version": {"year": 2026, "month": 5},
          "downloadSizeBytes": 361187697,
          "installSizeBytes": 429793280,
          "sizeBytes": 361187697,
          "sourceURL": "https://download.freizeitkarte-osm.de/garmin/latest/DEU+_en_gmapsupp.img.zip",
          "releaseDate": "2026-05-03",
          "identifier": "DEU+",
          "release": "2026-05",
          "artifacts": [
            {
              "id": "freizeitkarte-deu-main",
              "kind": "main",
              "sourceUrl": "https://download.freizeitkarte-osm.de/garmin/latest/DEU+_en_gmapsupp.img.zip",
              "sizeBytes": 429793280,
              "downloadSizeBytes": 361187697,
              "required": true,
              "validationState": "validated"
            }
          ]
        }
      ]
    }
  ]
}
```

The example shows one map entry for brevity; the current snapshot contains 63
Freizeitkarte Garmin map entries. The provider catalog may change after that
date.

The client-compatible package list contains only records with a normalized
version and a known download size. `sizeBytes` remains the backwards-compatible
package-size field. New clients must use `downloadSizeBytes` for
archive/network sizing and `installSizeBytes` for final Garmin storage sizing.
`installSizeBytes` may be `null`; `null` is unknown and must not be treated as
zero or as the download size. The macOS storage gate blocks until it has a
measured final IMG size. The client still validates the extracted IMG before
installation even when the catalog provides this metadata.
`sourceURL` is always an original provider URL. The API never fetches that
archive for the client and never streams its bytes.

`version` is the comparable year/month value used by clients for update
ordering. When a provider publishes a native release label such as FZK's
`2/2026`, the API derives this comparable value from the provider source date
(`2026-05` for a `2026-05-03` source date) and preserves the original label in
`release` and `releaseMetadata.versionLabel`. The historical `2000-01`
serializer sentinel is never emitted.

The collector uses the release page as the provider-wide version signal. For
each official regional page it selects the English Garmin package when
available, otherwise the first published language variant. It validates the
archive byte length with `HEAD` when available and reads only bounded ZIP tail
and central-directory `Range` sections from the original provider URL to find
the selected `.img` entry's uncompressed size. It never downloads the full
archive to the VPS. If Range is unavailable or the ZIP is malformed, the
download size may remain known while `installSizeBytes` remains unknown; a
diagnostic is stored and the previous known-good value is preserved. A full
collection failure does not clear the previous known-good catalog.

Successful responses include:

```text
Cache-Control: no-store
ETag: "<sha256>"
Last-Modified: <HTTP date>
```

Map availability is time-sensitive. Conditional map requests return a fresh
HTTP 200 body; clients must not reuse stale catalog authorization.
The `catalogVersion` value changes only for an intentional contract change;
adding optional metadata fields does not require a version bump.

For the new artifact contract, package `sizeBytes` and
`downloadSizeBytes` describe the provider archive/network payload. Artifact
`sizeBytes` is the final extracted Garmin IMG size when measured and is
`null` when that measurement is unavailable;
`downloadSizeBytes` is the archive size. This preserves the native client's
storage gate while making both meanings explicit. Artifact `sourceUrl` is
always an original provider URL. `checksumSha256` is optional until a
provider-published checksum is available. `main` is required and `contours`
is optional; artifact validation and package availability are independent.
Providers are registered only through known server-side adapters. A provider's
catalog visibility, lifecycle status, source health, and acquisition
availability remain separate; publishing metadata never activates a provider
or grants a device write path.

## `GET /admin/providers.json`

Returns the authenticated provider registry as a private, no-store/noindex
JSON response. Each row contains `id`, `name`, `adapterId`, lifecycle
`status` (`ACTIVE`, `PAUSED`, `RETIRED`), health (`HEALTHY`, `DEGRADED`,
`DOWN`, `UNKNOWN`), official website, license and attribution metadata,
catalog-sync/check timestamps, package counts, broken-package count, and the
broken URL count, and the last health error. Additive `affectedPackageCount`
and `problematicSourceCount` are the current problem units used by the admin
UI; the health state/error is separate. The endpoint never returns
provider binaries or executable adapter configuration.

## `GET /admin/providers` and `GET /admin/providers/{id}`

These authenticated, no-store/noindex HTML pages provide the operator views
for the provider registry and each registered provider. The list shows the
latest catalog sync in its heading, one card of Active, Healthy, Package issues
and Provider issues tiles, then a table of provider name, lifecycle/health
state, package count, Issues (affected packages · problematic sources; unknown
is `—`) and catalog sync. The
detail page shows one summary card (Health, Catalog, Package issues, Downloads
and Previews tiles), one Issues card grouped by recorded reason (five rows per
group and `Show all N in Packages`), one Packages list with search,
Issues/Available filter, 25/50-row pagination and a per-row actions menu, Checks
and Syncs cards with their latest result, and one collapsed Technical details
card whose tabs hold History, Health checks, Syncs and Releases, Preview layers,
Download links (search, broken-only filter and pagination) and Attribution with
Original links. It provides `Check provider health`, `Refresh catalog`, `Recheck
affected packages`, targeted package rechecks, Disable/Enable downloads,
`Pause`/`Activate`, `Turn previews on`/`off` and an overflow `Retire` control;
`docs/admin-behavior-contract.md` owns the layout. A request without a valid admin session
redirects to `/admin/login`; the page never serves map binaries.

`GET /admin/providers/{id}.json` and `GET /admin/providers/{id}/audit` are
private JSON projections for operator tooling and carry the same session gate.
Provider detail also returns an `activationGate` projection. Its
`canActivate` value is false until the latest health check is `HEALTHY`, a
successful catalog collection is recorded, the stored current package set
matches that collection, all current packages are `AVAILABLE`, and every
required artifact is present, validated, and free of broken links. A provider
may add a stricter completeness requirement in its reviewed adapter policy;
such a requirement is provider-specific evidence, not a universal package
count.

## `GET /admin/providers/{id}/health`

Returns the latest provider health result and up to 10 previous checks from the
last 30 days. The newest result is retained even when older than 30 days. The
health record separates website, catalog, redirect, download, MIME, magic
bytes, ZIP, IMG, and last-update statuses. Checks use bounded `HEAD`/`GET`/`Range`
requests and do not persist an archive on the server. For raw IMG downloads
(MapRando, Lucky Maps) a missing `Content-Type` header is not a MIME failure:
MIME is HEALTHY only when the IMG identity read passes. A wrong type, such as
`text/html`, stays DEGRADED.

## Provider monitoring and download controls

The scheduler checks active providers every hour by default, independently of
catalog collection. Each provider supports 1, 6, or 24 hours from its last
completed check. The worker wakes every minute and uses the same provider lock
and persisted Retry-After cooldown as manual checks and collection. A failed
provider does not stop checks for other providers. Scheduled observations do
not create hourly Admin audit entries. Raw health observations older than
30 days are pruned, retaining the latest observation per provider. Admin audit
and collection evidence are not deleted by this cleanup.

`POST /admin/providers/{id}/health-schedule` accepts exactly
`{"intervalHours":1}` (or 6/24). `POST /admin/providers/{id}/downloads` accepts
`{"packageId":"…","enabled":false,"reason":"…"}`. Both require the existing
Admin session and CSRF token and create audit records. Disabling requires a
non-empty reason of at most 500 characters; enabling clears it. The reason is
private Admin evidence. The package must belong to this provider; a package of
a retired provider returns `409 provider_retired`. The separate
package override survives catalog refreshes; it does not change source
validation or remove installed files.

Provider detail adds `monitoring` (`intervalHours`, `nextCheckAt`, `stale`) and
`downloadBlockReason`; package rows add `downloads_disabled` and
`downloads_disabled_reason`. `nextCheckAt` includes a provider cooldown and is
a due time, not a guarantee when another provider operation holds the lock.

Public map catalogs add nullable `downloadBlockReason` to providers/packages:
`PROVIDER_DOWN`, `PROVIDER_PAUSED`, `PROVIDER_RATE_LIMITED`, `STATUS_STALE`,
`ADMIN_DISABLED`, or `PACKAGE_UNAVAILABLE`. Only download-specific DOWN blocks
all maps; website failure alone does not. Up to eight original source URLs are
sampled. All transport/5xx failures mean DOWN; mixed outcomes or missing maps
mean DEGRADED. A missing/unknown observation or one older than its interval plus
10 minutes means STATUS_STALE; a known outage remains blocked until checked
again. HTTP 429 stops further probes and persists a cooldown. A check that had
no download to sample (for example, run before the provider's first catalog
collection) has overall status UNKNOWN, so it never satisfies the activation
gate, and the first successful collection with packages after it makes the
provider due again on the next scheduler minute instead of after its interval.

Catalog responses use `Cache-Control: no-store` and return a fresh body even
for conditional requests because eligibility can change with elapsed time.
Validated catalog entries remain visible. The native app refreshes metadata
while open and rechecks current API eligibility before creating acquisition
workspace or sending provider download requests. Blocked Install/Update
controls display a named provider reason; installed-map removal remains
independent. These controls require the updated native client; already released
clients do not interpret the new fields. No map data passes through the API.

## `POST /admin/providers/{id}/check`

Runs one authenticated CSRF-protected health check and records an audit row
in the same transaction as the health observation.
The request body is an empty JSON object. The response includes the health
check ID and the component result. Health checks are operational metadata, not
device compatibility evidence.

## `GET /admin/providers/{id}/runs`

Returns the append-only catalog collection runs for one known provider,
including status, timestamps, package/artifact counts, and bounded error
details.

## `POST /admin/providers/{id}/state`

Changes only the lifecycle state of a known prebuilt adapter. The JSON body is
`{"status":"ACTIVE"}`, `{"status":"PAUSED"}`, or
`{"status":"RETIRED"}`, with an optional bounded `reason`. The action requires
the existing admin session and CSRF token and writes an `admin_audit_log`
record with the admin user, provider, old status, new status, timestamp, and
reason. Changing to `ACTIVE` is rejected with HTTP `409` and
`provider_activation_blocked` when `activationGate.canActivate` is false. The
activation gate and the status change run under the provider lock; while a
check, collection or recheck holds it the request returns `400 provider_busy`. The
HTML `Activate` control is disabled in the same state. It cannot upload parser
code, execute arbitrary provider logic, or activate an unknown provider.

## `POST /admin/providers/{id}/collect`

Runs one known server-side adapter, stores metadata-only package/artifact
records, records a `catalog_collection_run`, and returns counts. The body is
an empty JSON object. The `provider.catalog_collected` or
`provider.catalog_collection_failed` audit row is written in the transaction
that finishes the run; a busy provider or an active cooldown starts no run and
writes no collection audit. Provider map binaries remain direct provider → user's
Mac.

## `POST /admin/providers/{id}/previews`

Turns map style previews on or off for one provider. The JSON body is exactly
`{"enabled": true}` or `{"enabled": false}`; anything else is rejected with
`invalid_preview_control`. The action requires the admin session and CSRF
token, sets `map_provider.preview_enabled` and writes a
`provider.previews_enabled` or `provider.previews_disabled` audit record.
Retired providers cannot be changed and return `409 provider_retired`
(unknown providers stay `404 provider_not_found`). Turning previews off hides
the provider's layers from the public manifest of the API process that handled
the switch at once (a manifest build that overlapped the switch is discarded)
and from any other process within a minute; it does not change catalog,
download or installation behaviour.

The provider detail page shows the switch as a secondary action in its action
bar, a Previews summary tile (On/Off and the layer states that occur), and a
"Preview layers" table under Technical details with each area and style, its
state (Published, Not covered, Waiting, Failed — text badges), package and
version, render time and the last problem.

## `POST /admin/providers/{id}/retire`

Equivalent to a CSRF-protected state change to `RETIRED`; it accepts an empty
JSON body or an optional bounded `reason`, and writes an audit record.
Retiring a provider does not delete its historical metadata.

## `POST /app-funnel/events` and `GET /admin/app-funnel.json`

First-run funnel telemetry; meaning, fields and limits are owned by
[`APP_FUNNEL_CONTRACT.md`](../../../contracts/APP_FUNNEL_CONTRACT.md). Intake
accepts at most 4 KiB of schema-version-1 JSON, rejects unknown fields (`400`),
is idempotent by event `id` (`201` stored, `200` duplicate), and allows 120 events
per client address per minute. `GET /admin/app-funnel.json?period=today|24h|7d|30d|all`
(default `7d`; optional `timeZone` sets where `today` starts and is echoed in
the additive `timeZone` field)
requires an admin session and returns the distinct non-local session count
(`sessionCount`), the additive `neverConnectedSessionCount` (period sessions
without a `DEVICE_CONNECT`/`CONNECTED` event in the period), distinct session
counts per stage/outcome (zero-filled; not exclusive) plus the top ten base
models (each with all of its rows) with authorization outcome `PENDING`,
`UNKNOWN_MODEL` or `AMBIGUOUS`, each with
the additive diagnostic `catalogStatus` from the current installation policy.
Additive fields `journey`, `neverConnected`, `previous`, `versions`, `bucket`
and `trend` carry the connected and approved session counts, the
never-connected breakdown, the previous window, the same counts per app
version and sessions per bucket (meanings in the contract). Intake also accepts
the optional measurement fields `conflictingApps`, `holderKind` (with
`DEVICE_CONNECT`/`BUSY`), `usbProductId`, `usbInterfaceClass` (with
`DEVICE_CONNECT`/`NOT_MTP_MODE`) and `catalogFailureReason` (with
`CATALOG`/`BUNDLED_FALLBACK`); a field with another stage/outcome pair or a
value outside its closed set is `400` (`unexpected_<field>`,
`invalid_<field>`). The additive `measurements` list of the read model has one
entry per field: the sessions with its outcome, the sessions that reported the
field and the sessions per reported value. The visual Admin presentation is not part of this route.

## `POST /support/reports`

User-sent support reports; meaning, the exact `report` keys and limits are owned
by [`SUPPORT_REPORT_CONTRACT.md`](../../../contracts/SUPPORT_REPORT_CONTRACT.md).
Intake accepts at most 64 KiB of schema-version-1 JSON, rejects unknown fields at
every level (`400`), is idempotent by report `id` (`201` stored, `200` replay,
both with `{"reference":"TR-XXXXXX","status":...}`), returns `409
reference_conflict` if another report owns the deterministic reference, and
allows 10 reports per client address per minute and 30 per 24 hours (`429`;
each send counts, including a retry of the same report id; the in-memory
counters reset when the API restarts). The client address is
used only by the in-memory limiter and is never stored. A `-local` release label
stores the report as local test data. Reports are kept 12 months after receipt.

The Admin routes are `GET /admin/support-reports?status=open|handled&offset=N`
(list, 50 per page, public builds only), `GET /admin/support-reports/TR-XXXXXX`
(detail, including local test reports reached from Test data) and the
CSRF-protected form posts `/admin/support-reports/handle`, `/reopen` and
`/issue` (`reference`, optional `note` ≤ 2000 characters, `linked_github_issue`
as `#123` or empty to unlink; `#0` is invalid). Each action writes `support_report_audit` and
`admin_audit_log` and redirects to the detail; an unknown reference is `404`,
invalid input `400`. Local test reports are listed on `/admin/test-data` and
deleted by its purge, in the same transaction as local telemetry.

## `POST /map-events`

Accepts at most 8 KiB of schema-version-1 JSON and is rate limited to 600
events per client address per minute (the client address is derived behind the
trusted reverse proxy; see `operations.md`). This is deliberately separate from `/compatibility/events` and does
not accept compatibility, device, manifest, path, serial, Unit ID, raw log, or
raw error fields. The allowlisted fields are `id`, `operationId`, `timestamp`,
`providerId`, `releaseLabel`, optional `mapId`/`region`, `eventType`, `outcome`,
optional `appBuild`/`mapResultIndex`, and the download acquisition fields described below. `releaseLabel` must be a strict SemVer app identity;
the exact `-local` suffix classifies the row server-side as local test data.
The released beta.9 client (builds 10/11) predates `releaseLabel`; its exact
shape (`schemaVersion`, `id`, `operationId`, `timestamp`, `providerId`, string
`mapId`, optional `region`, a download/install event type, `outcome` and string
`appBuild`, with no acquisition or result-index fields) is accepted and stored
with an unknown (NULL) release label, never as local test data. Any other body
without `releaseLabel` is rejected with `400`. A `timestamp` without a
timezone or earlier than 2026-08-01T00:00:00Z is rejected with `400`; the same
floor applies to app-funnel `occurredAt` and support-report `createdAt`.
Event types are `DOWNLOAD_STARTED`, `DOWNLOAD_SUCCEEDED`,
`DOWNLOAD_FAILED`, `INSTALL_SUCCEEDED`, `INSTALL_FAILED`,
`MAP_UPDATE_SUCCEEDED`, and `MAP_UPDATE_FAILED`; event IDs are
UUIDs and are idempotent. The server stores only the normalized columns in
`map_download_event`; it does not retain the raw JSON body. A `mapId` that is
not yet a catalog package is kept as `reported_map_id` so the event can be
attributed exactly once the package is published. A successful
insert returns `201`, a duplicate returns `200`, and both return the
`operationId`. Local rows are excluded from production map statistics and can
be removed only by an authenticated, CSRF-protected admin action at
`/admin/test-data`; the purge deletes both telemetry streams and local support
reports in one transaction.

`MAP_UPDATE_*` events represent a safe replacement of an already installed
Terento-owned provider map. They are counted separately from first
installations; they do not increase installation totals, country coverage, or
map popularity counts. Admin Dashboard and Map statistics render successful
and failed updates as separate series; their colours follow the statistics
contract (update successful Stone Dark, update failed red diagonal stripes,
install failed solid red). Map statistics supports
filtering by either update event type.

This endpoint receives map-usage diagnostics while the independent map-usage
diagnostics switch is enabled in `Terento → Diagnostics`; it must not be used
as unrelated background telemetry. It contains no raw device identifier and
does not alter compatibility evidence.

## `GET /admin/map-statistics.json`

Returns private aggregate map-operation rows with `event_count`, a source-aware
statistical `operation_count`, first/last occurrence, provider, map, region, event type,
outcome, and the optional `component_kind` (`main` or `contours`). Where the existing registry has names, admin rows also include
`provider_name` and `map_package_name` for human-readable popularity tables;
`region_display_name` is an additive display-only region label and
`region_identity` is an additive cross-provider grouping key derived from
existing canonical region/country metadata. The technical IDs remain available.
Supported query filters are `provider`, `map`, `region`,
`dateFrom`, `dateTo`, `eventType`, and `outcome`, plus `period` (`today`, `24h`,
`7d`, `30d` or `all`, default `all`; any other value is `400
invalid_period_filter`), `timeZone` and `source` (`all`, the default: app and
web installer rows summed; `app`, the directly downloaded app; `appstore`, the
Mac App Store build; or `web`; any other value is `400
invalid_source_filter`; the response echoes it as `source`). Event detail rows
are app reports only, so `source=web` returns none. A non-`all` period replaces `dateFrom`
with its start; `today` starts at midnight in `timeZone` (absent or unknown is
UTC). `provider`, `map`, `region`,
and dates define the KPI, coverage, and popularity population. `eventType` and
`outcome` affect only the Event detail projection; pagination is also detail
only. The response is no-store/noindex and
does not expose individual event payloads or device identifiers. Each response
row is an event group, not a complete download/install total: a single map
operation can produce started, completed, and failed event groups. For download
event groups, `operation_count` counts distinct `acquisition_id` values (or the
legacy event identity when that field is absent), so main-map and contours
acquisitions remain separate. For explicit install/update groups it counts
distinct retained result events. Admin KPI totals use that source-aware count
for the relevant terminal event type, while compatibility evidence remains a
separate data source.
The response also includes an additive `linkage` summary. It matches one
map result from each stream only when their UUID `operationId`, provider and
region are equal and the match is unambiguous; `mapResultIndex` keeps sibling
results separate. An operation ID alone, or provider + region alone when
multiple map results are possible, is not enough to infer a match. A missing or
ambiguous watch event is coverage data, not an inferred installation outcome.
This field is private admin data and does not change either stored event stream.
Compatibility fallback rows include only verified successes or failures after
writing started. An explicit `write_started = false` result remains diagnostic
detail, not a failed fresh-install row. An existing explicit
`map_download_event` `INSTALL_FAILED` is never removed or duplicated.
The linkage summary contains `mapOperationCount`, `mapSessionCount`,
`linkedOperationCount`, `mapInstallationCount`, `linkedInstallationCount`,
`mapOnlyInstallationCount`, `linkedWriteStartedInstallCount`,
`linkedSuccessfulInstallCount`, `linkedFailedInstallCount`,
`linkedPrewriteFailureCount`, `linkedUnclassifiedInstallCount`, and
`linkageRate`, plus the explicit aliases
`freshMapAttemptCount`, `freshMapLinkedDiagnosticCount`,
`freshMapMissingDiagnosticCount`, and `freshMapDiagnosticCoverageRate`.
The historical operation/session compatibility fields and `linkageRate` stay
at operation-key scope (`mapSessionCount` is the distinct non-null operation
UUID count). The explicit `freshMap*` fields are per-map-result fields and are
the only linkage fields used for diagnostic coverage. They must not be
interchanged merely because both are returned in the same object.
`linkedPrewriteFailureCount` is the subset that failed before a device write;
it remains visible for traceability but is not folded into the existing
write-started compatibility success-rate aggregate.

The response's `rows` remain the complete population aggregate used for KPI,
coverage, and popularity calculations. The additive `summary` object contains
those KPI values and is never recomputed from detail rows. The additive
`allTimeSummary` object contains the matching all-time badge values. The
additive `trend`, `bucket`, and `timeZone` fields carry the selected-period
download/install series and its display boundary. Period selection therefore
changes the series while the all-time badges remain all-time. The additive
`detailRows` projection is bounded for the Event detail disclosure.
`detailPage` and `detailPageSize` (`25` or `50`) select its page,
`detailTotal` reports the number of detail-filtered aggregate groups and the
additive `detailEventCount` the raw event records across all of those groups. An empty
detail projection does not turn a non-empty population into an overall no-data
state. These pagination parameters are private admin presentation controls.

The aggregate response carries the complete population summary used by the
Admin map-statistics view. Visible labels, KPI grouping, popularity row layout,
provider-table columns, and chart presentation are defined in
[`admin-behavior-contract.md`](admin-behavior-contract.md); statistical
populations and formulas are defined in
[`contracts/STATISTICS_CONTRACT.md`](../../../contracts/STATISTICS_CONTRACT.md).
In the current HTML runtime, Providers shows one stream at a time (Installs,
Updates or Downloads) with Successful, Failed, Rate and the stream's last
success date. The API populations and payload are unchanged.
Popular-map grouping still uses only the eligible successful fresh main-map
population, and the response searches the complete eligible set before any
All maps pagination. Provider activity is an independent projection and does
not infer installs from downloads or downloads from installs.

Linkage is per independent map result. A reliable shared `operationId` and
`mapResultIndex`, with unambiguous provider/region identity, is required;
session-level `min(provider)`, time, model, or region matching is not used. A
linked diagnostic is an observation regardless of success/failure state, while
a missing diagnostic is an observation gap and never a synthesized failure.
Needs attention actions may operate on all diagnostic rows in the selected
operation; the missing-diagnostic dismiss action instead targets one exact map
event ID. Neither administrative action scope merges per-map statistics.

## `GET /admin/map-statistics`

Returns the authenticated, no-store/noindex Maps page for the aggregate read
model. It supports Today, Last 24 hours, Last 7 days, Last 30 days, and All time
(default All time), the All/App/Web `source` switch (default All), plus
provider, map, region, event-type, outcome, and exact `eventId` detail filters.

The visible order is the period tiles (Downloads, Installs, Updates from
`summary`), Countries and Top countries, Providers (one stream at a time), Top
maps, the collapsed Events disclosure, and last the Downloads and Installs trend
cards; `docs/admin-behavior-contract.md`
owns the presentation details. These analytics remain visible. Diagnostic linkage coverage is
retained in the private JSON contract but is not rendered as an Admin block.
The filter form sends `timeZone`; the page reloads with the browser-selected zone
so trend buckets and period boundaries match the Dashboard.

Provider, map, region, and date filters define the summary population. Event
type, outcome, exact event, and detail pagination affect Event detail only.
Missing/unknown values use an explicit neutral state or em dash. Unauthenticated
requests redirect to `/admin/login`. A pre-write diagnostic remains outside the
fresh-install denominator; an explicit `DOWNLOAD_FAILED` remains acquisition
activity and is not converted into an installation failure.

## `GET /devices/catalog.json`

Returns catalog version 2 for the separate Garmin device catalog. Records are discovered from the
official smartwatch category and do not mean that Terento has tested or
supports the model. The retail source is not a complete historical Garmin
database; models that left the current category remain in the response as
active, retired-from-retail records.

```json
{
  "catalogVersion": 2,
  "updatedAt": "2026-08-21T06:27:14Z",
  "legal": {
    "manufacturerNotice": true,
    "text": "Garmin and fēnix are trademarks of Garmin Ltd. Terento is an independent open-source project and is not affiliated with Garmin."
  },
  "devices": [
    {
      "id": "garmin-fenix-8-47-amoled",
      "manufacturer": "Garmin",
      "family": "fenix",
      "familyName": "fēnix",
      "model": "fēnix 8",
      "canonicalModel": "fenix 8",
      "variant": "47 mm, AMOLED",
      "caseSizeMm": 47,
      "displayType": "AMOLED",
      "partNumber": "010-02904-10",
      "productURL": "https://www.garmin.com/en-US/p/1228429/",
      "active": true,
      "asset": {
        "status": "AVAILABLE",
        "url": "https://api.terento.app/assets/devices/garmin/fenix-8-47-amoled.webp",
        "version": 1,
        "scope": "MODEL_SIZE",
        "source": {
          "type": "OFFICIAL_PRODUCT_MEDIA",
          "brand": "Garmin",
          "attributionRequired": true
        }
      },
      "sourceAsset": {
        "url": "https://res.garmin.com/en/products/010-02904-10/g/cf-lg.jpg",
        "scope": "MODEL",
        "version": 1,
        "attribution": "Garmin official product media",
        "source": {
          "type": "OFFICIAL_PRODUCT_MEDIA",
          "brand": "Garmin",
          "attributionRequired": true
        }
      }
    }
  ]
}
```

`caseSizeMm`, `displayType`, and `partNumber` may be `null` when the official
source does not provide the field. `asset` is always present in version 2 and
is either `{ "status": "MISSING" }` or an `AVAILABLE` asset. An optional
`sourceAsset` contains only allowlisted official Garmin media metadata and is
not a Terento-hosted binary. Review and
deprecated states are never exposed as public URLs. An available asset has a
scope of `FAMILY`, `MODEL`, `MODEL_SIZE`, `EXACT_VARIANT`, or `GENERIC`, a
valid `source` declaration, a version, and an optional checksum under the same API domain:
`https://api.terento.app/assets/devices/`. A discovered device remains catalog
metadata only and never becomes a compatibility or support claim.

### Device Assets and Attribution

Device images are used only for device identification and a better display of
the connected hardware. They do not indicate endorsement, partnership,
certification, or official support. Asset availability never changes the
separate compatibility evidence status (`TESTING`, `TESTED`, `SUPPORTED`, or
`VERIFIED`).

The `asset.source` object uses exactly one of these source types:

- `OFFICIAL_PRODUCT_MEDIA` — official Garmin product media used only for
  identification; `brand` is `Garmin` and `attributionRequired` is `true`.
- `TERENTO_RENDER` — a Terento-created visual representation; `brand` is
  `Terento` and `attributionRequired` is `false`.
- `GENERIC_FALLBACK` — the neutral Terento fallback illustration; `brand` is
  `Terento` and `attributionRequired` is `false`.

The top-level `legal` object is reusable global metadata. For Garmin product
media, clients must show or make available the following notice:

> Garmin and fēnix are trademarks of Garmin Ltd.
> Terento is an independent open-source project and is not affiliated with Garmin.

The macOS app consumes the controlled `asset` first. If that is missing, it
may consume `sourceAsset.url`, or derive the documented Garmin product-media
URL from a validated catalog `partNumber`, only after validating the HTTPS
`res.garmin.com` origin and Garmin attribution metadata. The image is fetched
directly by the Mac and cached locally; the API does not proxy or host it. A
missing or invalid asset/source falls back to the generic Terento watch
illustration.

The device endpoint retains its public cache policy:
`ETag`, `Last-Modified`, `Cache-Control: public, max-age=300,
stale-while-revalidate=86400`, and conditional GET responses with HTTP 304.

The device catalog is metadata only. It has no route for connected-device
identifiers or ownership decisions.

## `GET /devices/installation-policy.json`

Returns the small, public-read policy projection consumed before any native
write. Schema version 3 contains exact internal catalog model/variant records,
the nullable `mapCapable` value, and derived `installationAuthorization`
(`APPROVED`, `BLOCKED`, or `PENDING`) plus `scope` (`IN_SCOPE`,
`OUT_OF_SCOPE`, or `UNKNOWN`). `active=true` and `mapCapable=true` are the only
catalog conditions that produce `APPROVED`; `support_status` is intentionally
absent. It contains no compatibility counts, evidence status, Unit IDs,
operation IDs, or map data. A model absent from this response is pending/unknown
and a failed or invalid response is unavailable; both must fail closed.

`baseModel` is derived from the catalog `model` label, whose identity is shared
by SKU variants; `canonicalModel` may contain Solar, Sapphire or no-Wi-Fi
details. The app first matches a normalized exact base model, then narrows
candidates only with reliable variant facts. A conflicting variant attribute
is treated as unknown and does not filter candidates: conflicting variant
evidence broadens the candidate set. It does not by itself deny authorization.
Authorization is determined from the Maps capability of all remaining
possible candidates. All active candidates with Maps=Yes permit installation;
all Maps=No block it; mixed or NULL capability, an unresolved base-model
identity, or no candidates produces `PENDING`. A base-model conflict is not
treated as a variant conflict and remains pending. This endpoint is not the
public Compatibility surface and successful-install counts never grant
authorization. A stale `catalogDeviceID` is only a hint and cannot narrow the
candidate set by itself. The
read-only `tools/installation-policy-audit.sql` query reports the live Garmin
row counts and expected row-level decisions; it does not mutate the database.

The response also contains generation-label and regional-label alias rows.
These rows come from the reviewed `GENERATION_LABEL_BASE_MODEL_ALIASES` table in
`installation_policy.py`; its entries are `epix pro` → `epix pro gen 2`,
`fenix 5 plus apac` → `fenix 5 plus` and `fenix 6x pro asia` → `fenix 6x pro`.
For each catalog row of the target base model, an alias row
copies every field except `baseModel`, which becomes the alias, and `id`, which
becomes `<catalog id>@alias-<alias>`. Released clients require unique ids and use
them for nothing else. Therefore the policy has more `devices` entries than the
audit query has catalog rows: one extra entry per aliased target row. The
schema, key sets and `policyVersion` are unchanged. The reviewed
`AMBIGUOUS_REPORTED_BASE_MODELS` table adds rows the same way: while a real
`epix` row exists, every `epix gen 2` row is copied as
`<catalog id>@alias-epix` with `baseModel: "epix"`, because the original epix
and epix (Gen 2) both report `EPIX`. The owning rule is in
[`INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md).

The local policy implementation sends `Cache-Control: no-store` and returns
fresh HTTP 200 JSON even when a conditional request is supplied; it does not
reuse the public device-catalog 304/stale-cache behavior. The native client
also requests a fresh response and treats invalid payloads as unavailable.
Safe Update fetches policy at operation start and again immediately before
its first remote mutation, and aborts if the connected identity changes.
Cleanup after writing begins requires no further policy request.
This route returned HTTP 404 in the 2026-09-22 live audit, so the local
contract must not be read as a deployed capability. The backend must be
deployed and the live route, schema, projection and cache headers checked
before distributing a dependent app. See the
[tracked authorization rule](../../../contracts/README.md).

## `GET /assets/devices/<asset>.webp`

Serves only validated WebP runtime assets from the same `api.terento.app`
origin. Assets use a long-lived immutable cache policy and an SHA-256 ETag.
Review storage, source images, arbitrary files, and traversal paths are not
served.

## `GET /maps/previews/manifest.json`

Public map style preview manifest (`contracts/map-preview-manifest.schema.json`).
It lists every curated area with its extent, zoom range, tags, `featured` flag,
`diffScore` (0–1, how different the rendered styles look; `null` until two
layers exist) and one layer per style with status `AVAILABLE`, `NOT_COVERED`
or `PENDING`. Only ACTIVE providers with previews switched on can report
`AVAILABLE`, and only for layers present in the current tile release. The
renderer also draws a PAUSED provider whose previews are switched on, so a
provider prepared for a release has its previews ready when it becomes ACTIVE;
until then its styles and layers stay out of the manifest (its tiles exist
under the release path but nothing links to them).
`release` and `tileUrlTemplate` are `null` before the first release. The body
is rebuilt from PostgreSQL at most once a minute per API process and is served
with `Cache-Control: public, max-age=300` and `X-Robots-Tag: noindex`.

## `GET /assets/previews/<release>/<area>/<style>/<z>/<x>/<y>.webp`

Serves one preview tile from the current or previous release under
`<TERENTO_ASSET_ROOT>/previews/releases`. The path must match the release,
lower-case slug and numeric tile pattern exactly and the file must start with
a WebP RIFF header; anything else, traversal included, is `404 tile_not_found`.
Tiles are immutable per release: `Cache-Control: public, max-age=31536000,
immutable`, an inode/size ETag with `304` support, `X-Robots-Tag: noindex` and
`Access-Control-Allow-Origin: *`. Tiles are rendered images, not provider map
binaries.

## `POST /internal/operations/observations`

Accepts a schema-version 1 operational observation from reviewed Terento
GitHub workflows. Requests require `Authorization: Bearer` with the separately
configured `OPERATIONS_INGEST_SECRET`, use JSON, and are limited to 16 KiB.
Kinds, components, statuses, GitHub run URLs, commit hashes, timestamps,
release/build labels, summaries, and scalar detail values are allowlisted and
validated. `observationId` makes retries idempotent. In addition to existing
workflow observations, `kind: "INDEXNOW"` and `component: "indexnow"` accept
only the bounded submission result contract: publication ID, result code,
last real submission and last HTTP 200 timestamps, attempted URL count,
separate HTTP 200/202 counts, an optional HTTP status, pending count and
oldest-pending timestamp, a safe error code/summary, and at most ten validated
`https://terento.app/` URL preview entries. Keys, key locations, authorization
values, raw requests/responses, exception text, and private paths are rejected
by the allowlist. HTTP 200/201 from this route means only that the report was
stored; it is not an IndexNow HTTP 200.

`observationId` is also the retry identity when a workflow must resend the
same report. The existing observation table is the durable store; no second
IndexNow queue is created. The route does not execute tests, accept raw logs,
or expose a public read API; retained results are shown only on authenticated
`/admin/system-health`.

## `GET /internal/operations/report-context`

Returns bounded provider catalog status for the weekly health workflow.
Requests require the same independent `OPERATIONS_INGEST_SECRET` bearer token.
The response contains only provider ID/name, normalized health, latest release,
last successful collection, last detected release change, and an actionable
reason. It contains no credentials, user/device identifiers, raw logs, or map
binaries and is returned with `Cache-Control: no-store`.

## `GET /internal/attention`

Read-only Needs attention projection for an operator agent (for example a
scheduled Claude session) so open work is triaged without an Admin login.
Requests require `Authorization: Bearer` with a token whose lowercase SHA-256
hex digest is configured as `ADMIN_READ_TOKEN_SHA256`; the server never holds
the token itself. With a `page` parameter the same route returns one Admin
page as text instead ([below](#admin-page-text-get-internalattentionpageadmin)). Without a configured digest, or with any other token, the
route answers `401 {"error":"unauthorized"}`. At most 12 requests per client
per minute are counted before authorization (`429` above that). The token
grants no Admin login, form or CSRF token and only the diagnostic review writes
([below](#plan-resolve-or-reopen-one-diagnostic-post-internalattention)): Plan or
Resolve one installation or update diagnostic, Reopen one the agent resolved, or
approve or reject one Model sources link; it is
independent of the Admin login, `OPERATIONS_INGEST_SECRET` and
`WEB_INSTALLER_INGEST_SECRET`. Rotating or removing the digest and redeploying
revokes it.

`schemaVersion: 1` returns `generatedAt` and nine sections. A section whose
read fails is `{"available": false}`, never a shorter list:

- `counts`: the Dashboard Needs attention counts (`installationIssues`,
  `plannedFixes`, `githubIssuesInProgress`, `identityPending`, `readyToPublish`,
  `missingDiagnostics`, `supportReports`) and `identityConflicts` (the
  `identityConflicts` total, `null` when that read fails).
- `identityConflicts`: `total` and up to 50 newest `items`, one per assigned
  app or counted web result whose catalog model the current catalog
  contradicts (Identity review `Conflicts`, owner decision 2026-11-16): a
  reviewed Garmin XML part number or USB code link names another model
  (`codeConflict: true`), or a reported name, size, screen, Solar or inReach
  fact contradicts it and no manual assignment with a written reason
  confirmed it. A code link whose review is incomplete (another target still
  `PENDING`) is not counted, and a reviewed generation-label alias is no name
  conflict. Each item has `source` (`app`/`web`), `operationKey`,
  `occurredAt`, `reported`, `canonicalDeviceModelId`, `codeConflict`,
  `fields` and `adminUrl`.
- `installationProblems`: `total` and up to 50 newest `items`, one per open
  installation problem operation (the `installationIssues` population and
  unit). Each item has `operationKey`, `diagnosticIds` (the exact open
  `result:<operation>:<index>` keys of that operation), `occurredAt`, catalog `model`/`variant`
  or the reported identity, `canonicalDeviceModelId`, `reason` (one sentence
  naming what went wrong, the same text as the Admin history Error cell),
  `appVersion`, `adminUrl`, and the sanitised `issueTitle`/`issueBody` that
  Admin prepares for a GitHub issue.
- `updateProblems`: `total` (the Update reports Open tile: failed, active) and
  up to 50 newest `items` with `diagnosticId`, identity, `appVersion`,
  `linkedGithubIssue`, `adminUrl` and the sanitised update issue report.
- `plannedFixes`: `total` and up to 50 newest `items`, one per planned failed
  result, each with `kind` (`INSTALL`/`UPDATE`), `diagnosticId`, `version`,
  `note` (what the fix solves), `occurredAt` and `adminUrl`. Unit: one result,
  while `counts.plannedFixes` counts installation operations.
- `supportReports`: `total` open public reports and up to 50 newest `items`
  with `reference`, `receivedAt`, `category`, `appVersion`, `operationId`,
  `linkedGithubIssue`, `adminUrl`, the stored allowlisted `report` and the
  user's description.
- `modelSources`: Garmin code links nobody has approved or rejected yet
  (Model sources `Needs review`): `total` and up to 500 `items` by model and
  code, each with `mappingId`, `kind` (`XML_PART_NUMBER`, `USB`, `RETAIL_SKU`),
  `code`, `sourceNames`, `sourceUrl`, `model`, `canonicalDeviceModelId` and
  `adminUrl`.
- `systemChecks`: Health checks whose status is `FAILED` or `WARNING`
  (including provider catalogs) with `check`, `status`, `group`, `reason`,
  `action`, `actionUrl` and `lastChecked`.
- `watchSideFailures`: watch-side failures of the last `days` (7), which are
  not open problems (STATISTICS_CONTRACT, Needs attention): `total` and
  `byAppVersion` items with `appVersion`, `results` (every nonlocal,
  non-excluded install result of that release in the window, active or
  resolved, without pre-install download failures) and `watchSideFailures`.
  Unit: one map result. It lets the operator see a release that fails more
  often at the watch.

Every text value inside the sections, at any depth (including support report
bodies, descriptions and Health reasons and actions), passes through the
issue-report sanitiser, which redacts email addresses, serial/Unit/device IDs,
secrets, tokens and local paths. The only exceptions are `issueTitle` and
`issueBody` (already the sanitised reports Admin prepares), `adminUrl` and
`actionUrl` (links the server builds) and the top-level server timestamp
`generatedAt`. The
Open update total comes from its own count; if that count fails, the section
is unavailable.

The response is `Cache-Control: no-store` and `noindex`. It contains no
serial number, Unit ID, account, local path, raw log, manifest, map content,
client IP or Admin user data. Reading it changes no diagnostic, report,
statistic or audit state. Linking, handling, Archive, Reopen of a resolution
the agent did not make and every other action stay authenticated Admin
actions.

### Plan, resolve or reopen one diagnostic: `POST /internal/attention`

The agent may plan the fix of an installation or update problem it has
diagnosed, close the problem, and undo its own resolution. The same token and route accept one
JSON body (`Content-Type: application/json`, no query string) with exactly the
fields of one of these diagnostic actions, or of the Model sources action
below:

```json
{"action": "resolve_installation_diagnostic",
 "diagnosticId": "result:2bd926cd-8929-4a10-bf46-9cae7321a8f1:0",
 "reason": "NOT_TERENTO_ISSUE",
 "note": "Watch was not visible after a long download (-2); nothing was written."}
```

| `action` | `diagnosticId` | Fields |
| --- | --- | --- |
| `plan_installation_diagnostic` | the same key as Resolve | `action`, `diagnosticId`, `version`, `note` |
| `resolve_installation_diagnostic` | one `result:<lowercase operation UUID>:<index>` key from `installationProblems.items[].diagnosticIds` | `action`, `diagnosticId`, `reason`, `note` |
| `reopen_installation_diagnostic` | the same key | `action`, `diagnosticId`, `note` |
| `plan_update_diagnostic` | the same UUID as Resolve | `action`, `diagnosticId`, `version`, `note` |
| `resolve_update_diagnostic` | one lowercase update diagnostic UUID from `updateProblems.items[].diagnosticId` | `action`, `diagnosticId`, `reason`, `note` |
| `reopen_update_diagnostic` | the same UUID | `action`, `diagnosticId`, `note` |

- An installation operation UUID, `web:`, `legacy:`, an uppercase or braced
  UUID, or a key of the other kind is refused, so one call never changes a
  batch.
- `version` (Plan only) is an app version `X.Y.Z`; its `note` says what the fix
  solves.
- `reason` (Resolve only) is `NOT_TERENTO_ISSUE` or `FIXED`.
- `note` is required, 1 to 486 characters after trimming, and is stored as
  `Claude agent: <note>` (Admin's 500-character note limit).

Plan runs the same change as Admin Plan the fix: the active failure leaves Open
problems for Planned fixes, stays active and is audited. A result that did not
fail or is already resolved answers `404` (installation) or `400` (update). A
new plan replaces the earlier one.

Resolve runs the same lifecycle change as Admin Resolve: the result becomes
`RESOLVED` with that reason and note, one lifecycle audit row is written
(installation: `compatibility_diagnostic_lifecycle_audit`; update:
`map_update_diagnostic_audit` and `admin_audit_log`), the installation or
update result, statistics and evidence stay unchanged, and an already resolved
diagnostic stays as it is. The audit rows and `resolved_by` carry no Admin
user; the note prefix names the agent. Admin shows such an installation result
as resolved `by Claude agent` and an update diagnostic with its `Claude
agent:` resolution note.

Reopen runs the same change as Admin Reopen, but only for the agent's own
resolution: when the diagnostic (for an installation key, every resolved row in
its scope) is resolved with no Admin user and a note starting `Claude agent: `,
it returns to Needs attention; a resolution by the owner, by GitHub issue sync
or with any other note answers `409 not_agent_resolution` and changes nothing.
An already active diagnostic stays as it is. The reopen note is kept in the
audit (installation lifecycle audit `resolution_note`; update `admin_audit_log`
`details.note`). Admin Reopen of any resolution stays an owner action.

Model sources (owner decision 2026-12-22): the agent reviews Garmin code links
itself.

```json
{"action": "review_model_source", "mappingId": 123, "status": "APPROVED",
 "note": "The product page of this model lists this part number."}
```

`mappingId` comes from `modelSources.items[]`, `status` is `APPROVED` or
`REJECTED` and `note` follows the rule above. It runs the same change as Admin
Model sources (`review_identity_mapping`) with one audit row: no installation,
write permission or public compatibility changes. It decides only a link that
waits for review or that the agent decided itself; a decision by the owner or
the catalog import answers `409 not_agent_decision`, and a refused review
answers `409` with its own code (for example
`identity_mapping_report_conflict`). The answer is `200
{"status":"approved"|"rejected","mappingId":…}`, or `404 mapping_not_found`.

Answers of the diagnostic actions: `200
{"status":"planned"|"resolved"|"reopened","diagnosticId":…}`, `400
invalid_action` (any other action, field, value or shape), `401
unauthorized`, `404 diagnostic_not_found`, `409 not_agent_resolution`,
`413`/`415` for a body of the wrong size or type, `429 rate_limited` (10 per
client per minute for all actions together, counted before
authorization, own budget) and `503 action_unavailable`. All answers are
`no-store` and `noindex`. Link issue, Remove plan, Archive, Handle, support
reports, identity assignments, policy, catalog and provider changes have no
agent write,
and nothing is deleted.

### Admin page text: `GET /internal/attention?page=/admin/...`

The same token also reads any Admin GET page as text, so the agent sees what
the owner sees (Dashboard, Installations and model pages with their history,
Devices, Maps, Providers, Update reports, Support reports, Web installer,
First run, Web visits, Health and the review queues). `page` is the
URL-encoded Admin path with its own query, for example
`?page=%2Fadmin%2Fdevices%2Fgarmin-fenix-8%3Fperiod%3D30d`. The route stays
`/internal/attention`, so the existing bearer secret covers it.

The server renders the page with the same Admin code and data as a signed-in
owner (same populations, periods, deduplication and filters), with a
synthetic read-only session that matches no stored session and an empty CSRF
token. Browser cookies are ignored, so the period and time zone come only from
the page's own `period` and `timeZone` parameters (else each page's default
and UTC). Admin redirects inside Admin are followed up to three times.

Refused with `400 {"error":"page_not_readable"}`: anything outside `/admin`,
`/admin/login`, `/admin/setup`, `/admin/logout`, `/admin/account`, static
assets and downloads (any last segment with an extension other than `.json`,
for example the Web installer CSV), and paths with `//`, `/.`, a fragment,
spaces or control characters. A render that would write its own response
instead of an Admin page or JSON fails closed with `503 page_unavailable`. Page
reads have their own limit of 60 per client per minute, counted before
authorization; the Needs attention read keeps its 12.

`schemaVersion: 1` returns `page` (the page finally rendered), `status` (the
Admin status, such as 200, 404 or 503) and one of:

- HTML pages: `title`, `text`, `truncated` and `links`. `text` is the page's
  visible text in reading order: headings as `#`, list items as `-`, table
  cells joined by ` | `, chart labels as `[chart]` and their per-bucket values
  (data attributes and SVG titles) as `[chart value]`. The top bar, scripts,
  styles, form fields, option lists, hidden and `aria-hidden` markup are
  dropped; button labels stay as text. `links` lists up to 400 readable Admin
  links on the page, for the next `page` value. `text` is cut at 1.5 million
  characters (`truncated: true`).
- Admin JSON routes (`/admin/api/umami`, `/admin/api/gsc`, `/admin/*.json`):
  `json`, with every rendered `html` fragment replaced by `text` and `links`.
  The Web visits page loads its blocks this way, so read
  `/admin/api/umami?period=…` and `/admin/api/gsc?period=…` for its numbers.
- Redirects that leave Admin or reach a refused page: `redirect`.

Every text line and JSON string passes through the same issue-report sanitiser
as the Needs attention read. The page read writes nothing and is not an Admin
login: it cannot open the HTML Admin, submit a form, pass CSRF or call a POST
route. Rotating or removing `ADMIN_READ_TOKEN_SHA256` revokes both reads.

## Optional contour metadata and admin projections

OpenTopoMap source-validated contours are enabled by the public rollout policy.
Live collection counts vary and are not an API invariant. Main-map availability
must not depend on an optional contour download.

The collector independently inspects optional official contour sources using
bounded HTTP ranges (8 MiB total, 4 MiB per request), exact root IMG path,
Garmin/provider/region header identity, stable strong ETag and Last-Modified.
Unreachable or invalid optional sources are omitted without failing main.
A contour is attached only to the package whose region it describes
(`sourceIdentity` `opentopomap:<providerRegionId>:contours`). The shared Canada
archive linked from Canada East and West is therefore not listed: released apps
reject its CANADA header for a CANADAEAST/CANADAWEST package (2026-11-05).
Independent HTTP dates and metadata-derived source proofs are retained; revision
is not a payload checksum. Legacy beta.9 URL/size fields always describe main,
including when database rows arrive contours first. No map binaries are stored,
mirrored or served. No native Install/Remove code is changed. No application
release, website announcement or issue closure is included.

Optional artifact `version` is its independent HTTP source year/month;
`sourceProof.revision` is metadata identity, not a payload checksum. PostgreSQL
integration validates source-proof round trips and legacy main-field projections.

Provider-wide availability probes sample active required main artifacts only.
Optional contour failure cannot mark the whole provider unavailable; contour
validation remains attached to the independently collected optional artifact.

Artifact details are disclosed under the wide region/package column, with
readable header widths and top-aligned cells; the count column remains numeric.

Map accessibility labels use standard country display names rather than
normalized alias tokens, preserving spaces and accented country names.


### Coverage interaction

Map dragging suppresses native browser selection, including WebKit selection;
Reset clears stale selection and region emphasis. Top countries shows up to 10 rows;
All maps has search and ten-row pagination, while Regions remains the full
canonical-region grouping. Download sources use
artifact metadata to show Main map / Contours labels and separate source counts
(shared contour URLs count once).

Map resource review: Leaflet's official GeoJSON choropleth example
(https://leafletjs.com/examples/choropleth/) supplies country hover, fitBounds,
legend and navigation primitives. OpenFreeMap's MapLibre integration
(https://openfreemap.org/quick_start/) offers a modern vector basemap; it adds
external tile requests and WebGL. OpenTopoMap tiles are a possible optional
terrain background, subject to current service terms and visible attribution
(https://wiki.opentopomap.org/about). Leaflet with the local OpenStreetMap-derived
country data is the current choice. No new mapping dependency or external tile
service is added by this selection/interaction fix.

### Leaflet coverage component

Admin Map statistics uses self-hosted Leaflet 1.9.4 (BSD-2-Clause), loaded only
on that page. Exact allowlisted `/admin/map-assets/` JS/CSS routes require the
existing session and CSRF cookie checks. Assets are privately cached; script
nonces and same-origin stylesheet policy preserve the admin CSP. The bundled
world-map SVG is a versioned nonce script setting `window.terentoWorldMapSvg`
before the page script runs, not inline page data.

`static/map/coverage-map-v1.js` exposes `TerentoCoverageMap(container, options)`:
trusted bundled SVG, country names, callbacks, `update([{code,count,name}])`,
`highlight(code, focus)`, `zoom(action)` and `destroy()`. Optional
`unavailable` country codes get a grey hatched fill and `unavailableLabel` in
their accessible name. The full-world fit is the minimum zoom (100%). The renderer performs
no fetches and knows no admin routes, cookies, telemetry IDs or provider query
schema. Admin aggregates its existing data and owns provider tooltip details.
A future public page can reuse the renderer with separately approved aggregate
data and its own asset delivery; no public statistics route is introduced now.
OpenStreetMap-derived boundaries use Leaflet CRS.Simple/SVGOverlay without
downloading map tiles. The generated snapshot keeps the Ukraine relation above
the overlapping Russia relation for the Crimea area, matching the selected
product presentation. CSS tokens have neutral fallbacks. JS/CSS footprint is approximately
162 KB raw / 46 KB gzip before the small adapter; the existing SVG is reused.

### Diagnostic report boundary

The compatibility event schema is unchanged. Administrator GitHub exports label
the reported transport category as potentially inferred and direct the user to
the app's Report issue for the extended local trace. The API does not receive,
store or reconstruct that trace. Legacy event values remain unchanged.

### BBBike v4 projection

`/maps/catalog-v4.json` adds the active `bbbike` provider. Registration migrations initially pause a
provider; activation is a separately reviewed operation.
`/maps/catalog.json` remains exactly the reviewed FZK/OTM provider set and v3
remains exactly FZK/OTM/MapRando. The additive catalog body retains schemaVersion2.
Provider registration is not a public compatibility claim or activation.

BBBike packages expose `mapType` (`bbbike-latin1`, `ontrail-latin1` or, in v5
only, `opentopo-latin1`) and
`geographicRegionId`. `region` and `canonicalRegionId` are the existing native
lifecycle identity slot and include source path plus type; for example
`EUROPE-LITHUANIA-BBBIKE-LATIN1`. `providerRegionId` is `europe/lithuania`, and
both variants share geographic identity `LITHUANIA`. The package name is the
reviewed geographic display name. All types remain one statistics provider.

`opentopo-latin1` (BBBike OpenTopoMap style, no contour lines) is published
only in `/maps/catalog-v5.json`; `catalog.json`, v3 and v4 keep exactly the
`bbbike-latin1` and `ontrail-latin1` packages that released 1.0.x clients know.
All BBBike types of one source region share Garmin tile numbers, so at most one
type per region may be on a device; the client blocks the second type instead
of replacing or deleting it.

Main artifacts include bounded original-source `sourceProof`: source URL,
strong ETag, Last-Modified, exact ZIP/IMG lengths, payload path, README source
region/style/generated timestamp, payload MD5, a source revision, and the
header-identity validation marker. MD5 is the provider's payload-integrity
value, not a Terento cryptographic trust assertion. Native acquisition must
validate the whole downloaded payload independently. Calendar versions use
README day; same-day republishes do not invent a new version ordering.

Unavailable BBBike entries may have unknown ZIP bytes represented as0, unknown
install size, unavailable artifact validation and no source proof. They are
catalog metadata only and cannot be acquired. This also holds after a failed
recheck of a previously validated package: publication omits `sourceProof`,
`sourceUpdatedAt` and `installPayloadPath` from an unavailable BBBike main
artifact while the stored proof remains database evidence, because released
clients reject the whole catalog when such an artifact carries a proof. The
backend release gate `test_catalog_native_acceptance` mirrors the native
per-package acceptance rules for every published package; provider IMG identity
matching remains covered by the native released-client gate. Ready-region pages for Cambodia, Jordan and Luxembourg point to the provider's
separate example namespace. Exactly those six URLs (three regions × two types)
are reviewed aliases: source README/IMG identity, complete country input-PBF
bounds and ready-region polygon bounds were checked for both styles. No other
example URLs are accepted. Other types and the Russia subtree are outside
this adapter's catalog scope.

Both telemetry streams accept `bbbike`; the existing strict `-local` label
classification, deduplication, privacy schema and local purge boundary remain.
Map statistics resolve the stored package to its geographic identity and expose
`map_type`; diagnostics fallback without a variant identity does not guess a
package or type. Candidate package IDs must be seeded in the receiving DB before
owner testing, because unknown map IDs cannot link to package geography.

### OSMapaPL v5 projection

`/maps/catalog-v5.json` is the v4 provider set plus `osmapa` (OSMapaPL,
https://osmapa-garmin.las.org.pl). `catalog.json`, v3 and v4 never contain
`osmapa`; released 1.0.x clients request v4. Migration 087 registers the
provider `PAUSED`, so every v5 OSMapaPL package carries
`downloadBlockReason=PROVIDER_PAUSED` until activation.

Eight packages: `osmapa-<pl|plext>-<podstawowa|ogonki|light|warstwice>`.
`mapType` is the style, `geographicRegionId` is `POLAND` or
`POLAND-WITH-BORDER-AREAS`, `region`/`canonicalRegionId` is the variant
lifecycle identity (for example `PLEXT-OGONKI`), `country` is `PL`.
WARSTWICE (20 m contour lines) is a standalone main package, not a contour
component. `conflictGroup` (`osmapa-<style>`) names packages that share one
Garmin family ID and tile numbers (PL and PLext of one style): at most one may
be on a device, and the client blocks instead of replacing or deleting.

Collection is one index GET plus two ranged GETs per package (64 KiB ZIP tail
and head); no HEAD, no full download, no MPS read. A transport error without an
HTTP status (for example a connection reset) is retried once per request; an
HTTP status is never retried. Only the newest exact
`/products/OSMapaPL(ext)?-<STYLE>-YYYYMMDDV<n.n>_IMG.zip` link per package is
accepted, without redirects; a missing or ambiguous package fails the whole
collection. Each response must be HTTP 206 with a `Content-Range` whose start
and end equal the requested range,
strong ETag and Last-Modified equal on both ranges. The ZIP must hold exactly
one unencrypted deflated `gmapsupp.img` below 4 GiB; its first 4 KiB must be an
unencrypted Garmin IMG whose stitched description (`0x49` plus `0x65`) equals
the filename coverage and style, whose creation date equals the filename date,
and whose only MDR index name equals the style family ID (4, 5, 6, 12).
`sourceProof` records URL, ETag, Last-Modified, ZIP and IMG sizes, CRC32,
coverage, style, family ID, title, source version, date and a revision. The
source publishes no checksum: native acquisition validates the whole payload
and its MPS family ID before any write.

HTTP 403, 429 or 5xx on the index or any range closes the source gate: the run
fails and the previous snapshot stays. A package that fails validation is not
offered; if it was known before, it stays listed `UNAVAILABLE` without proof.
Compatibility events accept `osmapa`.

Each closed projection computes `updatedAt`, `Last-Modified` and the ETag from
the change times of its own providers only, so registering, collecting or
checking `osmapa` (or any provider outside a projection) never changes
`catalog.json`, v3 or v4. Since this change, v1 and v3 no longer count MapRando
(v1) or BBBike changes, so their `updatedAt` may move earlier once; their
provider content is unchanged.

### Lucky Maps v7 projection

`/maps/catalog-v7.json` is the v6 provider set plus `luckymaps` (Lucky Maps,
https://luckymaps.ch), for 1.3.1 and later. `catalog.json` and v3 to v6 never
contain `luckymaps`, even when it is `ACTIVE`: the author's server answers a
full download with one redirect that the 1.3.0 downloader (v6) refuses, so
1.3.0 would list maps it cannot download (owner decision 2026-12-05). Released
1.1.0 to 1.2.x clients request v5, 1.3.0 requests v6. Migration 097 registers
the provider `PAUSED`. OpenFietsMap (migration 098) is a v6 provider and is
registered `PAUSED` the same way.

A provider that has never been `ACTIVE` (`map_provider.first_activated_at` is
null) is left out of every projection, so a registered but unreleased provider
shows users no filter entry and no unavailable rows. Migration 097 sets
`first_activated_at` from `created_at` for every provider registered before it,
and the first change to `ACTIVE` sets it, so a provider paused later (for
example during an outage) stays listed with `PROVIDER_PAUSED` as before. For
hardware tests a Debug build requests `/maps/catalog-v7.json?preview=<id,...>`
(v6 accepts `?preview=` too); only ids in `CATALOG_PREVIEW_PROVIDERS` that the
projection publishes are honoured, and their packages still
carry `PROVIDER_PAUSED`. Activation is an Admin change to `ACTIVE`; no app
update is needed.

The source is the author's index for Terento,
`https://luckymaps.ch/terento/v1/maps.json` (live 2026-12-02; the site's own
`/assets/maps.json` is no longer read): a list of groups (`name`, `updated`,
`children`; a flat list whose items name their own `group` is also read). In
each region `map` and optional `contour` are objects with `url` (relative or
absolute), positive integer `size`, hex `sha256` and `built`. Files sit in
versioned folders (`/assets/maps/terento/v1/<release>/`): a file never changes
at its address, new versions get a new folder and the index is updated last.
A main map without `size` and `sha256` leaves its region out; a contour without
them is not offered. Every file must be
`https://luckymaps.ch/assets/maps/[<folder>/…]<stem>.img` (at most three plain
folder segments, no query, port, user info, percent-encoding or redirect). A
contour pairs only with `<stem>-ct.img`. A malformed or duplicate region is
left out and logged; it never hides the others. A full GET of a file gets one
302 to the same file below `/assets/maps/<release>/` (the author's download
statistics); ranged GETs that name an end are answered directly with 206. The
preview worker follows exactly that one redirect for `luckymaps` (same reviewed
host and path shape, same file name, no second redirect); every other provider
still follows none. The 1.3.0 app refuses it; 1.3.1 follows it the same way.

One package per region: id `luckymaps-<stem lower-cased, non-alphanumerics to
->`, `providerRegionId`/`identifier` = the file stem as published (for example
`US-West`, `SouthDE_AT_FL`), `region`/`canonicalRegionId` the upper-cased stem.
Name, country codes and region kind come from the reviewed table
`luckymaps_geography.py`; a new region keeps the index name and unknown
geography. Release and `version` are the main IMG creation day. The main map is
a required raw IMG artifact; the contour IMG is an optional `contours`
artifact (published whenever it is `VALIDATED`; the OpenTopoMap contour rollout
mode does not apply) with its own creation month as `version`.

Collection is one index GET plus one 4 KiB ranged GET per file (IMG header and
FAT). When the file's URL, strong ETag, Last-Modified and length differ from the
stored proof, one more bounded ranged GET (at most 64 KiB) reads the MPS
product subfile. Each response must be HTTP 206 with the exact requested
`Content-Range`, a strong ETag and Last-Modified; an IMG of 4 GiB or more is
never offered. The IMG must be unencrypted, its stitched description must equal
the stem, the main map must name exactly one MDR family ID and the contour none,
and every MPS map and family record must name that one family ID, the area
`<stem>` and the publisher `luckymaps.ch`. When the index gives `size`, it must
equal the served length. `sourceProof` records URL, ETag, Last-Modified, sizes,
`sourceIdentity` (`luckymaps:<stem>:main` or `luckymaps:<stem>-ct:contours`),
family ID, title, `createdAt`, publisher, the author's `sha256` and a revision.
`checksumSha256` is the author's value; Terento never computes it here. Native
acquisition validates the whole download, including that SHA-256, before any
write.

Two regions whose maps share one family ID are both withheld from acquisition
(listed `UNAVAILABLE` if known before, otherwise omitted). Two contour files
that share a family ID cannot coexist on a watch, so neither contour is offered
until the author gives them distinct IDs (measured 2026-11-21: 25049 was used by
`fr-corse-ct` and `SouthDE_AT_FL-ct`, 25050 by `Alps-ct` and `fr-guyane-ct`; the
2026-12-02 rebuild gives `fr-corse-ct` 25057 and `fr-guyane-ct` 25056, and a
live dry run on 2026-12-05 offered all 263 regions, 261 with contours).
HTTP 403, 429 or 5xx on the index or any range closes the source gate: the run
fails and the previous snapshot stays. A main file that fails validation is
not offered; if it was known before, it stays `UNAVAILABLE` as a single
proof-free main artifact. Compatibility events accept `luckymaps`.

### OpenFietsMap in the v6 projection

`/maps/catalog-v6.json` (and so v7) also contains `openfietsmap` (OpenFietsMap
by Minko, https://www.openfietsmap.nl/); `catalog.json` and v3 to v5 never do. The
cartography licence is CC BY-NC-SA 3.0 with further distribution only with the
author's permission, which he gave Terento in writing on 2026-11-21. Terento
lists the original files and never hosts or mirrors them. Migration 098
registers the provider `PAUSED`, so every package carries
`downloadBlockReason=PROVIDER_PAUSED` until the hardware activation gate.

Source: the author's server `https://ligfietser.dev.openstreetmap.org/openfietsmap/`
(hosted by OpenStreetMap.org). The 2024 copy on ftp.nluug.nl is stale and never
used. Fifteen GPS (`gmapsupp.img`) packages, id `openfietsmap-<key>`,
`providerRegionId` = key, `region`/`canonicalRegionId`/`geographicRegionId` =
upper-cased key:

| key | file | payload | family ID | IMG title | mapType |
|---|---|---|---|---|---|
| `benelux` | `benelux/full/OpenFietsMap.zip` | `gmapsupp.img` | 10010 | `OFM_BNL(dd-mm-yyyy)` | `ofm-full` |
| `benelux-light` | `benelux/light/OpenFietsMap_light.zip` | `gmapsupp.img` | 20010 | `OFM_light(dd-mm-yyyy)` | `ofm-light` |
| `benelux-hiking` | `benelux/hike/gmapsupp.zip` | `gmapsupp.img` | 50010 | `OFM_hike(dd-mm-yyyy)` | `ofm-hiking` |
| `germany` | `germany/OFM_DE(dd-mm-yyyy_gps).zip` | `Garmin/gmapsupp.img` | 4900 | `OFM_DE(dd-mm-yyyy)` | `ofm-full` |
| `alps` | `Alps/OFM_Alps(dd-mm-yyyy_gps).zip` | `Garmin/gmapsupp.img` | 4143 | `OFM_Alps(dd-mm-yyyy)` | `ofm-full` |
| `atlantic` | `Atlantic/OFM_Atlantic(dd-mm-yyyy_gps).zip` | `garmin/gmapsupp.img` | 34351 | `OFM_Atlantic` | `ofm-full` |
| `baleares` | `Baleares/OFM_Baleares(dd-mm-yyyy_gps).zip` | `garmin/gmapsupp.img` | 34971 | `OFM_Baleares` | `ofm-full` |
| `iceland` | `Iceland/OFM_Iceland(dd-mm-yyyy_gps).zip` | `garmin/gmapsupp.img` | 35400 | `OFM_Island` | `ofm-full` |
| `europe-<gb,n,w,c,sw,se,e>` | `EU_<year>/<mmdd>/GPS/OFM(EU<year>_<AREA>_GPS).zip` | `garmin/gmapsupp.img` | year × 10 + area position (GB 1 … E 7) | `OFM(EU<year>_<AREA>)` | `ofm-full` |

Measured on every published file on 2026-11-21 (and the Europe family-ID rule
also on the 2024 release). Every family ID is distinct, so no two packages
conflict; overlapping areas (Germany or the Alps and Central Europe) may be
installed together. A Europe update gets a new folder and a new family ID each
year; the package identity is the key, so Update replaces the managed file of
the same key. The Europe areas are the author's rectangles: `europe-e` reaches
Kaliningrad and `europe-n` the St Petersburg, Pskov and Vyborg area (owner
decisions 2026-11-21: listed). `RU` is never a package country code.

Discovery reads the eight area listings (newest dated `_gps` file; the Benelux
names are stable), the root listing (newest `EU_<year>/`) and that year's
`EU_<year>/map.html` (links in the area popups; all seven areas must be there).
Listings may be UTF-16 with a BOM. Per package two ranged GETs (64 KiB tail
with the classic ZIP central directory, 64 KiB head) must return HTTP 206 with
the exact `Content-Range`, a strong ETag and Last-Modified, unchanged between
the two. The archive holds at most eight entries: exactly one deflated,
unencrypted payload at the reviewed path, at most its empty folder entry and
only readme/leesmij/leesme `.html`/`.txt` and `setup.exe` side files. The first
4 KiB of the IMG must be an unencrypted Garmin header whose title matches the
table, whose only MDR family ID is the reviewed one and whose creation date
equals the filename or title date (Europe: from the folder date up to three
days later, since the areas are built over two days). `sourceProof` records URL,
ETag, Last-Modified, sizes, `payloadPath`, ZIP `crc32`, `sourceIdentity`
(`openfietsmap:<key>`), `area`, `mapType`, `familyId`, `imgTitle`,
`generatedAt` and a revision. No SHA-256 is published. Release and `version`
(with `day`) are the IMG creation day.

HTTP 403, 429 or 5xx on a listing or range closes the source gate: the run
fails and the previous snapshot stays. A listing that lacks a package fails the
run. A file that fails validation is not offered; if it was known before, it
stays `UNAVAILABLE` as a single proof-free main artifact. Compatibility events
accept `openfietsmap`.

### T-MZ v8 projection

`/maps/catalog-v8.json` is the v7 provider set plus `tmz` (T-MZ,
https://tmz.skr.jp/data/gmap.html: OpenStreetMap maps of Japan with romaji
labels), for 1.4.0 and later. `catalog.json` and v3 to v7 never contain
`tmz`, even when it is `ACTIVE`: the author's conditions (written permission
2026-12-07: a clear User-Agent, the credit "T-MZ" with a link to the page, at
most one check a day) are met only by the app that reads v8. Migration 103
registers the provider `PAUSED` with a 24-hour health interval; until its first
`ACTIVE` it is in no projection, and a Debug build sees it with
`/maps/catalog-v8.json?preview=tmz` (v8 accepts `?preview=` like v6 and v7).

Two packages, both a full main map of Japan (`country` `JP`,
`geographicRegionId` `JAPAN`): `tmz-japan` ("Japan", map type `tmz`,
`gmapsupp_YYMMDD.zip`) and `tmz-japan-contours` ("Japan with contours", map
type `tmz-contours`, `gmapsupp_YYMMDDcntr.zip`). Both carry `conflictGroup`
`tmz-japan`: they share one Garmin family ID, so a watch holds at most one.
`region`/`canonicalRegionId` are `TMZ-JAPAN` and `TMZ-JAPAN-CNTR`: the app
builds its file name on the watch from this ID and reads the ending
`_contours` as a contour add-on, so a full map never ends in `CONTOURS`.
Each map takes its newest file on the page (the day in the file name is the
OSM data day); a map missing from the page is not offered. Release and
`version` (with `day`) are the IMG creation day, as for OpenFietsMap; the
file name day stays in the source URL only.

The page (Shift_JIS, links inside HTML comments ignored) is the index; no
redirect is followed. Each file gets two ranged GETs of at most 64 KiB (ZIP
tail and head), must have a strong ETag and Last-Modified, and its central
directory may hold only `gmapsupp.img` (first, deflated, unencrypted, below
4 GiB), `gmapsupp_search.img` and `osmmap_license.txt`; only `gmapsupp.img` is
installed. The IMG title (`OSM Japan` or `"Japan OSM"`), a creation day within
14 days after the file day and one family ID are checked; the proof binds them
(`generatedAt` and `imgCreatedAt` are the creation day) with size, CRC-32,
ETag and Last-Modified. The author publishes no checksum.
HTTP 403, 429 or 5xx stops the collection and keeps the previous snapshot.

Reads per day: the nightly collection reads the page once (no retry); the
daily health check sends one HEAD to the page instead of reading it, plus its
ranged reads of the two files; the Admin interval for `tmz` is fixed at 24
hours. Map previews (style `tmz`, the map without contours) are off until
switched on; one preview download per T-MZ release. Compatibility events
accept `tmz`. The web installer does not list T-MZ.

### Acquisition lifecycle extension

Schema1 additionally accepts paired optional `acquisitionId` (random UUID) and
`componentKind` (`main` or `contours`) for download events. Earlier client
requests remain valid. `DOWNLOAD_PROCESSING`, `DOWNLOAD_CANCELLED`, and `DOWNLOAD_INTERRUPTED`
require this pair and outcome `UNKNOWN`; new successes/failures require the
corresponding outcome. Every event type must agree with its outcome, including
legacy payloads without acquisition identity. `mapResultIndex` is an optional
non-Boolean integer from 0 through 2147483647.

Download events with the acquisition pair may also carry optional
`acquisitionPurpose` (`install` or `update`). Omitted or null means unknown;
historical purpose is never inferred from missing install/update results.
Migration 068 stores this nullable value without rewriting old rows. An update
may download successfully and stop before device writing; the download outcome
and update outcome remain separate facts. These are metadata only, never filenames or device IDs.
A repeated event/phase is idempotent and one acquisition admits one terminal.
Recent activity groups the new acquisition phases with component and history;
it shows only acquisitions with a recorded outcome.
Cancellation/interruption are excluded from download failure/success ratios.
The API and migration supporting this contract must be deployed before a client
that emits these fields is distributed.

`DOWNLOAD_FAILED` may carry an optional `failureReason`: `TIMED_OUT`,
`CONNECTION_LOST`, `OFFLINE`, `CANNOT_CONNECT`, `NETWORK_ERROR`,
`PROVIDER_REFUSED`, `PROVIDER_RATE_LIMITED`, `PROVIDER_NOT_FOUND`,
`PROVIDER_SERVER_ERROR`, `INCOMPLETE`, `SOURCE_UPDATED`, `SOURCE_INVALID`,
`MAC_STORAGE` or `OTHER`. Any other value, or a reason on another event type,
is `400`. Omitted or null is unknown; clients through 1.0.0 never send it.
Migration 083 stores it in nullable `map_download_event.failure_reason`. It is a
diagnostic label only and never changes a download count.

### Admin information hierarchy (local UI implementation)

Diagnostic detail presents the saved model assignment separately from automatic
source checks. An administrator assignment does not turn incomplete evidence
into a match; a conflicting check for the assigned candidate remains visible.
The compact outcome precedes expandable identity evidence, source corrections,
issue management and full technical details. Other candidates retain their
complete check tables behind individual disclosures. Source correction forms
show the selected field's original reported value; corrections do not reassign
installations. Original identifiers, source revisions and review history remain
available. No identity policy, API mutation semantics or compatibility counts
change as part of this presentation work.

Provider details distinguish AVAILABLE package counts, non-retired catalog
entries and broken artifacts. The latest recorded check and its coverage are
separate from package issues. Collection and check results precede source URLs
and release distributions. Download history uses a compact wrapping timeline;
full timestamps remain in markup and accessible labels, with time-only visible
labels when all phases occur on the same day in the selected timezone.

### Model sources

`GET /admin/device-identification` is the authenticated, no-store Model
sources tool under Tools (`?q=` searches models and codes, `?device=` opens one
model). The list has a number row, client-side state quick filters and search
(`?q=` fills the search) and a sortable paginated table (Model, Garmin code,
State); a model's page lists its code links with source, state and decision, and
keeps `Change a decision` and Technical details closed. Existing
CSRF-protected `POST /admin/devices/identity-mapping` remains the mutation route.
Saved installation assignments and compatibility approval semantics are
unchanged.

### Per-collection map updates (local, not deployed)

Provider collection history includes Updates, the sum of new package IDs and
existing packages with changed release or source_updated_at. One package counts
once, independent of its artifacts; removed packages are not updates. The
initial catalog import counts all packages as new. Counts are captured during
snapshot persistence in the same transaction, tied to a RUNNING run for the
same provider. Scheduled/manual collectors and BBBike candidate import supply
that run ID. Health checks alone do not populate these counts.

Migration 054 adds nullable new_package_count and updated_package_count to
catalog_collection_run. Historical unknowns stay NULL. The admin table shows
counts only for successful runs with both values recorded; older, incomplete
and failed runs show —, never an inferred zero from release_change_detected.

Compatibility intake delivery logs record stored, duplicate and validation-rejected
reports with strictly formatted random event/operation UUIDs and rejection reason
codes. They do not record raw request payloads, device identity fields or native
logs. This allows delivery correlation without synthesizing a device diagnostic
from a map-statistics event. Historical rejected payloads cannot be reconstructed
from these new log entries.

### Operation-owned installation failure reports (local follow-up)

The compatibility-event failure-code allowlist additionally accepts
`INSTALL_FAILED_UNKNOWN`. This represents a failed boundary for which the app
has no proven domain-specific failure code; it must not be relabelled as an
assumed disconnect. Existing schema versions/fields and the other failure codes
remain unchanged. Release this additive acceptance before publishing a client
that can emit it.

App reports retain the operation ID shared with map statistics. Model assignment
continues to require existing identity evidence. An unassigned historical map
statistic cannot provide a missing watch identity. Final FAILED reports enter
compatibility accounting only when writing actually started (or the documented
legacy fallback applies); current pre-write results remain diagnostic history and
are outside completed attempts and the Dashboard fresh-install fallback.
NOT_STARTED remains outside completed attempts; an explicit download-only map
event is still not converted into an additional install failure.

`test_operation_diagnostic_delivery.py` checks intake, idempotency, actual insert
and identity assessment (SQLite adaptation), and review/diagnostic/model/photo
and assignment/GitHub control rendering. It does not create issues or constitute
production PostgreSQL/browser validation.

### Build31 operation diagnostic acceptance

Compatibility-event intake additionally accepts INSTALL_FAILED_UNKNOWN without
adding fields or changing schema versions. The app uses it only when an observed
failed boundary has no proven domain-specific cause. All prior accepted codes
remain valid. Apply this acceptance before publishing build31; follow the
[app–API release contract](../../../contracts/APP_API_RELEASE_CONTRACT.md).

Operation-owned reports retain initial identity/map context and operationId even
when the screen closes. Existing received-versus-reviewed identity, assignment,
local-test partition and counting rules remain unchanged. This prospective fix
does not reconstruct historical missing reports.
