# Terento statistics contract

Semantics version: 2

This document defines what Terento's numbers mean. One number has the same
population, period and deduplication everywhere it is shown. Labels and layout belong
to the [Admin behavior](../backend/catalog-api/docs/admin-behavior-contract.md).

The numbers are incomplete by design: sharing is optional, a report can get lost, and
old versions sent less. A missing report is not a failure.

## Populations

These populations are separate. Do not add them together or use one to explain
another, except where this document says so.

| Population | Unit | Source |
| --- | --- | --- |
| Installs | One main map on one device in one operation | Compatibility and map events |
| Updates | One map update that reached the write boundary | Map events |
| Downloads | One finished provider download | Map events |
| [First run](APP_FUNNEL_CONTRACT.md) | One app launch session | Funnel events |
| [Web installer](WEB_INSTALLER_STATISTICS_CONTRACT.md) | One map result or relay job | Web installer server |
| Web visits | Visitors, visits, views, clicks | Umami |
| Google Search | Clicks and impressions per Pacific Time day | Google Search Console |
| App Store | Impressions, page views, downloads per report day | Apple Analytics Reports |
| GitHub downloads | Increase of a release file counter | GitHub |
| [Support reports](SUPPORT_REPORT_CONTRACT.md) | Review work, never a statistic | App |

**App, App Store and Web.** App results come from two distributions. A release label
with the `appstore` build metadata (`1.1.0+appstore`) is App Store; every other label
is the direct download. `terento_is_app_store_release` decides it for all read models.
The two parts use the same rules, so App plus App Store is the app number. Web
installer results are counted separately and added only in the All view. They never
change evidence status, open problems or permission. The one exception is Identity
review, which also counts web installs without a model.

**Test data.** Results with a `-local` label, and rows that an administrator marked as
test data, are left out of every number.

## Installs

A result is one main map: `operationId` plus `mapResultIndex`. One operation can have
several maps. An old event without this identity uses its event ID. A missing index is
never guessed.

- **Success:** the main map and all required parts are verified.
- **Failure:** there is proof that writing or verification started. A write can fail
  with zero bytes, so the byte count is not the test.
- **Not started:** `writeStarted=false`. It is not an attempt. This covers download,
  validation, device check, free space, identity, permission and cancellation.
- **Old records:** a record without a write fact keeps its old meaning only when its
  schema version is 1 or 2, or when it has no version, build and release label.
- **Contours** and other optional files belong to their main map and are never another
  install. A separate catalog package, such as MapRando France contours, is its own
  main map.
- **Custom maps** count as installs. They get no guessed provider, region or country,
  and create no provider download.

`terento_fresh_result_classification` implements these rules for every read model.
`statistics_semantics.py` is the reference, and both run the same test cases.

An event for a device outside the scope (`active=false` or Maps = No in the catalog)
that did not write is `OUT_OF_SCOPE_PREWRITE`: kept, but in no number and no review
queue. If it did write, it is `OUT_OF_SCOPE_WRITE`, a security review case.

## Updates

Only `MAP_UPDATE_SUCCEEDED` and `MAP_UPDATE_FAILED` after the write boundary count. An
update never changes installs, their success rate, popularity or compatibility.
Diagnostic update reports (`operationKind=update`) are stored in
`map_update_diagnostic` and never add a result.

A model page shows a different number: the update reports assigned to that exact model.
Reports of one operation, provider and region count once, and only when they agree. The
two numbers can differ because the two streams are shared separately.

## Downloads

Only `DOWNLOAD_SUCCEEDED` and `DOWNLOAD_FAILED` count. Started, processing, cancelled
and interrupted downloads do not. A download is not an install.

- `acquisitionPurpose` is `install` or `update`. Without it the purpose is unknown.
  Totals include all three and show them separately.
- `failureReason` explains a failure. It does not change the count.
- From 1.2.2, `DOWNLOAD_CANCELLED` means that the person pressed Cancel. Before that it
  also covered stops made by the app.

## Formulas

```text
success rate = successful / (successful + failed)
```

The same formula is used for installs, updates and downloads, each with its own
population. When there is no finished result, the rate is `—`, not 0 %.

```text
diagnostic coverage = install attempts with a linked device report / all install attempts
model coverage      = active models with Maps = Yes and a verified install /
                      all active models with Maps = Yes
```

## Linking map and device reports

The app sends two independent streams: map events (provider, region, package) and
compatibility events (device model, write facts). The person can share either one.

- A link needs the same operation and an unambiguous match of provider, region and
  map. An operation ID alone is not enough when several maps are possible.
