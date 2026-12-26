# Terento web installer statistics contract

Schema version: 1

This document defines what the web installer reports: what the page did in a visit, and
what the installer server did when it delivered a map. The general rules are in the
[statistics contract](STATISTICS_CONTRACT.md).

## What counts

- **Map result.** Every `MAP_RESULT` attempt counts, as in the app. `SUCCEEDED` is a
  success. `FAILED` counts only when `writeStarted` is `true`. A cancelled map, a failure
  before writing and a connection problem never count. The view
  `web_installer_map_result` is this definition.
- **Download.** A relay job that is `DELIVERED` is a successful download. `FAILED`,
  `REFUSED` and `INTERRUPTED` are failed downloads. Other outcomes do not count.
- **Test records** (`isTest: true`) are stored and never counted.

Counted web results are added to app results on Dashboard, Installations, Maps, the model
pages and the public compatibility pages, always with the Web part shown. These stay
app-only: evidence status, open problems, missing reports and the first-run numbers. Web
results never give or remove write permission. A model with web results only can be
published after a review.

## Which model

The API decides the model of a `CONNECT` or `MAP_RESULT` when it arrives, and again in
every scheduler cycle while it is open or was decided automatically.

| `identity_resolution` | Meaning |
| --- | --- |
| `EXACT`, `SINGLE_MATCH` | The [identification rules](../backend/catalog-api/README.md#model-identification) of app reports give one model |
| `USB_LEARNED` | The USB code belongs to exactly one model, and the reported name also names it |
| `MANUAL` | An administrator decided it. The scheduler never changes it |
| `UNRESOLVED` | No single model. It counts in the totals and waits in Identity review |

The models of a USB code are its links that are not rejected, plus the models of confirmed
app reports with that code. A code alone never decides, and a manual decision does not
teach a code.

## Installer version

The web installer has its own version numbers, separate from the app: `1.1`, `1.2`, and
`1.1.1` for an urgent fix. Every release gets a new number. `installerVersion` is optional
in both records:

- **Page event:** the version of the open page. A page that was opened before a release
  keeps reporting its own version. The server never fills it in or changes it.
- **Relay job:** the version of the server that started the job, also when a later version
  sends it after a restart.

A record without it has an unknown version. The rule is two or three numbers from 0 to 999
with dots and no leading zeros; anything else gives `400`. The version is the same for
every visitor and never changes a count, a model or a permission.

The [server-first rule](APP_API_RELEASE_CONTRACT.md#server-first) covers the web installer
too. Deploy the API that accepts a field before the installer that sends it. To go back,
roll back the installer first and the API after it. An API that refuses the field loses
every record of that installer, and the installer's log shows `HTTP 400`.

## Privacy

Events have no serial number, Unit ID, account, IP address, file name, local path, list of
maps, raw error text or permanent identifier. `sessionId` is a random UUID per page load
and stays in the memory of the page. The server stores only the columns below. Rows are
deleted 24 months after receipt.

## Transport

The page sends events to its own server (`./api/events` on `https://terento.app/install/`).
That server applies a limit per computer and forwards events and finished relay jobs to:

- `POST https://api.terento.app/internal/web-installer/events`
- `POST https://api.terento.app/internal/web-installer/relay-jobs`

Both need `Authorization: Bearer <WEB_INSTALLER_INGEST_SECRET>`, JSON and at most 4 KiB.
Unknown fields give `400`, a wrong secret `401`, more than 1200 requests a minute `429`. A
new record gives `201` and a repeated `id` gives `200`. A lost record is not sent again.

Optional fields can be left out or null.

## Page events: `/internal/web-installer/events`

| Field | Rule |
| --- | --- |
| `schemaVersion` | integer `1` |
| `id` | canonical UUID; event identity |
| `sessionId` | canonical UUID; random per page load |
| `occurredAt` | RFC 3339 UTC time the installer server received the event; a time more than 10 minutes after API receipt uses the receipt time |
| `isTest` | optional boolean |
| `stage` | `GATE`, `CONNECT`, `MAP_RESULT`, `REMOVE` or `RECOVERY` |
| `outcome` | one of the stage's outcomes below |
| `osFamily` | optional, every stage: `macOS`, `Windows`, `Linux`, `ChromeOS`, `Android`, `iOS`, `Other` |
| `osMajor` | optional integer 0–99, every stage |
| `browserFamily` | optional, every stage: `Chrome`, `Edge`, `Opera`, `Brave`, `Chromium` (a Chromium browser with no other brand), `Firefox`, `Safari`, `Other` |
| `browserMajor` | optional integer 1–999, every stage |
| `installerVersion` | optional, every stage: the version of the page, `1.1` or `1.1.1` |
| `model` | optional watch model text as the watch reports it, lower case, `[a-z0-9 .+\-–/()]`, 1–80; not on `GATE` |
| `firmware` | optional `\d{1,5}(\.\d{1,3})?`; not on `GATE` |
| `usbVendorId`, `usbProductId` | optional integers 0–65535, both or neither; the watch's USB model code (the same for every watch of one model); `CONNECT` and `MAP_RESULT` only |
| `baseModel` | optional, same rule as `model`; `CONNECT` only |
| `operation` | `install` or `update`; `MAP_RESULT` only (required there) |
| `provider` | `[a-z0-9-]{1,40}`; `MAP_RESULT` and `REMOVE` |
| `packageId` | catalog package ID `[A-Za-z0-9._-]{1,120}`; `MAP_RESULT` only |
| `sizeBucket` | `<100MB`, `100-500MB`, `500MB-1GB`, `1-2GB`, `2-4GB`, `>4GB`; `MAP_RESULT` only |
| `failureStage` | `PREPARE`, `DOWNLOAD`, `WRITE`, `VERIFY`; failed or cancelled `MAP_RESULT` only |
| `reason` | reason code below; failed or cancelled `MAP_RESULT`, failed `REMOVE` |
| `writeStarted` | boolean; `MAP_RESULT` only |
| `writeS`, `verifyS` | integer seconds 0–86400; `MAP_RESULT` only |
| `errorName` | optional diagnostic, any failure: `AbortError`, `DataError`, `InvalidAccessError`, `InvalidStateError`, `NetworkError`, `NotAllowedError`, `NotFoundError`, `NotReadableError`, `NotSupportedError`, `OperationError`, `QuotaExceededError`, `SecurityError`, `TimeoutError`, `TypeError`, `RangeError`, `UnknownError`, `Error`, `Other` |
| `httpStatus` | optional integer 100–599: the installer server's HTTP status when a download step failed |
| `mtpResponse` | optional integer 8192–43263 (`0x2000`–`0xA8FF`): the MTP response code when the watch refused an operation |

| Stage | Outcomes |
| --- | --- |
| `GATE` | `PASSED`, `PASSED_TESTING_PLATFORM`, `BLOCKED_BROWSER`, `BLOCKED_MOBILE`, `BLOCKED_PLATFORM` |
| `CONNECT` | `CONNECTED`, `NO_WATCH_CHOSEN`, `CHOOSER_TIMEOUT`, `STARTUP_ENTRY`, `MODEL_NOT_ENABLED`, `POLICY_UNAVAILABLE`, `OTHER_TAB`, `TIMEOUT`, `CONNECTION_LOST`, `OPEN_ACCESS_DENIED`, `INTERFACE_CLAIM_FAILED`, `USB_TRANSFER_FAILED`, `WATCH_REFUSED`, `UNEXPECTED_RESPONSE`, `FAILED` |
| `MAP_RESULT` | `SUCCEEDED`, `FAILED`, `CANCELLED` |
| `REMOVE` | `SUCCEEDED`, `FAILED` |
| `RECOVERY` | `FINISHED`, `STILL_BLOCKED` |

`PASSED_TESTING_PLATFORM`: a desktop Chromium browser with WebUSB passed the
gate on a system or browser not yet hardware-verified (Windows, Linux, or any
brand other than Google Chrome, such as Edge, Opera or Brave).
`BLOCKED_BROWSER`: the browser has no WebUSB (Firefox, Safari).

`OPEN_ACCESS_DENIED` and `INTERFACE_CLAIM_FAILED`: the system refused the browser's
USB open or interface claim before any MTP session existed (an unsupported
Windows driver, missing Linux USB permission, possibly another app). `CONNECTION_LOST` is only for a
connection that was made and then ended or became uncertain.

A setup failure before that names its cause: `STARTUP_ENTRY` (the watch's
startup USB entry was chosen, among them USB code `091e:0003`, "GPS (various
models)"), `TIMEOUT` (a USB step got no answer in time), `USB_TRANSFER_FAILED`
(the browser's USB transfer failed or ended short), `WATCH_REFUSED` (the watch
answered with an MTP error code, sent as `mtpResponse`), `UNEXPECTED_RESPONSE`
(an answer that is not the expected MTP, or a watch that does not report as a
Garmin with the needed operations), `POLICY_UNAVAILABLE` (the list of supported
watches could not be loaded, its timeout too). `FAILED` is left for anything
else.

Page reason codes: `CANCELLED`, `WATCH_FULL`, `CHECK_MISMATCH`,
`CONNECTION_LOST`, `CATALOG_CHANGED`, `COMPUTER_FULL`, `EARLIER_CHANGE`,
`SERVER_BUSY`, `PREPARE_FAILED`, `BAD_FILE`, `DOWNLOAD_STOPPED`,
`DOWNLOAD_BLOCKED` (neither the direct download host nor the Cloudflare-proxied
lab host could be reached from the visitor's network), `OTHER`.

The page sends one `GATE` per load, one `CONNECT` per connection attempt, one
`MAP_RESULT` per map when it ends, one `REMOVE` per removal and one `RECOVERY`
per recovery check.

## Relay jobs: `/internal/web-installer/relay-jobs`

Sent once, when the job ends (a job that a restart cut short is sent as
`INTERRUPTED` when the server starts again).

| Field | Rule |
| --- | --- |
| `schemaVersion` | integer `1` |
| `id` | the server's job reference, `[0-9a-f]{16,32}`; never the browser's job key |
| `isTest` | optional boolean |
| `installerVersion` | optional: the version of the server that started the job, `1.1` or `1.1.1` |
| `requestedAt`, `finishedAt` | RFC 3339 UTC; `requestedAt` ≤ `finishedAt` ≤ API time + 10 minutes |
| `readyAt` | optional RFC 3339 UTC, when the map copy was ready for the browser; between `requestedAt` and `finishedAt` |
| `provider` | `[a-z0-9-]{1,40}` |
| `packageId` | `[A-Za-z0-9._-]{1,120}` |
| `region` | optional text, 1–120, no control characters |
| `release` | optional text, 1–40, no control characters |
| `sizeBytes` | optional integer ≥ 0, size of the prepared map |
| `servedBytes` | integer ≥ 0, bytes that reached the browser |
| `outcome` | `DELIVERED`, `NOT_DOWNLOADED`, `FAILED`, `CANCELLED`, `EXPIRED`, `REFUSED`, `INTERRUPTED` |
| `reason` | server reason code below; required for `FAILED`, `REFUSED`, `INTERRUPTED`, not allowed otherwise |
| `providerHttpStatus` | optional integer 100–599, only with `PROVIDER_HTTP_ERROR` |
| `servedVia` | optional: `direct` (from `dl.terento.app:8443`), `proxied` (through the Cloudflare-proxied lab host, used when the visitor's network blocks the direct port) or `mixed` (both, e.g. a resumed download) |

`DELIVERED`: the browser downloaded every byte. `NOT_DOWNLOADED`: the copy was
ready but the browser let it go before it had every byte. `EXPIRED`: the copy
was never collected. `CANCELLED`: the browser cancelled before the copy was
ready.

Server reason codes and the installer server messages they replace:

| Code | Meaning |
| --- | --- |
| `NOT_REVIEWED` | provider is not enabled for relaying (redistribution review) |
| `SERVER_BUSY` | queue full or server busy |
| `COMPUTER_LIMIT` | this computer already has the maximum maps in preparation |
| `POLICY_WITHHELD` | catalog policy withholds the map (region or provider rule) |
| `NO_ARTIFACT` | unknown package, no validated main file, or unsupported size |
| `SOURCE_NOT_ALLOWED` | provider URL outside the official HTTPS allowlist or not public |
| `PROVIDER_HTTP_ERROR` | provider answered with an HTTP error (`providerHttpStatus`) |
| `PROVIDER_UNREACHABLE` | provider timed out or could not be reached |
| `PROVIDER_CHANGED` | provider file size or checksum differs from the catalog |
| `BAD_ARCHIVE` | archive or IMG failed the safety checks (entries, paths, one exact-size IMG, header) |
| `SIZE_LIMIT` | download, metadata or unpacked size above the limit |
| `DISK_FULL` | no room on the server within its budget |
| `SERVICE_RESTARTED` | the server restarted during the job |
| `OTHER` | anything else |

## Admin numbers

Periods use `occurredAt` for events and `requestedAt` for relay jobs.

- **Visits**: sessions with a `GATE` event. This is page loads, not people.
- **Maps installed**, **Maps updated**, **Failed after write start** and the median times
  use counted results.
- **Problems** lists every failed attempt, counted or not, by step and code. A group shows
  its number of sessions, so the retries of one person are not read as many people.
  The installer version never splits a group. The group lists every version it was seen
  in, newest first, and `—` for records without one.
- **Watch models** and **Systems and browsers** group by the reported text and by
  `osFamily` or `browserFamily`.
- **Server**: requests without `REFUSED`; failed jobs; preparation time
  (`readyAt` − `requestedAt`); sending time (`finishedAt` − `readyAt`); data sent; and jobs
  sent through Cloudflare (`servedVia` `proxied` or `mixed`).
- The CSV export has one row per event and job of the period, without test records. An
  unknown value is empty. `Installer version` is written as `v1.10`, so a spreadsheet does
  not read it as a number. Text that starts with `=`, `+`, `-` or `@` gets a `'` in front.
