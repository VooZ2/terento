# Shared public JSON contracts

These Draft 2020-12 schemas describe current public payloads, not database
models. They are canonical contract documentation and test inputs; production
Python, Swift and JavaScript do not load JSON Schema validators.

| Schema | Public payload | Body version |
| --- | --- | --- |
| `map-catalog.schema.json` | `GET /maps/catalog.json` | `schemaVersion: 2`, legacy `catalogVersion: 1` |
| `map-catalog.schema.json` | `GET /maps/catalog-v3.json` | same body versions; Freizeitkarte, OpenTopoMap, MapRando |
| `map-catalog.schema.json` | `GET /maps/catalog-v4.json` | same body versions; adds BBBike and its two map types |
| `map-catalog.schema.json` | `GET /maps/catalog-v5.json` | same body versions; adds OSMapaPL (`osmapa`), its four map types and `conflictGroup`; for 1.1.0 and later |
| `map-catalog.schema.json` | `GET /maps/catalog-v6.json` | same body versions; adds OpenFietsMap (`openfietsmap`, 15 ZIP packages, three `ofm-*` map types); for 1.3.0; never Lucky Maps |
| `map-catalog.schema.json` | `GET /maps/catalog-v7.json` | same body versions; v6 plus Lucky Maps (`luckymaps`, raw IMG main map plus optional contours IMG); for 1.3.1 and later, which follow the author's one same-file download redirect |
| `map-catalog.schema.json` | `GET /maps/catalog-v8.json` | same body versions; v7 plus T-MZ (`tmz`, two ZIP maps of Japan, map types `tmz` and `tmz-contours`, `conflictGroup` `tmz-japan`); for 1.4.0 and later |
| `device-catalog.schema.json` | `GET /devices/catalog.json` | independent `catalogVersion: 2` |
| `installation-policy.schema.json` | `GET /devices/installation-policy.json` | public-read `schemaVersion: 3`, capability-derived native write policy |
| `compatibility-event.schema.json` | `POST /compatibility/events` request body | accepted versions 1–4; current emitter uses 4 |
| `map-event.schema.json` | `POST /map-events` request body | `schemaVersion: 1` |
| `app-funnel-event.schema.json` | `POST /app-funnel/events` request body | `schemaVersion: 1`; meaning owned by [`APP_FUNNEL_CONTRACT.md`](APP_FUNNEL_CONTRACT.md) |
| none (fixtures `web-installer-*.json`) | `POST /internal/web-installer/events` and `/relay-jobs` (web installer server only) | `schemaVersion: 1`; meaning owned by [`WEB_INSTALLER_STATISTICS_CONTRACT.md`](WEB_INSTALLER_STATISTICS_CONTRACT.md) |
| `support-report.schema.json` | `POST /support/reports` request body | `schemaVersion: 1`; meaning owned by [`SUPPORT_REPORT_CONTRACT.md`](SUPPORT_REPORT_CONTRACT.md) |
| `map-preview-manifest.schema.json` | `GET /maps/previews/manifest.json` | `schemaVersion: 1` |
| `map-preview-areas.schema.json` | `map-preview-areas.json` (curated preview areas, not an HTTP payload) | `schemaVersion: 1` |

The installation policy contract contains exact Garmin catalog rows and
`active`, normalized `baseModel` from the catalog model label, nullable
`mapCapable`, derived `scope`, and derived
`installationAuthorization`. `mapCapable=true` plus `active=true` is the only
catalog condition that can produce `APPROVED`; `false` produces `BLOCKED`, and
`null` produces `PENDING`. `support_status`, public Compatibility status,
successful-install counts, and `TESTED`/`VERIFIED` are not included and cannot
grant or revoke native write access. Candidate matching remains the native
client's responsibility; authorization is determined from the Maps capability
of all remaining possible candidates.

For a connected device, require a reliable Garmin manufacturer and normalized
exact base-model identity. Collect all active policy rows for that base model;
use reliable, independently observed variant facts only to narrow the possible
candidate set. Evaluate each variant attribute independently. If signals for a
variant attribute conflict, treat that attribute as unknown and do not filter
on it. **Conflicting variant evidence broadens the candidate set. It does not
by itself deny authorization. Authorization is determined from the Maps
capability of all remaining possible candidates.**

