# App–API compatibility and release contract

## Stable release 1.4.0 build 52 — published

Published on 2026-12-23 from GitHub-verified source
`d917476ae0bd8660955f9cd82e2a631c14b89491` (main after PR #867), tag
`v1.4.0-build52`, on the `stable` update channel. It is the first client that
requests `catalog-v8.json`; that route was live before publication with T-MZ
still `PAUSED`. It is also the first client that may send the app funnel
measurement fields. The tag is listed in
`contracts/released-catalog-clients.json` with `catalog-v8.json`.

DMG: 9,453,229 bytes, SHA-256
`f7c58f5c0efd531906325ee832575cdf2cc868876541ac29e66ec546d9ab8158`.
ZIP: 8,612,877 bytes, SHA-256
`48b474dfbd80cd1ff598d78c3f3ce08a01b26ff091f7551087b94884baf03d76`.
Public GitHub asset digests match independently downloaded files.

## Stable release 1.3.1 build 51 — published

Published on 2026-12-07 from GitHub-verified source
`b6d9656ea02e27c4ec616b84a1538a4c9accd03d` (main after PR #798), tag
`v1.3.1-build51`, on the `stable` update channel. It is the first client that
requests `catalog-v7.json`; that route was live before publication with Lucky
Maps still `PAUSED`. The tag is listed in
`contracts/released-catalog-clients.json` with `catalog-v7.json`.

DMG: 8,774,207 bytes, SHA-256
`3b8c64391418dad8103ec3885caf85a3c4eb91d8bd03e6d80efdd5dd51433a1b`.
ZIP: 7,878,656 bytes, SHA-256
`2acf6aec7b3c21180831af0df99207e3cc913f0622f3bb593cfbaaa057d9631c`.
Public GitHub asset digests match independently downloaded files.

## Stable release 1.3.0 build 50 — published

Published on 2026-11-22 from GitHub-verified source
`9ab9f22f9ce7c3f65c6edcc8313e28ad98c85f94` (main after PR #782), tag
`v1.3.0-build50`, on the `stable` update channel. It is the first client that
requests `catalog-v6.json`; that route was live before publication with
OpenFietsMap `ACTIVE` and Lucky Maps left out (`PAUSED`, never activated). The
tag is listed in `contracts/released-catalog-clients.json` with
`catalog-v6.json`.

DMG: 8,682,127 bytes, SHA-256
`d2f4bc23d8a2c871e439efb5df709ccf00ec413720caee84605f3d759cfb20cb`.
ZIP: 7,823,941 bytes, SHA-256
`bf2ca19cb0e02de561b597b7e1d08ec9e0ae413b3ad0d9fb586ebf3c37fdcfb2`.
Public GitHub asset digests match independently downloaded files.

## 1.4.0 server-first acceptance (T-MZ in catalog-v8)

The API serves `catalog-v8.json`, the closed projection of v7 plus T-MZ
(`tmz`, migration 103), before any build requests it. T-MZ is registered
`PAUSED` and has never been `ACTIVE`, so live v8 lists the same providers as v7
until it is activated; v3 to v7 never list `tmz`, even when it is `ACTIVE`.
The author's conditions (a clear User-Agent on downloads, the credit "T-MZ"
with a link to https://tmz.skr.jp/data/gmap.html, at most one check a day)
are met only by the 1.4.0 app, so v8 is its only route. The live-catalog gate
covers v8, and the 1.4.0 tag is listed in
`contracts/released-catalog-clients.json` with `catalog-v8.json`. A T-MZ ZIP also holds `gmapsupp_search.img` and
`osmmap_license.txt`; the client installs only `gmapsupp.img` (the artifact's
`installPayloadPath`). Rollback: an API without the v8 route answers 1.4.0
with 404 (cached or bundled catalog, no downloads); never roll the API back
below v8 once 1.4.0 is published. Activating T-MZ is an Admin change after
1.4.0 is published and the hardware test passes.

## 1.4.0 server-first acceptance (app funnel measurement fields)

Deployed on 2026-12-21 (main `d5556cf`), before any client that sends the
fields is published; the 1.4.0 app is the first client that may. Migration 104
adds five nullable columns to `app_funnel_event`, and `POST /app-funnel/events`
accepts the optional fields `conflictingApps` and `holderKind` (only with
`DEVICE_CONNECT=BUSY`), `usbProductId` and `usbInterfaceClass` (only with
`DEVICE_CONNECT=NOT_MTP_MODE`) and `catalogFailureReason` (only with
`CATALOG=BUNDLED_FALLBACK`); values and meaning are in the
[funnel contract](APP_FUNNEL_CONTRACT.md#measurement-fields). The schema
version stays 1 and no route changes.

Released clients through 1.3.1 send none of the fields; their events are
stored and counted exactly as before. The API before this change rejects an
event that carries any of them with `400` (unknown field), and such an event
is parked on the Mac under "Rejected telemetry parking", so it can be lost if
this API is not deployed first. A rollback to the previous API revision is
safe for the database (it never reads or writes the new columns) but rejects
these events again, so after a client that sends them is published, keep
accepting the fields.

## 1.3.1 server-first acceptance (Lucky Maps in catalog-v7)

Deployed on 2026-12-05 (PR #797, main `c2ec402`) and live before 1.3.1 is
published: `catalog-v7.json` is served and `catalog-v6.json` does not list
`luckymaps`; Lucky Maps is still `PAUSED`, so v7 lists the same providers as
v6 until it is activated. The 1.3.1 app requests `/maps/catalog-v7.json`, the closed
projection of catalog-v6 plus Lucky Maps (`luckymaps`). Lucky Maps answers a
full download with one 302 to the same file name in another folder on
luckymaps.ch; 1.3.0 refuses it, 1.3.1 follows exactly that one redirect. So
from this API on, v6 never lists `luckymaps`, even when it is `ACTIVE` (owner
decision 2026-12-05), and v7 is its only route. Deploy and verify this API
before any build that requests catalog-v7; the release live-catalog gate
(updated with the 1.3.1 app change) fails until v7 is served and rejects
`luckymaps` in v6. The same API reads the author's Terento index
(`/terento/v1/maps.json`), requires its size and SHA-256, and lets the preview
worker follow the one redirect. No migration. Rollback: an API without the v7
route answers 1.3.1 with 404, so 1.3.1 falls back to its cached or bundled
catalog and cannot download until the route is back; never roll the API back
below v7 once 1.3.1 is published. Activating Lucky Maps stays an Admin change
after 1.3.1 is published and the hardware test passes. The 1.3.1 tag is listed
in `contracts/released-catalog-clients.json` with `catalog-v7.json`.

The same API accepts the optional failure-context field `conflictingApps`
([shared contract](README.md#structured-installation-failure-context)): with
`terento_snapshot` -5 only, the closed codes of the known apps that can hold a
Garmin which were running when the watch's session could not be opened (`[]` =
none). 1.3.1 sends it in installation diagnostics and
support reports, and Admin technical details and the GitHub issue body show
it. Released clients through 1.3.0 never send it, so a -5 cannot say whether
Garmin Express was running. An API without it rejects such a report with
`400` (parked on the Mac within the "Rejected telemetry parking" limits), so
this API must be deployed before 1.3.1 is published (deployed with PR #797 on
2026-12-05). The same API batch, with
no client change: a model with counted web installer successes and no app
install can be published to public Compatibility (owner decision 2026-12-05,
migration 102; `compatibilityIdentity` null in `models.json`, which the Mac
app does not read and the site replaces with the model name), a model that cannot be published reads `Not shown · no
successful installs`, and hour buckets of App downloads name the App Store
series `App Store (daily only)`.

## 1.3.0 server-first acceptance (Lucky Maps)

Superseded for Lucky Maps by the 1.3.1 section above: v6 no longer lists it.
Not deployed yet. The 1.3.0 app requests `/maps/catalog-v6.json`, the closed
projection of catalog-v5 plus Lucky Maps (`luckymaps`, migration 097). Deploy
and verify this API before any build that requests catalog-v6; the release
live-catalog gate (`Packaging/validate-live-map-catalog.sh`) fails until the
route serves only providers the 1.3.0 client knows. Released clients through
1.2.x keep `catalog-v5.json` and never see Lucky Maps. The provider is
inserted `PAUSED` and, because it has never been `ACTIVE`, is left out of
v6 entirely (a Debug build sees it with `?preview=luckymaps`), so 1.3.0 shows
users nothing of it. Activating it is a separate owner decision made in Admin;
it needs no app update. When 1.3.0 is
published, add its tag to `contracts/released-catalog-clients.json` with
`catalog-v6.json`.

OpenFietsMap (`openfietsmap`, migration 098) joins the same catalog-v6
projection, also inserted `PAUSED`: 15 GPS packages from the author's server,
each proof binding the ZIP payload path, CRC-32, IMG title, build day and
Garmin family ID. It has never been `ACTIVE`, so it is likewise left out of
v6 (a Debug build sees it with `?preview=openfietsmap`) and activation is an
Admin change with no app update. The live-catalog gate allows `openfietsmap`
in v6 only.

## 1.3.0 server-first acceptance (installation reports)

Not deployed yet. Deploy and verify this API before any client that sends it
is published; the 1.3.0 app is the first client that does. It adds:

- the optional protection fields `inventoryRule` and `inventorySide`, only
  with `inventory-ambiguous` ([shared contract](README.md#structured-installation-failure-context)):
  which inventory coherence rule rejected the comparison and on which side.
  Released clients through 1.2.2 never send them, so an `inventory-ambiguous`
  stop with unavailable counts cannot say which rule broke;
- the app funnel stage `RECONNECT_WAIT` (`SHOWN`, `RESUMED`, `CANCELLED`,
  `TIMED_OUT`, `DIFFERENT_DEVICE`; [funnel contract](APP_FUNNEL_CONTRACT.md)),
  stored after migration 096, which only widens the stage and outcome checks.
  Released clients through 1.2.2 report nothing about the reconnect wait.

The 1.2.2 API rejects both with `400`. A rejected installation report or
funnel event is parked on the Mac and offered again only within the limits of
"Rejected telemetry parking" (three times per build, ten times overall), so it
can be lost if this API is not deployed first. The 1.3.0 connection facts in a
Help-menu `CONNECTION` support report use only existing report fields, so they
need no API change. No route or other payload changes.

## Stable release 1.2.2 build 49 — published

Published on 2026-11-20 from GitHub-verified source
`b612cf5c8e49c96b1ee2d1076a8a496449186bcc` (main after PR #747), tag
`v1.2.2-build49`, on the `stable` update channel. It is app-only (#735, #744,
#745): it requests `catalog-v5.json` and adds no route, payload field or
migration, so no API deploy preceded it. The read-back repeat reports
`retryCount` 1 in the existing failure context. App-made download stops are
sent as the existing `DOWNLOAD_INTERRUPTED` value, and `DOWNLOAD_CANCELLED`
only when the person presses Cancel; the API already accepted both values. The
tag is listed in `contracts/released-catalog-clients.json` with
`catalog-v5.json`.

The full packaging suite and PR CI passed. Apple notarization was Accepted.
Signing, stapling, Gatekeeper and ZIP/DMG launch checks passed. The deferred
Freizeitkarte and OpenTopoMap Update gate stays recorded in
`contracts/release-hardware-gates.json`.

DMG: 7,819,590 bytes, SHA-256
`908836b1218af8aabeab66b4e02b12d4f8aeb5be30abb5a3aaa38d9d9e5f3f19`.
ZIP: 7,027,843 bytes, SHA-256
`8a1f2f9d20152feaa6be00d8bf3a9a4cfd020302b4bf8785aecbea27cf4d287f`.
Public GitHub asset digests match independently downloaded files.

## Stable release 1.2.1 build 48 — published

Published on 2026-11-14 from GitHub-verified source
`4fbf4f15598fea8130fe7d3576c961f2ff8ed7fd` (main after PR #702), tag
`v1.2.1-build48`, on the `stable` update channel. It is app-only (#699: wait
for the same watch after a stop before any write): it sends the same telemetry
and failure context as 1.2.0, requests `catalog-v5.json` and adds no route,
payload field or migration, so no API deploy preceded it. The tag is listed in
`contracts/released-catalog-clients.json` with `catalog-v5.json`.

The full packaging suite and PR CI passed. Apple notarization was Accepted.
Signing, stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner gave
the release word and reported the real-watch check of the reconnect wait as
passed. The deferred Freizeitkarte and OpenTopoMap Update gate stays recorded
in `contracts/release-hardware-gates.json`.

DMG: 7,641,713 bytes, SHA-256
`06bedd5c494b2788a6764a93aa7d7a00134c134eb052e357961881ecc021ff51`.
ZIP: 6,878,230 bytes, SHA-256
`ad66c18848feb35becd01975c2057fca21bd610079a8c686bf7256595be9467c`.
Public GitHub asset digests match independently downloaded files.

## 1.2.0 server-first acceptance

Deployed: catalog API from main after PR #662 (merge `dd45a0bd`, deploy
finished 2026-11-07 22:20 UTC). The 1.2.0 app is the first client that sends
these fields; its other changes (the bounded check before Remove, the stopped
map read, the leftover-file follow-up text, the Donate line of the GitHub build
and the bundled catalog without the shared Canada contours) are app-only and
add no route, telemetry event or migration. Deploy and verify this API before
any client that sends it is published. It adds the optional failure-context fields `writeFailureStep`
and `ptpResponseCode` for an attempted native map send that failed
(`terento_map_write` -7): the step where it stopped and the numeric PTP
response of the watch or the Mac's PTP layer
([shared contract](README.md#structured-installation-failure-context)), shown
in Admin technical details and the GitHub issue body. Released clients through
1.1.0 never send them, so a -7 cannot say whether the watch refused the object
(busy, full, access denied) or the USB transfer failed. The same client reports
a final authorization refusal as `terento_map_write` -25 instead of -7; the
API already accepts any signed code, so that needs no API change. The 1.1.0
API rejects the two fields with `400`; such a report is parked on the Mac and
offered again only within the limits of "Rejected telemetry parking" (three
times per build, ten times overall), so it can be lost if this API is not
deployed first. No route, migration or other payload changes.

## Stable release 1.2.0 build 47 — published

Published on 2026-11-10 from GitHub-verified source
`a4f5179e4d71621266009f4f53f5b078cd73e301` (main after PR #673), tag
`v1.2.0-build47`, on the `stable` update channel. It requests
`catalog-v5.json` and sends `writeFailureStep` and `ptpResponseCode`; the 1.2.0
server-first acceptance API above was deployed first (revision `dd45a0bd`, an
ancestor of the release source). It adds no route, telemetry event or migration
of its own. The tag is listed in `contracts/released-catalog-clients.json` with
`catalog-v5.json`.

The full packaging suite and PR CI passed. Apple notarization was Accepted.
Signing, stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner
named the 1.2.0 marketing version and approved publication. Real-watch checks
of the 1.2.0 fixes are not recorded; they and the deferred Freizeitkarte and
OpenTopoMap Update gate are listed in KNOWN ISSUES.

DMG: 7,602,682 bytes, SHA-256
`b8db780ef87a1477bb83544f461b8df08a28b9eca2ab8b69da2263edd982e0e2`.
ZIP: 6,850,545 bytes, SHA-256
`904fec208a9df718be20ffdf2e30533444ce778a0ca19b419abaae8fa0c316f6`.
GitHub asset digests match the digests of the locally built files.

## 1.1.0 server-first acceptance

Deployed: every addition below is in catalog API revision `80f54a77` (main
after PR #563, deploy run 40394035206 finished 2026-10-26 20:32 UTC), which
contains #550, #551, #554, #560 and #563. The 1.1.0 app changes #553, #555,
#565 and #568 are app-only. Deploy and verify this API before any client that sends it is
published. It adds:

- the failure-context native code namespace `terento_map_verify`, the
  result of the native sampled read-back after a complete map write
  ([shared contract](README.md#structured-installation-failure-context)).
  Released clients through 1.0.1 report such a failure only as a derived
  `app_error` readback context with `nativeFailureCode=READBACK_FAILED`, so
  Admin cannot tell an unreadable sample from sampled bytes that differ from
  the source;
- the optional protection field `affectedFolder` (closed list of `/GARMIN`
  folder names and coarse buckets, only with an added/removed/changed
  protection reason). Released clients through 1.0.1 never send it, so a
  protection stop cannot say which watch file changed.

The 1.0.1 API rejects both with `400`; a report sent to it would stay parked
on the Mac until this API is deployed. These two additions change no route,
migration or other payload.

### OSMapaPL (1.1.0)

Deploy and verify this API before any client that requests catalog-v5 is
published. It adds:

- the closed projection `/maps/catalog-v5.json`: the four v4 providers plus
  OSMapaPL (`osmapa`), eight packages (`podstawowa`, `ogonki`, `light` and
  standalone `warstwice` contour lines, each for Poland and Poland with border
  areas), additive package `conflictGroup` and the OSMapaPL `mapType` values
  ([shared contract](README.md#responses-and-client-compatibility));
- `osmapa` as an accepted compatibility-event provider (migration 087).

`catalog.json`, `catalog-v3.json` and `catalog-v4.json` never contain `osmapa`,
and each projection's `updatedAt`, `Last-Modified` and ETag now come only from
its own providers, so OSMapaPL registration, collection and health checks do
not change those responses. On deploy, v1 and v3 `updatedAt` may move earlier
once because providers they do not publish stop counting; released clients use
`updatedAt` for display only. Released 1.0.x clients are otherwise unchanged. The provider is
registered `PAUSED` and every v5 OSMapaPL package carries
`downloadBlockReason=PROVIDER_PAUSED` until the activation gate passes
(hardware evidence per package). The 1.1.0 client requests v5 and is added to
`released-catalog-clients.json` only when it is published; the live
checkout-client validator adds v5 with that client change, never before.

The 1.1.0 client accepts an OSMapaPL package only with the full source proof
(reviewed URL whose coverage, style and date match the package, strong ETag,
family ID, header title, sizes, CRC-32 and revision); an unavailable package
must carry exactly one artifact and no `sourceProof` at all (JSON `null`
counts as none; a malformed proof is rejected). Before writing it checks the ZIP
(one `gmapsupp.img`, deflate, sizes and CRC from the proof) and the IMG (CRC,
title, date, MDR and MPS family IDs), and blocks a second coverage of the same
style, an unmanaged or unidentified OSMapaPL map, an unreadable map file and a
foreign map with the same family ID. The final check before writing repeats
this content check over the scan of the same inventory, and any map image
without scan evidence blocks. It never deletes a watch file to resolve a
conflict.

## Stable release 1.1.0 build 46 — published

Published on 2026-10-27 from GitHub-verified source
`380d08920d5055711fad7ca0335108c51ebe2bb1` (main after PR #569), tag
`v1.1.0-build46`, on the `stable` update channel. It requests
`catalog-v5.json`, sends the `terento_map_verify` native code and the
protection `affectedFolder`, and reports `retryCount` for a busy watch at
install start. The 1.1.0 server-first acceptance API above was deployed and
verified first (revision `80f54a77`, an ancestor of the release source). It
adds no route, telemetry event or migration of its own. The tag is listed in
`contracts/released-catalog-clients.json` with `catalog-v5.json`.

The full packaging suite and PR CI passed. Apple notarization was Accepted.
Signing, stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner
approved the release notes and chose the 1.1.0 marketing version before
publication. Real-watch evidence: the owner's local build `1.0.2-local` (46),
the same app source before the version change, passed every OSMapaPL package,
BBBike (OpenTopoMap) with the same-region block, and installed maps in Install
maps; the other fixes and the deferred Freizeitkarte and OpenTopoMap Update
gate are listed in KNOWN ISSUES. OSMapaPL stays `PAUSED` until the owner
activates it in Admin after this publication.

DMG: 7,566,176 bytes, SHA-256
`a5c06992d1289adab36c894dad68cee249a4311bd8057c34aea0d5a83bc4a0c7`.
ZIP: 6,818,630 bytes, SHA-256
`f6842e8da662433d76f721c6209dee2e661f4bd1ac8c04bd27d61f20f1c8d96d`.
GitHub asset digests match the digests of the locally built files.

## 1.0.1 server-first acceptance

Deploy and verify this API before any 1.0.1 client is published. It adds:

- the failure-context native code namespace `terento_map_write`, the result of
  the native map write call ([shared contract](README.md#structured-installation-failure-context));
- an optional map-event `failureReason` on `DOWNLOAD_FAILED` only, stored by
  migration 083 (fixture `map-event.valid-download-failure-reason.json`);
- acceptance of the declined-cleanup report that released clients through
  1.0.0 already send: a derived `app_error` cleanup context with
  `cleanupAttempted=false` and the original context kept (fixture
  `compatibility-event.valid-context-cleanup-declined.json`). Earlier API
  revisions rejected it with `400`, so those post-write failure reports stayed
  parked on the Mac; once accepted, a parked report is delivered on its next
  retry.

Every other released payload is unchanged. 1.0.1 reports a declined cleanup
with its original failure code and context instead.

## Stable release 1.0.1 build 45 — published

Published on 2026-10-17 from GitHub-verified source
`6fb3e56b8d0f289f802f7a6ead2d8801596fe903` (main after PR #491), tag
`v1.0.1-build45`, on the `stable` update channel. It sends the
`terento_map_write` native code, `failureReason` on `DOWNLOAD_FAILED`, and
reports a declined cleanup with its original failure code and context. The
1.0.1 server-first acceptance API above was deployed from the same source and
verified first (catalog API deploy run 39060510620, 2026-10-17). It adds no
route, telemetry event or migration of its own. The tag is listed in
`contracts/released-catalog-clients.json`.

The full packaging suite and PR CI passed. Apple notarization was Accepted.
Signing, stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner
approved the release notes before publication. Real-watch evidence: the owner
used a local build `1.0.1-local` (45) of the same app source for a BBBike
installation and the busy-watch message naming MacDroid; the other fixes and
the deferred Freizeitkarte and OpenTopoMap Update gate are listed in KNOWN
ISSUES.

DMG: 7,499,246 bytes, SHA-256
`c1237c668c4aa62f263670a4d421ad198fd2cb6b0d5e79bb1313923416ec65c6`.
ZIP: 6,742,079 bytes, SHA-256
`33bdafdde342f4132725ce09f42caf29e8626719ea7cdd43aaad593dd2e32c8c`.
GitHub asset digests and publicly downloaded bytes match the digests of the
locally built files.

## Stable release 1.0.0 build 44 — published

Published on 2026-10-15 from GitHub-verified source
`d6bd129eeac7e5f833bb0b17148453155fdb8c6d` (merge of PR #485), tag
`v1.0.0-build44`, on the `stable` update channel; a stable build is offered
stable releases only, and installed beta builds are offered it. It changes only
app messages for an unopened watch session and a rebuilt BBBike map, and the
bundled fallback catalog; it adds no API field, route, telemetry event or
migration and keeps every rc.3 payload unchanged. The catalog API from its
source revision was already deployed, so no further server deployment preceded
it. The API validates its labels as SemVer: `1.0.0` is stored as public and
`1.0.0-local` as local test data.

The full 94-runner packaging suite and PR CI passed, and the tagged source's
decoder passed the live catalog contract on every route; the tag is listed in
`contracts/released-catalog-clients.json`. Apple notarization was Accepted.
Signing, stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner
approved the release notes before publication. Real-watch evidence: the owner
used a local build of the same app source for a BBBike installation and the
busy-watch message; the deferred Freizeitkarte and OpenTopoMap Update gate is
listed in KNOWN ISSUES.

DMG: 7,485,026 bytes, SHA-256
`1c2285c775a59925b5d7d9520e687e654944cc967ce234ba4bf0bbaf01e17fef`.
ZIP: 6,734,425 bytes, SHA-256
`be30e3f151bb5bb476d5f0da63fd296cc80fb168c7cf7fafdcca4b34fc812cb2`.
GitHub asset digests and independently downloaded draft bytes match these
values.

## Release candidate 1.0.0-rc.3 build 43 — published

Published on 2026-10-11 from GitHub-verified source
`5989cc32a13f8adc8408fcc5b01d9bb4a8e5a4c9` (merge of PR #427), tag
`v1.0.0-rc.3-build43`, on the existing `beta` update channel. It changes only
on-device recovery records, map-archive extraction and helper-process handling;
it adds no API field, route, telemetry event or migration and keeps every rc.2
payload unchanged. The catalog API from its source revision was already
deployed, so no further server deployment preceded it. The API validates its
labels as SemVer: `1.0.0-rc.3` is stored as public and `1.0.0-rc.3-local` as
local test data.

The full 94-runner packaging suite and PR CI passed. Apple submission
`97d7728f-6721-4233-b038-74a0ac5f31b1` was Accepted with no issues. Signing,
stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner approved the
release notes before publication. Real-watch evidence: the owner used a local
build of the same app source; an interrupted Update was not reproduced on a
real watch, which the release notes list in KNOWN ISSUES.

DMG: 7,483,755 bytes, SHA-256
`95232983e5dd10f471e943420de1bfd0c1b3d396be410bcc7f44faa67c7756bb`.
ZIP: 6,732,868 bytes, SHA-256
`7f37418caa20cfa09abd203bd5b6101c870b7ef43ae7a7feda29ef5359f8cab4`.
GitHub asset digests and independently downloaded draft and public bytes match
these values.

## Release candidate 1.0.0-rc.2 build 42 — published

Published on 2026-10-07 from GitHub-verified source
`1e9b97ad403178f4af4ed7de21d3166136f2a3ec` (merge of PR #381), tag
`v1.0.0-rc.2-build42`, on the existing `beta` update channel. It changes only
the Device page's connection messages, help links and status icons; it adds no
API field, route, telemetry event or migration and keeps every rc.1 payload
unchanged, so no server deployment preceded it. The API validates its labels as
SemVer: `1.0.0-rc.2` is stored as public and `1.0.0-rc.2-local` as local test
data.

The full 94-runner packaging suite and PR/merged-source CI passed. Apple
submission `f4aae891-559d-4230-b792-d2de7368b0e8` was Accepted with no issues.
Signing, stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner
approved the release notes before publication. Real-watch evidence: none for
the new connection messages, which are listed in KNOWN ISSUES with the rc.1
faster Update checks.

DMG: 7,458,435 bytes, SHA-256
`22e965f4d4ecdfe193ea12a662cb2140010c0f15c9514197149b11f56f0a99b7`.
ZIP: 6,709,370 bytes, SHA-256
`b98ad5628017634291fbc548c8b1a400848c69849b709151e47ddf547e742d6b`.
GitHub asset digests and independently downloaded draft and public bytes match
these values.

## Release candidate 1.0.0-rc.1 build 41 — published

Published on 2026-10-06 from GitHub-verified source
`64949f19b09594dc9e5ed654de7e691f801a233b`, tag `v1.0.0-rc.1-build41`, on the
existing `beta` update channel ([versioning](../VERSIONING.md)); the manifest
schema and channel values are unchanged, so installed beta builds are offered it
by build number. It ships every app section below that was previously marked
unreleased. Server first: the catalog API from the same source SHA was deployed
before the app (deployment run 37466445343, migrations 067–072 applied:
statistics integrity, acquisition purpose, reported identity facts, app funnel
events, support reports, inventory metrics), then the site. The API validates
release labels as SemVer, so `1.0.0-rc.1` is stored as public
(`is_local_test=false`) and `1.0.0-rc.1-local` as local test data.

The full 93-runner packaging suite and PR/merged-source CI passed. Apple
submission `2f29874f-e088-4403-b1aa-6031d8063a4f` was Accepted. Signing,
stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner approved the
release notes before publication. Real-watch evidence: Update was validated
during the beta with BBBike and MapRando (corrected 2026-10-14: Freizeitkarte
Update is not confirmed on a real watch); fast removal was
validated with the rc.1 local build; the faster Update checks remain pending
real-watch confirmation and are listed in the release notes' KNOWN ISSUES.

DMG: 7,452,800 bytes, SHA-256
`f051c7a781c1180c5e673a7c1a0d09914faca9ec2e4ed7b9db544776cc33bbbb`.
ZIP: 6,705,326 bytes, SHA-256
`5050a3746aa19e5043265a948c42eea0711851d6fa14154ae95e4ed49a1e13ca`.
GitHub asset digests and independently downloaded draft bytes match these values.

## Statistics integrity and acquisition purpose — rc.1/build41

Schema-1 download map events add optional `acquisitionPurpose=install|update`
with the existing acquisition ID/component pair. Absent/null historical values
remain unknown; no missing terminal event implies a fresh installation.
Migration 068 adds only a nullable constrained column and preserves old writers.
Deploy migration and API acceptance, then verify old-client intake and freshly
encoded install/update downloads before distributing the native producer.
An API rollback must retain acceptance of the field after client distribution.
There is no schema-version, device identifier, compatibility authority or map
write policy change. Strict event-type/outcome agreement also covers legacy
requests; map result indices reject Boolean, fractional and out-of-range values.
The API change was deployed before rc.1/build41 shipped the native producer.

## Rejected telemetry parking — rc.1/build41

Every durable telemetry queue (map usage, compatibility/update diagnostics and
the app funnel) treats HTTP 4xx except 408/425/429 as a rejection of that one
event. The client parks the event locally with its rejection status, count, time
and app build, and continues with independent later events in order. A parked
event is offered again only by a different app build or after a 24-hour back-off,
at most three times per build and ten times overall, and is dropped after the
24-month telemetry retention window. Retryable failures (network, 408, 425, 429,
5xx) never park or drop an event: they keep queue order and stop the current send
attempt, so a rate limit is not burned by later reports. Opt-out clears parked
events with pending ones. Parked reports keep their original event ID and kind;
a server rollback that rejects a field therefore delays, but never blocks, other
telemetry. Replays remain idempotent by event ID. No payload field changes.

Finished compatibility/update diagnostics are written to the durable outbox
synchronously at the operation result boundary, before delivery is scheduled,
like map events. Acquisition phases from the download context are persisted in
callback order from that context, so a fast terminal cannot be dropped behind its
start and a quit cannot lose an already observed phase. Installation
`writeStarted` becomes true immediately before the device transfer call; a local
recovery-record failure before it is a not-started manifest failure. A Safe
Update cancelled before it enters the transaction is not reported; a busy
lifecycle lease reports `UPDATE_BLOCKED_TRANSACTION_ALREADY_RUNNING`; only a
disconnect or eject that invalidated the operation reports
`UPDATE_FAILED_DEVICE_DISCONNECTED`. Existing codes and fields are unchanged.

The Install plan accepts at most 100 selected maps per operation ("Select up to
100 maps at a time."), equal to the API's `selectedMapCount <= 100` diagnostic
bound; the native map-selection runner fails if the two constants diverge.

## Catalog and installation-policy decoder tolerance — rc.1/build41

rc.1/build41 accepts `/maps/catalog-v4.json` per package and tolerates
additive installation-policy fields; both rules are owned by
[`contracts/README.md`](README.md#responses-and-client-compatibility) and
[`INSTALLATION_AUTHORIZATION.md`](INSTALLATION_AUTHORIZATION.md). Released
beta.14–beta.18 clients remain strict, so the API must keep the schema-3 policy
projection key-exact and every published catalog package strictly valid until
those clients are retired. A breaking policy change ships as a higher
`schemaVersion`, which the new client reports as update required (no write).
No payload, route or schema version changes in this release.

## Beta.16 build 38 — provider recovery and update diagnostics

Beta.16 build 38 accepts both reviewed BBBike README date forms in
backend and native validation. It adds provider artifact rechecks and separate
update outcome diagnostics. Published tag `v1.0.0-beta.16-build38` points to GitHub-verified source
`b2bbabf5afd0acd4cb655e0859cd8da34a6dce8f`. All 83 release runners passed;
the optional migration 062 PostgreSQL check also passed separately. Signing,
Apple notarization, stapling, Gatekeeper and launch checks passed for ZIP and DMG.
API deployment [37059654512](https://github.com/VooZ2/terento/actions/runs/37059654512)
deployed that same source before distribution, including migrations 064–065 and
released-client catalog verification. The initial SSH timeout was retried with
the same immutable image.

The DMG is 6,860,640 bytes, SHA-256
`7cd45a731d3cdfa589ac4fe7fa41aae4226a381ee447bf6b9247962152d9a794`;
the ZIP is 6,182,464 bytes, SHA-256
`90ad60036a2020ca1a15743d89e64e07009aa2ba913f27450564b1ef69698ea2`.
No new hardware test or broader model claim is established by this release.

Before shipping the native producer, deploy migrations 064–065 and backend acceptance
of schema-v4 `operationKind=update`, required Boolean `oldMapPreserved`, and the
closed `UPDATE_*` failure-code set. These additive fields do not change schema
version or catalog routes. Old producers remain accepted; an old backend may
reject the new update report, so backend deployment and intake verification must
precede the app release. Report storage must bypass installation/compatibility
aggregation and share the existing diagnostic opt-out and 24-month retention.

Migration 065 adds only server-side identity assessment and admin review fields,
plus review audit storage. Shared install/update error presentation, GitHub
report preparation/linking, and exact-model update history do not add native
payload fields. Model update totals use retained diagnostics and remain separate
from map-activity totals and installation evidence. Conflicting reports for one
logical operation are excluded from model attempt totals and remain inspectable.
GitHub closure synchronization changes review state only; it never changes a
recorded failure into a successful operation. Existing reports with no assessed
identity remain unassigned instead of being backfilled by name.

Update diagnostics send measured cleanup attempt/result facts. An unmeasured
`transferProgressBucket` is omitted only for explicit update reports; the
existing installation contract still requires it. If a rolled-back backend
rejects an update report, the client parks it under its original ID and kind
(see "Rejected telemetry parking") and continues sending supported installation
reports. It never removes the discriminator or recasts the update as an installation.

Local update reports and their pending/uploaded IDs are stored separately in
`update-evidence.json`. The legacy `installation-evidence.json` contains only
installation reports, so an older app cannot resend updates as installations.
The installation file remains the canonical sharing-choice record. The update
file stores its last consent stamp; a changed stamp or a declined choice clears
pending updates on load, including an old-app revoke/reaccept cycle. Local reports
remain available. Each file is written atomically, updates first; event IDs remain
idempotent across retries and recovery of an unreleased mixed-file candidate.

Release checks include separate fresh/update counters, pre-write NOT_STARTED,
write failure, duplicate/intake-order handling, exact diagnostic correlation,
old-client acceptance, provider queue recovery and the two BBBike date formats.
Use the same operation ID for local, diagnostic and map-update records. Publish
neither a cause for the historical France failure nor new hardware compatibility
claims from these checks. The owner approved the release notes and app-update notification copy on
2026-10-02; the approved text is published with build 38.

This is the shared release contract for the native app, catalog/evidence API and
admin read models. Read it before changing either diagnostic stream, payload
schemas, accepted codes, correlation, counting, or release order. The behavioral
requirements remain in [the admin contract](../backend/catalog-api/docs/admin-behavior-contract.md);
statistics populations and formulas are canonical in
[`STATISTICS_CONTRACT.md`](STATISTICS_CONTRACT.md).
A build number is not an API schema version.

## Beta.15 build 37 cleanup and Install action parity

Beta.15 build 37 keeps the beta.15 API and telemetry contract unchanged. It
further hardens the Install action handoff so transient preparation states do
not expose an action the operation engine cannot accept, and removes obsolete
internal installation/update code. Current authorization, ownership, transfer
verification, rollback and cleanup safeguards remain in force. There are no
backend, API schema, catalog route or telemetry semantic changes.

Published tag `v1.0.0-beta.15-build37` points to packaged source
`6a1c9823f7b6308d50d0d74d23540d310bee6125`. The release pipeline passed the
full regression suite, live catalog validation, Developer ID signing, Apple
notarization, stapling, and ZIP/DMG Gatekeeper and launch checks. PR CI run
[36277139019](https://github.com/VooZ2/terento/actions/runs/36277139019) passed
all applicable checks. The published DMG is 6,837,465 bytes with SHA-256
`35fe79dab413843300e1cac4d0bfa07af1641ded5083e580318697566ea75ec3`; the ZIP
is 6,165,106 bytes with SHA-256
`44118c6b303a3bd5d0cf90cc65cbbad85d4b30b45fd025ecb4fbc0362046464f`.

Owner-reported hardware evidence on a Garmin fēnix 8 AMOLED 47 mm covers BBBike
fresh install, update and remove, MapRando three-map installation, and
disconnect/reconnect inventory verification. Update/remove duration, including
remove pausing around 87% before completion, and intermittent USB/MTP stalls
remain known follow-ups; OpenTopoMap India issue
#278 remains under investigation. This release does not claim broader model
compatibility or an Edge path.

## Beta.15 build 36 UI and update-metadata correction

Compared with beta.14 build 35, beta.15 build 36 forwards the current connected
device authorization into the map engine, keeps Install disabled with a visible
reason until authorization and the map scan are ready, and surfaces an operation
failure if authorization is unavailable. It also accepts the existing bounded
plain-text release summary while keeping the public summary within the beta.14
client's 240-character limit. There are no diagnostic payload, API schema,
catalog route, or backend runtime changes in this release.

Published tag `v1.0.0-beta.15-build36` points to packaged source
`facaa07a8ca6a4fb687f3fefc889ff49ee4f730e`. The release pipeline passed all
83 regression runners, live catalog validation, Developer ID signing, Apple
notarization, stapling and ZIP/DMG Gatekeeper and launch checks. Tag CI
[36237324252](https://github.com/VooZ2/terento/actions/runs/36237324252) passed
the native-to-API, PostgreSQL, app/native, site and release contracts. Freshly
downloaded published assets matched the approved checksums. The owner confirmed
the corrected Install and Update behavior with the local candidate on a Garmin
fēnix 8 47 mm; this remains owner-reported hardware evidence for that model and
behavior.

## Beta.14 build 35 authorization delta

Compared with beta.13 build 34, beta.14 build 35 refreshes schema-3
installation policy before acquisition and at the final write boundary, including
Safe Update. Matching and unknown/conflicting identity semantics are owned by
[`INSTALLATION_AUTHORIZATION.md`](INSTALLATION_AUTHORIZATION.md), independently
of public Compatibility status. Authorization refusals do not manufacture an
installation diagnostic result. The API accepts the additive failure codes
`INSTALL_BLOCKED_TERENTO_DEVICE_SCOPE` and `INSTALL_AUTHORIZATION_UNAVAILABLE`.
Map activity adds optional `mapResultIndex`; older payloads without it remain
accepted, and historical indices are not inferred.

Deployed backend source `0f9905fa63e6c61bd21cc68539bc680f84a86e99` includes these
contracts. Integrated source `e8f6005a3da20c0588da59ec569abd0b9c9b46fa` has no
backend runtime differences from that revision: subsequent differences are
workflow/helper, tests and documentation only. This compatibility record does not
replace fresh encoder-to-API, PostgreSQL, live-read and final artifact gates.

Published tag `v1.0.0-beta.14-build35` points to packaged source
`19d465dc97c53198dff3ec10c4cd73dad13fa2df`. Full packaging tests, Developer ID
signing, Apple notarization, stapling and ZIP/DMG launch checks passed. Tag CI
[36043055010](https://github.com/VooZ2/terento/actions/runs/36043055010) passed
the native-to-API, PostgreSQL, app/native and release contracts. Downloaded
published ZIP/DMG checksums match the approved artifacts. These automated and
artifact gates do not add real-device lifecycle evidence or resolve #278.

## Required compatibility record

Every affected release receipt must identify the app build/tag and packaged
source SHA, API source SHA and completed deployment run, payload schema versions,
changed fields/codes, old-client compatibility, test runs and live verification.
List each stream separately:

| Stream | Producer and context | Delivery | Consumers |
| --- | --- | --- | --- |
| Compatibility diagnostics | Operation-owned observer; initial device/map context and observed per-map result | InstallationEvidenceController durable queue, independent sharing choice | /compatibility/events, exact-model evidence, Needs attention and diagnostic actions |
| Map activity | MapEngine and existing acquisition journal; provider/map/component phases | MapStatisticsEventController queue, independent sharing choice | /map-events, Maps and Dashboard reconciliation |

Use the same random operationId for an operation in both streams. Correlate each
map result by `operationId + mapResultIndex` when available, together with
package/map, provider/region and component identity; legacy records retain their
event identity. Do not use operationId alone, provider/region alone, timestamp,
or a nearby watch. Neither stream can manufacture missing facts from the other.
Different sharing preferences can legitimately leave only one stream. A missing
report must remain visible as missing.

## Mandatory tests before merging/releasing

1. Coordinate the native encoder/producer, shared schema/fixtures and API
   acceptance when fields or controlled codes change. Additive server acceptance
   may land first with fixtures; native emission follows its deployed acceptance
   gate and must pass freshly encoded payload tests. Do not assume API acceptance
   from a successful statistics upload or a matching version label.
2. Run the native operation diagnostics suite. It exercises a real MapEngine
   failure without ConnectScreen, persists and sends reports through the existing
   queue, and passes freshly Swift-encoded failure payloads to the loopback API
   intake/storage/identity/admin tests. Committed fixture tests remain available
   on Linux. All InstallationFailure codes plus the diagnostic-only unknown code
   must pass both schema and actual API validation.
3. Preserve result semantics: one fresh result per main map, optional components,
   write/pre-write/verification failure, separate acquisition/update outcomes,
   partial maps, NOT_STARTED, cancellation, disconnect, screen reset,
   retry/restart, duplicate event IDs and opt-out. Do not fabricate writeStarted,
   cause or device identity.
4. Run backend PostgreSQL migration/read-model integration, full app/native and
   release suites. Retain legacy client contracts and local-test exclusion.
5. Follow the admin contract through review → diagnostic → correct device/history
   and existing assignment/issue actions. Record live authenticated read-only
   verification after deployment. Never create public issues or synthetic public
   install data merely to make a release gate green. Missing access is pending
   evidence, not a successful check.

The executable native-to-API gate is
`app/TerentoCore/Tests/run-app-installation-operation-diagnostics-tests.sh`.
It runs its backend half, `backend/catalog-api/tests/test_operation_diagnostic_delivery.py`,
against the payload the Swift producer just wrote; the backend suite also runs
that module with its fixtures. Both are registered in the test-suite manifest. Live semantic behavior still needs the separate read-only review above.

## Publication order and recovery

1. Merge tested source and deploy additive API/schema acceptance first. Confirm
   the deployment's exact SHA contains every code/field the candidate can emit.
2. Verify old-client catalog contracts, health and affected authenticated admin
   workflows. Record unresolved criteria honestly; do not equate green deploy
   status with complete workflow validation.
3. Package from the exact clean, GitHub-verified merged source; sign/notarize and
   validate artifacts. Only then publish the immutable app tag/assets and update
   the public manifest/notes with real checksums and the next build number.
4. Never release a client against an API known to reject its payloads. If a server
   rollback is needed after client publication, retain additive acceptance for
   every distributed client. Prefer a compatible forward fix over rejecting
   queued reports. Retried event IDs must retain idempotency. Released beta.9
   (builds 10/11) map events have no `releaseLabel`; the API keeps accepting that
   exact legacy shape and stores the release as unknown (NULL), never local.
   `contracts/fixtures/map-event.valid-beta9-legacy.json` guards it.

App first-run funnel events (`POST /app-funnel/events`, migration 070,
[`APP_FUNNEL_CONTRACT.md`](APP_FUNNEL_CONTRACT.md)) follow the same order: deploy
the API that accepts schema version 1 before any client build emits them.
Support reports (`POST /support/reports`, migration 071,
[`SUPPORT_REPORT_CONTRACT.md`](SUPPORT_REPORT_CONTRACT.md)) likewise require the
API and its migration to be deployed and verified before an app build shows
"Send report"; until then a client must keep the report locally and
only offer the GitHub option.

For build31, `INSTALL_FAILED_UNKNOWN` is the additive compatibility-event code;
existing schema versions and fields remain unchanged. `MAP_UPDATE_SUCCEEDED` and
`MAP_UPDATE_FAILED` are additive map-event types for the local Update candidate;
the API acceptance and database check constraint must be deployed before a
public client can emit them. Initial operation context
is in memory and terminal reports enter the existing durable outbox. This does
not add crash journaling before a result exists, and cannot recover a historical
missing report or infer an unknown user's watch.

## Server-first inventory metrics

Schema version 4 additionally accepts an optional top-level `inventoryMetrics`
object (`scope` `FULL|GARMIN`, `prewriteObjectCount` 0…10,000,000,
`prewriteDurationMs` 0…86,400,000, optional `postwriteObjectCount` and
`postwriteDurationMs`; unknown nested keys are `400`, null means absent;
versions 1–3 reject it). Migration 072 stores it in the nullable
`compatibility_evidence_event.inventory_metrics` column; update reports keep it
in their payload. The metrics are diagnostics only and never counts. Deploy and
verify the API before an app build emits the field; an older API rejects the
unknown key with `400`.

## Server-first structured failure context

The version-4 additive contract accepts optional top-level `failureContext` and
`originalFailureContext`. Either omitted or explicitly null context is
unavailable; non-null objects use the same nonrecursive closed shape, with
optional nested `protection`. Null normalizes to absence and SQL NULL, not JSONB
`null`, without schema v5 or an additional migration. A non-null original
context still requires a terminal cleanup context object. The exact fields and bounds are defined in
[the shared event contract](README.md#structured-installation-failure-context).
Versions 1–3 remain accepted without the new fields, and existing v4 payloads
remain valid. Server acceptance alone is not app emission or a deployment claim.

The server group covers schema/explicit validation, additive persistence,
Admin/report presentation and tests. Its prerequisite gate is recorded by the
release coordinator as passed for source `97e6cd9`, deployment
[35565491844](https://github.com/VooZ2/terento/actions/runs/35565491844) and beta CI
[35565491848](https://github.com/VooZ2/terento/actions/runs/35565491848): migration
and legacy acceptance verified, production absent/null/object requests accepted
with idempotent replays, and historical unavailable context verified in
Admin/report presentation. This backend evidence does not release the app.
Historical rows retain unavailable context. Preserve both terminal cleanup context and its
original failure context; do not reconstruct either from a legacy code.

Validation must exercise nested privacy rejection and numeric bounds, legacy
requests, absent/null equivalence, idempotent replay, SQL NULL persistence and
Admin/generated-report unavailable presentation. Both optional fields,
including explicit null, are v4-only; versions 1–3 remain accepted unchanged
when both fields are absent. Non-null objects remain strictly validated.
The loopback delivery suite uses SQLite and does not replace PostgreSQL migration
and read-model integration. Before merging the local app candidate, run the actual Swift
encoder-to-API gate, app/native suites and the Xcode product build; verify new
Swift source membership in both the Xcode target and explicit shell-runner
source lists. The repository all-suite runner does not replace those separate
PostgreSQL and Xcode gates.

Comparator version 1 denotes the earlier diagnostics-only comparison semantics.
The hybrid safety implementation retains the accepted version 2 numeric value and
existing payload schema with its bounded protected-inventory implementation.
No backend field, accepted value, app version or public release is changed by this
work. Release review must identify the exact app source/build and its comparator
scope; the version number alone does not establish which files were compared.

The safety contract uses native authorization and a local per-artifact
mutation journal as primary controls, exact target verification, and a secondary
protected inventory comparison. The stable metadata key is storage/path/name/size/
kind; session handles are not cross-session identity. Whole-device equality is
not an installation invariant. Existing protection booleans describe the bounded
protected scope, not proof that every device byte stayed fixed.
Unknown objects remain protected; only evidence-scoped runtime categories outside
map and operation scope are diagnostic. Same-path duplicate plain files outside
`/GARMIN` without a map suffix stay protected and are compared as a multiset
instead of blocking as ambiguous. Incomplete authorization/journal evidence,
ambiguous targets and uncertain cleanup identity fail closed. No automatic retry
or name-plus-size cleanup authority is introduced.

The pre-write and post-write protected comparisons of fresh installation and
Safe Update cover the map scope: every storage-root entry on every storage plus
the complete subtree of the single root folder named `GARMIN` (ASCII case
ignored). Objects inside other top-level folders (for example `/Music/**`) are
no longer compared. This is sufficient because every Terento mutation is
object-scoped inside that subtree: a fresh object is sent into the verified
`/GARMIN` folder handle under native authorization and a same-session
no-overwrite check, and every native delete resolves the same folder and
removes one exact verified object in it (the replaced map or a managed map
after its recorded sampled removal proof, or full SHA-256 comparison when the
manifest entry has no proof; a user-confirmed external map always after full
SHA-256 comparison; automatic cleanup after a lost creation session is refused). The scan only recognizes, manages or
offers Remove for maps in `/GARMIN` and `/GARMIN/Map`, and storage-root map
files remain compared. When the native session cannot prove exactly one root
folder, or the scoped listing fails, it answers with the previous full walk;
each comparison uses the narrowest scope both sides cover. Map scan, detection,
Remove, the post-update rescan and prefix reads keep the full walk. The exact
boundary is described in `app/TerentoCore/README.md` (map-scope protection
inventory).

Safe Update content checks are app-local and change no payload, schema or
accepted value. For a Terento-managed map whose manifest entry carries a removal
proof bound to its recorded size and SHA-256, the installed map is checked
before writing by that recorded sampled proof in one native read-only session
(exact same-session object in `/GARMIN`, recorded regions, IMG header, recorded
digest, re-resolved identity) plus its IMG identity and version; an entry
without a bound proof (maps installed by earlier versions) keeps the full read
and SHA-256 of the installed map. The new map is always verified, before the old
map is touched, by the same sampled read-back as fresh installation against the
validated local artifact. A sampled mismatch, identity change or read failure
blocks the update as a full mismatch does and is never retried as another check.
Apps newer than 1.2.1 repeat the post-write sampled read-back once, as the same
check in a new USB session, when a sample could not be read
(`terento_map_verify` -9). That repeat and the earlier repeat after a metadata
lookup that did not find the exact object share one count: at most one repeat
per written map. A failure after a repeat reports `retryCount` 1 in the
existing failure context; a repeat that passes is not reported. No API change
is needed for it.
The residual limitation is the one of installation and removal: same-name,
same-size content that differs only outside the sampled regions is not detected.
The exact rules are in `app/TerentoCore/README.md` (Safety and verification).

Compatibility events (installation and `operationKind=update`) may carry an
optional top-level `inventoryMetrics` object: `scope` (`FULL` or `GARMIN`;
`GARMIN` only when every measured read was scoped), `prewriteObjectCount`,
`prewriteDurationMs` and, once a post-write read completed,
`postwriteObjectCount` and `postwriteDurationMs` (non-negative integers). It
contains no path, name, size or object handle and is omitted when no inventory
was measured. Older APIs reject unknown fields, so API acceptance of exactly
this shape must be deployed before a client that emits it is distributed; until
then the client parks rejected reports under the existing telemetry parking
rules.

Durable local ownership is independent of app version and mutation-journal lifetime.
Without a reliable device/map manifest, managed Update is unavailable and no silent
ownership inference is allowed. Explicit external Remove remains available after
confirmation and native same-session physical-device, exact-target, protection and
content revalidation. A prior install ledger is not required for this new removal
operation. Confirmation is never a substitute for same-operation cleanup provenance.
Cross-computer, app-upgrade and state-loss regressions must preserve these separate
authorities; protected maps remain read-only with or without a manifest.
Model-only legacy namespaces and conflicting physical-device namespaces must never
be combined into managed ownership. Preserve legacy files as local evidence,
without silently migrating or binding them to the current physical device.

Native journal identifiers, exact paths, physical identity, handles, claim files
and raw outcomes remain local; they are not new backend diagnostics fields.
Existing privacy minimization, opt-out, outbox and idempotency contracts remain.
The app retains typed failure provenance and original context when cleanup fails.
Before any distribution, source/encoder/API validation must confirm that candidate
protection semantics are documented without changing accepted schema values by
accident. Independent reviews, native executable tests, full matrix and a fresh
real-device hybrid gate are required. Source `7a6067a3` passed those integration
gates with MapRando Malta on fēnix 8 47 mm AMOLED / firmware 23.31, including
independent reconnect/full-target hashing and owner-confirmed on-watch use.
This validates the tested fresh-install path; it does not establish destructive
lifecycle hardware evidence, a new app release or historical #249 causation.

The existing failure-context release gate still requires fresh encoder fixtures
for preflight, protection and contours cleanup, followed by HTTP/storage/report
round-trips and idempotent replay. Committed fallback examples cannot replace
fresh encoder output. Native failure categories must reflect explicit failure
branches, preserving original provenance and component identity through transport,
local diagnostics, outbox reload, encoding and API delivery. Focused/full-matrix
results belong to the candidate integration record, not earlier server results.

## Toolchain changes and final artifact startup

An SDK/toolchain upgrade requires a fresh bundled-native build and a launch
check of the final app extracted from each distribution format on the local
macOS host. API contract tests, signing, deployment-target load commands and
Apple notarization are independent evidence; none proves the app starts.
A failed local launch blocks publication of the app, tag and update metadata.
Record the OS, Xcode version, exact source and runtime checks in the release
receipt. Do not infer older-OS compatibility from a successful newer-host run.

## Coordinate the release source window

Before final candidate CI, identify the release owner and pause unrelated merges
into `main`, the only release branch, until the candidate is merged and its verified source SHA is recorded.
An API change required by the new client must land before this window. Otherwise
an unrelated merge can invalidate an up-to-date-branch check and force the entire
candidate CI to rerun. Do not bypass branch protection to recover lost time.
After the immutable source is recorded, later API/admin work must preserve the
released-client acceptance contract; it does not change the artifact's source.


## Beta.17 build 39 — provider availability (PR 336)

Published on 2026-10-05, tag `v1.0.0-beta.17-build39` points to signed source
`8a709166274359061bf0776f5b6e348d8c2e4929`. Apple notarization submission
`b20e8c57-eeab-4811-92d0-9bb55c1de408` was accepted without issues. Stapling,
Gatekeeper and launch validation passed for the ZIP and DMG.

The DMG is 6,901,952 bytes, SHA-256
`3fd52d6c23177f7d20354f9ef298be8306f086f0e1e3f60ebdf5f22ded8cd745`;
the ZIP is 6,226,377 bytes, SHA-256
`4ed5db9c5e0b35349279c5091e52252f588f5c8c87dff3e2d3ca8c827442eafd`.
GitHub asset digests match these packaged artifacts. Publication metadata and
the site deployment follow the real artifact publication; a GitHub release
alone is not evidence that the site's manifest has updated.

The release adds migration 066 (default-safe provider monitoring/cooldown and
package download overrides), an hourly scheduler worker with per-provider
1/6/24-hour intervals, and additive nullable `downloadBlockReason` in the map
catalog. Schema and catalog versions remain unchanged. Backend revision
`f81eab2ef7ae41825fc0312ee7652d34041c6439` was deployed before distribution via
the normal immutable-image migration path; deployment
[37231790220](https://github.com/VooZ2/terento/actions/runs/37231790220) passed,
including live catalog and released-client checks. The scheduler and catalog
`no-store` response were verified. This release establishes no new hardware
PASS or broader model compatibility claim.

Released older clients ignore the new restriction fields; this rollout does
not retroactively enforce manual map controls in those binaries. The beta.17
native client keeps restricted maps visible, disables Install/Update, and
checks current remote eligibility before acquisition. Removal and device
ownership rules are unchanged. If the API is unreachable or its health evidence
is stale, new acquisition waits for a current response. An in-flight transfer
is not cancelled when monitoring changes. The released-client registry pins
beta.17 build 39 as the representative decoder for this behavior.


## Beta.18 build 40 — Garmin write profile correction

Published on 2026-10-05 from GitHub-verified source
`e0f0e7041e4aed9e53bdeebb226dff4cd2b6b8c5`, tag `v1.0.0-beta.18-build40`.
The shared root/storage resolver checks the complete physical profile before
acquisition and final write. Root-only canonical comparison preserves existing
manifest paths and protected-object facts. No payload fields, schema versions,
catalog routes, server codes or database migrations change. The deployed API
remains `f81eab2ef7ae41825fc0312ee7652d34041c6439` (deployment 37231790220),
which already accepts these schema-v4 preparation-failure reports. Beta.17 stays
the representative released catalog decoder; the tag CI also validates this
release source against the live catalog.

The full 83-runner packaging suite and PR/merged-source/tag CI passed, including
fresh Swift-to-API diagnostic payloads, backend integration, native mutation
safety and installation/update regressions. Apple submission
`2875108d-bf2e-4d6c-8765-cd35f0180ac5` was Accepted without issues. Signing,
stapling, Gatekeeper and ZIP/DMG launch checks passed. The owner approved the
release notes before publication. No new hardware result is claimed.

DMG: 6,908,669 bytes, SHA-256
`17dc52b1c213add8217ad6f2bee4e392e1264fb1ecccc62477c52ca5c9270755`.
ZIP: 6,233,753 bytes, SHA-256
`df5c5191d25941d251e8353b3eacd2d263085b8d09843a84bea349d74e0c0211`.
GitHub asset digests and independently downloaded draft bytes match these values;
public asset and website verification are separate publication checks.
