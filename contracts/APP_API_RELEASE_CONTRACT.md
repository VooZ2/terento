# App–API compatibility and release contract

This contract is shared by the Mac app, the catalog/evidence API and the Admin
read models. Read it before changing a diagnostic stream, a payload schema,
accepted codes, correlation, counting or the release order.

Related owners: [Admin behavior](../backend/catalog-api/docs/admin-behavior-contract.md),
[statistics](STATISTICS_CONTRACT.md), [payload schemas](README.md),
[installation authorization](INSTALLATION_AUTHORIZATION.md). Release versions,
checksums and notes are in [`RELEASE_NOTES.md`](../RELEASE_NOTES.md) and
[GitHub Releases](https://github.com/VooZ2/terento/releases). An app build
number is not an API schema version.

## Server first

1. Deploy and verify the API that accepts a new route, field or code before any
   client that uses it is published. An API that does not know a field answers
   `400`, and a missing catalog route answers `404`.
2. Every published client stays supported. Never remove a route, field or code
   that a published client uses, and never roll the API back to a revision that
   rejects one. Prefer a compatible forward fix. The live web installer is such
   a client: roll it back before the API.
3. Migrations are backward-compatible with the API revision that is still
   running and with a rollback to it.
4. A provider that needs a new client is added only to the catalog version that
   client reads. Older catalog versions never list it, also when it is `ACTIVE`.

## Published clients

[`released-catalog-clients.json`](released-catalog-clients.json) lists the
source commit and catalog route of each representative published client. The
release check decodes the live catalog with every one of them.

| Client | Catalog route | Added to the API contract |
| --- | --- | --- |
| Pre-releases of 1.0.0 | `catalog.json`, `catalog-v3.json`, `catalog-v4.json` | Update diagnostics, map result index, acquisition purpose, app funnel events, support reports, inventory metrics |
| 1.0.0 | `catalog-v4.json` | Nothing |
| 1.0.1 | `catalog-v4.json` | Native code namespace `terento_map_write`; `failureReason` on `DOWNLOAD_FAILED` |
| 1.1.0 | `catalog-v5.json` (OSMapaPL) | Native code namespace `terento_map_verify`; protection `affectedFolder` |
| 1.2.0 | `catalog-v5.json` | `writeFailureStep`, `ptpResponseCode` |
| 1.2.1, 1.2.2 | `catalog-v5.json` | Nothing |
| 1.3.0 | `catalog-v6.json` (OpenFietsMap) | Protection `inventoryRule` and `inventorySide`; funnel stage `RECONNECT_WAIT` |
| 1.3.1 | `catalog-v7.json` (Lucky Maps) | `conflictingApps` in the failure context |
| 1.4.0 | `catalog-v8.json` (T-MZ) | Funnel fields `conflictingApps`, `holderKind`, `usbProductId`, `usbInterfaceClass`, `catalogFailureReason` |

Rules that follow from these clients:

- The clients before 1.0.0-rc.1 decode strictly. The schema-3 installation
  policy keeps exactly its published keys, and every published catalog package
  stays valid. A breaking policy change needs a higher `schemaVersion`.
- Clients older than 1.0.0-beta.17 ignore `downloadBlockReason`.
- Map events of 1.0.0-beta.9 have no `releaseLabel`. The API accepts that shape
  and stores the release as unknown
  (`fixtures/map-event.valid-beta9-legacy.json`).
- Lucky Maps answers a full download with one redirect. Only 1.3.1 and later
  follow it, so `catalog-v7.json` is its oldest route.
- T-MZ requires a clear User-Agent, a visible credit with a link, and at most
  one check a day. Only 1.4.0 and later meet this, so `catalog-v8.json` is its
  oldest route. The client installs `gmapsupp.img` from the T-MZ ZIP and
  ignores its other files.
- Each catalog projection takes `updatedAt`, `Last-Modified` and ETag from its
  own providers only.

## Two diagnostic streams

| Stream | Producer | Delivery | Read by |
| --- | --- | --- | --- |
| Compatibility diagnostics | The operation: device and map context, one result per map | `InstallationEvidenceController` queue | `/compatibility/events`, model evidence, Needs attention |
| Map activity | `MapEngine` and the acquisition journal: provider, map and component phases | `MapStatisticsEventController` queue | `/map-events`, Maps, Dashboard |

- Both streams use the same random `operationId`. Match a map result by
  `operationId` and `mapResultIndex` plus package, region and component. Do not
  match by operation, provider, time or a nearby watch alone.
- Each stream has its own sharing choice, so one can exist without the other.
  Show a missing report as missing. Never create facts from the other stream.
- Keep one result per main map. Keep optional components, download, write,
  verification, cleanup, cancellation and disconnect results separate.
- `writeStarted` becomes true immediately before the device transfer. A failure
  before it is `NOT_STARTED`. An authorization refusal is not a failed install.
- Update reports use `operationKind=update` and `oldMapPreserved`. They are
  stored apart from installation evidence and installation counts.
- A GitHub issue or a review action changes the review state only. It never
  changes a recorded result.

## Queues and rejected events

- Reports are written to the durable local queue when the operation ends, before
  delivery starts. Sending is idempotent by event ID.
- A network failure, `408`, `425`, `429` or `5xx` keeps the queue order and stops
  the current attempt.
- Any other `4xx` parks that one event with its status, count, time and app
  build. Later events continue.
- A parked event is offered again by a different app build or after 24 hours, at
  most three times per build and ten times overall. It is dropped after 24
  months. Turning sharing off clears it.
- Local update reports are in `update-evidence.json`, installation reports in
  `installation-evidence.json`, so an older app cannot resend an update as an
  installation.
- One operation has at most 100 maps. The app limit and the API limit
  (`selectedMapCount`) must stay equal.

## Privacy

Paths, file names, serial numbers, physical identity, object handles, manifests,
journals and raw logs stay on the Mac. Nested diagnostic objects have a closed
shape and the API rejects unknown keys. See
[structured failure context](README.md#failure-context),
[funnel fields](APP_FUNNEL_CONTRACT.md) and
[support reports](SUPPORT_REPORT_CONTRACT.md).

Changing which files the app compares before and after a write changes the
meaning of the protection fields. Raise the comparator version and state its
scope in the change. The API accepts only the versions it knows, so deploy the API with
the new version first. The rules for the comparison and for map removal are in the
[app README](../app/TerentoCore/README.md).

## Checks before a release

1. Run `app/TerentoCore/Tests/run-app-installation-operation-diagnostics-tests.sh`.
   It creates real failure reports in Swift and sends them through the API
   intake, storage and Admin tests. Committed fixtures do not replace it.
2. Run the PostgreSQL migration and read-model tests, and the full app, native
   and release suites. A new Swift file must be in the Xcode target and in the
   test runner source lists.
3. Run the live catalog check for every route and every published client.
4. After an API deploy, check health and the affected Admin pages. A green deploy
   alone does not prove the workflow.
5. Never create a public issue or an artificial public installation to pass a
   check.
6. After an SDK or toolchain change, rebuild the bundled native libraries and
   start the final app from the ZIP and from the DMG. Signing and notarization
   do not prove that the app starts.

## Publication order

1. Merge and deploy the API change.
2. Pause unrelated merges to `main`, merge the app, and record the
   GitHub-verified merge commit.
3. Package, sign, notarize and check the artifacts from that commit.
4. Publish the tag and the GitHub Release.
5. Update the manifest, release notes and website with the real checksums, and
   add the client to `released-catalog-clients.json`.

Record for each release: tag, build, source commit, API commit, new fields and
codes, tests, and what was confirmed on a real device. See
[packaging](../Packaging/README.md) and [versioning](../VERSIONING.md).