A conflict in manufacturer or base-model identity itself is unreliable
identity and produces `PENDING`; never let a preferred source select a
different base model. `catalogDeviceID` is a prior hint, not identity proof,
and cannot by itself narrow the candidate set. Missing case size, display,
Solar, or inReach facts are not mandatory fields. If every remaining possible
active candidate has Maps=Yes, authorize; if every candidate has Maps=No,
block; if candidates have mixed Maps values, any candidate has Maps=NULL, or
there are no candidates, return `PENDING`. An identified inactive row cannot
grant approval and is `BLOCKED`; a model that leaves Garmin's current category
is retired from retail but stays active, so it keeps its Maps decision. An unknown base model is `PENDING`, not
permanently unsupported. No family or substring match may grant a write,
including across Garmin product families. Separately, the server applies a
reviewed table of exact, whole-name generation-label aliases (for example,
reported `epix pro` → `epix pro gen 2`). For each alias, the policy contains
copies of the target rows, so the result still comes from those rows'
capability. A second reviewed table lists exact names that several catalog
generations report (reported `epix`: the original epix and epix (Gen 2)); the
policy then also copies the other generation's rows under that name, so every
generation is a candidate; see `INSTALLATION_AUTHORIZATION.md`.

Fetch fresh policy before acquisition/extraction and at the final write
boundary. Safe Update refreshes at operation start and immediately before its
first remote write, checking connected identity around both requests. A
missing, invalid, or unavailable policy fails closed as a temporary
verification failure; a previous approval cannot be reused. After writing
starts, exact-target cleanup uses the operation's established safety facts.
Edge is not blacklisted: an Edge base model absent from the API catalog is
pending, and the MTP Edge rows of migrations 090 and 091 (owner test decision,
2026-11-02) have Maps=Yes and are authorized by the same matching rules; older
Edge generations have Maps Unknown and stay pending. Public
compatibility remains a separate evidence-gated claim. The endpoint returned
HTTP 200 with schemaVersion 3 and policyVersion 3 in the 2026-09-24 read-only
check. Native enforcement remains published in beta.15 build 36; backend
availability alone was not its release gate. The valid fixture uses a synthetic Maps=No model; it is not a
live catalog snapshot.

`map-preview-areas.json` is the single curated list of places, trail sections
and city centres rendered for the public map style comparison page. The
backend preview job and the site generator both read it; `regionHints` only
order candidate packages before download, and the job still verifies that
the downloaded map covers the area. Review coverage and install-based gaps
with `scripts/select-preview-areas.py` before editing the list.

HTTP authentication, idempotency and rate-limit headers are outside these body
schemas. Schema versions are independent of Terento app versions and build
numbers. Relative `$id` values identify files within this directory; `$ref`
values resolve only to local `$defs`. No schema or fixture needs network access.

Statistics populations, formulas, deduplication and historical interpretation
are canonical in [`STATISTICS_CONTRACT.md`](STATISTICS_CONTRACT.md). The
contract distinguishes terminal provider acquisitions, fresh main-map results,
optional components and updates; it does not authorize a production migration
or claim complete telemetry coverage. App first-run funnel sessions are a
separate population owned by [`APP_FUNNEL_CONTRACT.md`](APP_FUNNEL_CONTRACT.md).
User-sent support reports ([`SUPPORT_REPORT_CONTRACT.md`](SUPPORT_REPORT_CONTRACT.md))
are operator work, never statistics.

## Responses and client compatibility