- Time, model or region alone never links two reports.
- A map event of a failed install counts only when its linked device report proves that
  writing started.
- A missing stream stays missing. No result is created from the other one.
- When both streams report one result, the earlier time is the time of the result.
- `INSTALL_SUCCEEDED` is sent when the main map is verified, even if contours failed.

Repeated delivery of the same event ID changes nothing. A real retry has a new
operation. Results with conflicting facts stay visible and are left out of rates.

## Periods and charts

Periods are `today` (from local midnight), `24h`, `7d`, `30d` and `all`. The request
sends the time zone; without one it is UTC.

- Buckets: hours for today and 24 hours, days for 7 days, weeks for 30 days. All time
  uses days up to 14 days, weeks up to 60 days, then months. All Dashboard charts use
  one grid.
- If a reported time is more than 10 minutes later than the time of receipt, the time
  of receipt is used.
- The installation chart has provider installs, custom installs, failed installs, and
  successful and failed updates. It never has downloads or not started results.
- Filters for provider, map, region and dates change all numbers. Filters for event
  type, outcome and page change only the event list.

## Popularity and countries

- **Popular maps** count successful installs of known catalog packages. Custom maps,
  contours, updates and downloads are not included.
- **Countries** count every successful install. The country comes from the package, or
  from the provider's region code. Installs without one country are in their own rows
  (`Several countries`, `Custom .img`, `Unknown country`), so the table adds up to
  Installs.
- **Last install**, **Last update**, **Last download** and **Last report** are four
  different dates.
- An event with a map ID that is not in the catalog yet keeps the ID and is matched
  when that exact package is published.

## GitHub and App Store downloads

GitHub gives a running total per file. Terento shows the increase between two checks,
which is not a list of single downloads.

| State | Meaning |
| --- | --- |
| `baseline` | First check, no increase |
| `verified` | Both checks have the same set of files |
| `legacy` | An older check without data about the files |
| `partial` | A bucket with some uncertain intervals |
| `gap` | The increase covers missing checks and is not spread over them |
| `discontinuity` | The counter went down or the files changed, so there is no increase |

An unchanged counter is a zero. A missing check is unknown. Release names come only
from GitHub's data.

Apple's numbers come one or two days late. Totals come from the Standard reports.
Campaign numbers come from the Detailed reports, where Apple leaves out small rows, so
they are lower and never added to the totals. Impressions include product page views,
as in App Store Connect. App updates are not downloads.

The Dashboard number "App downloads" is the only sum of the two sources: the GitHub
increase plus first downloads and repeated downloads from the App Store. It always
shows its parts.

## Web visits

These numbers keep the meaning of their source. Direct visitors are all visitors minus
the visitors of every referrer, at least 0. The Mac conversion is the share of Mac
visitors with a `download-click`. A click is not a download. Google's newest days are
preliminary and appear only in the chart.

## Open problems and review work

An open installation problem is one operation with an active `FAILED` report that
Terento can fix and that waits for a decision: it is not planned for an app version and
the operation has no linked GitHub issue. Dashboard, Installations and model pages use
the same definition.

These failures are not open problems, because the download, the device, its USB link or
the person's setup caused them:

- The download failed before writing.
- The device did not open its session or was not found before writing.
- The device was full before writing, or was disconnected.
- The send failed in the USB transport (`terento_map_write` -7 with `ptpResponseCode`
  0x02F9, 0x02FA or 0x02FF).
- The device could not return the map in the check after writing
  (`terento_map_verify` -9).

They stay in the history and in all counts. A report without these facts stays an open
problem.

Other review work has its own rows: failed updates, identity review, publication
review, linked GitHub issues, and a failed map event without a device report. One
operation is one installation task, and planning its fix or linking an issue moves it to
another row.

Planned fixes counts operations with at least one planned report and no failed report
that waits for a decision, and planned update reports. They are in no other row, and
they are not part of the pending review total.

Provider problems have three numbers: affected packages, broken sources and the last
health check. One broken source with two packages is two packages and one source.

Plan, Resolve, Reopen, Archive and closing a GitHub issue change only the review. They never
change a result.

## Zero, unknown and unavailable

`0` is a measured zero. `—` or `Unknown` is missing data. A failed query is unavailable
and never an empty zero. Partial data is marked. A number never falls back to another
unit.

## Data and privacy

Stored events are never changed. Classification happens when they are read. Statistics
never need Unit IDs, serial numbers, accounts, local paths, manifests, raw logs, map
files or permanent identifiers.
