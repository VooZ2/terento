# Catalog database schema

The PostgreSQL schema is applied by the forward-only migrations in
`src/terento_catalog/migrations/`. Map/provider tables store metadata only;
map style preview tables (migration 073) store render bookkeeping, never map
files.
Compatibility evidence, administrator credentials, and sessions are isolated
from those tables and contain no Garmin Unit IDs, serial numbers, local
manifests, local paths, or map binaries.

## `map_provider`

One row for a reviewed external map provider. There is no fixed provider count;
the registry contains only providers with a known server-side adapter.

| Column | Type | Meaning |
| --- | --- | --- |
| `id` | `text` | Stable Terento provider ID, for example `freizeitkarte` or `opentopomap` |
| `name` | `text` | Display name |
| `adapter_id` | `text` | Stable ID of a server-side prebuilt adapter; never uploaded through the API |
| `status` | `text` | `ACTIVE`, `PAUSED`, or `RETIRED` lifecycle state |
| `website` | `text` | Official provider map page |
| `license` | `text` | Provider/data licensing summary (canonical field) |
| `license_information` | `text` | Provider/data licensing summary |
| `attribution` | `text` | Attribution shown to clients |
| `license_url` | `text` | Official license/source page |
| `last_catalog_sync` | `timestamptz` | Last successful metadata snapshot time |
| `preview_enabled` | `boolean` | Operator switch for map style previews (migration 073, default `false`) |
| `created_at`, `updated_at` | `timestamptz` | Local catalog audit timestamps |

## Map style previews (migration 073)

`map_preview_layer` has one row per preview area and style (primary key
`area_id`, `style_id`): `provider_id`, `status` (`AVAILABLE`, `NOT_COVERED`,
`PENDING`, `FAILED`), the rendered `package_id` and `package_version`,
`release` that contains the tiles, `tile_count`, `bytes`, `rendered_at`,
`attempted_at`, `retry_not_before` and the last `error_code`/`error_message`.
A failed refresh of a published layer keeps its status and facts and only
records the problem.

`map_preview_package_bounds` caches the WGS84 bounds read from a downloaded
package version so packages that cannot cover an area are not downloaded
again. `map_preview_area_score` keeps each area's 0–1 style difference score.
`map_preview_release` records each published tile release (`id` such as
`20261006T010000Z`, `layer_count`, total preview `bytes`). The single-row
`map_preview_lease` lets only one renderer work at a time across restarts and
deploy overlap; a renderer renews a 15-minute lease while it works, and a lease
reaching further ahead than that is treated as stale and taken over. Tile files live on the asset volume, not in PostgreSQL.

## `map`

One logical map region owned by a provider.

| Column | Type | Meaning |
| --- | --- | --- |
| `id` | `text` | Stable map ID, for example `freizeitkarte-deu` |
| `provider_id` | `text` | Foreign key to `map_provider` |
| `name` | `text` | User-facing name, for example `Germany` |
| `region` | `text` | Normalized provider region, for example `DEU` |
| `country` | `text` | Country or provider region label |
| `identifier` | `text` | Provider identifier, for example `DEU+` |
| `managed_by_terento` | `boolean` | Catalog management flag; not device ownership |
| `created_at`, `updated_at` | `timestamptz` | Local catalog audit timestamps |

`managed_by_terento` describes catalog scope only. It never proves that a
remote device file is Terento-owned; that proof remains local to the Mac
manifest.

## `map_version`

The latest known metadata for a normalized provider release. A unique
`(map_id, version_year, version_month)` key makes the weekly collector
idempotent while retaining the provider's raw release label.

| Column | Type | Meaning |
| --- | --- | --- |
| `id` | `bigserial` | Internal database ID |
| `map_id` | `text` | Foreign key to `map` |
| `version_year` | `smallint` | Comparable release year |
| `version_month` | `smallint` | Comparable release month |
| `raw_version` | `text` | Provider signal, e.g. `2/2026` or `Release 26.05` |
| `file_size_bytes` | `bigint` | Legacy provider package/download size; exposed as the backwards-compatible `sizeBytes` field |
| `download_size_bytes` | `bigint` | Explicit validated archive/network size from `Content-Length` or Range total |
| `install_size_bytes` | `bigint` | Exact uncompressed size of the selected final Garmin `.img` payload; nullable when unknown |
| `install_payload_path` | `text` | Canonical ZIP entry selected as the final install payload |
| `size_measurement_method` | `text` | Internal measurement method, for example `zip-central-directory-range` |
| `size_measured_at` | `timestamptz` | Internal last measurement timestamp |
| `size_measurement_warning` | `text` | Internal bounded-measurement diagnostic; not exposed by the API |
| `source_url` | `text` | Original provider download URL; HTTPS only |
| `release_date` | `date` | Provider underlying-data date when published |
| `checksum_sha256` | `text` | Optional provider checksum, currently nullable |
| `detected_at` | `timestamptz` | Last successful observation |
| `updated_at` | `timestamptz` | Last metadata change used for cache validators |

The API selects the highest normalized version for each map. If a version has
no known download size, it remains in PostgreSQL but is omitted from the
current public package list rather than being assigned a placeholder. An
unknown install size does not hide a map; it is returned as `null` and blocks
storage approval in the client.

## `provider_source`

Allowlisted provider source endpoints (`WEBSITE`, `CATALOG`, `LICENSE`, or
`DOWNLOAD`). URLs are HTTPS-only and are metadata references, not server-side
binary storage. The unique provider/type/URL key makes collection updates
idempotent and `last_checked_at` supports health freshness reporting.

## `map_package`

Provider-neutral package identity and release metadata. `provider_region_id`
preserves the provider token; `canonical_region_id` and `region` are the
normalized geographic presentation values. `availability` is independent of
provider health and artifact validation (`AVAILABLE`, `WITHHELD`,
`UNAVAILABLE`, or `RETIRED`). Existing `map` rows are linked through
`legacy_map_id` during migration 026 so existing macOS clients remain
compatible. Provider-specific package IDs and region shapes are preserved by
the adapter, while the public package contract remains provider-neutral and is
not limited by a hardcoded country allowlist.

## `map_artifact`

One package payload, currently `main` or optional `contours`.

| Column | Type | Meaning |
| --- | --- | --- |
| `kind` | `text` | `main` or `contours` |
| `source_url` | `text` | Original provider URL; HTTPS only |
| `size_bytes` | `bigint` | Provider archive/network size |
| `install_size_bytes` | `bigint` | Extracted Garmin IMG size used by the native storage gate |
| `checksum_sha256` | `text` | Optional provider checksum |
| `content_type` | `text` | Observed/declared MIME type |
| `required` | `boolean` | Whether the artifact is required for package usability |
| `validation_status` | `text` | `NOT_VALIDATED`, `VALIDATING`, `VALIDATED`, `FAILED`, or `UNAVAILABLE` |
| `install_payload_path` | `text` | Selected archive entry when applicable |