The published 1.4.0 client requests `/maps/catalog-v8.json` (v7 plus T-MZ); the 1.3.1 client requests `/maps/catalog-v7.json` (v6 plus Lucky Maps); the 1.3.0 client requests `/maps/catalog-v6.json` (v5 plus OpenFietsMap, never Lucky Maps); the 1.2.2 client, like 1.2.1, 1.2.0 and 1.1.0, requests `/maps/catalog-v5.json`; 1.0.1, 1.0.0, rc.1, rc.2 and rc.3 request `/maps/catalog-v4.json`. The legacy route
retains Freizeitkarte and OpenTopoMap; v3 additionally exposes MapRando.
Older clients (beta.18 and earlier) can reject a complete snapshot containing
an unknown installable provider, so these projections must remain separate.
From rc.1, the native client accepts the remote catalog per
package: a package that fails its provider adapter, reviewed source host, IMG
identity or BBBike rules (or names a required artifact of an unknown `kind`) is
dropped and counted; an optional artifact of an unknown `kind` is ignored.
Duplicate provider or package IDs, a missing document field, or no compatible
package make the whole catalog incompatible, which the client reports as
"update Terento" rather than a connection problem. Acquisition re-validates only
the package being acquired against the current catalog. Release and deploy gates
still require every published package to pass the strict client validator. v4 additionally exposes
BBBike with `bbbike-latin1` and `ontrail-latin1` map types. v5 additionally exposes
OSMapaPL (`osmapa`) for clients from 1.1.0: map types `podstawowa`, `ogonki`, `light` and
`warstwice` (contour lines as a standalone package), each for Poland and Poland with border areas,
and `conflictGroup`: two packages of one group share a Garmin family ID and tiles and must not be
on one device; the client blocks and never deletes automatically. v5 also adds the BBBike
`opentopo-latin1` map type (BBBike OpenTopoMap style); all BBBike types of one region share tiles,
so at most one type per region may be on a device. Released 1.0.x clients never
receive `osmapa` or `opentopo-latin1`. Catalog body versions
remain unchanged. Source activation and exact-model evidence are separate.
MapRando/BBBike/OSMapaPL versions may include an optional day; legacy provider versions
retain their existing meanings.

`released-catalog-clients.json` pins a published source revision for each route.
Daily and deployment checks run those exact native decoders, independently of
the current beta checkout. This is source-client compatibility evidence, not
an execution of a downloaded notarized app or a real Garmin transfer.

Response objects permit unknown additive fields, including nested objects.
`required` lists specify the serialized response contract. They do not impose
new requirements on existing clients. Optional properties can be absent;
nullable properties explicitly permit JSON null. Map-level `sizeBytes` retains
the legacy download/package meaning; artifact-level `sizeBytes` is the final
image size or null. `downloadSizeBytes` and `installSizeBytes` are distinct.

The bundled native `Resources/Maps/catalog.json` is deliberately the legacy
`catalogVersion: 1` decoder projection, without public `schemaVersion: 2` and
some API fields. It is not validated against the public response schema or
rewritten to match it. Swift tests decode it through the unchanged loader.
The native decoder also tolerates an omitted public `schemaVersion`; the
shared missing-schema-version fixture therefore fails JSON Schema but still
decodes in Swift. Missing `providers` fails native decoding, while the website
retains its static fallback. Missing device `canonicalModel` fails decoding.

Website provider cards consume the map catalog. The Compatibility page uses
`/compatibility/public/models.json`, a separate payload outside these five
contracts. No website consumer of the device catalog is introduced here.

## Event strictness and privacy

Event schemas use the existing server field allowlists and reject additional
properties. Do not add Unit IDs, serials, accounts, local paths, raw logs, map
binaries, arbitrary metadata or persistent device identifiers. `id` and
`operationId` are random event/operation identifiers. `canonicalDeviceId` is a
public model identity. `identityResolutionCode` reports a method name only.
Custom IMG compatibility events use coarse `custom` labels; map events exclude
custom imports. No change to collection defaults, retention or privacy policy
is authorized by these schemas.

Current map events and compatibility diagnostic versions 3–4 require a strict
SemVer `releaseLabel`. The one exception is the exact released beta.9 map-event
shape (builds 10/11, fixture `map-event.valid-beta9-legacy.json`), which predates
the field; it is stored with an unknown release label and is never local. A valid label ending exactly in `-local` is classified
server-side as local test telemetry; it is excluded from production aggregates
and can only be purged through the authenticated admin test-data flow.
Compatibility versions 1–3 retain the historical `deletionToken` field; version
4 forbids it. This documents old request acceptance, not a restored deletion
feature. Versions 3–4 check structured diagnostic types and consistency.
The existing server does not validate the semantics of those diagnostic fields
on versions 1–2; the schema records this legacy limitation rather than silently
tightening the API. A present value that the typed database columns cannot store
(a non-UUID `operationId`, a non-integer or boolean index/count, a non-boolean
write fact, or a stage/bucket/identity code outside the stored domain) is
rejected with `400` on every version instead of failing as a retryable `503`.
Event and operation IDs must be canonical 8-4-4-4-12 UUID text, and a boolean is
never accepted as a map-event `schemaVersion`. Clients must not exploit that gap to transmit extra diagnostic data.
A future tightening requires its own privacy/compatibility review.

