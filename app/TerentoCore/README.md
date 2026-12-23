# Terento native core

## Local update diagnostic continuation — 2026-10-02

The working tree accepts both reviewed BBBike README date layouts. Safe Update
now retains an explicit `writeStarted` fact at the transport write boundary,
including failures that return no remote object. Update completion produces a
schema-v4 diagnostic with `operationKind=update`, a shared operation ID, closed
failure stage/code and `oldMapPreserved`. The local issue report uses that same ID.
Pre-write failure is `NOT_STARTED`; only successful updates or failures after
the write boundary emit terminal map-update statistics.

These reports reuse `InstallationEvidenceController` delivery and its sharing
preference. Backend migration 064 and matching intake must be deployed before
this app producer is released. Backend storage is update-only, separate from
installation compatibility evidence and counts. Raw local reports remain on the
Mac. This is a local implementation description, not a new published release or
real-device acceptance claim; see `contracts/APP_API_RELEASE_CONTRACT.md`.

This is the production SwiftPM module and native regression harness consumed by
`Terento.xcodeproj`. `app/Terento/` owns the macOS shell and packaging resources.
The retained `TerentoPoC`, `TerentoWriteTest` and `TerentoInterruptionTest` target
names are implementation identities, not a claim that the product is a prototype.

Current release identity and beta limitations are in
[release notes](../../RELEASE_NOTES.md). Terento supports macOS 13+ on Apple
Silicon. Production builds bundle source-built arm64 libmtp/libusb; users do
not need Homebrew. See [packaging](../../Packaging/README.md) and
[third-party notices](../../THIRD_PARTY_NOTICES.md).

## Current functionality

The app connects a map-capable Garmin smartwatch, resolves provider metadata,
downloads to the Mac, validates the source package and Garmin image, checks
storage, installs, verifies the transfer, and records local ownership.

Device discovery starts automatically. While no Garmin is on USB, the Device
page shows a calm "Connect your device" checklist and polls only the USB device
list; libmtp is not entered and no timeout runs. The 2-minute connection window
starts when a Garmin USB device appears. More than one Garmin, a watch held by
another app (repeated session-open failures) and a Garmin that never appears as
a file-transfer device are shown while discovery keeps polling; only
not-yet-enumerated and transient read failures are silent retries. After a
timeout, a failed check or an unexpected disconnect, unplugging and reconnecting
the watch restarts discovery. `DeviceConnectOutcome` exposes each episode
outcome for the first-run funnel; `DeviceEngine` itself sends no telemetry.

Apps newer than 1.2.1 learn about a plugged or unplugged USB device from the
macOS device-matching notifications (`GarminUSBChangeNotifier`, Garmin vendor
`0x091E`). A notification only ends the current poll delay early, so the usual
USB probe runs sooner; the 0.5 s presence poll stays as the fallback, and is the
only path when registration fails or a test transport is used. The notifier
lives in the app process, opens no device and installs no background service.
From 1.4.0 a notification during a detection read also starts a 5-second limit
for that read: a watch that leaves and returns while it is being read (as it
does when it switches to file transfer) leaves the read waiting on a connection
that no longer exists. A read still running after the limit is stopped, is not
reported as a failure, and discovery reads the new connection. The "isn't
ready yet" hint also ends when the watch reconnects or answers a read: the
screen returns to connecting and the 2-minute window restarts, once per plug-in.
A Garmin that appears still settles 0.75 s before its first read, as in every
release so far; with a notification that read starts no earlier after the
appearance than before. The notifications need a real-device check on each
release candidate (plug, replug, replug during detection, eject and replug,
Garmin Express running) before release.

Reading an appearing Garmin at once, with the settle spent only after a failed
first read, exists in `DeviceDetectionPolicy` but is off
(`readsImmediatelyOnAppearanceByDefault = false`), and `DeviceEngine` does not
turn it on. The settle was added after a real-device test in which a reconnect
did not work without it. A failed session open makes the native library reset
the USB link on every model except USB product `51b8`, and a read that stalls
ends detection only after the 90-second snapshot bound, so the gain of under a
second does not justify it untested. When on, the option makes one immediate
read per plug-in: a failed one (not yet enumerated, session not opened,
transient) is not counted as an attempt and shows nothing, and after it every
return from a brief USB drop settles first. Turn it on only after real-device
checks on more than one model, including a model other than `51b8`.