The unique `(package_id, kind)` key prevents duplicate main/contours records.
The server never stores the artifact bytes.

## `provider_health_check`

Append-only bounded provider checks. It stores aggregate status and separate
website, catalog, redirect, download, MIME, magic bytes, ZIP, IMG, and last-update results,
plus final URL/content metadata, checked artifact count, timing, and a bounded
error code/detail. It does not store response bodies or map archives.
The aggregate describes checks that were actually performed: unavailable
freshness metadata or not-yet-collected artifact probes remain individually
`UNKNOWN` without masking healthy website/catalog availability.

## `catalog_collection_run`

Append-only metadata collection execution record for a provider. It records
`RUNNING`, `SUCCEEDED`, `PARTIAL`, or `FAILED`, timestamps, package/artifact
counts, and bounded failure details.

## `map_download_event`

Privacy-minimised, idempotent map-operation statistics. It stores UUID event
and operation IDs, known provider/package references, region, allowlisted event
type/outcome, app build, and occurrence/receipt timestamps. It has no device
identifier, raw JSON, local path, manifest, serial, Unit ID, or log field.
`event_id` is the primary idempotency key; a secondary unique operation/event
type/package key prevents accidental duplicates.
Nullable `failure_reason` (migration 083) holds the closed download failure
reason of a `DOWNLOAD_FAILED` event; NULL is unknown.

## `github_download_snapshot`

One cumulative observation of public GitHub release asset downloads for a UTC
hour. The scheduler upserts the current hour so retries do not create duplicate
rows. Production schema through migration 063 stores aggregate counters, a
compact release/asset population identity, and the separate release-marker
population; it does not retain asset names, response bodies, or binaries. The
Dashboard derives `.dmg` and `.zip` increases
only between valid consecutive observations. The first observation is a
baseline; unchanged counters are observed zero; nonnegative deltas from rows
with missing population metadata remain legacy/unverified observations; counter
decreases or confirmed population changes are discontinuities; and missing or
long-gap intervals are unknown/uncertain rather than filled with zero.
`observed_at` is the source measurement time, while `hour_start` is only the
upsert key. Equality of `release_count` alone does not prove equal asset
composition, and a nullable fingerprint alone does not prove that the
population changed.

| Column | Type | Meaning |
| --- | --- | --- |
| `hour_start` | `timestamptz` | UTC start of the observed hour and primary key |
| `observed_at` | `timestamptz` | Time the GitHub totals were read |
| `dmg_total` | `bigint` | Current sum of `.dmg` asset download counts |
| `zip_total` | `bigint` | Current sum of `.zip` asset download counts |
| `release_count` | `integer` | Number of public releases observed in the paginated read |
| `asset_count` | `integer` | Number of counted `.dmg` and `.zip` assets in the observation; nullable for legacy rows |
| `population_fingerprint` | `text` | Stable hash of counted release/asset identities; nullable for legacy rows |

## `github_release_marker` (migration 063)

The collector upserts the minimum immutable facts returned by GitHub's
authoritative release list. This population is intentionally separate from
hourly download snapshots so historical releases can be backfilled and several
releases can share one chart bucket. Runtime readiness requires the complete
target migration inventory; release markers are never inferred from snapshot
dates or counter discontinuities.

| Column | Type | Meaning |
| --- | --- | --- |
| `release_id` | `text` | Stable GitHub release ID, or tag fallback, and primary key |
| `release_tag` | `text` | GitHub tag when available |
| `release_label` | `text` | Reliable display label/version/build |
| `published_at` | `timestamptz` | GitHub authoritative publication time |

## `admin_audit_log`

Append-only audit records for provider health checks, collections, lifecycle
state changes, and other provider administration. It stores the admin user
reference, action, provider, structured old/new status, reason, target, request
ID, bounded JSON details, and timestamp. It never stores provider code or
binary payloads. Provider rows are retained; lifecycle retirement is a state
transition, not deletion.

## `device_family`

One canonical Garmin family discovered from the official smartwatch source.

| Column | Type | Meaning |
| --- | --- | --- |
| `id` | `text` | Stable family ID, for example `garmin-fenix` |
| `manufacturer` | `text` | Manufacturer, currently `Garmin` |
| `name` | `text` | Display family name, preserving diacritics |
| `canonical_name` | `text` | ASCII identity slug, for example `fenix` |
| `source_url` | `text` | Official category source URL; HTTPS only |
| `created_at`, `updated_at` | `timestamptz` | Local audit timestamps |

## `device_model`

One canonical model or meaningful hardware/display variant. Cosmetic color,
band, and material SKUs are collapsed by the collector.

| Column | Type | Meaning |
| --- | --- | --- |
| `id` | `text` | Deterministic stable device ID |
| `family_id` | `text` | Foreign key to `device_family` |
| `manufacturer` | `text` | Manufacturer name |
| `model` | `text` | Official display model name |
| `canonical_model` | `text` | ASCII canonical model identity, for example `fenix 8` |
| `variant` | `text` | Official meaningful variant text |
| `case_size_mm` | `smallint` | Explicit case size, nullable |
| `display_type` | `text` | Explicit AMOLED/Solar/MicroLED label, nullable |
| `part_number` | `text` | Representative official part number, nullable |
| `product_url` | `text` | Official Garmin product page |
| `source_url` | `text` | Official category source |
| `source_image_url` | `text` | Allowlisted direct official Garmin media URL (`res.garmin.com`), nullable |
| `active` | `boolean` | Whether the row takes part in installation authorization; retail retirement never clears it |
| `consecutive_missed_collections` | `smallint` | Complete-collection absence counter; 3 or more marks a collector row retired from retail |
| `record_source` | `text` | `CURRENT_RETAIL`, `HISTORICAL_REVIEWED`, or `EVIDENCE_DISCOVERED` |
| `collector_managed` | `boolean` | Whether the current retail collector may update this row and count its absence |
| `first_seen_at`, `last_seen_at` | `timestamptz` | Observation timestamps |
| `created_at`, `updated_at` | `timestamptz` | Local audit timestamps |

Records are preserved. Only `collector_managed = true` rows participate in the
absence policy: after three consecutive successful complete collections do not
observe a model, it is **retired from retail** (`consecutive_missed_collections
>= 3`). Retirement keeps `active = true`, so owners of a discontinued watch keep
the stored catalog Maps decision; Admin shows the lifecycle as "Retired from
retail". A partial or failed collection does not advance the counter, and a
retired model observed again returns to current retail with the counter reset.
No routine path sets `active = false`; an inactive row is a deliberate
withdrawal and confers no approval. Migration `016` seeds reviewed historical
identities, including fēnix 7, with `collector_managed = false`, so retail
absence never counts for them.

