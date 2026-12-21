# Terento app first-run funnel contract

Status: active (backend accepts and reads; the app producer ships separately)
Schema version: 1

This document owns the meaning of app first-run funnel telemetry. It makes
pre-install failures visible in Admin: a session that never reaches an install
leaves no install, update, download or compatibility evidence, so without this
population those failures are invisible.

## Consent and privacy

Funnel events are sent under the existing device-compatibility reporting
consent (the same opt-out that controls compatibility evidence). They carry no
serial number, Garmin Unit ID, account, local path, IP-derived field or
persistent user/device identifier. `sessionId` is a random UUID created per app
launch, kept in memory only and never persisted. The server stores only the
normalized columns below and does not retain the raw JSON body or the client
address.

## Request: `POST /app-funnel/events`

JSON (`Content-Type: application/json`), at most 4 KiB, schema
[`app-funnel-event.schema.json`](app-funnel-event.schema.json). Unknown fields
are rejected with `400`. The event `id` is idempotent: a new event returns `201`,
a replay `200` and stores no second row. Validation failures return `400`, an
oversized body `413`, a wrong content type `415`, and the per-client limit
(120 events per minute, client derived behind the trusted proxy) `429`.

| Field | Rule |
| --- | --- |
| `schemaVersion` | integer `1` |
| `id` | canonical UUID; event identity |
| `sessionId` | canonical UUID; random per app launch |
| `occurredAt` | RFC 3339 UTC timestamp (`Z` or `+00:00`), not before 2026-08-01T00:00:00Z |
| `appBuild` | non-blank string, at most 80 characters |
| `releaseLabel` | strict SemVer; a label ending in `-local` is stored as local test data |
| `stage` | `DEVICE_CONNECT`, `AUTHORIZATION`, `CATALOG`, `INSTALL_BLOCKED` or `RECONNECT_WAIT` |
| `outcome` | one of the stage's outcomes below |
| `baseModel` | optional normalized Garmin base model (for example `fenix 8`, `Forerunner 965`), at most 80 characters; only for `DEVICE_CONNECT=CONNECTED` and `AUTHORIZATION` |
| `droppedPackageCount` | optional integer ≥ 0; only for `CATALOG=REMOTE_PARTIAL` |
| `conflictingApps` | optional array of unique `garmin_express`, `garmin_express_service`, `openmtp`, `macdroid`, `android_file_transfer`, `image_capture` (empty = none running); only for `DEVICE_CONNECT=BUSY` |
| `holderKind` | optional `registry_owner`, `candidate_running`, `none` or `unknown`; only for `DEVICE_CONNECT=BUSY` |
| `usbProductId` | optional integer 0–65535; only for `DEVICE_CONNECT=NOT_MTP_MODE` |
| `usbInterfaceClass` | optional `mass_storage_08`, `still_image_06`, `vendor_ff`, `mixed` or `unknown`; only for `DEVICE_CONNECT=NOT_MTP_MODE` |
| `catalogFailureReason` | optional `unavailable`, `incompatible`, `offline`, `timeout`, `http_error` or `invalid_response`; only for `CATALOG=BUNDLED_FALLBACK` |

Optional fields may be omitted or `null`; both mean "not reported". A field
sent with any other stage/outcome pair, or with a value outside its set, is
rejected with `400`.

| Stage | Outcomes |
| --- | --- |
| `DEVICE_CONNECT` | `CONNECTED`, `TIMEOUT_NO_USB`, `TIMEOUT_USB_PRESENT`, `BUSY`, `MULTIPLE_DEVICES`, `NOT_MTP_MODE`, `DISCONNECTED`, `FAILED` |
| `AUTHORIZATION` | `APPROVED`, `PENDING`, `OUT_OF_SCOPE`, `UNKNOWN_MODEL`, `AMBIGUOUS`, `CATALOG_UNAVAILABLE`, `UPDATE_REQUIRED` |
| `CATALOG` | `REMOTE`, `REMOTE_PARTIAL`, `BUNDLED_FALLBACK`, `UPDATE_REQUIRED` |
| `INSTALL_BLOCKED` | `AUTHORIZATION`, `DEVICE_STORAGE`, `MAC_STORAGE`, `CATALOG_UNVERIFIED`, `LOCAL_CAPABILITY`, `OTHER` |
| `RECONNECT_WAIT` | `SHOWN`, `RESUMED`, `CANCELLED`, `TIMED_OUT`, `DIFFERENT_DEVICE` |