Some checks remain procedural: raw JSON byte limits (16 KiB compatibility,
8 KiB map events), Python UUID normalization, accepted ISO timestamp syntax,
and `mapResultIndex < selectedMapCount`. Map timestamps require a timezone;
legacy compatibility timestamps do not. Standard schema validation alone is
not equivalent to server acceptance. Tests also call the existing validators.
The map server's equality comparison currently accepts JSON `true` as version
1; the schema records that behavior without changing the runtime. Compatibility
versions explicitly reject booleans. These are documented existing limits,
not new allowed data uses.

## Structured installation failure context

The server-first change adds optional top-level `failureContext` and
`originalFailureContext` to compatibility-event version 4 without changing its
schema version. Both fields, including explicit JSON `null`, are v4-only.
In v4, omission and explicit null both mean unavailable. Non-null objects use
the same closed, nonrecursive shape below; neither can contain another context.
Versions 1–3 retain legacy acceptance when both fields are absent; reject either
field on versions 1–3 even when null, before null normalization or legacy
validation early returns. For v4, normalize null as absent before applying
object-specific rules. This correction requires neither schema v5 nor an
additional database migration. This change
does not implement app emission, comparator version 2, retries or a deployment.

Each non-null context object requires `boundary`, `classificationSource` (`native` or
`derived`) and `devicePresence` (`unknown`, `present` or `absent`). Missing
observations must not be fabricated: a read error alone does not establish
absence.

`boundary` and optional `lastSuccessfulBoundary` use the same closed set:
`initial_snapshot`, `initial_inventory`, `prewrite_inventory`,
`prewrite_protection`, `write`, `readback`, `postwrite_inventory`,
`postwrite_snapshot`, `target_validation`, `postwrite_protection`, `cleanup`,
`manifest`, `source_validation_complete`, `preflight_policy_passed`.
Omit `lastSuccessfulBoundary` when unknown.

Optional context fields have these controlled values:

| Field | Accepted values |
| --- | --- |
| `operation` | `snapshot`, `inventory`, `file_prefix`, `file_range`, `write`, `readback`, `cleanup`, `manifest`, `protection_check` |
| `executionMode` | `in_process`, `worker` |
| `resultKind` | `native_error`, `timeout`, `cancelled`, `process_launch_error`, `process_exit`, `request_io_error`, `response_io_error`, `decode_error`, `invalid_response`, `app_error`, `protection_failed` |
| `nativeCategory` | `detection`, `session_open`, `storage_read`, `inventory_read`, `object_read`, `allocation`, `invalid_argument`, `unspecified` |
| `nativeCodeNamespace` | `terento_snapshot`, `terento_inventory`, `terento_file_prefix`, `terento_file_range`, `terento_map_write`, `terento_map_verify` |
| `nativeResultCode` | Signed 32-bit integer; present if and only if `nativeCodeNamespace` is present |
| `retryCount` | Integer 0–255; operation retries, not diagnostic upload attempts |
| `componentKind` | `main`, `contours`, matching the artifact component kind |
| `writeFailureStep` | `unknown`, `source_open`, `object_info`, `object_data`, `cancelled`, `object_metadata`; only with `terento_map_write` -7 |
| `ptpResponseCode` | Integer 1–65535; only with `writeFailureStep` `object_info` or `object_data` |
| `conflictingApps` | Array of unique `garmin_express`, `garmin_express_service`, `openmtp`, `macdroid`, `android_file_transfer`, `image_capture` (empty = none running); only with `terento_snapshot` -5 |