## `device_usb_identity`

Separately reviewed hardware evidence associated with a model. This table is
not populated from Garmin retail metadata and is not returned by the public
device catalog endpoint. The initial row is the narrowly validated fēnix 8
MTP observation (`091e` / `51b8`); it must not be generalized.

## `device_asset`

Lifecycle-managed metadata for a Terento-controlled product asset. The
collector creates a `MISSING` baseline for discovered devices; it never
approves an image automatically. Review candidates are private.

| Column | Type | Meaning |
| --- | --- | --- |
| `device_model_id` | `text` | Foreign key to `device_model`; nullable only for `GENERIC` |
| `asset_type` | `text` | Asset role, for example `product-image` |
| `status` | `text` | `MISSING`, `PENDING_REVIEW`, `AVAILABLE`, or `DEPRECATED` |
| `url` | `text` | Available URL under `https://api.terento.app/assets/devices/`, nullable |
| `storage_key` | `text` | Private storage key such as `devices/garmin/fenix-8.webp` |
| `scope` | `text` | `EXACT_VARIANT`, `MODEL_SIZE`, `MODEL`, `FAMILY`, or `GENERIC` |
| `sha256` | `text` | Optional content checksum |
| `width`, `height` | `integer` | Optional dimensions |
| `mime_type` | `text` | Optional declared media type |
| `source_url` | `text` | Licensing/source evidence URL |
| `license_information` | `text` | Asset licensing notes |
| `attribution` | `text` | Required display attribution when applicable |
| `source_type` | `text` | `OFFICIAL_PRODUCT_MEDIA`, `TERENTO_RENDER`, or `GENERIC_FALLBACK` |
| `source_brand` | `text` | Controlled source brand: `Garmin` or `Terento` |
| `attribution_required` | `boolean` | Whether external attribution is required |
| `asset_version` | `integer` | Optional asset version |

Migration `004` adds scope support. Migration `005` changes the lifecycle,
adds the storage key, permits a global generic asset, and limits public URLs
to the existing API domain. Migration `006` restores a PostgreSQL unique
constraint for model-owned assets and a separate unique index for the global
generic asset. Migration `007` adds the explicit source type/brand/attribution
contract and fail-closes legacy available rows without that metadata. Separate
asset records are allowed for different scopes. Migration `008` adds the
allowlisted nullable `device_model.source_image_url` used for direct official
Garmin source media metadata. The Garmin collector never
approves these rows automatically. The public device catalog also exposes one
reusable top-level `legal` object containing the Garmin/Terento independence
notice; it is not duplicated in each device row.

`source_image_url` is not a `device_asset` row and is never downloaded by the
catalog service. When valid, the API exposes it as `sourceAsset` with
`OFFICIAL_PRODUCT_MEDIA` metadata. The macOS client may fetch it directly and
cache it locally only after validating the host and HTTPS URL.

## `device_collection_run`

Append-only operational diagnostics for Garmin collections. It stores source,
timestamps, counts, status (`RUNNING`, `SUCCEEDED`, `PARTIAL`, `FAILED`), and
structured warning/error diagnostics. These diagnostics are not exposed by
the public API. Migration `014` adds nullable before/after/add/update counts
for syncs recorded after that migration and exact first/last collection-run
links on `device_model`. Historical runs without those counters remain
explicitly unknown rather than being presented as zero.

Migration `014` also adds the independently reviewed `device_model.map_capable` field
(`true`, `false`, or `NULL` for unknown) and the separate operator-controlled
`device_model.support_status` field (`SUPPORTED`, `UNSUPPORTED`, or
`NOT_EVALUATED`). Neither field is added to the public device catalog
contract. Map capability, support state, and installation evidence remain
independent concepts. The migration carries forward the existing exact
write-capable `garmin-fenix-8-47-amoled` profile as `map_capable = true` and
`support_status = 'SUPPORTED'`. The public-read installation-policy v3
contract exposes the stored nullable capability as `mapCapable` and derives
`baseModel` from the catalog model label. Only an active Maps=Yes row derives
`APPROVED`; Maps=No or an inactive row derives `BLOCKED`, and an active
Maps=NULL row derives `PENDING`.
`support_status` remains Admin/operator metadata and is not projected into or
used by that write policy. The native client uses normalized base-model and
available variant matching to determine which active catalog rows are
plausible. Conflicting variant evidence broadens the candidate set; it does
not by itself deny authorization. Authorization is determined from the Maps
capability of all remaining possible candidates. It approves only when all
plausible rows are Maps=Yes; all Maps=No blocks, and mixed or NULL values are
pending. A base-model conflict remains pending. Unrecognised models remain
pending/unknown rather than being treated as permanently unsupported. The
public device-catalog `mapCapable` display remains separate from the native
write-policy decision.

## Compatibility evidence and statistics

`compatibility_evidence_event` contains idempotent shared event rows identified
by a client-generated UUID. Only allowlisted columns are retained; the original
JSON payload is not stored. The nullable `deletion_token_hash` column remains
only for legacy schema-version-1 through schema-version-3 rows; current
schema-version-4 clients send no deletion credential, and uploaded events are
immutable through the public API. Rows older than 24 months are deleted
automatically. The retired confirmation table has been removed because the
current client does not create a separate post-install confirmation signal.
Migration 011 removed older beta events that had no deletion token, rather than
retaining reports the revised client could not erase. `compatibility_model_review`
stores maintainer-reviewed physical-device evidence, notes, review state, and
the default-false public-statistics switch/display name. Readers match a
review by `COALESCE(identity_key, model)`; when a legacy row already holds the
identity text as its `model` key for another identity, a new review uses
`identity:<identity>` as its primary key. A model with web installer successes
only has no identity: its review uses `device:<device_model_id>` as its primary
key and sets `device_model_id` (migration 102).

Migration 017 adds schema-v3 structured diagnostics. `operation_id` groups the
per-map rows produced by one Install action; map index/count, app build/release,
allowlisted failure stage and codes, write/object/cleanup state, and coarse
progress are stored as separate columns. No raw JSON or error message is
retained. `NOT_STARTED` is reserved for selected child maps skipped after an
earlier result stopped the batch.

