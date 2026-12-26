# Terento native core

This SwiftPM package holds the engine, screens and native tests of the Terento Mac
app. The root `Terento.xcodeproj` builds the app from it; `app/Terento/` has the
application shell and resources. `TerentoPoC` is the internal name of the main
target.

Terento supports macOS 13 and later on Apple Silicon. The app bundles its own arm64
libmtp and libusb. The version and changes are in the
[release notes](../../RELEASE_NOTES.md).

Related contracts:

- [Installation authorization](../../contracts/INSTALLATION_AUTHORIZATION.md):
  which device Terento may write to.
- [App and API compatibility](../../contracts/APP_API_RELEASE_CONTRACT.md): which
  catalog and payload version each app version uses.
- [Statistics](../../contracts/STATISTICS_CONTRACT.md),
  [first run](../../contracts/APP_FUNNEL_CONTRACT.md) and
  [support reports](../../contracts/SUPPORT_REPORT_CONTRACT.md): what the app sends.

## Build and test

Use Xcode with Swift 6. Development builds take libmtp and libusb from Homebrew or
`LIBMTP_PREFIX`. Cross-component checks need Node.js 22 and Python 3.12 or 3.13.

```sh
swift build --package-path app/TerentoCore
Tests/run-app-tests.sh
Tests/run-native-tests.sh
```

The app suite checks screens, wiring and wording rules. The native suite checks
device safety, provider files, manifests and the map lifecycle with a fake libmtp.
[Tests](../../Tests/README.md) explains which suite CI selects.

`run-write-test.sh` and `run-interruption-test.sh` write to a real device. They are
developer tools: run them only on purpose, on your own device, and never in CI.

## Connection

- While no Garmin is on USB, the app polls only the USB device list. macOS device
  notifications make the next poll start sooner.
- When a Garmin appears, the app waits 0.75 s and starts a 2-minute connection
  window. Brief USB drops shorter than 10 s keep the connecting state.
- A notification during a detection read limits that read to 5 s, because a device
  that switches to file transfer leaves it waiting on a closed connection.
- The page names the cause it found: more than one Garmin, a device not in
  file-transfer mode, a device used by another app, or no answer. Apps are named
  only when the running-application list shows them.
- After a final failure, reconnecting the device or Try again starts a new check. If
  the device was busy, one check also starts when Terento becomes active or when one
  of the known apps quits.
- `DeviceConnectOutcome` gives each result to the first-run statistics.
  `DeviceEngine` sends nothing itself.

`GarminDevice.xml` gives the model description and part number. Size, screen, Solar
and inReach are separate facts, and a missing word does not mean "no". A missing XML
keeps the MTP identity. The app has no compiled list of allowed models: permission
always comes from the server policy.

Device names are formatted for display only. The formatting does not change
identity, catalog matching or manifest keys.

## Catalog and downloads

The current catalog comes from the API. The bundled copy lets people browse when the
API is unreachable, but it cannot authorize a download. A package the app cannot
read is skipped and counted, and the rest stay usable. An idle app refreshes the
catalog every five minutes, but not while the review or install step is open.

Before each download the app checks the current catalog again: the provider, the
package, the region and the device authorization. RU and Crimea packages are refused
before any request.

Downloads go directly to the reviewed provider addresses:

- BBBike, OSMapaPL, OpenFietsMap and T-MZ redirects are refused. Lucky Maps may
  redirect once, to the same file name on the same site. For the other providers the
  new address must also pass the reviewed address rules.
- A download ends after 30 s without data. Connection errors are retried after 2, 5
  and 15 s. HTTP errors, invalid files and a full Mac are not retried.
- A partial download continues with `Range` and `If-Range` only when the server
  gives a strong validator. BBBike downloads always start again.
- The Mac needs about 2.5 times the download size. A ZIP that declares more than two
  full map images, or more than the free space, is refused before extraction.
- A finished or partial download is kept for up to 7 days or until its map is
  installed, at most 16 GiB in total. It survives quitting and is validated again
  before use. "Kept downloads" deletes them.
- Every request names the app: `Terento/<version> (+https://terento.app)`.

Each provider has its own validator. All of them check the size, the IMG header, the
identity and the version of the file, plus every checksum that the provider
publishes:

| Provider | Specific rule |
| --- | --- |
| Freizeitkarte, MapRando | ZIP package with a reviewed layout. MapRando contours for France are a separate map |
| OpenTopoMap | ZIP package. Contours are an optional separate file |
| BBBike | Three map types. Two types of one region share tile numbers and cannot be installed together |
| OSMapaPL | Four map types. Both coverages of one type share a map ID and cannot be installed together |
| OpenFietsMap | Only `gmapsupp.img` is taken from the ZIP |
| Lucky Maps | Raw IMG with an optional contour file, bound to its published proof |
| T-MZ | Two styles of Japan share a map ID, so only one fits on a device |

A map with a conflicting ID stops the installation before writing. Terento never
removes the other map automatically.

A map the person imports from a file is a custom map. It has no automatic update and
creates no provider download event.

## Ownership and protected files

Terento manages a map only when both conditions are true: the file has a
Terento-managed name, and the local manifest of that physical device has the exact
record. A similar name, a known provider or an old object ID is not ownership.

- Garmin maps, `.gma`, `.unl`, `D*.img`, `gmappmap.img`, `gmaptz.img` and unknown
  files are read-only. Swift and the C bridge both check this.
- A valid map that Terento does not manage can be removed after a separate
  confirmation for that one file. This does not give update rights.
- Manifests stay on the Mac. A record without a physical device identity never gives
  ownership.
- An unreadable manifest is renamed to `manifest.corrupt-<UTC date>.json` and the
  installation stops before writing. An unreadable recovery file is renamed the same
  way, but the installation continues.