`RECONNECT_WAIT` (apps newer than 1.2.2; migration 096) describes the
"Reconnect your device" wait that replaces the failure dialog after a stop
before any write (a busy watch, a watch no longer visible, or an unplug):
`SHOWN` when the wait appears, then how it ended: `RESUMED` (the same watch
came back and the installation started again as a new operation),
`CANCELLED` (the person pressed Cancel), `TIMED_OUT` (5 minutes without the
same watch ready) or `DIFFERENT_DEVICE`. The first stop keeps its own
installation report; the wait never changes it, and a resumed installation is
counted by its own operation, not here.

### Measurement fields

Apps newer than 1.3.1 may add five measurement fields (migration 104) that say
more about three outcomes. Each is a closed set or a model-level USB code: no
app name, path, bundle identifier, serial number, Unit ID or other device
identifier, and no free text. Released clients through 1.3.1 send none of
them, and their events are accepted and counted as before.

With `DEVICE_CONNECT=BUSY` (the watch's file-transfer session could not be
opened):

- `conflictingApps` is the same closed list as in the
  [installation failure context](README.md#structured-installation-failure-context):
  the codes of the known apps that can hold a Garmin and were running on the
  Mac at that moment. An empty array means the app checked and none was
  running. A running app is a candidate, not proof that it held the watch.
- `holderKind` says what the app learned about who holds the watch:
  `registry_owner` (macOS reports that another process has the watch's USB
  interface open; only this fact is sent, never which process),
  `candidate_running` (no such report, but an app of the closed list was
  running), `none` (neither) or `unknown` (the app could not check).

With `DEVICE_CONNECT=NOT_MTP_MODE` (a Garmin is plugged in but does not offer
file transfer):

- `usbProductId` is the USB product ID of that Garmin device (USB vendor
  `0x091E`; the app sends the field for no other vendor). It names a hardware
  model or USB mode, like the `usbProductID` of installation reports, and is
  the same for every unit of that model.
- `usbInterfaceClass` is the kind of USB interfaces the device offered, read
  on the Mac without any request to the device: `mass_storage_08` (USB drive
  mode), `still_image_06`, `vendor_ff`, `mixed` (more than one kind) or
  `unknown` (not readable).

With `CATALOG=BUNDLED_FALLBACK` (the app used its built-in catalog copy):

- `catalogFailureReason` says why the current catalog was not used:
  `offline` (no network connection), `timeout` (no answer in time),
  `http_error` (the server answered with an error status),
  `invalid_response` (the answer was not a catalog document, for example a
  captive-portal page), `incompatible` (a catalog this app version cannot use)
  or `unavailable` (any other failure). No URL, status code or error text is
  sent.

The app sends at most one event per (stage, outcome, baseModel) per session,
through the same durable queue and parking rules as other telemetry.

## Storage and retention

Migration 070 adds `app_funnel_event` (`event_id` primary key, `session_id`,
`occurred_at`, `received_at`, `app_build`, `release_label`, `is_local_test`,
`stage`, `outcome`, `base_model`, `dropped_package_count`). Database checks repeat
the stage/outcome and field-placement rules. Rows are deleted 24 months after
receipt, like the other telemetry streams. Migration 096 widens the stage and outcome
checks for `RECONNECT_WAIT` without changing any stored row. Local test rows are retained until
that retention and are excluded from every read model; the admin local-test
purge does not yet include this table. Migration 104 adds the nullable columns
`conflicting_apps` (JSON array), `holder_kind`, `usb_product_id`,
`usb_interface_class` and `catalog_failure_reason`, each with a check that
repeats its closed set and its stage/outcome pair; rows without the fields
keep `NULL`.

## Read model: `GET /admin/app-funnel.json`

Admin authentication is required. `period` is `today`, `24h`, `7d` (default),
`30d` or `all`, with the windows defined in
[`STATISTICS_CONTRACT.md`](STATISTICS_CONTRACT.md); the optional `timeZone`
(IANA name; absent or unknown is UTC) sets where `today` starts and is echoed as
`timeZone`. Any other query parameter is `400`. The response reports, for the period,
the number of distinct non-local sessions with any funnel event
(`sessionCount`), the number of those sessions with no `DEVICE_CONNECT` outcome
`CONNECTED` event in the period (`neverConnectedSessionCount`), the distinct
session count for every stage/outcome pair (zero-filled), and the top ten base
models by distinct sessions with `AUTHORIZATION` outcome `PENDING`,
`UNKNOWN_MODEL` or `AMBIGUOUS`. A session that reports several outcomes counts
once in each, so outcome counts are not exclusive and their sum can exceed
`sessionCount`. Most non-`CONNECTED` `DEVICE_CONNECT` outcomes are signals seen
while the app keeps waiting (`TIMEOUT_NO_USB`, `NOT_MTP_MODE`, `BUSY`,
`MULTIPLE_DEVICES`), and `DISCONNECTED` follows a connection, so
`neverConnectedSessionCount` (not the sum of those outcomes) is the number of
sessions that did not connect. Period membership uses the event time, except that a time more
than 10 minutes after server receipt is treated as the receipt time (the same
rule as map statistics).

The read model also reports, for the same population:

- `journey`: `sessionCount`, `connectedSessionCount` (sessions with
  `DEVICE_CONNECT` `CONNECTED`) and `approvedSessionCount` (sessions with both
  `CONNECTED` and `AUTHORIZATION` `APPROVED` in the period).
- `neverConnected`: `sessionCount` (equal to `neverConnectedSessionCount`),
  `withoutConnectionSignalCount` (never-connected sessions with no
  `DEVICE_CONNECT` event at all) and `outcomes`, the distinct-session count of
  each `DEVICE_CONNECT` outcome among the never-connected sessions only,
  non-zero, largest first. These rows are not exclusive either.
- `previous`: the same `sessionCount`, `connectedSessionCount`,
  `neverConnectedSessionCount` and `approvedSessionCount` for the window just
  before the period (`today` compares with yesterday from midnight up to the
  same time; the rolling periods with the equally long window ending at
  `since`), with its `since`/`until`; `null` for `all`.
- `versions`: the period's sessions split by app version, newest version first
  (SemVer precedence). The version is the session's `releaseLabel` without
  build metadata, so `1.3.1` and `1.3.1+appstore` are one version; the app
  creates a session per launch, so a session has one version (the lowest label
  in text order if it ever carried two). Each entry has `version`,
  `sessionCount`, `connectedSessionCount`, `approvedSessionCount` and
  `neverConnected` (`sessionCount`, `withoutConnectionSignalCount`,
  `outcomes`), each defined as the period value of the same name and counted
  over that version's sessions only. Every period session is in exactly one
  entry, so the entries add up to the period totals. The split reads the stored
  `releaseLabel`; it adds no collected field.
- `bucket` and `trend`: one entry per `hour` (`today`, `24h`), `day` (`7d`),
  `week` (`30d`) or `month` (`all`) in `timeZone`, with `sessionCount`,
  `connectedSessionCount` and `neverConnectedSessionCount`; a session counts
  once, in the bucket of its first event in the period. Empty buckets inside
  the period are filled with zeros for display; they are not telemetry.
- `catalogStatus` on each `modelsNeedingReview` entry: what the current
  installation policy says about that exact normalized base model
  (`NOT_IN_CATALOG`, `MAPS_UNKNOWN`, `MIXED`, `NO_MAPS`, `WITHDRAWN`,
  `APPROVED_NOW`, or `UNAVAILABLE` when the policy could not be read). It is a
  diagnostic explanation for Admin and never grants or revokes write
  authorization.

- `measurements`: one entry per measurement field, in the order of the field
  table above, each with `field`, its `stage` and `outcome`,
  `outcomeSessionCount` (the period's distinct sessions with that outcome),
  `reportedSessionCount` (those of them that reported the field) and `values`
  (`value` and `sessionCount`, the distinct sessions that reported that value;
  non-zero, largest first, at most 20). `conflictingApps` counts a session
  once under each app it reported and adds `emptySessionCount`, the sessions
  that reported an empty list. Sessions of apps that do not send a field are
  in `outcomeSessionCount` only, so a share of `reportedSessionCount`
  describes the reporting sessions, not all sessions with that outcome. The
  entries never change `sessionCount` or any other count above.

## Population boundary

Funnel sessions are a separate population. They are never mixed into fresh
install, update, download, acquisition, compatibility, model-evidence, public
compatibility or Needs attention counts, and they never grant or revoke native
write authorization. A funnel `AUTHORIZATION` outcome describes what the app
decided for that session; it is not identity evidence for a device model.