The server-first v4 failure-context extension retains optional validated
`failureContext` and `originalFailureContext` separately on the compatibility
event in nullable JSONB columns `failure_context` and `original_failure_context`.
Non-null values use the same nonrecursive closed object; `protection` is nested
inside its owning context. This is allowlisted structured evidence, not storage
of the original request body or an unrestricted diagnostic JSON bag. The exact
field contract is defined in
[the shared event contract](../../../contracts/README.md#structured-installation-failure-context).
For accepted v4 events, omitted and explicit JSON-null contexts both persist as SQL NULL, not JSONB
`null`. This normalization uses the existing nullable columns and requires no
additional migration or schema v5. Strict validation of non-null v4 objects
remains unchanged; a non-null original context requires a terminal cleanup
context object. Absent context on existing rows remains absent, with no historical backfill or
inferred reason. Event identity, idempotency, retention and statistics semantics
are unchanged. Cleanup failure must not overwrite its originating context.
Migration replay and persistence/read-model tests must use PostgreSQL; SQLite
delivery tests alone do not establish this storage gate. This extension is a
server-first source change, not evidence of deployment or new app emission.

Migration 018 adds the sanitized `raw_mtp_model` label and the controlled
`identity_resolution_code` category. It stores neither the MTP serial nor the
Garmin Unit ID. The migration also quarantines only the issue #32 legacy
`CHE+` failures (fēnix 8, 51 mm, firmware 2326, 2026-08-26) under an
identity-pending label; it preserves the rows for diagnosis and prevents their
lossy base-model identity from affecting public aggregation.

Migration 019 adds the internal `diagnostic_status` lifecycle (`ACTIVE` or
`RESOLVED`) and resolution metadata. Failed events from clients before the
beta.6 structured-diagnostics rollout are marked `RESOLVED`, not deleted. They
remain available in the private exact-model diagnostics drill-down but are
excluded from current compatibility counts, rates, status badges, and public
evidence projections. New beta.6 and later events remain active by default.

Migration 021 adds additive diagnostic resolution fields and lifecycle audit
rows, exact identity-resolution state/audit rows, and installation-
authorization audit rows. The newest `compatibility_identity_resolution_audit`
row per event is the administrator identity decision; an identical retry adds
no row. `compatibility_diagnostic_lifecycle_audit` records every issue link or
workflow change with the real previous workflow state. It also installs the canonical threshold function
used by the live compatibility view: recognized map-capable evidence is
required, then 0 successful operations is `TESTING`, 1–2 is `TESTED`, 3–4 is
`SUPPORTED`, and 5+ is `VERIFIED`; unrecognized or non-map records have no
compatibility status. Migration 025's older active/write-started operation
projection is superseded by migration 056's logical per-result semantics while
per-map evidence remains available for diagnosis. Historical reviewed records
are not counted by the retail absence policy. Compatibility evidence, canonical
links, and operator installation authorization remain separate from device write
authorization.

`compatibility_model_statistics` is a live SQL view over the evidence event
table and model review metadata. It includes active events and retained failed
history under the historical-count rule; resolved history remains queryable
through the private diagnostics path. The
canonical population, result classification and rate definitions are in
[`contracts/STATISTICS_CONTRACT.md`](../../../contracts/STATISTICS_CONTRACT.md).
Migration `032_custom_img_compatibility_evidence.sql` extends the event source
constraint with the fixed `custom` local-IMG label. Custom evidence still uses
the same watch/model aggregation and never creates a provider map-event row;
eligible custom fresh results may be projected into common map-statistics read
models without a guessed catalog package or country.
Events with a `canonical_device_model_id` are
grouped by that exact Garmin catalog record; textual `compatibility_identity`
is only the fallback for older uncanonicalized events. Formatting changes
between app versions therefore increase one variant's report and success
counts instead of creating another model row. Schema-v3 rows are first grouped
by logical map result (`operation_id + map_result_index`); legacy rows each form
one result. A verified main-map result or a failure after writing began enters
the fresh-install denominator; current pre-install `write_started=false` and
unknown write facts do not. Optional component outcomes remain on the main
result, and a multi-map operation therefore contributes one result per selected
main map rather than one result per component.
Separate map-result and pre-write-failure totals remain available for private
diagnosis. The view calculates attempted, successful and
failed installation counts, success rate, firmware coverage, latest outcomes,
error-category totals and the canonical evidence status. Events carry an exact
compatibility identity plus optional variant/case-size and reconnect/map-
visibility observations. Reconnect is informational only. Status depends only
on successful shared installations: zero is `TESTING`, 1–2 is `TESTED`, 3–4
is `SUPPORTED`, and 5 or more is `VERIFIED`. The private dashboard reads this view. The
prepared public query additionally requires both `review_status = 'APPROVED'`
and `public_statistics_enabled = true` and only exposes evidence-backed
statuses.

Migration `056_statistics_semantics.sql` replaces the earlier per-operation and
`write_started` interpretation with logical map-result classification,
explicit pre-install exclusion and conflict-safe deduplication. It retains raw
evidence and historical failure visibility; it does not migrate or invent
production counts.

The alternate `060_installation_authorization_statistics_exclusions.sql` draft
is preserved only as [non-executable migration-source provenance](migration-source-provenance/060_installation_authorization_statistics_exclusions.sql.txt).
The executable beta migration `060_missing_diagnostic_review_tasks.sql` remains
unchanged. Candidate migration 062 adds server-classified statistics-exclusion
and security-review fields.
Only explicit `write_started=false` plus no remote object can receive
`OUT_OF_SCOPE_PREWRITE`; NULL or legacy write facts are not guessed. This
general exclusion mechanism preserves historical evidence and does not infer
missing write facts.

The complete `2026-09-23` pre-063 live schema preflight ran from
`tools/installation-statistics-schema-preflight.sql` as one audit inside a
`READ ONLY` transaction (`transaction_read_only = on`) and ended with
`ROLLBACK`. Of 25 expected objects, 24 matched. The live `schema_migrations`
history contains versions through `061`, but confirmed drift remains:
`compatibility_evidence_event` lacks `statistics_exclusion_code`,
`statistics_exclusion_reason`, and `security_issue_code`;
`map_download_event` lacks `map_result_index` and those same three fields;
`statistics_exclusion_audit` and the expected exclusion/audit constraints and
indexes are absent; and the live `compatibility_model_statistics` view does
not apply the exclusion filter. The exact missing-object matrix is recorded in
the full preflight result and final task report. The original SQL executed for
the live migration records is unknown because the history stores no content
checksum. The earlier `062_reconcile_installation_statistics_schema.sql`
reconciliation is historical provenance for that pre-063 audit; the current
063 release-marker migration is additive and does not alter those historical
rows. Do not treat old version marks or local SQL as proof of current schema
parity; use the exact 001–063 runtime gate and read-only postcheck.
Historical map-download rows without a recorded result index remain `NULL`; the
reconciliation does not invent or backfill historical `map_result_index`
values.

Migration `015_canonical_compatibility_aggregation.sql` replaces the earlier
view rule that promoted one successful install to `SUPPORTED`. The view now
uses the same thresholds as `terento_catalog.compatibility_status`, and the
runtime API reapplies that classifier before rendering. This keeps raw DB
views, admin output, and public evidence output aligned.

Compatibility evidence may resolve to a reviewed historical `device_model`
transactionally during ingestion. An unresolved identity is retained under
its textual compatibility identity rather than rejected for missing retail
catalog membership. Neither the canonical link nor the evidence status is a
device write authorization.

The private `/admin/devices.json` aggregate joins evidence only through
`compatibility_evidence_event.canonical_device_model_id = device_model.id`.
It returns one row per exact Garmin catalog record, so display model strings
cannot merge separate variants. The HTML `/admin/devices` page uses the same
query and keeps technical USB identities inside the detail dialog. Migration
025 stores one server-time row in `compatibility_device_card_failure_epoch`.
Device-card Attempts include all retained successful results plus eligible
failed results received on or after that epoch; Failed includes only those
post-epoch eligible failures. Resolving a post-epoch failure does not remove it
from the card, while every failure received before the epoch remains excluded.

## Administrator authentication

`admin_user` stores a unique username and salted PBKDF2-SHA256 password hash;
no recoverable password is stored. `admin_session` stores only hashes of the
opaque session and CSRF tokens with an expiry and user foreign key; a password
change deletes the user's other sessions in the same transaction. PostgreSQL
is not published outside the private Docker network.

## Operational health

Migration 030 adds `operational_observation` and `scheduler_heartbeat`.
Operational observations retain an idempotent GitHub run identity, a bounded
kind/component/status, timestamp, Terento Actions URL, commit SHA, optional
release/build labels, short summary, and scalar JSON details. Raw workflow
logs, arbitrary URLs, user/device identifiers, and credentials are outside the
contract. Observations are pruned after 180 days during later ingestion.

`scheduler_heartbeat` is a singleton per known job and records its next run,
latest start/completion, status, and a fixed bounded error summary. These
tables are private `/admin` observability inputs and grant no command or test
execution capability.

Migration044: `map_package.map_type`, `geographic_region_id`, `country_codes`
(JSONB), and `region_kind` are additive. Existing provider identities and
historical event rows are unchanged. BBBike enforces its two allowed map types
and non-null geographical key while lifecycle identity remains variant-specific.
The map statistics read model uses geographical identity for grouping and a
separate `map_type` for type attribution. The compatibility provider constraint
adds BBBike independently of its PAUSED activation state.

Migration087: registers OSMapaPL (`osmapa`) as `PAUSED` without changing an
existing row, requires an OSMapaPL `map_type` in `podstawowa`, `ogonki`,
`light`, `warstwice` with a non-null geographical key, and adds `osmapa` to the
compatibility provider constraint. Additive; no existing row changes.

Migration097: registers Lucky Maps (`luckymaps`) as `PAUSED` without changing
an existing row and adds `luckymaps` to the compatibility provider constraint.
No package column or constraint changes: Lucky Maps has no map type.

Migration098: registers OpenFietsMap (`openfietsmap`) as `PAUSED` without
changing an existing row, requires an OpenFietsMap `map_type` in `ofm-full`,
`ofm-light`, `ofm-hiking` with a non-null geographical key, and adds
`openfietsmap` to the compatibility provider constraint. Additive.

Migration088: widens `bbbike_map_type_check` to also allow `opentopo-latin1`
(BBBike OpenTopoMap style). Additive; no existing row changes. Catalog v3/v4
projections exclude that type (see `docs/api.md`).

### Migration049: component acquisition evidence

`map_download_event` adds nullable paired `acquisition_id` UUID and
`component_kind` (main/contours). Legacy operation/event/package uniqueness is
retained as a partial index for NULL acquisition IDs. New attempts use unique
acquisition/event phases and at most one terminal phase. Existing rows are not
rewritten. Accepted additional phases are DOWNLOAD_PROCESSING,
DOWNLOAD_CANCELLED and DOWNLOAD_INTERRUPTED. All retain the existing telemetry
privacy, retention and local-test exclusion boundaries.

### Migration069: reported identity facts and one fresh-result classifier

Additive and rollback-compatible. `map_download_event.reported_map_id` (nullable,
safe-identifier text) keeps the exact `mapId` of a map event whose package was not
in the catalog at ingest; known packages keep only the `map_package_id` foreign
key. Read models resolve a package by `COALESCE(map_package_id, reported_map_id)`,
so a later-published package is attributed by exact identity, never by provider +
region. `compatibility_evidence_event.schema_version` (nullable SMALLINT) stores
the evidence payload version for new rows; earlier rows stay NULL and are not
backfilled. `terento_fresh_result_classification(...)` is the single SQL fresh
result classifier used by `compatibility_model_statistics` (same 29 columns) and
the map-statistics, Dashboard and linkage read models. Its legacy write rule
applies only when `write_started` is NULL and either the stored schema version is
1 or 2, or (no stored version) both app build and release label are NULL.

### Migration070: app first-run funnel events

Adds the independent `app_funnel_event` table (event UUID primary key, random
per-launch `session_id`, `occurred_at`, `received_at`, `app_build`,
`release_label`, `is_local_test`, `stage`, `outcome`, optional `base_model` and
`dropped_package_count`) with checks for the stage/outcome pairs and field
placement, plus occurred/received indexes. It holds no device, account, path or
address identifiers, is pruned 24 months after receipt, and never feeds install,
update, download or compatibility read models. Meaning:
`contracts/APP_FUNNEL_CONTRACT.md`.

### Migration071: support reports

Adds `support_report` (report UUID primary key, unique deterministic
`reference` `TR-[A-Z2-7]{6}`, `received_at`, client `created_at`, `app_build`,
`release_label`, `is_local_test`, `category`, optional `operation_id` and
`user_message` ≤ 2000, structured `report` JSONB object, `status` `OPEN|HANDLED`
with a matching `handled_at`, `handled_by`, optional `linked_github_issue`
`#n`, `note` ≤ 2000, `updated_at`) with an open-queue index over public rows, a
received index and an operation index, plus `support_report_audit` (action,
previous/new status and issue, note, admin, time; cascades with its report). No
IP, serial, Unit ID, account or path is stored. Rows are pruned 12 months after
receipt by `prune_compatibility_events`; local rows are removed by the Test data
purge. Never read by statistics. Meaning: `contracts/SUPPORT_REPORT_CONTRACT.md`.

### Migration072: installation inventory metrics

Adds the nullable `compatibility_evidence_event.inventory_metrics` JSONB object
column (optional schema-v4 `inventoryMetrics`: scope, pre-/post-write object
counts and durations). Additive and ignored by the previous revision; no view or
count reads it. `Database.inventory_metrics_distribution()` computes the
non-local per-model median/p90 read model for `/admin/inventory-metrics.json`.

### Migration074: canonical device evidence index

Adds `compatibility_evidence_canonical_device_idx` on
`compatibility_evidence_event (canonical_device_model_id, compatibility_identity)`.
Additive, transactional (`CREATE INDEX IF NOT EXISTS`) and used unchanged by the
previous revision; no data, view or count changes. It serves the per-device
evidence lookups of `compatibility_model_statistics` (review linkage) and of the
Devices/Installations snapshot (first verified success). That snapshot reads the
statistics view once per request through a materialized CTE instead of once per
catalog device. The Admin page reads of the statistics view (Installations/Devices
statistics and snapshot, and the Dashboard's Needs attention summary and
review-required list) disable PostgreSQL JIT for their transaction
(`SET LOCAL jit = off`), which changes only the execution strategy: the view's
review lookup makes its cost estimate grow with `compatibility_model_review`
rows, and past `jit_optimize_above_cost` compilation takes seconds for a read
that runs in milliseconds.
The Maps reads (`map_statistics`, its trend and `map_statistics_linkage`) do the
same: under their hash-join preference a date-scoped linkage lookup or a
provider filter leaves a join only a nested loop can run, whose disable cost
crosses the JIT threshold although the query executes in milliseconds.

### Migration075: reviewed Maps catalog decisions

Owner decisions of 2026-10-09 (canonical rule:
[`contracts/INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md)).
Data-only and additive; no column, constraint, index or existing identity
changes, and the previous revision reads every row unchanged.

1. Inserts 34 `HISTORICAL_REVIEWED`, `collector_managed = false`, active
   Maps=Yes rows (`ON CONFLICT (id) DO NOTHING`) for map-capable watches the
   catalog lacked or whose reported name is a distinct base model: quatix 7 Pro,
   D2 Mach 1 Pro, Forerunner 945 LTE, quatix 6X/7X Solar, Descent Mk2S/Mk2i, the
   eight first-generation MARQ models, D2 Delta/Delta S/Delta PX/Charlie, fēnix
   5S/5X Plus, the original epix, the tactix 7 Pro/Pro Ballistics/Standard
   Edition names, the MARQ (Gen 2) Carbon and Damascus Steel Edition names, the
   Japanese "Dual Power" names of fēnix 8 (47/51 mm), quatix 6X and Forerunner
   955, and quatix 8 Pro 51 mm. Each row records the official Garmin source and
   map row in `specification_evidence.map_capable`; the `model` label is chosen
   so the policy base model equals the reported one. The `garmin-marq` family is
   inserted if absent. fēnix 6 rows are not touched.
2. Sets Maps=No on Bounce 2, D2 Air X15, Forerunner 70/170/170 Music, vívofit
   jr. 3 (both) and vívosmart 5 only where the value is still NULL and the
   product URL matches (reviewed owner decision; no official map row).
   Approach (golf) rows are not touched; the later golf-section rule is in
   `contracts/INSTALLATION_AUTHORIZATION.md`.
3. Reactivates collector rows that only the former three-missed-run rule made
   inactive (`collector_managed AND NOT active AND
   consecutive_missed_collections >= 3`).

Rollback to the previous revision is safe: its collector would again mark a
model inactive after three missed complete runs, which is that revision's rule.

### Migration076: fēnix 6 map editions

Owner decision of 2026-10-10 (canonical rule:
[`contracts/INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md)).
Data-only and additive: inserts seven `HISTORICAL_REVIEWED`,
`collector_managed = false`, active Maps=Yes rows (`ON CONFLICT (id) DO
NOTHING`) whose `model` label gives the base model the watch reports: fēnix 6
Pro, 6S Pro and 6X Pro (`Full vector map: yes` on their Garmin product pages;
the Pro Solar names normalize to these), the Japanese fēnix 6/6S/6X Pro Dual
Power names, and fēnix 6X Asia (fēnix 6 Pro Series owner's manual Map topic;
Garmin device types 006-B3769, 006-B3771 and 006-B3516). The existing fēnix
6/6S/6X rows are unchanged, and the standard fēnix 6 and 6S Dual Power
editions are not added because Garmin publishes no map row for them. The
previous revision reads every row unchanged.

### Migration077: web installer statistics

Additive and rollback-compatible: two new tables the previous revision never
reads or writes ([`WEB_INSTALLER_STATISTICS_CONTRACT.md`](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md)).
`web_installer_event` (event UUID primary key, random per-page-load
`session_id`, `occurred_at`, `received_at`, `is_test`, `stage`, `outcome`, OS
and browser family/major, watch `model`, `firmware`, `base_model`,
`operation`, `provider`, `package_id`, `size_bucket`, `failure_stage`,
`reason`, `write_started`, `write_s`, `verify_s`, `error_name`, `http_status`,
`mtp_response`) and `web_installer_relay_job` (server job reference primary
key, `received_at`, `is_test`, requested/ready/finished times, `provider`,
`package_id`, `region`, `release`, `size_bytes`, `served_bytes`, `outcome`,
`reason` required exactly for FAILED/REFUSED/INTERRUPTED, and
`provider_http_status` only with `PROVIDER_HTTP_ERROR`). Both are a separate
population, never read by app statistics, and deleted 24 months after receipt.

### Migration078: web installer served via

Additive and rollback-compatible: one nullable `web_installer_relay_job.served_via`
column (`direct`, `proxied` or `mixed`) the previous revision never reads
([`WEB_INSTALLER_STATISTICS_CONTRACT.md`](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md)).
It records whether a job's map went straight from the server, through the
Cloudflare-proxied lab host, or both.

### Migration080: web installer shared install statistics

Additive and rollback-compatible: four nullable `web_installer_event` columns
and one view the previous revision never reads
([`WEB_INSTALLER_STATISTICS_CONTRACT.md`](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md)).
`usb_vendor_id` and `usb_product_id` (0–65535) are the watch's USB model code,
the same for every watch of one model. `canonical_device_model_id` (references
`device_model`, `ON DELETE SET NULL`) and `identity_resolution` (`EXACT`,
`SINGLE_MATCH`, `UNRESOLVED`) hold the catalog model the API resolved with the
app identity assessment. The view `web_installer_map_result` lists the counted
web map results (every non-test `MAP_RESULT` that succeeded, or failed after
writing started) that the shared install statistics add to app results.

### Migration081: learned USB code resolution

Widens the `web_installer_event.identity_resolution` check with
`USB_LEARNED`: the record's catalog model came from a USB model code that
names exactly one model
([`WEB_INSTALLER_STATISTICS_CONTRACT.md`](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md)).
Rollback-compatible: the previous revision never writes the value.

### Migration082: manual web identity

Widens the `web_installer_event.identity_resolution` check with `MANUAL` (an
administrator assigned the model in Identity review) and adds
`web_installer_identity_audit`: one row per decision (`ASSIGN`,
`MANUAL_ASSIGN`, `LEAVE_UNRESOLVED`) with the previous and new model, the
previous resolution, reason, optional note, administrator and time. A record
with any decision is never resolved by the scheduler again.
Rollback: the previous revision never writes `MANUAL` and only re-resolves
records with no model or a learned USB code, so manual assignments stay. It
does not read the audit table: a record an administrator unassigned is
resolved again by the automatic rules, which assign a model only where they
name exactly one.

### Migration083: download failure reason

Additive and rollback-compatible: one nullable `map_download_event.failure_reason`
column with a closed CHECK, allowed only on `DOWNLOAD_FAILED`
([`map-event.schema.json`](../../../contracts/map-event.schema.json)). The
previous revision never writes or reads it; clients through 1.0.0 send no
reason, which stays NULL.

### Migration084: epix (Gen 2) identity codes

Data only and rollback-compatible: three PENDING `device_identity_mapping`
rows link XML part numbers 006-B3943-00 and 006-B3944-00 (Garmin's device list:
"epix (Gen 2)") and USB 091e:4f67 (libmtp: "EPIX 2") to `garmin-epix-gen-2-47`.
Migration 048 linked the part numbers only to quatix 7. An administrator
reviews the links in Admin; a PENDING USB link already counts as a model the
code names for web installs (`WEB_INSTALLER_STATISTICS_CONTRACT.md`). No
report, assignment, permission or statistic is changed by the migration.

### Migration085: epix (Gen 2) photograph

Media only and rollback-compatible: fills the missing `source_image_url` of the
historical `garmin-epix-gen-2-47` row with Garmin's official epix (Gen 2)
Standard Edition 47 mm product photograph (checked 2026-10-19), recorded in
`specification_evidence.source_image` like migrations 051–053. Identity,
specifications and approvals are unchanged.


### Migration086: model source review

Data only and rollback-compatible. Undecided `device_identity_mapping` rows
without review history are deleted when the same kind, code and model already
has a decided or older row (a newer source snapshot or changed product page had
added them; the unique key includes `source_version`). It then records
source-backed decisions, checked 2026-10-19 against Garmin's device list and
libmtp (the source versions of migration 084). Every link the corrected import
makes from those versions is added when missing, only for existing catalog
models, so no import run is needed. 54 links the source names directly are
approved and 41 earlier import links whose source names a different variant or
size are rejected; the other added links stay PENDING. Only PENDING rows change; each change gets
a `device_identity_mapping_audit` row with no administrator. Administrator
decisions, reports, assignments, permissions and statistics are unchanged;
identity assessment reads the reviewed links on its next pass.

### Migration090: Edge map catalog

Owner decision of 2026-11-02 (canonical rule:
[`contracts/INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md)).
Data-only and additive: inserts the `garmin-edge` family if absent and eight
`HISTORICAL_REVIEWED`, `collector_managed = false`, active Maps=Yes rows
(`ON CONFLICT (id) DO NOTHING`) for the Edge cycling computers that connect
over MTP: Edge 540, 840, 1040, 1050, 550, 850, 1060 and Edge Explore 2. Each
`model` label gives the reported base model (Solar editions normalize to it),
and each row records `Ability to add maps: yes` from its Garmin product
specifications (checked 2026-11-02) in `specification_evidence.map_capable`.
The rows let the owner test Edge installs. They are not published to public
Compatibility by themselves; since the owner decision of 2026-12-05 newer Edge
bike computers with map support are officially supported, and an Edge model
appears in public Compatibility only after Admin publication. The previous revision reads
every row unchanged.

### Migration091: Edge retail catalog

Owner decision of 2026-11-02 (canonical rule:
[`contracts/INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md)).
Data-only. The 090 rows still in Garmin's cycling category (Edge 1060, 850,
550) become `CURRENT_RETAIL` collector rows with missed count 0; the 090 rows no
longer in it (Edge 540, 840, 1040, 1050, Explore 2) become collector rows with
the missed count at the retirement threshold, the same storage as a watch
retired from retail. Both updates touch only rows still `collector_managed =
false`. It inserts (`ON CONFLICT (id) DO NOTHING`) Edge MTB, 1040 Solar,
Explore 3 and Explore 3 Plus as current rows and Edge 540 Solar and 840 Solar as
retired rows, all Maps=Yes with their Garmin specification evidence, and 27
older Edge models (1030 Plus back to Edge 205) as `HISTORICAL_REVIEWED` rows
with Maps Unknown. Names, product pages and images come from Garmin's cycling
category, product pages, Connect IQ device list and owner's manuals; Edge
Explore, Edge 25 and Edge 20 have no Garmin image left and store none. The
collector rows get the collector's `MISSING` image placeholder. The previous
revision reads every row unchanged; its collector would only count current
Edge rows as missed (an Admin label), with no change to Maps or
authorization. Withdrawing a collector-managed Edge row needs Maps=`false`:
the collector reactivates a row it sees and fills a NULL Maps value from the
specification, but keeps a stored `false` (pinned by
`test_edge_retail_catalog`).