Booleans are not integers. Native codes describe the named Terento boundary
(`terento_map_write` is the result of the native map write call, for example
-4 when no single watch session could be opened, -7 when libmtp attempted the
send and it failed, and -25 when the final authorization gate refused the send
so libmtp was never called (clients through 1.1.0 report that refusal as -7
too); `terento_map_verify` is the result of the native sampled
read-back after the write, for example -8 when the fresh watch session could
not be opened, -9 when a sample could not be read and -11 when the sampled
bytes differ from the validated source; apps newer than 1.2.1 repeat the
read-back once after -9 and then report `retryCount` 1 with the final result);
no libmtp namespace or invented libmtp result code is accepted.

Optional `conflictingApps` (apps newer than 1.3.0) is sent only with
`terento_snapshot` -5, when the watch's file-transfer session could not be
opened: the codes of the known apps that can hold a Garmin and were running on
the Mac at that moment, from the app's closed recognition list
(`garmin_express` is the Garmin Express window app, `garmin_express_service`
its background service that keeps running after the window closes). An empty
array means the app checked and none was running; a missing field means the
client did not check (released clients through 1.3.0). A running app is a
candidate, not proof that it held the watch. No app name, path or bundle
identifier is sent. It is a diagnostic observation only and never changes a
result, classification or authorization.

Optional `writeFailureStep` (apps newer than 1.1.0) names where an attempted
native send (`terento_map_write` -7) stopped, read only from the exact error
texts of the pinned libmtp: `source_open` (the local map file could not be
opened), `object_info` (the watch refused the object before any data, for
example busy, full or access denied), `object_data` (the data transfer
failed), `cancelled`, `object_metadata` (the object was sent but its details
could not be read back), or `unknown` (any other or reworded text). Optional
`ptpResponseCode` is the numeric response of that `object_info` or
`object_data` step: a PTP/MTP response from the watch (`0x2000`–`0x2FFF`,
`0xA800`–`0xAFFF`) or a PTP-layer error on the Mac (`0x02F9`–`0x02FF`, for
example `0x02FF` USB I/O and `0x02FA` timeout). Device or libmtp text is never
sent. They are diagnostic observations only and never change a result,
classification or authorization. Optional
`protection` is a nested closed object requiring `protectionBoundary`
(`pre-write` or `post-write`) and `protectionReason`, one of:
`target-present-before-write`, `non-target-object-added`,
`preexisting-object-removed`, `preexisting-object-changed`,
`inventory-ambiguous`, `target-missing`, `target-duplicate`, `target-invalid`,
`target-filename-mismatch`, `target-size-mismatch`.

Its optional `stableIdentityComparisonVersion` is integer 1 or 2 and is reported
only if comparison executed. Acceptance of 2 reserves the contract; this
server change does not implement or validate that comparator. Optional
`beforeObjectCount`, `afterObjectCount`, `addedObjectCount`,
`removedObjectCount` and `changedObjectCount` are integers 0–16384.
Before/after counts cover all observed entries; deltas cover non-target objects.
Omit deltas when inventories cannot be paired. Never clamp an observed count
to fit the bound.

Optional `affectedFolder` (apps newer than 1.0.1) is allowed only with
`non-target-object-added`, `preexisting-object-removed` or
`preexisting-object-changed`. It names where the first object (in path order)
of the set that decided the reason lives, as one closed value: a standard
`/GARMIN` folder name in Garmin spelling (`Activity`, `Apps`, `Courses`,
`Debug`, `Device`, `ErrLogs`, `Goals`, `Locations`, `Map`, `Metrics`,
`Monitor`, `NewFiles`, `Records`, `RemoteSW`, `Schedules`, `Settings`, `Sleep`,
`Sports`, `Text`, `TLG`, `Totals`, `Workouts`), `map-file` (any `.img`, `.gma`,
`.unl` or `.sid` file), `garmin-root` (an object directly in `/GARMIN`),
`garmin-other` (any other `/GARMIN` folder) or `outside-garmin`. Folder names
are matched case-insensitively; a path, filename or unlisted name is never
sent. It is a diagnostic observation only and never tolerates or authorizes a
change.