The Connect page says why the watch is not connected and what to do
(`Errors/UserFacingErrorMessage.swift`). Every problem follows the calm pattern
of the waiting page: an outline status icon, a title of one heading line, one
short sentence saying what is wrong, then one light box. The box leads with
what Terento found (for example "Android File Transfer is running"), lists the
steps as icon bullets, links the cause's section of the troubleshooting guide
and ends with a note on what Terento does meanwhile. The illustration has two
sizes that depend only on the window height: larger without a help box,
smaller with one, so it does not change between messages. While a Garmin is on USB
the connecting state says it may take up to 2 minutes and that Terento will say
if something is wrong. The live attention states (busy, more than one Garmin,
not yet ready for file transfer) use the box while discovery keeps polling.
Once a whole 2-minute window has passed with nothing on USB (the
`timeoutNoUSB` signal), the waiting page's checklist becomes the "Still not
showing up?" box: four plain lines without icons (data cable straight into the
Mac, allow the accessory if the Mac asks, unlock or restart, quit Garmin
Express) and the guide link, without a note. A final failure is titled
by its cause ("Your device didn't get ready", "Your device lost connection" when
the watch left USB just before the window ended, "Your device may be in use",
"Your device didn't connect", "Not ready for file transfer" or "Your device
isn't responding"); its last step is to reconnect the watch or click Try
again, and its note says Terento checks again only then. A final busy failure
is the exception (1.4.0): one new check also starts when Terento becomes the
active app or when one of the known apps leaves the running-application list.
Each such event starts at most one check, through the same path as Try again;
no timer starts one, and the session and USB handling are unchanged. USB Mode is named as in the guide ("If your watch has
USB Mode (usually under Settings › System), choose MTP"). A busy watch, and a
timeout with the watch on USB, name the apps found by the read-only
running-application scan (Garmin Express, OpenMTP, MacDroid, Android File
Transfer, Image Capture). When the connection could not be opened and none
of them is running (1.4.0), the message does not say the watch is in use and
names no app: "Your device didn't connect" (live: "Your Garmin isn't
connecting") with unlock, quit other apps and restart steps. Apps newer than 1.2.1 also name "Garmin Express" when only its
background service (`com.garmin.renu.service`) is running, matched by that
exact bundle identifier. The messages do not change detection: the policy and its timing, the
error classification, the replug watch and the funnel outcomes are independent
of them, and intermittent USB/MTP stalls remain a known limit. The sidebar
status shows an icon with its text and colour, including "Needs attention".

While maps are downloaded and checked on the Mac, or the no-write preflight
runs, the install page offers Cancel; it uses the existing task cancellation
and workspace cleanup, and nothing has been written to the watch. Once the
install step owns the device it is not cancellable, and every such step
(Preparing, Installing, Finishing) follows one rule: Cancel is not shown. After a failure in which
nothing was written, validated provider artifacts are kept for 7 days or until
the map is installed, keyed by package and artifact with their SHA-256. They
survive quitting the app: each kept download has a `record.json` under
`Caches/Terento/KeptDownloads/`, the launch check drops a record that is
expired, damaged or whose file is missing or of the wrong size (it contacts no
provider), and kept downloads over 16 GiB are removed oldest first, never those
of the running operation. A kept file is only input to the unchanged
installation path: availability, authorization, SHA-256 and source validation
run again before any write. While anything is kept, the Install maps page shows
"Kept downloads" with its size and Delete, which asks for confirmation and
removes every kept download from the Mac; it is unavailable while a download or
installation runs or waits for confirmation. A custom import is never kept. A device that disappears before any write (while the download runs,
while Install waits for confirmation, or during the pre-write check) keeps the
downloads validated so far the same way; a disconnect during or after a write
keeps only what that operation kept. When the Mac lacks space for a new
download, kept downloads of other maps are freed first. A pre-write read that
finds no Garmin with file transfer any more (snapshot -2/-3, typically after a
long download) says "Terento can no longer see your device." and offers the
reconnect wait; Try again (offered for
download, connection, pre-write check, write-start and authorization-check
failures) keeps the selection, rereads the watch and reuses them instead of
downloading again. Availability is rechecked and the coordinator revalidates
identity, version, size and SHA-256 before any write. When that pre-write
reread finds the watch on USB but cannot open its file-transfer session (the
snapshot result detection classifies as busy), it first retries that read-only
snapshot every 2 s, at most 6 times, as detection does, and counts the retries in
the failure context. Every map and contour of an installation rereads the watch
before its own write, and each of those reads has its own 6 retries, so a watch
still busy after an earlier map's write does not stop the rest; cancelling ends
the wait. If the session is still busy, apps newer than 1.3.0 record which
known apps that can hold a Garmin were running at that moment (the closed
`conflictingApps` codes of the failure context, `[]` when none; never a name or
path) and the advice follows that fact: a running app is named ("Garmin Express
may be using your device. Quit it, then try again."), and with none running the
watch itself did not answer, so it asks to unplug, restart and plug the watch
back in. Without the check (released clients through 1.3.0) it says the watch
may be in use by another app and asks to quit Garmin Express and similar apps.
It links the guide's busy-watch section, says no map was written only when no
earlier map or contour of the same installation was written, and the reported
failure code is unchanged. When that
stop comes before any map or contour of the installation was written (a busy
session after its retries, the snapshot no longer seeing a Garmin (-2/-3), or a
confirmed unplug, at the reads before the write), the failure dialog is replaced
by "Reconnect your device" shown on the page in place of the install progress,
under the page title "Waiting for your device" and with a waiting indicator
(it stays across the unplug and the sidebar is locked until it ends): unplug the watch, wait 5 seconds and plug it back in,
with Cancel and no other action; it names no map, because it is about the
device. Only a new connection after the unplug can
continue. The same watch (its local physical key) that is read again and whose
authorization has resolved starts the normal installation again exactly like Try
again: a new operation, every identity, authorization, inventory, storage and
preflight check from the start, and the kept download revalidated before any
write. A different or unidentifiable watch, an authorization that no longer
allows installing, 5 minutes without the same watch ready, or Cancel ends with
the failure dialog (Report issue included); if the watch never left, it shows
the original failure unchanged, otherwise what happened during the wait. The
wait announces its state to VoiceOver, and the update offer is never claimed
while it runs. In the GitHub (DMG) build that offer is one quiet line at the top
of Device ("Terento X is available" with What’s new, Later and Download), not a
dialog; it is claimed only when nothing is reading, writing or waiting. What the failure dialog shows (map, reason, safety line, help topic and the
prepared report) is captured when the installation fails. A disconnect resets
the engine's failure state while that dialog is open or about to open; the
dialog then keeps the captured failure instead of the generic "Installation
could not be completed safely.", and Report issue keeps its details. Try again
and Manage maps still depend on the live state, so they are not offered after
the disconnect. The
wait never touches the watch and the first stop stays reported as before;
apps newer than 1.2.2 report the wait to the first-run funnel
(`RECONNECT_WAIT`: `SHOWN` when it appears, then `RESUMED`, `CANCELLED`,
`TIMED_OUT` or `DIFFERENT_DEVICE`), which changes nothing in the wait. A disconnect keeps the downloads kept for Try again. A custom
import stopped that way (1.3.1) is kept too, for that one watch and no longer
than the wait: only the same watch, read again, gets it back as the selected
map, and the file is revalidated (size, SHA-256) before any write like every
import; any other end of the wait removes it. A watch still busy right after
the wait continued the installation does not wait a second time: the failure
dialog says what to do (quit the named app, or restart the watch). That rule
is bound to the one installation the wait started (1.4.0), so cancelling it
leaves the next installation free to wait again. Quitting
removes retained artifacts and a kept import. While maps are downloaded, prepared, written or verified, and during
Update and Remove, the app holds a user-initiated activity that prevents idle
system sleep; Quit during a device write asks for confirmation. The app has one
main window; reopening it shares the same engines and lifecycle model.

Before a download starts, Terento checks that the Mac's temporary and Caches
volumes have about 2.5 times the download size free. A full disk before or
during download, copy or extraction is reported as "Your Mac doesn't have
enough free space (needs X GB)", never as a connection problem. A provider
ZIP (Freizeitkarte, OpenTopoMap, MapRando) is inspected with one `unzip -Z`
listing before extraction: besides unsafe paths and symbolic links, an archive
that declares more uncompressed data than two full map images (2 × 4 GiB − 1
byte) is refused as an invalid package, one that declares more than the Mac's
volume has free is refused as not enough Mac space with the needed size, and
one whose sizes cannot be read is refused. The limit is a declared-size check,
not proof against a forged directory; the extracted map still passes the
existing size, identity, version and SHA-256 validation. The storage planner
keeps 1 GiB free on the device (`StoragePlanner.defaultSafetyReserve`): the
selected maps must fit with that reserve left. When they do not, the storage
summary says so in numbers ("Not enough space: the selected maps need X and
Terento keeps 1.07 GB free on the device, but Y is available. Free up Z or
select fewer maps."), and VoiceOver reads the same line. Downloads are
written in the chunks URLSession delivers instead of byte by byte, with the
same 64 KiB progress cadence, reviewed redirect policy, 30-second inactivity
bound and BBBike source-proof checks. Download files left in the temporary
directory by a crash (`terento-map-download-*`, untouched for an hour) are
removed at launch. Every map scan, including the one after an install, Update
or Remove, refreshes the watch's free space for the Device page and the storage
planner. A failed map read on a connected watch shows "Couldn't read your
maps" with Try again; a map read stopped by other work (not by a newer read or
a reset) ends the same way instead of staying on "Reading your maps", and
closing the custom map warning never stops a map read. When an install fails
after a map object was created, the original cause stays the primary message,
followed by "Reconnect your device. If the map is still on it, remove it in
Manage maps and install it again." and a "Manage maps" action; automatic
cleanup is still declined.
Remove reads the watch's file list before deleting in the bounded worker with
the bound of the last map read (60 s plus 30 ms per object), so a watch that
stopped answering ends Remove with the reconnect message instead of a silent
wait; the read and the deletion safety checks are unchanged. After a complete
installation the GitHub (DMG) build shows a secondary "Donate ↗" button beside
Eject device on Maps installed, the same link as About; nothing is counted or
sent, the donation unlocks nothing and App Store builds compile it out. A declined
cleanup is not a cleanup failure: the result, the installation report and the
Admin record keep the original failure code and context with
`cleanupAttempted=false` (clients through 1.0.0 reported `INSTALL_FAILED_CLEANUP`
and "a partial map may still remain", even when the map was complete). Manage
maps shows such a map as "Installation not finished" with Remove only.

The review Install action starts from idle. After successful preflight, the
engine continues automatically; its transient `awaitingConfirmation` phase is
processing, not a second executable Install action. Authorization, device
identity and pre-write safety checks still apply to the continuation.

Freizeitkarte, OpenTopoMap, MapRando and BBBike use the shared lifecycle.
BBBike, BBBike (Ontrail) and BBBike (OpenTopoMap) are separate map types from
one provider. All types of one region share Garmin tile numbers, so any two
same-region types conflict and cannot be installed together; the copy names the
installed type when Terento owns it. OSMapaPL has four
map types (Podstawowa, Ogonki, Light and standalone Warstwice contour lines),
each for Poland and Poland with border areas. Both coverages of one type share
one Garmin map ID, so they are never installed together; any other OSMapaPL
map of that type, an unreadable map file or another map with the same ID stops
the install, and nothing is removed automatically. The download must be the
single `gmapsupp.img` named by the catalog proof; size, CRC-32, header title,
release date and the MDR and MPS map IDs are checked on the Mac before
writing. Lucky Maps (catalog-v7 only, provider PAUSED until activated) publishes
raw IMG files whose header names only the file stem; the catalog proof binds
each file (map and optional `-ct` contour add-on) to its URL, size, title,
creation day and Garmin family ID, and the Mac rechecks size, header, MDR and
MPS family, area and publisher (and SHA-256 once published) before writing.
Lucky Maps answers a full download with one 302 to the same file name in
another folder on luckymaps.ch (the author's download statistics); from 1.3.1
the app follows exactly that one redirect. Any other target, host, file name
or a second redirect stops the download, as it does for BBBike, OSMapaPL and
OpenFietsMap, which follow no redirect. 1.3.0 refuses that redirect.
On rescan a Lucky Maps file is Terento's only through its exact manifest
record; the same bytes under another name stay an outside map. OpenFietsMap
(catalog-v6, provider PAUSED until activated) publishes GPS ZIP archives with
one `gmapsupp.img` beside readme files; before extraction the Mac checks the
archive's central directory (reviewed payload path, CRC-32 and size, only
reviewed side files, no second IMG), then the whole IMG's size, CRC-32,
header title, build day and MDR family ID. Its titles name the map, so an
OpenFietsMap file on a watch is recognized from its header. T-MZ
(catalog-v8, from 1.4.0, provider PAUSED until activated) publishes two ZIP
maps of Japan, "Japan" and "Japan with contours". Both share one Garmin map
ID, so only one can be on a device: the other is not selectable, and a T-MZ
file of the other style, an unreadable map file or another map with the same
ID stops the install before writing; nothing is removed automatically. The
archive is checked like an OpenFietsMap one, and only its `gmapsupp.img` is
installed, under a Terento-managed name; `gmapsupp_search.img` and the
licence file stay on the Mac. Every provider request names the app in its
User-Agent (`Terento/<version> (+https://terento.app)`). OpenTopoMap
and Lucky Maps contours are optional source-validated components, not a
Debug-only feature.
Compatible local IMG imports have no automatic provider update path.

Install Maps provides geographic and provider/type filtering, local search
(an exact name first, then names containing the text, then maps that only
cover it), retained selections and one-provider batches. A search that finds
nothing shows its message in the middle of the list area with a "Clear search"
button. Month-only provider
releases read "2026-03", like the other dates. Filtering uses a cached
presentation index and does not rescan the device. Manage Maps exposes current
owned-map lifecycle actions and exact valid external-map removal with
separate confirmation. About is opened through `Terento → About Terento`;
it offers a secondary "Check for updates" and a primary "Update" only once an
update is found; under "Map sources and licenses" a provider's licence text
stands alone when it repeats the attribution, otherwise both lines show.
Diagnostics contains sharing settings, with the same checkboxes as Install maps; its title is the window's
title bar only, and Diagnostics, About and Send Report share one window template (`TerentoUtilityWindow`): width 560, margins 24, section gap 20, height that fits the content, 16 pt section titles, 14 pt text and button height 40. The main window's title is hidden in its title bar only, and the
sidebar is set off by its background, without lines. The sidebar remains Your Garmin
(the page title of the connected watch), Install maps, Manage maps. UI layout and exact copy are reviewed visually; tests should
protect actions, state transitions, accessibility and data contracts.

Type and layout (2026-11-22): Terento.app bundles Inter and Instrument Sans
(`Resources/Fonts`, SIL OFL 1.1 with their licence files) and registers them at
launch, so the app shows the same faces as the website. Text uses only the six
`TerentoTypography` roles: page title 42, device name 28, lede 19, row title 16,
meta 14 and caption 12 (`run-app-typography-tests.sh` fails on any other text
size; SF Symbol sizes are icon metrics). A map row in Install and Manage maps
has the title, one metadata line (provider style, release), and, only when the
map is blocked or has a warning, the message on its own line in the colour of
the row's status icon. In Install maps an installed map has a check and
"Already installed" (or the update state with the installed release under it)
in the right column, the other style of a selected map says why it cannot be
added, and rows of another provider turn grey without fading. A region name
appears once in Install maps: when several maps have the same name (compared by
letters and digits only, without accents, so "Czech-Republic" joins "Czech Republic", and a
provider's whole-country "Germany (DEU)" joins "Germany"; parts such as
"Germany (North)" and different words such as "Balearics" stay apart), one
row with a chevron shows "7 maps · from 5,7 MB" (or "· 1 selected" / "· 1 installed")
and opens to one row per map, titled by provider or style and release with a
line on what that provider's map is for (the lines live in the app, so a new
provider shows only its name); a search that leaves one region opens it at once.
Selection rules do not change. Lines separate rows only in the long Install maps
and Manage maps lists; the short lists (Ready to install, Installing maps, Maps
installed) use spacing. Icons, checks and titles of every map row and of the
Maps installed card share one grid: inset 4, icon column 24, gap 9. A BBBike style has one name everywhere:
"BBBike (OpenTopoMap)", and every Manage row starts with its provider or style
("Freizeitkarte · 2026-09 · 4 MB"). Manage maps lists provider maps as one
list without provider headers; Imported maps, External maps and Garmin keep a
group header on the same left edge, and Update and Remove are 36 pt high. Install maps opens and closes the import
panel with "Import map file", a quiet header button left of Refresh in the
same style (selected look while open), so Refresh sits on the same right edge
as on Manage maps; "Delete" for kept downloads is a text button like Remove, and
Storage ("14.77 GB available · 0 maps selected"; with a selection "1 map · 4.07 MB
selected · 14.77 GB available after installation") shares the footer row with
Continue.

## Safety and verification

Ownership requires BOTH an approved managed filename and the exact file in the
local device manifest. Garmin maps, GMA/UNL and protected system files remain
read-only. A valid IMG with no identified provider may be removed explicitly,
including an unowned file with a Terento-style name. Each external row represents
one exact file; separate confirmation and a fresh live identity/header check are
required. Invalid/unreadable images and ambiguous multi-file targets remain blocked;
recognition never confers ownership. Protected filename checks apply in both
Swift and the native delete bridge.

BBBike inventory joins both fixed description fields and recognizes the complete
source path, style and BBBike.org marker, corroborated by its binary creation
date. An old exact manifest entry without BBBike context can then be recognized;
a truncated path/style is never guessed. Duplicate or contradictory contextual
records do not grant ownership.

Removal content check (inside the native delete session, after the exact live
object is resolved and before `DeleteObject`):

- Terento-managed map with a recorded removal proof (Remove and Update's
  old-map removal): only the recorded sampled regions are read. At install or
  update time, after the written object passed its verification, Terento records
  in the local manifest entry a format-1 proof computed from the validated local
  artifact in one pass that also re-hashes the whole file against the recorded
  SHA-256: 32 non-overlapping 65,535-byte regions (2,097,120 bytes; maps up to
  that size are covered completely), always including the first region with the
  `DSKIMG`/`GARMIN` header and the final bytes, the other 30 spread one per equal
  stratum by a seed derived from the artifact SHA-256, plus the SHA-256 of the
  concatenated regions. The native mutation authorization carries the plan and
  digest; the bridge validates the exact geometry itself, reads each region from
  the object resolved in the same session (unique `/GARMIN` entry, filename,
  size, storage, parent folder), checks the IMG header, compares the digest, and
  re-confirms the same object handle, name and size before the authorized delete.
  Any mismatch, read error, malformed or partial proof refuses the delete
  exactly as before; it never falls back to another check. This is sufficient
  because the proof is not a claim about an unknown file: it binds the exact
  object Terento itself wrote, verified and recorded on this Mac to sample
  digests of those same bytes, and the same-session identity checks are
  unchanged. A same-name, same-size replacement that differs only outside the
  sampled regions is not detected by this check; the ownership, identity and
  protected-file rules still apply. A 434 MB map is read as about 2 MB instead
  of 434 MB (the fake-libmtp harness reads 2,097,120 bytes in 32 requests instead
  of 434,000,000 bytes in 6,624).
- Terento-managed map without a proof (entries written before this format, a
  proof that does not exactly match the entry's size and SHA-256, failed-install
  recovery records): the full SHA-256 of the object, as before.
- External (not Terento-managed) map: always the full SHA-256 of the object
  confirmed by the user; the native external delete refuses any sampled proof.
- Ownership imported from a Terento ownership file (for example a map
  installed by the other distribution of the app on this Mac): the import
  already reads the complete map from the same watch and requires its SHA-256
  to equal the exported record. The removal proof is computed from exactly
  those verified bytes and recorded with the recovered entry, so a later Remove
  or Update of that map uses the sampled check instead of a second full read.
  A map this copy of Terento neither installed nor imported, and an entry
  written before proofs existed, have no proof and keep the full read; a proof
  cannot be created for them without reading the whole map once.

The manifest change is additive: `removalProof` (`format`, `regionLength`,
`offsets`, `sha256`) is optional per entry. Older entries decode unchanged, are
re-encoded without the key, and an unreadable proof leaves the entry readable
with the full check. Older app versions ignore the field.

A safe update downloads and validates the replacement, checks space for both
versions, uploads and verifies the replacement, then removes the old owned
version. Insufficient space stops the update. Interrupted transfers must not
remove a known-good version. The update does not create a persistent local
backup; the existing device object is the recovery boundary until the new
object is verified. Recovery records retain exact created-object
identity; cleanup never expands into heuristic deletion. Update records the new
object before sending it and removes that record only after the manifest is
reconciled or the new object is cleaned up, so an unplug after the old map is
removed leaves the verified new map recoverable. Remove of such an incomplete
installation deletes only objects a recovery record matches exactly (path,
filename, size); a managed map in the same row, such as the old map of an
unconfirmed update, is kept. The write profile is
bound from the live Garmin USB identity and read-only `/GARMIN` inventory; it
does not contain a model allowlist.

Safe Update content checks (the transaction order is unchanged: installed map
checked, protected baseline, write, new map verified while the old map is still
installed, old map removed, protected final inventory, manifest):

- Installed map, before anything is written. The method is chosen from the
  local record before any device read and is never switched afterwards:
  - Terento-managed entry whose recorded removal proof exactly matches the
    entry's size and SHA-256 (format-1 geometry) at `/GARMIN/<managed name>`:
    one native read-only session validates the live device, resolves the exact
    object (one regular file of that name and recorded size in the single
    `/GARMIN` folder of the bound storage), reads only the 32 recorded regions,
    checks the `DSKIMG`/`GARMIN` header and the recorded digest, and re-resolves
    the same handle, name and size; a header read then checks the IMG
    provider/region and version. A 434 MB map is read as 2,097,120 bytes.
  - Entry without a proof (maps installed by earlier versions), a proof not
    bound to the entry, or anything else: the whole object is read and its
    SHA-256 compared with the record, as before.
  - A sampled content mismatch blocks the update exactly like a full SHA-256
    mismatch (`UPDATE_FAILED_METADATA_MISMATCH`); a changed identity or a read
    failure blocks as well. Nothing is written, and a failure is never retried
    as the other method.
- New map, after the write and before the old map is touched: the sampled
  read-back fresh installation uses (same settle, bounded worker, exact
  managed name and size, the first and last 4 MiB plus up to five regions
  spread by the artifact SHA-256, compared byte for byte with the validated
  local artifact; every planned region must match), then the IMG identity and
  version of the written object. Any failure cleans up only the new object as
  before and keeps the old map installed. A 434 MB map is read as 29,360,128
  bytes instead of 434,000,000.
- Read-back request size: sampled read-back regions are read with at most
  1 MiB per `GetPartialObject` on every Garmin (owner decision 2026-11-22;
  the fēnix 8 AMOLED keeps odd lengths, 1 048 575 bytes). Owner probe
  2026-11-22, fēnix 8 AMOLED firmware 24.20, read only: 64 KiB and 256 KiB
  requests each took about 0.5 s (0.14 / 0.57 MB/s), 1 MiB requests about
  0.14 s (6.8–7.8 MB/s); on firmware 23.39 (2026-10-10) every size read about
  1.7 MB/s. Only the fēnix 8 AMOLED was measured. Every planned byte is still
  read and compared. Recorded 65 535-byte proof regions and full-object hashes
  keep 64 KiB requests. finishing.log records `region_timing` per region and
  `read_timing` per read-back (chunks, bytes, watch time, slowest chunk and its
  offset, local read time, MB/s).
- Old-map removal keeps the removal content check above, and the new entry
  records its removal proof from the validated local artifact as before.
- Residual limitation, the same as for fresh installation and removal: a
  same-name, same-size installed map that differs only outside the recorded
  regions, or a write corruption of the new map only outside the compared
  regions, is not detected by these checks. Ownership, exact identity,
  protected-inventory and authorization rules are unchanged.
- Measured with the fake-libmtp harness (`run-native-fast-update-tests.sh`), a
  434 MB managed update reads 33,554,368 content bytes over MTP (2,097,120 +
  29,360,128 + 2,097,120) instead of 870,097,120 (434,000,000 + 434,000,000 +
  2,097,120); inventory and header reads are unchanged. The local finishing
  trace (and the issue report's filtered trace) records
  `update_current_check method=sampled|full bytes=…`,
  `update_new_check method=sampled regions=… bytes=…` and, for every removal,
  `removal_check method=sampled|full bytes=…`; only the method and counts, never a
  path, name or handle.

Manage maps shows a determinate bar, percentage and current action throughout
Update. Downloading and Installing retain their byte counts and transfer speed.
Preparing reports completed package checks and measured local hashing; Checking
combines local source validation with the measured content check of the
installed map (its recorded regions, or the full read and hash without a
proof). Verifying separately reports the measured sampled read-back of the newly
written map. Checks that end within the 5-second warm-up show no time estimate.
Removing old reports measured content verification before deletion (the
sampled removal proof, or the full read without one), and
Finishing advances through the existing confirmed checks. Each
percentage belongs to its displayed stage, not the whole update or time remaining.
Stage weights allocate work; they do not predict duration. ZIP extraction, device
inventory and the deletion command itself do not expose intermediate completion, so
progress holds at the last completed checkpoint with an action description until
the call returns. Unknown download lengths show an empty bar without a
percentage until a total is known; no timer fabricates progress. Install steps,
Manage rows and the storage meters share one 6 pt capsule bar
(`TerentoProgressBar`); a percentage appears only for a measured value above zero,
so a step that has measured nothing yet shows the bar without "0%". The install
Finishing step chains several waits and only one of them is measured: while the
transferred map is read back ("X of Y checked") its bar follows the checked bytes
(0-100 %); the other waits show an indeterminate bar. While a
provider package is being resolved, before its download starts, the install step
list shows Downloading as the current step; it is never drawn as complete and then
current again. The engine's reported phase is unchanged. Device safety checks and mutation order are unchanged.
Remove and Update's old-map removal reserve 20–90% for the content check
immediately before deletion (the recorded sampled proof of a managed map, which
usually ends before the 5-second estimate warm-up, so no time estimate appears,
or the full SHA-256 read otherwise). The internal C bridge reports bytes read
without changing read sizes, content/identity checks or authorization. Read
completion is not deletion success: hash or target mismatch still prevents the
destructive call. Remove reads “Removing” through the content check and the
deletion, then “Checking” while it confirms the map is gone, with the same
Interactive Primary bar as Install; a confirmed removal shows “<Map> removed.”
for 4 seconds above the list, and VoiceOver announces it. The list stays on
screen during the rescan that follows: the removed row fades out (no animation
with Reduce Motion), and "Reading your maps" appears only while there is no
list yet. Whenever a rescan keeps the list on screen (after Remove, or on opening
Manage maps, after an install or Refresh), the rows keep their buttons and Refresh stays
in place, all disabled until the new list is read, and the Device page's spinner with
"Reading your maps…" stands next to Refresh. While Remove or Update runs, the other
Update/Remove buttons and Refresh are disabled. A button drawn disabled is disabled: the
action itself refuses to run while a read or another operation is running, so a click
never opens the Remove or Update dialog then. Every dialog has one short
title, at most one essential line and at most two buttons with one- or
two-word labels that never wrap (Report issue, Send report and Help
are text links). The Remove dialog is the title "Remove <map>?" alone, centred
on the trash icon, with Cancel and Remove; Update is "Update <map>?" with the
one line "The current map stays until the new one is verified." and Cancel and
Update. There is no "can't be undone" line: a removed map can be installed
again. VoiceOver names each row action with
the map and provider ("Remove Lithuania, MapRando"). At 93%, the UI says “Confirming the map was removed”; repeated
inventory checks hold that value rather than increasing it for each retry. Only
confirmed absence completes removal. The existing settle delays and retry limits
are unchanged.

The confirm step has a time limit (1.3.0, owner QA 2026-11-22): the same bound
as the read before the delete, 60 s plus 30 ms per object last seen, at most
600 s. Its rescans run in the bounded helper, like that read, and each one gets
only the time left. When the limit is reached the row shows the existing failed
state ("The Garmin device could not be rescanned after removal."), no further
rescan starts, the delete is never repeated, and the watch is read again. Each
Remove step (start, check and its helper, delete, confirm start, each confirm
attempt and its helper, confirm end, result) is logged with its time in log.txt
("MAP REMOVAL ...") and in finishing.log (`removal_step`, `wall=` epoch
seconds). Remove state is kept only in memory, so after a relaunch Manage maps
shows the watch as read, with no stale "Removing" row.

This change is a candidate for the next app release; automated tests do not replace
a real-device large-map update acceptance check.

Remote transfer verification uses the implemented bounded sampled-read policy;
it is not a claim of a whole remote-file SHA-256. Sample workers have a
120-second advancing-byte inactivity limit and a 600-second absolute limit.
Only strictly increasing validated progress renews inactivity. Cancellation
reaps the owned child before releasing its lifecycle lease.
Connection/inventory and readback failures may still require physical reconnect.

One read-back failure is repeated automatically. When the fresh read-back
session opens and resolves the exact written map but a planned sample cannot be
read (`terento_map_verify` -9), the parent waits 5 seconds and runs the same
sampled read-back once more in a new bounded worker, and therefore a new USB
session (`SampledReadBackRetryPolicy`). The wait and the second attempt share a
120-second bound inside the 600-second verification limit. The method, the
planned regions and the validated local artifact are unchanged, and the repeat
sends no write and no delete. Its session is opened by the ordinary native
open, which re-checks the device and the exact object and, on every model
except USB product `51b8`, may reset the USB link when the first open attempt
fails, as any other session open does; the repeat adds no reset of its own.
A match on the second attempt is the normal verified result. A mismatch (-11),
an unopened session (-8), a changed identity or a second read failure ends the
verification exactly as before. Workers never repeat a check themselves, and no
other USB failure is repeated.

A read-back makes at most one repeat in total, so at most two USB sessions per
written map. The earlier single repeat after a completed metadata lookup that
did not find the exact object (1-second wait) shares that count with the -9
repeat: after either one, every failure is final. A failure after a repeat
carries `retryCount` 1 in the existing failure context. A repeat that passes is
written to the local finishing trace (`readback_repeat_succeeded` after the
`readback_failed` line that names the reason) and is not reported to the server: counting successful repeats there
needs a backend-first decision. `SampledReadBackRetryPolicy.run` is the whole
loop with an injected clock and wait, and is tested with a scripted device.
This applies to fresh installation and to the new map of an Update, which share
the read-back. Real-device confirmation of the repeat is required before
release.

The detection snapshot and the map scan's snapshot, inventory and map-header
reads also run in that bounded worker, so a stalled watch can no longer hold the
operation gate indefinitely. The detection snapshot has a 90-second bound. Scan
inventory allows 60 seconds plus 30 ms per object seen by the previous inventory
of the same watch, at most 600 seconds (600 seconds before the first
observation); header reads add 5 seconds per map. When a bound is reached the
worker child is ended, the gate is released and the user sees "The watch stopped
responding. Unplug it, wait 5 seconds, plug it back in." Later reads of that scan
fail immediately instead of retrying file by file. What is read is unchanged; the
detection IPC carries the device descriptor and serial inside the private,
per-operation worker directory, which is removed afterwards. USB presence probes
stay in-process because they only read the USB device list.

Stalled reads (1.3.0, owner QA 2026-11-22). libmtp gives every Garmin
`DEVICE_FLAG_LONG_TIMEOUT`, so one USB transfer may wait 60 seconds and the
closing CloseSession another 60. A watch that stopped answering therefore never
ended a read itself: the app's bound ended the helper in the middle of a
transfer. Read-only sessions (detection snapshot, inventory, map headers) now
shorten the per-transfer timeout to 20 seconds after OpenSession (libmtp's own
timeout for devices without the long-timeout flag; bundled libmtp extension
`read-timeout-v2`, see `Packaging/NativeDependencies/README.md`; from v2 a
directory listing stops at the first object after a timeout instead of waiting
it out once per remaining object, which held "Preparing" for ~14 minutes on a
watch that stopped answering in the 1.3.1 hardware test). When a
transfer times out the helper releases the USB interface without CloseSession
or reset, so nothing more is sent to the watch, and returns
`TERENTO_MTP_READ_STALLED` (-27), which is classified like a reached bound. A
stalled GarminDevice.xml read now fails the snapshot instead of letting the
next read open another session to the same watch, and a stalled map-scope walk
does not fall back to the full walk. Opening a session, writes, deletes and the
sampled read-back keep libmtp's timeout.

After such a stall (`TERENTO_MTP_READ_STALLED`), the connect read and the map
scan repeat the read once in a new
helper and USB session, after a 2-second wait (owner decision 2026-11-22,
`StalledReadRepeat`; one repeat per connect read and per scan). A helper that
reached its own bound is not repeated (2026-12-05): inside a session the
20-second limit ends a silent read first, so the bound is reached only while
the session is opened, and a second helper would wait the same bound again.
The install-path reads, which run in the app process, follow the same idea
without repeating anything: a session open that failed only after 10 seconds
or longer is reported instead of retried as a busy watch
(`MapEngine.readInitialSnapshot`), and after a stalled or slow-to-open header
read the remaining file-by-file header reads fail at once
(`UnresponsiveWatchReadGuard`). Only if that
fails too does the user see the existing "stopped responding" message, and the
first stall is what is reported even when the repeat could not open the watch
(busy). Opening the repeat's session is the ordinary native open, which may
reset the USB link on models other than USB product `51b8`. Writes, deletes,
Remove's checks, the install-path reads and the read-back are never repeated by
this rule. In the 2026-11-22 incident a replug did not recover the watch and
only a watch restart did, so the repeat is not expected to fix every stall.

Each connect and Manage maps read step is logged with its time in log.txt
("MAP READ ...") and finishing.log (`map_read_step`, `wall=` epoch seconds):
`scan_begin`/`scan_end` (outcome, elapsed, objects), each helper read
(`connect_snapshot`, `scan_snapshot`, `scan_inventory`, `scan_headers`, with
`_begin` timeout and `_end` outcome `ok`, `failed`, `timed_out` or `stalled`,
elapsed, objects or files) and `connect_repeat`/`scan_repeat`. The helper's own
native lines add `device_xml_begin`/`device_xml_end` and `read_stalled` for the
snapshot. Fixed labels and numbers only.

For issue #222, a local follow-up now classifies a pre-write inventory worker
timeout as preflight MTP-read failure instead of verification failure, records
the measured bounded wait, and never starts upload when inventory has not
completed. The pre- and post-write inventory worker bound scales with the
object count of the baseline inventory: 60 seconds (libmtp's LONG_TIMEOUT)
plus 30 ms per object, at most 600 seconds. A heavy watch with years of
activities and music (about 12,000 objects) therefore gets about 7 minutes
instead of a fixed minute; this is not a model-specific USB workaround. These
reads now use the map scope described under "Map-scope protection inventory"
below, so the bound (still derived from the full scan count) is an upper limit
rather than an expected duration. Local sanitized
trace markers separate session open, file-list read, session close and native
cleanup. The initiating 091e:51b5 hardware stall remains unproven pending a
controlled failing/successful-model retest.

Installation/removal evidence is model-specific. On 2026-10-02, the owner
confirmed **BBBike Update — PASS** and **MapRando Update — PASS** on Garmin
fēnix 8 47 mm AMOLED using beta.15 build 37 after a Migration Assistant transfer
to another Mac. This is owner-reported hardware evidence, not independent
verification or evidence for other models/variants. Two real newer-release
update checks remain: **Freizeitkarte** and **OpenTopoMap**. These results do
not establish the cause of the earlier update-blocking message or confirm a
code fix. No new release or API deployment is implied. See
[historical evidence](../../history/README.md).

## Catalog and privacy contracts

The current app uses `/maps/catalog-v8.json` (1.4.0 and later: v7 plus T-MZ);
1.3.1 uses `/maps/catalog-v7.json` (v6 plus Lucky Maps); 1.3.0 uses `/maps/catalog-v6.json` (v5 plus OpenFietsMap, never Lucky
Maps, whose download redirect 1.3.0 refuses); 1.1.0 to 1.2.x use `/maps/catalog-v5.json` and 1.0.1 used
`/maps/catalog-v4.json`. Legacy v2 to v7 routes retain
provider sets understood by older clients. The full bundled fallback is a
native decoder projection; it must not be silently rewritten into an API schema.
See [shared contracts](../../contracts/README.md).

The remote catalog is accepted per package: incompatible packages are omitted
and counted (`catalogDroppedPackageCount`) while every other map stays
installable. An incompatible catalog document keeps the local list browsable,
shows "Update Terento to install maps from the current catalog" and blocks
downloads with an update message instead of "check your connection"; a real
network failure keeps the existing local-catalog fallback. Connect and the
five-minute refresh share one load, merge and validate path, and the refresh is
skipped while the review or install step is open, so selections are not pruned.

Maps come directly from provider infrastructure. The server catalog no longer
lists russia and Crimea packages or maps whose IMG exceeds the FAT32 file limit,
and neither does the bundled fallback (`scripts/build-bundled-map-catalog.py
--check`). The app still withholds canonical russia and Crimea packages from any
catalog before workspace creation or HTTP acquisition. Existing device files
remain protected.

Manifests and device identifiers stay on the Mac. Compatibility and map-use
reports are privacy-minimized and enabled by default; either stream can be
turned off in Diagnostics. Custom maps contribute compatibility evidence and
eligible common fresh-install totals, but no provider-download event or guessed
catalog geography.
Strict `-local` labels keep local-test events outside public aggregates.
Report issue opens a user-reviewed GitHub draft; raw logs are not automatically
uploaded. "Send report" (failure dialog, Diagnostics, Help menu "Send Report…") is the
alternative without a GitHub account; see "Support reports" below. App updates use metadata checks and an explicit official-download
handoff, never silent application replacement.

Map-use delivery drains events appended during an in-flight upload before
reporting the queue uploaded. Retryable failures retain the queue and use the
existing bounded retry schedule. A non-retryable HTTP 4xx rejection parks only
that event (status, count, time and build are kept locally) and later events
continue in order; parked events are retried only by a new app build or after a
24-hour back-off, a bounded number of times, and expire with the 24-month
retention window. Compatibility/update diagnostics use the same parking rules.
Opt-out clears pending and parked events and stops the sender before another event is sent.
Telemetry queues, diagnostic stores and the compatibility-status cache are written with
`completeFileProtectionUntilFirstUserAuthentication`: still encrypted at rest, but writable
while the screen is locked, so a long operation that finishes on a locked Mac keeps its
results instead of failing the write.

The first-run funnel producer (`Telemetry/AppFunnelTelemetry.swift`, schema v1,
`POST /app-funnel/events`; meaning owned by `contracts/APP_FUNNEL_CONTRACT.md`)
records pre-install outcomes under the device-compatibility reporting
preference: device connect, resolved authorization (with the normalized base
model), catalog load result (`REMOTE`, `REMOTE_PARTIAL` with the dropped package
count, `BUNDLED_FALLBACK`, `UPDATE_REQUIRED`) and Install presses refused before
any device write. Three outcomes also carry the closed measurement fields of the
contract: a busy connection sends which listed apps were running and whether macOS
reports another process on the watch's USB interface (never which process); a
Garmin that is not in file-transfer mode sends its USB product ID and interface
kind; the bundled fallback sends why the current catalog was not used. They come
from the Mac's own app list, USB registry and the failed catalog request, with no
request to the watch. The session ID is random per launch and memory-only; at most one
event per stage, outcome and base model is queued per session in a durable outbox
with the shared parking rules. Turning off compatibility reporting clears it.
Connect outcomes are inferred from Device state until the connect classifier
calls `AppFunnelTelemetryController.recordDeviceConnect` directly. The API route
must be deployed before a release ships this producer; until then the route's
rejection parks events without affecting other telemetry.
A response already in flight cannot restore the opted-out status. This does not
add cancellation/interruption events or reconstruct missing historical outcomes;
a download start without a received outcome is not proof of a failed download.

### First-run additions (rc.1/build41)

- **Support reports** (`Diagnostics/SupportReport*.swift`, `POST /support/reports`,
  schema v1; meaning owned by `contracts/SUPPORT_REPORT_CONTRACT.md`). The sheet
  shows exactly the JSON that Send uploads: the structured form of the sanitised
  GitHub report (unknown values omitted, never "Unavailable"; no serial, Unit ID,
  account, local path, raw log or file content; the Diagnostic ID and
  `Transport: MTP` line are not sent) plus an optional description of at most
  2000 characters. The JSON sits under "Show technical details", open from the
  start when no plain line stands in for it. One plain line above the JSON says what failed and when
  ("Last saved report: removing Andalucía failed · 2026-11-19 20:35", local
  time), or "No saved report."; it comes from the map name and failure time kept
  in `failure-report.json` (older reports without a name say "a map"; without a
  time they use the file's save time, which is when that failure was saved) and is not part of the payload, whose `createdAt` is when the window
  opened. Nothing is sent before Send, and sending does not depend on
  the sharing toggles. The reply's reference is shown ("Report TR-XXXXXX sent");
  409 resends once under a new id; 429, 503 and network failures keep the report
  in `Application Support/Terento/support-report-unsent.json` and offer Try
  again with the same id. Saved failures keep their structured fields in
  `failure-report.json` beside `failure-report.md`, so the Diagnostics and Help
  menu entry points send the full report; without one only `macOSVersion` and a
  chosen category are sent, except "Connecting the device", which also sends
  what this launch knows about the latest connection attempt
  (`SupportConnectionFacts`, filled by `DeviceEngine`: `CONNECT_<funnel outcome>`,
  native code, detection class, the watch as read, Garmin on USB, fixed names of
  apps that can hold the device; apps newer than 1.2.2, existing fields only). A failed read of the watch's maps ("Couldn't read your maps") saves
  a `CONNECTION` report with the watch, `MAP_SCAN_FAILED`, the native code and
  the detection class; a map catalog that could not load saves none, and a
  refresh after an operation keeps that operation's report. `-local` builds are marked by `releaseLabel`. The
  API must be deployed before an app that sends reports is released.
- **Help links.** `Errors/TroubleshootingHelp.swift` is the only mapping from
  connection outcomes, authorization verdicts, catalog/acquisition errors,
  storage, post-write and Update/Remove states to the anchors of
  `https://terento.app/guides/troubleshooting/` (English URL). Links reuse the
  existing app referral parameters (`utm_source=terento_app`,
  `utm_medium=referral`) with `utm_campaign=app_troubleshooting` and
  `utm_content=<anchor>` (Help → Troubleshooting uses `help_menu`), followed by
  the `#<anchor>` fragment; no model, version or id is added. To keep the
  interface uncluttered, a "Help" text link (never a primary button) appears
  only for problems: inside error dialogs (currently the installation failure
  dialog), in the Diagnostics window's send-report help, and inside the Connect
  page's help box (a live attention state, a final failure or the "Still not
  showing up?" steps, linked to that cause's section by
  `TroubleshootingHelp.connectHelpTopic`). Plain waiting and connecting, the
  Device verdict, catalog notices, the review step, Manage maps rows, the
  scan-failure card and the support report sheet show no Help link;
  Help → Troubleshooting stays available from the menu.
- **Install selection guidance.** Every selectable map row shows the catalog
  download size and "about N min" ("Download 412 MB · about 7 min") from the
  median of the last five measured download speeds on this Mac (30 days, local
  only) or a conservative 1 MB/s. The size and the estimate each stay on one
  line and keep a 14 pt inset from the list's trailing edge, clear of the
  overlay scroller. The row checkbox has a Text Muted border (3:1 or more on
  every row background); VoiceOver still reads it as a checkbox. While no map on the watch is managed by
  Terento (first map selection only), the locale recommendation is also
  highlighted with "Recommended for your region" (never selected
  automatically). The keep-connected line appears only on the Installing
  screen, and "Choose maps from one provider at a time." sits in the map count
  row under the provider filter. The recommendation is every
  provider's map of the whole country of the Mac's locale region
  (`MapRegionRecommendation`), listed first: a catalog row with country codes
  must be a `country` row for exactly that country, and a row without codes
  must be named as the country itself, so subregions ("Germany North",
  "Bavaria") and multi-country maps ("Alps") are never recommended. It uses
  only the locale region; no location access, and nothing is sent.
- **Resumed downloads.** A provider download that fails or is cancelled after at
  least 1 MiB is kept for 7 days (the retained-artifact lifetime) when the server advertised byte ranges with
  a strong validator (non-weak ETag or Last-Modified), sent no content encoding
  and did not redirect to another host. Try again sends `Range` and `If-Range`;
  a 200, changed validator, size or host, 416 or malformed range restarts from
  zero. BBBike source-proof downloads are not resumed. Final size, identity,
  version and SHA-256 validation is unchanged. A partial file survives quitting
  the app: its bytes are confirmed on disk when the download stops, on quit and
  every 64 MiB, and the next launch continues from the confirmed bytes (a force
  quit loses at most the bytes since the last confirmation). The launch
  scavenger removes stale files that have no record. A dropped, stalled or offline
  connection (timeout, connection lost, no internet, host unreachable) is retried
  automatically after 2, 5 and 15 seconds, resuming the same way, before the
  error is shown; HTTP answers, validation failures, a full Mac and cancellation
  are never retried. A failed download sends a coarse `failureReason` with its
  DOWNLOAD_FAILED map event (for example `TIMED_OUT`, `OFFLINE`,
  `PROVIDER_SERVER_ERROR`, `SOURCE_INVALID`; see `contracts/map-event.schema.json`).
- **Time left.** "About N min left" is shown only for measured phases (download,
  device write, read-back, Update/Remove content checks) after a 5-second, 2 %
  warm-up, from a smoothed measured rate; it disappears after 15 seconds without
  progress and never appears for checkpoint-only phases.

These are local changes, not release or hardware evidence.

## Build and automated validation

Use Xcode with Swift 6 and macOS 13+ SDK support. The development SwiftPM bridge
uses libmtp/libusb from Homebrew or `LIBMTP_PREFIX`; distribution uses bundled
libraries. Node.js 22 is required for cross-component checks; backend tests use
Python 3.12/3.13 and the declared test dependencies.

From the repository root:

```sh
swift build --package-path app/TerentoCore
Tests/run-app-tests.sh
Tests/run-native-tests.sh
```

The app suite owns UI wiring contracts. The native suite owns device safety,
provider acquisition/identity, manifests and lifecycle behavior. The diagnostics
runner compiles a `TERENTO_TESTING`-only task observer so tests await the real
automatic upload rather than sleeping for a guessed 180 ms. The observer is
absent from app builds; no production retry policy is changed. Map-statistics
tests similarly observe real record/send task completion and hold one fake
response until a terminal event is durably queued. They cover queue draining,
retry exhaustion, permanent failure and opt-out during delivery without using
real telemetry endpoints.

Filter timings are always reported. For a controlled-machine performance gate,
set `TERENTO_ENFORCE_FILTER_BENCHMARK=1` when running the native map-selection
runner; the p95 threshold remains 16 ms. Functional and fixture checks always run.
See [test and CI policy](../../Tests/README.md) for selection and failure evidence.

## Developer hardware tools

`run-write-test.sh` and `run-interruption-test.sh` are developer-only tools.
They require explicit authorization for the exact device operation; never run
them as ordinary CI or infer general map compatibility from them. Read each
script's guard and target description before use. A failed exact-target check
must stop, not trigger broader cleanup.

For an authorized connection check, close other MTP clients, launch Terento,
connect the watch, inspect exact model/variant/firmware and storage, then check
disconnect/reconnect behavior. Automatic connection is the current app flow;
old “Read device” prototype instructions are not current UI. On-watch map
visibility/usability and other-provider update acceptance require separate
hardware evidence; the BBBike result above remains owner-reported.

## Exact-model diagnostic metadata

The XML reader accepts the official namespaced GarminDevice v2 `Device` root
and the legacy `GarminDevice` root, and independently extracts Model/Description
and Model/PartNumber,
including when the local Unit ID is unavailable or invalid. Existing local
identity keys, ownership and install/update/remove sequences are unchanged.
Write profiles are now live-bound and model-neutral; a missing XML document
preserves valid MTP DeviceInfo.
AMOLED/MicroLED/MIP, Solar and inReach are separate reported properties;
missing words do not mean false. Technical originals appear in Diagnostics
only in Debug builds with a `-local` release label. Public Diagnostics keeps
sharing controls and delivery status without connected-device technical fields;
the bounded API report fields are unchanged.
Opening Diagnostics neither sends a report nor starts a device operation.

Model labels and catalog IDs have no compiled per-model identification rules.
The client fetches public catalog v2 without uploading device observations,
then compares original model/size/screen/features conservatively. Shared or
missing variant evidence cannot assign a unique exact catalog ID for
model-specific diagnostic linkage. That linkage rule is separate from write
authorization, which matches a base model and evaluates Maps capability across
all remaining candidates. Catalog-derived screen properties are labelled
separately from MTP/XML observations; a submitted catalog ID remains a hint,
not identity proof. API failure preserves raw device metadata. The local
Map Manager registry is presentation/classification evidence, not a write
allowlist; native write permission comes from fresh API catalog authorization.
Historical manifest naming is frozen in the storage layer and is never a
model-identification source.

The existing v4 event queue sends bounded optional model and component-outcome
fields, with the existing diagnostic opt-out and local-test partition. The API
must accept these additions before releasing the app. The published release
remains whatever the canonical update manifest records. A read-only Mac-side
observation of fēnix 8 47 mm
received original XML AMOLED text and code 006-B4536-00; this is metadata
evidence for that watch, not other variants or map lifecycle acceptance. Map-operation safety
regressions remain required; no new install/remove hardware test is introduced.


### Device display labels

Connected-device headings format model names for display only; the model keeps
Pro, generation and size-family suffixes, while size, screen, Solar and inReach
appear in the subtitle in that order. Supplied special editions remain visible.
Commas separate variant facts; firmware remains a separate subtitle segment.
Missing specifications are not inferred from model names. This formatting does
not alter identity/evidence strings, catalog matching, local manifest keys or
installation authorization. The Map Manager registry includes the officially
documented fēnix 9 family; exact-model public evidence remains independent.
That local registry is presentation evidence, not a native write allowlist; it
never disables a server-approved Install action and is hidden on the Device
page once the watch is ready for maps.
The install/update path requires fresh API catalog authorization before
acquisition and again before writing. It matches a normalized base model and
filters candidates only with reliable variant facts. Conflicting variant
evidence broadens the candidate set rather than denying authorization; the
Maps capability of all remaining candidates determines the result. Unknown
base models, mixed or unknown candidate capability, and unavailable policy
remain pending/fail closed. See the [tracked authorization contract](../../contracts/INSTALLATION_AUTHORIZATION.md).
While the map read that follows every connection is running, Install maps and
Manage maps are disabled and a small spinner with "Reading your maps…" beside
them says why.
After connect the Device page shows the verdict with text and an icon only
while the watch is not ready: "Checking…" while the policy is resolving (never
a connection error), "Not yet enabled for this model" for PENDING/unknown/ambiguous models (browsing
stays available and Install maps is labelled), "Not available for this model",
or "Couldn't check" with Try again when the policy could not be fetched. An
approved watch ("Ready for maps") shows no badge: the "Connected and ready."
subtitle and the sidebar status already say so. The
five-minute catalog timer re-resolves an unavailable policy. A decision fetched
at download time is applied to `DeviceEngine`, so a rejection is shown on the
review page instead of silently returning to it. These are presentation and
retry changes only; the authorization rules are unchanged.
The Device page shows no public compatibility tier (Testing, Tested, Supported,
Verified): the tier counts shared successful installations, which proves write
and read-back but not that the device shows the map, and it is not a support
badge. The tier stays in the Compatibility API, Admin and diagnostics logs.
The Done page has no subtitle. One result line with a green check says what is
on the device: "<map> is on your Garmin" with the provider, release and size
under it, "3 maps are on your Garmin" above the list of those maps, or "2 of 3
maps are on your Garmin" above the maps that were installed when the
installation stopped before its last map, with a separate "Not installed:
<map>" line naming the others. Optional contours that were not added
are a separate notice in the same card ("Contour lines were not added", "The
map works without them."), never an error icon beside the installed map. A
second card gives the next step from the install guides: eject it here, then
unplug it, turn the new map on in the device's map settings, restart the device
if it is not listed. The primary button is "Eject device" (the sidebar's safe
eject, disabled while `SafeEjectPolicy` forbids it); Manage maps is in the
sidebar. In App Store builds a successful installation or verified update
also shows a "Help improve Terento" callout while no choice is
recorded (under those steps, or above the Manage maps list after an update),
with three equal buttons, Share, Not now and Don't share; nothing is
pre-selected. Not now, or leaving the page, records no choice and the callout
comes back once after the next successful operation, then never again. From the
second successful operation, once per version and never after the same
operation as the callout, the app asks macOS for the rating prompt
(`AppStoreReviewPolicy`, Packaging/AppStore/README.md). It asks one second
after the success page is on screen, never inside the view update that opens
it: asked there, the 2026-11-21 local test lost the Map installed page.
A map from an unrecognized provider is named by its whole IMG header
description (20 bytes at 0x49 joined with the 31-byte continuation at 0x65,
decoded as UTF-8). Recognized providers keep their own parsing. For an
unrecognized provider this whole name is also what the last-resort catalog name
match compares (it used to compare the 20-byte prefix).
The public beta.15 build 37 passes the connected-device authorization state into
the map engine and shows pending or blocked authorization on the Install review
screen. It also removes obsolete internal installation/update paths while
retaining the current safety boundaries. Owner hardware evidence covers a
Garmin fēnix 8 AMOLED 47 mm: BBBike install/update/remove, MapRando multi-map
installation, and disconnect/reconnect inventory verification.

### Provider download failures

Install and Update name the map provider when its download server cannot be
reached or returns an error. A timeout says the server did not respond in time;
it does not claim a confirmed provider outage. Offline errors identify the Mac's
connection. Server errors, missing downloads, rejected requests and rate limits
have separate guidance. Update preserves the typed, safe acquisition message
instead of replacing it with a generic failure; raw paths and unclassified
technical errors remain excluded from normal UI.

Provider downloads use a 30-second request inactivity timeout, not a 30-second
limit on the full map download. Structured network failures do not trigger an
additional health probe before showing the error. Downloads still come directly
from reviewed provider sources. A failed update download stops before device
writes and leaves the installed map intact.

### Map acquisition reporting

The app records each provider component acquisition directly through the shared
statistics controller, including checking/unpacking, cancellation and interruption.
The atomic local event queue journals active acquisitions; a subsequent launch
closes unfinished entries as interrupted, retaining their original build/provider
identity. Disconnect records interruption before clearing map state. Opt-out
clears both queued events and journal entries. Delivery remains bounded/retryable
and independent of installation safety. An absent server outcome is not proof
of download failure. OTM main maps and contours use separate random acquisition
IDs; manually imported IMG files do not create provider-download events, but
their eligible main-map results participate in the shared fresh-install read
model without guessed provider or geography. The API migration that introduced
these fields is append-only and must be deployed before distribution of a
client that emits them.

### Operation-owned installation reports

`InstallationOperationDiagnostics` captures the operation ID, initial device
identity and selected maps when MapEngine starts an operation. Workers report
actual component outcomes directly, independently of ConnectScreen lifetime.
The existing `InstallationEvidenceController` persists and retries one event ID
per map, using the same operation ID as map statistics and preserving the
compatibility sharing preference. Untouched maps after a failure are
`NOT_STARTED`; ordinary cancellation is not synthesized as `FAILED`.
Unclassified failures use `INSTALL_FAILED_UNKNOWN`, without guessing a cause.

The local installation-diagnostics candidate records a known initial snapshot,
initial inventory or prewrite inventory failure as
`INSTALL_FAILED_PREFLIGHT_MTP_READ`, with preflight stage and transport category.
A generic read error does not establish device disconnection; presence remains
unknown unless observed evidence establishes it. Confirmed disconnection retains
its disconnect classification. The shared boundary-to-stage resolver supplies
the local failure stage and uploaded result stage.

Optional v4 `failureContext` records bounded observations at the failed boundary.
Native read categories are captured explicitly in the C branch that encounters
the failure, rather than parsed from unrestricted native error text. Worker
timeout, process, I/O, decoding and native failures retain distinct result kinds.
The candidate adds no device-operation retries, extra probes or timeout-policy
changes. Regression coverage exercises native provenance through boundary and
worker wrappers, the durable outbox, local reports and Swift-to-API delivery.

Prewrite protection reports preflight; postwrite protection reports verify.
Protection detail records the failed condition and only observed bounded counts
and target booleans. Successful cleanup preserves the originating failure;
failed cleanup records terminal cleanup context and retains the origin separately
in `originalFailureContext`. A failed contours component is identified explicitly
and retains its own failure stage without rewriting a successful main-map result.
Manual IMG import remains custom, including an OTM-origin file; catalog OTM
installation remains a provider operation. No private filename, path, object ID,
hash or raw native message is added to uploaded context. The field contract lives
in [the shared contracts](../../contracts/README.md#structured-installation-failure-context).

### Hybrid mutation safety

The implementation replaces whole-device inventory equality with three independent
controls: native mutation authorization, exact target verification, and protected
inventory comparison. Native and Swift integration, independent review, and a fresh
real-device gate must complete together; comparator relaxation cannot ship alone.
The evidence below applies to the tested source, not a new public app release.

Native authorization must bind the physical device, operation purpose, exact
storage/path/name and expected state at the mutation boundary. A final same-session
target-absence check precedes upload. The local mutation journal records prepared,
dispatched and terminal outcomes per artifact; incomplete or incoherent successful
native results fail closed. An exclusive native claim prevents replay. This local
journal is separate from compatibility/statistics delivery and never grants retry
or cleanup authority merely because a record exists.

Fresh installation permits one authorized send and no delete. Update distinguishes
new-artifact send from old-artifact removal. Explicit removal requires its own
purpose and exact target validation. A failed-install object must not be deleted
based only on matching filename and size after reconnect: uncertain creation
identity leaves recovery evidence and refuses cleanup. External removal requires
final protected-file/header validation and full content-hash comparison inside
the delete session. Matching content establishes equivalence to the confirmed
map, not unique physical-object identity. Cleanup refuses deletion after its
creation session is lost; a filename/size match cannot restore that authority.

Removal has three distinct authority sources. Automatic failed-install cleanup
requires evidence that this same operation created the object; user confirmation
cannot replace that evidence. Managed Remove and Update require the durable local
manifest for the physical device and map. The manifest survives app version changes
and is independent of the short-lived mutation journal. A different Mac, reinstall
or lost local state grants no ownership, but leaves explicit external Remove
available, including for an unowned Terento-style filename. External confirmation
binds only the selected map and its content; the native delete session revalidates
the physical device, storage, exact path/name/size/kind, presence, uniqueness,
protected status and content hash. Missing manifest or old operation evidence never
makes a valid external map inherently unremovable. It also never grants automatic
replacement or Update authority. Garmin/protected objects stay read-only in every
case. Historical model-only manifest records remain on disk, but cannot silently
establish ownership of a physical watch. Scanning must not merge those records
with a physically bound namespace or combine conflicting physical identities.
Only the currently proven physical namespace may supply managed lifecycle records;
unproven legacy records leave the external Remove fallback available.
If the physical watch's manifest cannot be read when an install starts, Terento
renames it to `manifest.corrupt-<UTC date>.json` beside the original (never
deleting it), writes a local diagnostic and stops before downloading or writing;
the next install starts a fresh manifest. Maps listed only in the set-aside
record are then treated like any other unowned map (external Remove, no managed
Update), so no authority is widened. Recording after a write still fails closed.
An unreadable failed-install recovery file is set aside the same way
(`failed-install-recovery.corrupt-<UTC date>.json`, logged, never deleted) and
installs continue with a fresh file; objects listed only there lose their
interrupted-install status, which widens no authority. A single record this
version cannot read (for example after a downgrade) is skipped instead; before
the file is next rewritten, a dated copy keeps the original bytes. Every
set-aside file is logged.

After an authorized deletion, a fresh inventory proves removal by the old exact
path's absence. Historical MTP handles may identify unrelated objects in that
session. Update completion and manifest reconciliation likewise identify the
verified replacement by its unique stable path/name/size and compatible map
metadata, retaining the earlier verified hash and ownership evidence. They do not
require historical handles to disappear. Native live-handle revalidation before
deletion is a separate, unchanged gate; no cleanup authority or mutation retry
follows from these post-delete checks.

Before an Update sends its replacement, a physically bound native session reads
the map-scope raw inventory (see below) and builds the canonical
`ProtectedMapInventory`. After verified replacement and old-map removal, another
bound raw map-scope snapshot must match exactly the baseline minus the old target
plus the verified replacement, compared in the narrowest scope both reads cover.
Baseline protected locations remain protected in the final comparison. Unknown
objects, sidecars, folders and storage identity participate in the same classifier
used by installation. Invalid or ambiguous inventory blocks completion. A failed
final check does not commit a clean manifest or trigger another mutation. Completed
or uncertain deletion is never reported as proof that the old map was preserved.

Prefix reads pass stable storage/path/name/size/kind descriptors into a new native
session. That session resolves current handles before reading content; batches
resolve every member before the first read and return results by stable identity.
Lifecycle readers also validate the physical device in that session. Historical
handles never identify a cross-session read target. These metadata checks do not
establish whole-device byte equality.

When Safe Update reads the whole installed map (an entry without a recorded
removal proof), map metadata is parsed from the first bytes of that local
read-back, the same bytes covered by the full SHA-256; no separate prefix
session follows the full read. The recorded-proof check and the new-map
verification keep their header read. The old-map hash binding and exact
path/size/identity checks are unchanged. The full removal content check reads
in chunks through the bundled `LIBMTP_Terento_GetPartialObject_Validated`
extension, which skips libmtp's per-chunk metadata transactions; sampled reads
keep the upstream call.

`ProtectedMapInventory` compares storage ID, exact full path, filename, size and
file/folder kind; item/parent handles are session-scoped navigation and diagnostics.
Within the compared inventory it conservatively protects unknown objects,
IMG/GMA/UNL/SID files on every storage, map and SID containers, explicit
operation/manifest locations, and required ancestors.
Classification grants no ownership or deletion authority. Duplicates, aliases,
invalid paths and incoherent ancestry fail closed, with one narrow exception:
several entries listed under one path (or case alias) are tolerated when every
entry is a plain file outside `/GARMIN` without a map suffix, for example two
music tracks with the same name. Those entries stay protected and are compared
as a multiset, so removing or changing any of them still fails; a local
`*_inventory_duplicates` trace records how many such locations were seen. Folders,
duplicate handles, map files on any storage and everything under `/GARMIN`
(write target, map containers and runtime namespaces) keep failing closed.
Existing protected objects must remain stable; only explicit operation targets
may change.

**Map-scope protection inventory.** The pre-write and post-write protection inventories of a fresh installation and
the protected baseline/final inventories of Safe Update read the **map scope**:
every storage-root entry on every storage (files and folder entries with their
name, size and kind) plus the complete recursive subtree of the single root
folder named `GARMIN` (ASCII case ignored). Everything in that scope is compared
exactly as before, including the write target, every managed, third-party and
Garmin map in `/GARMIN` and `/GARMIN/Map`, SID data, activities and other
`/GARMIN` content, and a map-like file placed at a storage root. Objects inside
other top-level folders (for example `/Music/**` or `/Podcasts/**`, including any
map-suffixed file there) are no longer compared; their top-level folder entries
still are.

This keeps the safety goals: every Terento write is one object-scoped send into
the verified `/GARMIN` folder handle under native authorization with a
same-session no-overwrite check; every native delete (Update's replaced map,
managed and external Remove) resolves the same folder and removes one exact
verified object after its content check (the recorded sampled removal proof for
a Terento-managed map that has one, otherwise full SHA-256 comparison; always the
full SHA-256 for external maps), and cleanup after a lost creation session is
refused. The scanner only recognizes, manages or offers Remove for
`/GARMIN/*.img` and `/GARMIN/Map/**/*.img`. Ownership, manifests and native
authorization are unchanged. Changes outside the scope cannot be caused by those
operations and were already only observations, not attribution.

The native session uses the scoped walk only when it finds exactly one
storage-root entry named `GARMIN` across all storages, and that entry is a folder
with nonzero storage and object IDs. No root (`no_root`), several case-alias or
cross-storage roots or a root-level non-folder with that name
(`ambiguous_root`), or a failed scoped listing (`scoped_failed`) are answered by
the previous full walk in the same session; partial scoped results are never
returned. Every comparison uses the narrowest scope both sides cover: the full
scan baseline of an installation is projected onto the map scope when the live
read is scoped, and full-walk answers keep the full comparison. The worker bound
and libmtp timeouts are unchanged.

Map scan and detection, Remove (its live inspection and post-delete rescan), the
post-update rescan, header prefix reads and exact full-content reads keep their full
walk (the sampled checks resolve their object in the single `/GARMIN` folder); none of them performs the protected comparison. A watch whose bulk is
inside `/GARMIN` (for example years of activities in `/GARMIN/Activity`) still
walks those objects, so the gain depends on how much content lies outside
`/GARMIN`.

Installation and Safe Update record privacy-safe `inventoryMetrics`: `scope`
(`GARMIN` only when every measured read was scoped, otherwise `FULL`),
`prewriteObjectCount`, `prewriteDurationMs` and, once a post-write read
completed, `postwriteObjectCount` and `postwriteDurationMs`. Post-write duration
includes the single retry when the target was transiently absent. Durations
include worker start-up. They are attached to the installation/update
compatibility evidence, listed in the local issue report, and traced locally as
`prewrite_inventory_metrics` / `postwrite_inventory_metrics` (with the full scan
`baseline` count and fallback reason), `update_inventory_metrics` and native
`inventory_scope` (`rc` = fallback reason, `detail` = scope). No path, name,
size or handle is recorded. Protection-context object counts cover the compared
scope. The API must accept `inventoryMetrics` before a client emitting it ships.

Diagnostic-only cases are the exact `/GARMIN/GarminDevice.xml` file, immediate
FIT files in `/GARMIN/Monitor`, and descendant folders of `/GARMIN/TLG/PER`, based
on the captured no-write controls. Positive map classification or explicit target
scope overrides those cases. There is no blanket FIT/XML rule. Unknown companion
formats remain protected rather than assuming a complete Garmin format catalog.
Plain non-map files under `/GARMIN/Debug` (the watch's own logs) stay protected,
but a size change of an existing one is not a difference: watches rewrote such a
log during long transfers. Adding or removing a file there, folder changes, and
changes in any other folder still fail; the same rule applies to the pre-write
check, post-write check, and the map update replacement check.
Global changes outside protected/operation scope are observations, not proof that
Terento mutated them. Metadata equality does not prove unchanged same-size bytes.

Source `7a6067a3` passed the 77-runner matrix, Xcode Debug build, required CI and
independent safety/privacy review. On 2026-09-21, its fresh MapRando Malta install
passed the hardware gate on fēnix 8 47 mm AMOLED, firmware 23.31: recoverability,
one authorized native send, zero deletes, verified target and stable protected
metadata. After physical reconnect, the complete target SHA-256 matched the
provider source despite 313 item/41 parent handle changes. On-watch visibility and
basic use were owner-confirmed PASS. One Monitor FIT removal was diagnostic only.
This is evidence for that exact device and installation, not a hardware claim for
Update, external Remove or cleanup; those destructive paths have automated evidence
and require separately authorized hardware tests. Historical issue #249's exact
physical trigger remains unproven.

Local simulation follow-up (2026-09-21) reproduced false Update/Remove failures
caused by cross-session handle comparisons. PR258 corrected those checks; the
original Update reproduction is retained alongside the dedicated regressions.
The local simulation matrix now drives production install/update coordinators,
source validation, ownership/version comparison, durable manifests, protected
inventory and mutation ledger with injected device I/O. Its v1→v2 path verifies
one send/one delete, handle renumber/reuse and durable manifest advancement;
negative cases deny unproven ownership, changed source/target, incomplete ledger
and unexpected protected deltas. Separate executable native tests prove actual
entrypoint refusal and zero unauthorized primitive calls. These are layered local
evidence, not a real-provider hardware Update claim.
Fresh-install hardware evidence does not validate the destructive lifecycle
paths. Current cleanup APIs refuse deletion after the creation session closes;
successful same-operation cleanup must not be simulated by bypassing that refusal.
The local cleanup test invokes the actual refusal entrypoint and reloads retained
recovery from disk, with no native open/send/delete. Fresh-install hardware PASS
remains separate; real newer-provider Update and external Remove hardware remain
pending opportunistic validation and are not gates for this beta release.

Run `Tests/run-app-installation-operation-diagnostics-tests.sh` for the actual
engine/no-screen regression and producer/outbox/privacy cases. Initial context
is in memory; force-quitting before a terminal result is observed is not a
crash-recovery journal. Reports already persisted retain existing retry behavior.
Diagnostic delivery does not itself grant any device mutation authority.

### Provider and map download availability

Catalog v4 keeps blocked maps visible and supplies `downloadBlockReason` on
providers and packages. The native client carries these reasons through artifact
selection, disables Install/Update with provider-specific copy, and preserves
Remove and the installed map inventory. Provider website health alone does not
block acquisition; the API's download decision is authoritative.

Production acquisition checks current remote catalog authorization before creating
an acquisition workspace or sending a provider download request. Failure to obtain
current authorization stops acquisition; bundled data cannot authorize it. During
the running session the last accepted remote catalog is retained if a refresh
fails, preserving known blocks and disabling other rows until status can be checked.
Connection failures are explained as an inability to check availability, separately
from a confirmed provider outage. Failed or unavailable required main artifacts
also block acquisition when legacy metadata has no explicit reason. Every five minutes an idle app refreshes metadata
and recomputes comparisons from the existing inventory without scanning or writing
the device. Acquisition still rechecks authorization independently of this timer.

Provider availability shipped in beta.17/build39. Its automated checks do not
establish a new hardware lifecycle result.


### Garmin root/write profile correction — beta.18/build40 (2026-10-05)

The shared write-target resolver accepts the single valid ASCII root variants
`/GARMIN`, `/Garmin` and `/garmin`, keeps its actual storage binding, and refuses
missing/ambiguous roots, zero storage/object IDs and incomplete physical identity.
Install/custom acquisition checks the full profile before preparation; production
installation rechecks it against physically bound final inventory before write.
Lifecycle uses the same resolver and Safe Update rechecks the bound root/storage.
See `contracts/INSTALLATION_AUTHORIZATION.md` for the representation and privacy
contract. Canonical operation/manifest paths remain `/GARMIN`; no manifest or API
schema changes, fallback storage guesses or model exceptions are introduced.

`run-native-device-binding-profile-tests.sh` covers profile resolution and its
negative cases. The pre-fix regression reproduced the accepted `/Garmin` root
losing storage binding through an exact `/GARMIN` lookup. The native prefix
runner covers the actual C projection and Swift write adapter's nil/stale-profile
refusal. Protected inventory retains the observed root filename while accepting
the canonical path. The local managed-update simulation runs the production
coordinators and durable manifests for all three root spellings, including
reconnect, historical canonical paths and the existing failure matrix; its
injected inventory calls the actual C projection helper. Separate installation,
safe-update, native authorization and recovery tests retain the destructive-path
guards. No real Garmin writes are needed for these automated checks.

These tests reproduce a code defect, not the missing historical device facts.
The eight reported beta.16 attempts remain unconfirmed on hardware. The correction
is published in beta.18/build40; affected-watch confirmation remains a separate
evidence stage.

Candidate validation: native 34/34 and app 26/26 suite runners PASS, including
125 installation tests, 25 safe-update tests, 33 local lifecycle simulations and
actual Swift-to-backend diagnostic validation. Unsigned arm64 Xcode Debug build,
release documentation checks and `git diff --check` PASS. These initial results apply to
the candidate based on integrated beta `0febd192`. Packaged source `e0f0e704`
subsequently passed the full 83-runner release suite, signing, notarization,
Gatekeeper and both ZIP/DMG launch checks before beta.18 publication.

### Statistics reconciliation (rc.1/build41)

Acquisition events carry an optional `acquisitionPurpose` (`install` or `update`)
through all phases; legacy saved events without it remain unknown. Fresh events
also preserve the selected map result index. Download reporting starts only at
the awaited downloader boundary, after policy, current availability, workspace
and source checks. Pre-download failures produce no fictitious download attempt.
Rejected compatibility reports remain available under their original IDs and
are parked (see map-use delivery above) while independent reports continue.
A preflight component failure is attributed to its owning selected map, not the
flattened component position. MapRando's standalone France contours catalog entry
has its own main artifact; it remains a selectable independent map, distinct from
attached optional component downloads. Shipped in rc.1/build41; this is not
hardware evidence. No Checking UI or device-write sequencing changes are included.

### Connection and disconnect messages

While a Garmin is on USB but not yet offering file transfer, the app shows the
calm "Waiting for your Garmin…" state; the USB-mode hint appears only after the
watch stays invisible to file transfer for 45 seconds (watches commonly need
20-30 seconds after plugging in or unlocking). A watch that drops off USB for
less than 10 seconds while connecting keeps the connecting state. After an
unexpected disconnect the waiting screen is titled "Your Garmin was
disconnected" and, when Remove or Update was running, states what the safety
order guarantees at that point: before the removal content check finished
nothing was removed; an interrupted update keeps the current map until the new
one is verified; later phases point to Manage maps to check the result.
Otherwise it says only "Plug it back in. Terento reconnects automatically."
(detection restarts by itself); the cable icon and the first-connection tips
(USB data cable, unlock, quit Garmin Express) are shown only before a first
connection. The Device page has one Eject: "Eject device" beside the watch; the
sidebar eject icon appears on the other pages.