### Migration092: Forerunner 265 catalog rows

Data-only, additive (canonical rule:
[`contracts/INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md),
non-map watches that users connect). Inserts (`ON CONFLICT (id) DO NOTHING`)
Forerunner 265 and 265S as active `HISTORICAL_REVIEWED` rows with Maps=No
(`BLOCKED`), AMOLED, their Garmin product pages and images, and
`specification_evidence.map_capable` stating why (checked 2026-11-16). Garmin's
category no longer lists them, so the collector never created a row and the
app's permission check returned `PENDING` (Admin First run `Waiting models`).
It also inserts PENDING identity code links: XML 006-B4257-00 / 006-B4258-00
and USB 091e:50a1 / 091e:50a2. No report, assignment, statistic or other row
changes; the previous revision reads every row unchanged.

### Migration093: older Edge Maps values

Data-only (canonical rule:
[`contracts/INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md),
older Edge Maps). One guarded `UPDATE` of the 27 older Edge rows from migration
091: it writes only a row that still has Maps NULL, is `HISTORICAL_REVIEWED`,
not collector-managed and in the Edge family, and, for specification evidence,
still points at the reviewed product page. Maps=Yes with
`specification_evidence.map_capable` for 16 models (Garmin specification row
`Ability to add maps: yes`, or Garmin's TopoActive cycling maps compatible-device
list for Edge 820, Explore, Explore 820 and Explore 1000), Maps=No for 6 (reviewed
owner decision: no map row, not on the compatibility list). Edge 1030 Bontrager,
520, 500, 25 and 20 are not touched. No schema, identity, report, assignment or
statistic changes; the previous revision reads every row unchanged.

