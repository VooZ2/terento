# Terento app first-run contract

Schema version: 1

First-run events show where a session stopped before an installation. Such a session
leaves no installation, update, download or compatibility record. The general rules are in
the [statistics contract](STATISTICS_CONTRACT.md).

## Consent and privacy

Events follow the device compatibility sharing choice. They have no serial number, Unit ID,
account, local path, IP address or permanent identifier. `sessionId` is a random UUID per
app launch. It stays in memory and is never saved on the Mac. The server stores only the
fields below, not the JSON body or the client address.

## Request: `POST /app-funnel/events`

JSON, at most 4 KiB, schema [`app-funnel-event.schema.json`](app-funnel-event.schema.json).
A new event gives `201` and a repeated `id` gives `200`. An invalid event or an unknown
field gives `400`, a large body `413`, a wrong content type `415`, more than 120 events a
minute from one client `429`.

| Field | Rule |
| --- | --- |
| `schemaVersion` | integer `1` |
| `id` | canonical UUID; event identity |
| `sessionId` | canonical UUID; random per app launch |
| `occurredAt` | RFC 3339 UTC timestamp (`Z` or `+00:00`) |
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

Optional fields can be left out or null. A field with another stage or outcome, or a value
outside its set, gives `400`.

| Stage | Outcomes |
| --- | --- |
| `DEVICE_CONNECT` | `CONNECTED`, `TIMEOUT_NO_USB`, `TIMEOUT_USB_PRESENT`, `BUSY`, `MULTIPLE_DEVICES`, `NOT_MTP_MODE`, `DISCONNECTED`, `FAILED` |
| `AUTHORIZATION` | `APPROVED`, `PENDING`, `OUT_OF_SCOPE`, `UNKNOWN_MODEL`, `AMBIGUOUS`, `CATALOG_UNAVAILABLE`, `UPDATE_REQUIRED` |
| `CATALOG` | `REMOTE`, `REMOTE_PARTIAL`, `BUNDLED_FALLBACK`, `UPDATE_REQUIRED` |
| `INSTALL_BLOCKED` | `AUTHORIZATION`, `DEVICE_STORAGE`, `MAC_STORAGE`, `CATALOG_UNVERIFIED`, `LOCAL_CAPABILITY`, `OTHER` |
| `RECONNECT_WAIT` | `SHOWN`, `RESUMED`, `CANCELLED`, `TIMED_OUT`, `DIFFERENT_DEVICE` |

The app sends at most one event per session for each stage, outcome and base model.

`RECONNECT_WAIT` describes the "Reconnect your device" wait after a stop before any write:

- `SHOWN`: the wait appeared.
- `RESUMED`: the same watch came back, and the installation started as a new operation.
- `CANCELLED`: the person pressed Cancel.
- `TIMED_OUT`: the same watch was not ready within 5 minutes.
- `DIFFERENT_DEVICE`: another device was connected.

## Measurement fields

Each field is a closed list or a model-level USB code. Apps through 1.3.1 do not send them.

- `conflictingApps`: known apps that can hold a Garmin and were running. An empty list
  means that none was running. A running app is a candidate, not proof.
- `holderKind`: `registry_owner` means macOS reports that another process holds the USB
  interface. `candidate_running` means there is no such report, but a listed app runs.
  `none` means neither, and `unknown` means the app could not check.
- `usbProductId`: the USB product ID of a Garmin (vendor `0x091E`) that does not offer file
  transfer. It is the same for every unit of a model.
- `usbInterfaceClass`: the USB interfaces of that device: `mass_storage_08` (USB drive),
  `still_image_06`, `vendor_ff`, `mixed` or `unknown`. The Mac reads this without a request
  to the device.
- `catalogFailureReason`: why the app used its built-in catalog: `offline`, `timeout`,
  `http_error`, `invalid_response` (not a catalog, for example a hotel login page),
  `incompatible` or `unavailable`. No URL, status code or error text is sent.

## Storage

The table is `app_funnel_event`. Its checks repeat the rules above. Rows are deleted 24
months after receipt. Events of `-local` builds are stored and never counted.

## Read model: `GET /admin/app-funnel.json`

It needs an Admin session. `period` is `today`, `24h`, `7d` (default), `30d` or `all`.
`timeZone` is an IANA name, by default UTC. Another parameter gives `400`. An event time
more than 10 minutes after receipt is read as the receipt time.

Every count is distinct sessions. One session can report several outcomes, so the outcomes
can add up to more than `sessionCount`. Many connection outcomes are signals while the app
still waits. The number of sessions that never connected is therefore
`neverConnectedSessionCount`, not the sum of these outcomes.

| Field | Meaning |
| --- | --- |
| `sessionCount` | Sessions with any event |
| `neverConnectedSessionCount` | Sessions without `DEVICE_CONNECT` `CONNECTED` |
| `journey` | All sessions, connected sessions, and sessions that connected and were `APPROVED` |
| `neverConnected` | Never-connected sessions by connection outcome, and `withoutConnectionSignalCount` for those with no connection event |
| `previous` | The same counts for the period before; `today` compares with yesterday up to the same time; null for `all` |
| `versions` | The same counts per app version, newest first, without build metadata. Each session is in one version |
| `bucket`, `trend` | Counts per hour, day, week or month. A session is in the bucket of its first event |
| `modelsNeedingReview` | The ten models with most sessions in `PENDING`, `UNKNOWN_MODEL` or `AMBIGUOUS`, with `catalogStatus`: what the current policy says about that exact model |
| `measurements` | Per measurement field: sessions with the outcome, sessions that reported the field, and the reported values. `emptySessionCount` counts empty `conflictingApps` lists |

A share of a measured value is a share of the sessions that reported the field.
`catalogStatus` is only an explanation and never changes write permission.

## Separate population

First-run sessions are never added to installations, updates, downloads, compatibility or
open problems. An `AUTHORIZATION` outcome says what the app decided in that session. It is
not evidence for a model and never changes write permission.