Optional `inventoryRule` and `inventorySide` (apps newer than 1.2.2) are
allowed only with `inventory-ambiguous`. `inventoryRule` names the inventory
coherence rule that rejected one side of the comparison: `malformed-location`
(an entry with an invalid storage, path or filename), `ambiguous-handle` (a
zero or repeated object handle), `ambiguous-location` (a location listed twice
or under two spellings where that is not tolerated), `missing-ancestor` (an
entry whose parent folder is not listed) or `ancestor-not-directory` (a parent
that is not a folder); each of these requires `inventorySide`, `baseline` for
the inventory read before the write or `live` for the inventory compared with
it. `unresolved-difference` means both inventories were coherent but no added,
removed or changed object explains the refusal; it has no side. Rule names are
diagnostic observations only; they never tolerate or authorize a change, and no
path, filename or object handle is sent.

Optional `targetPresent`, `targetUnique`, `targetKindMatches`,
`targetFilenameMatches`, `targetSizeMatches`, `targetPathMatches` and
`targetItemIDMatches` are nullable booleans. Unknown is omitted or null, not
false. Full paths are intentionally compared across validated session snapshots;
report `targetPathMatches` only when that comparison was observed. Item IDs are
session-scoped: report `targetItemIDMatches` only for a comparable check within
the same session, never infer it across sessions. No actual paths, filenames or
object IDs are sent.

On cleanup failure, terminal `failureContext.boundary` is `cleanup`,
`cleanupAttempted` must be true, and
top-level `originalFailureContext` preserves the complete originating context,
including protection, without rewriting it. Successful cleanup does not change
the original failure stage or reason. Reject a non-null orphan
`originalFailureContext`: it requires a non-null terminal context object with
`failureContext.boundary=cleanup`; an absent or null terminal context cannot
satisfy this requirement. A null original context means unavailable. When both contexts
specify `componentKind`, they must match. Validate original protection against
the original boundary, not the terminal cleanup boundary.

Released clients through 1.0.0 refuse automatic cleanup before any device
mutation and still report it as a cleanup context with `cleanupAttempted=false`.
That declined cleanup is accepted only with `classificationSource=derived`,
`resultKind=app_error`, no native code, `cleanupSucceeded=false` and a non-null
`originalFailureContext` (fixture
`compatibility-event.valid-context-cleanup-declined.json`). From 1.0.1 a declined
cleanup is not a cleanup failure: the client reports the original failure code
and context with `cleanupAttempted=false`.

Context may accompany a successful main-map result only for an explicitly
failed selected contours component: `componentKind=contours`,
`optionalComponentSelected=true` and `optionalComponentOutcome=FAILED`.
Compare its boundary with `optionalComponentFailureStage`, not the main map's
null failure stage. Select context by explicit component identity, never
dictionary order. Aggregate `cleanupSucceeded` can describe another component
and cannot alone invalidate this context. Do not manufacture context for
success. Consistency checks use available facts without retroactively rejecting
legacy events that omit context.

Reject directly contradictory observed protection facts: target-present requires
`targetPresent=true`, target-missing requires `targetPresent=false`,
target-duplicate requires `targetPresent=true` and `targetUnique=false`, and
filename/size mismatch requires the corresponding match flag to be false.
These rules constrain supplied non-null observations; they do not require
otherwise unknown target facts to be manufactured.

Protection reasons must also match the context boundary:
`target-present-before-write` is valid only at `prewrite_protection`; all other
target reasons require `target_validation` or `postwrite_protection`.
Inventory reasons (`non-target-object-added`, `preexisting-object-removed`,
`preexisting-object-changed`, `inventory-ambiguous`) allow either
`prewrite_protection` or `postwrite_protection`. Null or omitted target
observations do not bypass this reason-to-phase invariant. Apply the same rule
to original context using its own boundary.

The nested allowlist does not disable existing privacy rejection. These objects
allow only the listed enums, bounded integers and booleans. Within a non-null
context object, null is allowed only for the listed target observations; the
top-level null-as-absent rule does not relax nested validation. They exclude raw text, paths, private
filenames, serials, Unit IDs, object identifiers, hashes and map contents.
Absent or explicit-null context stays unavailable; it is not reconstructed.
Persistence uses SQL NULL for either case, never a JSONB `null` value.

## Installation inventory metrics