### Migration094: Forerunner 955 and 955 Solar

Data-only. Garmin's device list has one Forerunner 955 device type
(`006-B4024-00`, urlName `forerunner955`, named "Forerunner® 955 Dual Power"),
and production results of both `Forerunner 955` and `Forerunner 955 Solar`
report it, so no reported fact separates Standard from Solar. The historical
row `garmin-forerunner-955` is the whole generation: its variant `Standard`
becomes `Historical` (guarded: only while still `Standard`,
`HISTORICAL_REVIEWED` and not collector-managed). Code `006-B4024-00` gets an
`APPROVED` link to that row and its `PENDING` link to
`garmin-forerunner-955-dual-power` is approved, each with an audit row; an
administrator's earlier decision stays. USB `091e:4fb8` stays `PENDING`. No
result, assignment, statistic or permission changes: the Solar results already
assigned to the row are correct under the new label. The previous revision
reads the rows unchanged.

### Migration095: App Store statistics

Additive only: four new tables for Apple's App Store Connect Analytics Reports
(`asc_stats.py`; separate population, statistics contract). The previous
revision never reads them, so it keeps working during the migration and after a
rollback.

- `app_store_daily_metric`: daily aggregates, primary key `(day, report_level,
  metric, source_type, campaign, territory, device)`, `count > 0`.
  `report_level` is `standard` (every total) or `detailed` (campaign rows
  only); `metric` is `impressions`, `product_page_views`,
  `first_time_downloads` or `redownloads`. Empty text means Apple gave no
  value. No person, device or account identifier exists in these rows.