- Another copy of Terento on the same Mac can export its records. They are imported
  only after a full read of the map gives the recorded SHA-256.

## Writing to the device

Only one device operation runs at a time. Each write or delete needs a native
authorization that binds the device, the purpose, the storage, the path, the name
and the expected state. The bridge checks them again in the same session. A claim is
used once.

The write target is the one valid root folder: `/GARMIN`, `/Garmin` or `/garmin`. A
missing or ambiguous root, or an incomplete device identity, stops the operation. The
storage planner keeps 1 GiB free on the device.

**Install.** Download and validate on the Mac, read the device again, check
authorization, identity, storage and the protected inventory, write one file, read
it back, compare the protected inventory, and record the map.

**Update.** Check the installed map, write the new map next to it, verify the new
map, remove the old one, compare the protected inventory, and save the manifest.
Both versions must fit. A failure before the last step keeps the old map.

**Remove.** Check the exact file and its content, delete it, and read the device
until the file is gone. The deletion is never repeated.

Cancel is available while maps download and before the first write. It is not shown
while Terento writes, verifies or removes.

After a failed write, Terento deletes only an object that the same open session
created. Otherwise it keeps a recovery record, and Manage maps shows the map as
"Installation not finished" with Remove only.

### Content checks

The method is chosen from the local record before the device is read, and never
changes afterwards. A failed check does not fall back to another method.

| Check | Managed map with a removal proof | Every other map |
| --- | --- | --- |
| Installed map before Update | 32 recorded regions | Full SHA-256 |
| Before a deletion | 32 recorded regions | Full SHA-256 |
| New map after writing | Sampled read-back against the local file | Same |

A removal proof has 32 regions of 65,535 bytes and their SHA-256. It is computed from
the validated local file, or from a full verified read when records are imported. It
is bound to the size and SHA-256 of the manifest entry. An entry without a valid
proof always gets the full read.

The read-back compares the first and last 4 MiB and up to five more regions, byte for
byte. It reads at most 1 MiB per request.

Known limit: a file with the same name and size that differs only outside the
compared regions is not detected. The ownership and identity rules still apply.

### Protected inventory

Before and after a write the app compares the **map scope**: every entry in the root
of each storage, and the whole `/GARMIN` folder. It compares storage, path, name, size
and kind, not session handles. The only accepted changes are the operation's own
files. If the scope cannot be read safely, the whole device is compared.

Some Garmin files change by themselves and are not a difference: `GarminDevice.xml`,
FIT files in `/GARMIN/Monitor`, folders in `/GARMIN/TLG/PER`, and the size of an
existing log in `/GARMIN/Debug`. Unknown files are protected. Duplicate entries stop
the operation, except plain files outside `/GARMIN` that are not maps.

### Time limits and repeats

Device reads run in a separate helper process, so a device that stops answering
cannot block the app.

| Read | Limit |
| --- | --- |
| One transfer in a read-only session | 20 s |
| Detection snapshot | 90 s |
| Inventory | 60 s plus 30 ms per known object, at most 600 s |
| Map headers | Inventory limit plus 5 s per map |
| Read-back | 120 s without progress, 600 s in total |
| Confirming a removal | Same as inventory |

- A stalled connect read or map scan is repeated once, in a new session after 2 s.
- A read-back is repeated at most once: after an unreadable sample (5 s wait) or a
  missing object (1 s wait). A mismatch is never repeated.
- A busy device before a write is read again every 2 s, at most 6 times.
- Writes and deletions are never repeated.
- Opening a session can reset the USB link on every model except USB product `51b8`.

If the device disconnects or stays busy before the first write, the page shows
"Reconnect your device". When the same device returns within 5 minutes, the
installation starts again from the beginning with all checks.

The Mac stays awake during downloads and device operations. Quitting during a write
asks for confirmation.

## Screens

The sidebar has the device page, Install maps and Manage maps. Rules for layout,
type, popups and wording are in [AGENTS.md](AGENTS.md).

- **Progress.** A percentage always comes from measured bytes or finished checks. It
  belongs to the shown step, not to the whole operation. A step without a measurement
  has an indeterminate bar. The time left appears only for measured steps, after 5 s
  and 2 %.
- **Errors** say what happened, whether something was written, and what to do next.
  The original cause stays the main message when a cleanup also fails.
- **Help links** come only from `Errors/TroubleshootingHelp.swift` and open the
  matching section of the troubleshooting guide.
- **Recommendation.** "Recommended for your region" uses only the Mac's region
  setting and only maps of that whole country. Nothing is selected automatically.
- **Authorization.** The device page shows a message only while the device is not
  ready. The number of installations of a model is never shown as a support level.
- **App updates** are offered as one line on the device page in the GitHub build.
  Download opens the official address; the app never replaces itself.
- **App Store build.** Sharing is off until the person chooses it. There is no
  donation link and no update check. A successful operation can lead to the system
  rating prompt.

## What the app sends

Map use, compatibility and first-run events are described in the contracts above.
The GitHub build shares them by default, and Diagnostics has a switch for each. The
App Store build shares them only after consent.

- Events wait in a local queue and are sent independently of the installation. A
  rejected event is parked, tried again after 24 hours or by a new build, and expires
  after 24 months.
- Opting out clears the queued events.
- A failed operation records the failed boundary, not a guessed cause.
- Serial numbers, Unit IDs, accounts, paths, manifests, map files and raw logs are
  never sent.
- `-local` builds mark their events as test data. Do not distribute them.

Report issue opens a GitHub draft that the person can edit. Send report shows exactly
what is sent and sends nothing before the person clicks Send.

Local logs are `log.txt` and `finishing.log`. They have fixed step names, times and
counts. They stay on the Mac.