Schema version 4 accepts an optional top-level `inventoryMetrics` object:
`scope` (`FULL` or `GARMIN`), `prewriteObjectCount` (0–10,000,000),
`prewriteDurationMs` (0–86,400,000) and optional `postwriteObjectCount` and
`postwriteDurationMs` with the same bounds. Unknown nested keys are rejected;
null means absent; versions 1–3 reject the field. It carries no names, paths or
identifiers and is diagnostics only, never a count.
`fixtures/compatibility-event.valid-inventory-metrics.json` is the reference.

## Changing a contract

1. Inspect the serializer, validator, API documentation and existing consumers.
2. Add an optional response field for additive evolution; coordinate server and
   client handling for breaking fields, versions or semantics. Do not use app
   release numbers as API versions.
3. Update the schema, descriptions and its explicit `required` list. Event fields
   require privacy review and the existing server allowlist to agree first.
4. Update shared fixtures and Python/Swift/website expectations as applicable.
   Run backend, native, app, site and shared/CI suites. Schema/fixture changes under `contracts/` select every suite, including release
   checks; prose-only Markdown changes use the documentation/CI checks.
5. Review canonical architecture/state and public documentation in the same
   change. Keep local-only `internal/` documentation out of public commits.

Fixtures in `contracts/fixtures/` are read directly by Python, Swift and Node
tests. They contain synthetic event IDs and public retail model metadata, never
real user/device identifiers. They are not copied into package resources or
language-specific directories. Invalid filenames identify the intended error;
backend tests assert the error keyword and location, not just any failure.

Local test setup:

```sh
python3 -m pip install -e 'backend/catalog-api[test]'
Tests/run-all-tests.sh
```

Backend tests validate real serializer outputs, shared fixtures, legacy request
versions, privacy rejection examples and procedural checks. Swift tests exercise
current decoders, additive fields and bundled fallback; Node tests execute the
actual provider-card script with mocked DOM/fetch and shared map fixtures.

## Optional XML model metadata and server identification

Compatibility events accept optional `garminModelDescription` (1–160 Unicode
code points, no control characters or local paths) and
`garminModelPartNumber` (1–64 ASCII letters, digits or hyphens). The latter is
the literal Model/PartNumber field, commonly `006-B…`; it is not a retail
`010-…` SKU. Existing v1–v4 requests remain valid. Invalid optional app fields
are omitted; whole XML, Unit ID and serial numbers remain excluded.

Device catalog v2 adds nullable `screenTechnology` (`AMOLED`, `MicroLED`,
`MIP`), `solar` and `inReach`. Legacy `displayType`, representative
`partNumber`, IDs and status criteria remain compatible. Null is unknown,
never false. The identity mapping registry is server-side and is not sent to
clients. A reported `canonicalDeviceId` is a candidate, never assignment
permission: the server resolves only one non-conflicting candidate whose name
every reported model label matches, or whose five identity checks all match.

An actually observed `010-…` XML value uses the separate retail SKU registry;
`006-B…` uses the XML/Connect IQ registry. Source-derived properties share their
provenance and never count as independent observations.

The `map-event.valid-acquisition.json` fixture is consumed by the Swift event
runner and Python schema checks. Optional paired acquisition/component fields
and processing/cancellation/interruption phases extend schema1; legacy fixtures
remain unchanged and accepted. Server UUID and outcome validation remains the
intake boundary. No raw device or file identity is added.

### Operation failure fixture

`fixtures/compatibility-event.valid-failed-operation.json` is a deterministic
synthetic fixture from the Swift InstallationEvidenceEvent encoder for an
operation-owned failed installation. The event schema adds the controlled
`INSTALL_FAILED_UNKNOWN` failure code for genuinely unclassified failures and
`INSTALL_AUTHORIZATION_UNAVAILABLE` for a temporary fail-closed policy
verification failure, plus the optional-component outcome fields; no private
data is added. The API must accept these codes
before the corresponding client is published. Backend delivery tests can also
consume fresh native fixture output through `TERENTO_DIAGNOSTIC_FIXTURE_OUTPUT`.

Cross-component changes and releases must follow
[APP_API_RELEASE_CONTRACT.md](APP_API_RELEASE_CONTRACT.md), including generated
Swift payload tests, accepted-code parity and API-before-client publication.