- `app_store_report_day`: which processed instance owns each day of one report
  (`report_kind` `engagement` or `downloads`, `report_level`, `day`): a newer
  processing date replaces the day, an older one leaves it (Apple: never merge
  one date across two instances).
- `app_store_report_instance`: every processed instance id once, with its
  report, processing date and row count, so a second run never doubles a
  count.
- `app_store_sync_state`: one row with the last read of Apple (attempt, last
  success, a fixed `last_error` reason of at most 200 characters, never a key,
  token, URL or body) and the report request state (`active`, `stopped`,
  `missing`).

### Migration096: app funnel reconnect wait

Expand only: widens the `app_funnel_event` stage and stage/outcome checks of
Migration070 to accept the stage `RECONNECT_WAIT` with the outcomes `SHOWN`,
`RESUMED`, `CANCELLED`, `TIMED_OUT` and `DIFFERENT_DEVICE` (apps newer than
1.2.2). No column, index or stored value changes; every row the previous
revision writes stays valid, so it keeps working during the migration and after
a rollback. Meaning: `contracts/APP_FUNNEL_CONTRACT.md`.

### Migration101: App Store updates

Additive only (`asc_stats.py`; statistics contract, App Store Connect).

- `app_store_daily_update`: App Store updates (Apple's App Store Downloads
  Standard report, Download Type `Manual update` plus `Auto-update`) per
  Apple report date, primary key `(day, source_type, territory, device)`,
  `count > 0`. A separate table, not a new `metric` value in
  `app_store_daily_metric`, because the previous revision sums every metric
  value it finds there. No person, device or account identifier.
