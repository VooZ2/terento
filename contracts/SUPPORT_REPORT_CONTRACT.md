# Terento support report contract

Schema version: 1

A support report is a problem report that a person chooses to send to Terento, without a
GitHub account. The GitHub issue option stays available.

## Consent and privacy

Each report needs its own "Send report" action. The sheet says what will be sent and shows
the exact content under "Show technical details". This consent is separate from automatic
sharing: a report can be sent when sharing is off, and sharing never sends a report.

A report has no serial number, Unit ID, account, username, local path, raw log, file or map
content. The server does not store the client IP address. The app cleans every text with
`DiagnosticReportSanitizer`. The server also rejects text with a local path (`/Users/`,
`file://`, `/private/`, `/Volumes/`, `\Users\`) or control characters, and any unknown key.

## What the app sends

- **Failed installation, update or removal:** a report with the matching category.
- **Maps on a connected device could not be read:** a `CONNECTION` report with the stage
  `Map scan`, the error code `MAP_SCAN_FAILED` and the read failure. It has no operation and
  no write facts. A catalog that did not load saves no report.
- **"Send Report…" in the Help menu:** the last saved report. Without one, the person picks
  a category. `OTHER` sends the macOS version and the description. `CONNECTION` also sends
  the last connection attempt of this launch: the error code `CONNECT_<outcome>`, the watch
  as read, and whether a Garmin is on USB and which known apps can hold it.

The Mac App Store build offers "Send report" only in the installation failure dialog, and
only while compatibility results are not shared. Its release label ends with `+appstore`.

## Request: `POST /support/reports`

JSON, at most 64 KiB, schema [`support-report.schema.json`](support-report.schema.json).

| Field | Rule |
| --- | --- |
| `schemaVersion` | integer `1` |
| `id` | canonical UUID; report identity and idempotency key |
| `createdAt` | RFC 3339 UTC timestamp (`Z` or `+00:00`) |
| `appBuild` | non-blank string, at most 80 characters |
| `releaseLabel` | strict SemVer; a label ending in `-local` marks a local test report |
| `category` | `INSTALL_FAILED`, `UPDATE_FAILED`, `REMOVE_FAILED`, `CONNECTION` or `OTHER` |
| `operationId` | optional UUID of the failed operation (the report's Installation ID) |
| `userMessage` | optional description, 1–2000 Unicode scalar values, at least one non-space character; newlines and tabs allowed |
| `report` | required structured report, below |

Optional fields can be left out or null.

### `report` keys

The keys follow the GitHub issue text of `InstallationIssueReport.swift`. Unknown values are
left out, never sent as `Unavailable`. "Text" has no control characters, no space at the
start or end, and no local path. Limits are Unicode scalar values.

| Key | Type and limit | GitHub report source |
| --- | --- | --- |
| `macOSVersion` | **required** text ≤ 120 | Operation · macOS |
| `title` | text ≤ 180 | issue title |
| `operation` | `INSTALLATION`, `UPDATE` or `REMOVAL` | Operation · Operation |
| `stage` | text ≤ 120 | stage label |
| `failureStages` | 1–8 texts ≤ 120 | Summary · Failure stage |
| `errorCategory` | text ≤ 80 | Summary · Error category |
| `errorCodes` | 1–8 codes `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$` | Summary · Error code |
| `message` | text ≤ 500 | Failure details · Detail |
| `device` | object, at least one of `model` ≤ 120, `variant` ≤ 120, `family` ≤ 120, `firmware` ≤ 40, `mtpModel` ≤ 120 | Device (model name strings only) |
| `maps` | 1–8 objects: `provider` (required) ≤ 80, `region` ≤ 200, `package` ≤ 200, `release` ≤ 80, `plannedBytes` integer 0…2^53−1 | Map packages |
| `writeStarted`, `objectCreated`, `cleanupAttempted`, `cleanupSucceeded` | boolean | Failure details |
| `transferProgressPercent` | integer 0…100 | Failure details · Transfer progress |
| `verification` | object: `originalFailure`, `cleanupFailure`, `transportClassification`, `failedComponent` (codes as above); `sourceBytes`, `remoteBytes`, `transferredBytes`, `elapsedMilliseconds`, `sampledBytes` (integer 0…2^53−1); `sampleCount`, `matchedSampleCount` (integer 0…2^31−1) | Verification details |
| `lifecycleFacts` | 1–16 texts ≤ 500 | Verification details (lifecycle lines) |
| `failureContext`, `originalFailureContext` | the closed failure-context object of `compatibility-event.schema.json` (same enums, counts and protection rules) | Structured / Original failure context |
| `finishingTrace` | 1–64 lines ≤ 300, each `FINISH_TRACE swift|native` followed by `key=value` tokens (lowercase keys, values limited to `A–Z a–z 0–9 _ . -`) including one `event=` token | Finishing diagnostics (already filtered by `FinishingTrace.safeLine`, `t`/`pid`/`child`/`trace` tokens removed; lines that do not match are omitted by the client) |

### Responses

| Status | Body | Meaning |
| --- | --- | --- |
| `201` | `{"reference":"TR-XXXXXX","status":"stored"}` | new report stored |
| `200` | `{"reference":"TR-XXXXXX","status":"duplicate"}` | replay of an existing `id`; the stored report is unchanged |
| `400` | `{"error":"<code>"}` | validation failure (for example `unknown_fields`, `unknown_report_fields`, `invalid_userMessage`, `invalid_report_message`) |
| `409` | `{"error":"reference_conflict"}` | another report already owns this reference; create a new `id` and send again |
| `413` | `{"error":"invalid_size"}` | body empty or larger than 64 KiB |
| `415` | `{"error":"invalid_content_type"}` | not `application/json` |
| `429` | `{"error":"rate_limited"}` | more than 10 reports per client per minute or 30 per 24 hours (client derived behind the trusted proxy) |
| `503` | `{"error":"support_reports_unavailable"}` | storage unavailable; keep the report locally and offer Try again |

The reference is `TR-` and the first six characters of the base32 SHA-256 of the lowercase
UUID. For example `6f1d2c3b-8a4e-4f60-9b7a-2c1d0e9f8a71` gives `TR-FYMEFT`. A retry with the
same `id` gives the same reference.

## Storage

Reports are stored in `support_report`, and Admin actions in `support_report_audit`. Both
are deleted 12 months after receipt, whatever the status. Reports of `-local` builds appear
only under Tools → Test data and are deleted with the other test data.

## Admin

Open reports are under Dashboard → Needs attention and on `/admin/support-reports`. An
administrator can mark a report handled, reopen it, link a GitHub issue and keep a note.
These actions are audited and never change the report. The presentation is in the
[Admin behavior contract](../backend/catalog-api/docs/admin-behavior-contract.md).

Reports are not statistics. They never enter a count, never prove a device identity and
never change write permission.