- `app_store_report_instance.parse_version` (`SMALLINT NOT NULL DEFAULT 1`):
  which parser read the instance. The current parser of App Store Downloads
  Standard is 2 (keeps updates); an instance read by version 1 is read again
  while Apple still lists it (daily instances stay about 35 days), so the days
  stored before this migration gain their updates. The previous revision never
  writes the column, so instances it reads after a rollback are read again by
  this revision.

### Migration102: web-only public compatibility

Owner decision 2026-12-05 (Edge Explore 2). Additive and rollback-compatible.

- `compatibility_model_review.device_model_id` (nullable, references
  `device_model`) with a partial unique index: the publication decision for a
  catalog model that has counted web installer successes but no app
  compatibility identity. The row's `model` key is `device:<device_model_id>`,
  which no reported identity matches, so `compatibility_model_statistics` is
  unchanged. Public `models.json` lists such a model (app parts 0) and, once
  app evidence arrives, shows its app row as published under the same decision.
  The previous revision ignores the column, so after a rollback such a model is
  simply not shown.

### Migration103: T-MZ provider

Registers T-MZ (`tmz`) as `PAUSED` with `health_check_interval_hours` 24 (the
author allows one check a day), constrains its packages to map types `tmz` and
`tmz-contours` with a geographic region, and adds `tmz` to the compatibility
provider constraint. Additive: the previous revision ignores the row and lists
no `tmz` package.

### Migration104: app funnel measurement fields

Additive and rollback-compatible: five nullable columns on `app_funnel_event`
for apps newer than 1.3.1, each with a check that repeats its closed set and
the one stage/outcome pair it belongs to.

- `conflicting_apps` (`JSONB` array) and `holder_kind`: only with
  `DEVICE_CONNECT`/`BUSY`. The array holds codes of the closed conflicting-app
  list; `[]` means checked, none running.
- `usb_product_id` (0 to 65535) and `usb_interface_class`: only with
  `DEVICE_CONNECT`/`NOT_MTP_MODE`.
- `catalog_failure_reason`: only with `CATALOG`/`BUNDLED_FALLBACK`.

`NULL` means not reported. No app name, path, bundle identifier, serial number
or device identifier is stored. The previous revision never writes or reads
the columns, so its rows stay valid during the migration and after a rollback.
Meaning: `contracts/APP_FUNNEL_CONTRACT.md`.

### Migration105: model photos and source review

Data only and rollback-compatible (review of 2026-12-24). It sets
`source_image_url` and `specification_evidence.source_image` for 20 models
(see `docs/device-api.md`), clears a wrong `part_number` (010-01758-10 is the
standard Edge 1030, not the Bontrager edition), states `solar = TRUE` for the
Edge 540, 840 and 1040 Solar rows and adds or approves the identity codes that
had no reviewed link. Sources are Garmin's device list, the Garmin FIT SDK,
Connect IQ compatible devices, libmtp and 737 production reports. A row changes
only while it holds the reviewed photo, and only undecided links change. Every
catalog model that can carry a shared code gets a link, so a completed review
never rules out a real watch. No report, assignment, permission, Maps value or
statistic changes. Edge 205 stays without a source; the unsized epix Pro (Gen 2)
row keeps only rejected links, because each size has its own row and code.

### Migration106: planned diagnostics

Additive and rollback-compatible: nullable `planned_version` and `planned_note`
on `compatibility_evidence_event` and `map_update_diagnostic`, and
`planned_version` on `compatibility_diagnostic_lifecycle_audit`.
`diagnostic_workflow_status` also accepts `PLANNED`, which requires a
`planned_version`. No existing row changes. The previous revision keeps reading
and resolving a planned row; until then it lists the row as an open problem.
Meaning: `docs/admin-behavior-contract.md`, Diagnostics.
