# Terento native dependencies

The production macOS target builds and bundles these libraries from pinned
upstream source archives:

| Library | Version | License | Source |
| --- | --- | --- | --- |
| libmtp | 1.1.23 | LGPL-2.1-or-later | <https://github.com/libmtp/libmtp> |
| libusb | 1.0.30 | LGPL-2.1-or-later | <https://github.com/libusb/libusb> |

The archive URLs and SHA-256 values are pinned in `build.sh`. The build uses
Apple Silicon (`arm64`) and the Xcode target's `MACOSX_DEPLOYMENT_TARGET`.
The resulting shared libraries use these install names:

```text
@rpath/libmtp.9.dylib
@rpath/libusb-1.0.0.dylib
```

The Xcode target invokes the script before compiling the C bridge. It places
the build outputs in derived data, links against those outputs, and copies
only the two shared libraries into `Terento.app/Contents/Frameworks`.
Apple system frameworks and `/usr/lib/libiconv.2.dylib` remain system
dependencies and are not bundled.

To build the native dependencies independently:

```sh
Packaging/NativeDependencies/build.sh \
  --output /private/tmp/terento-native-dependencies \
  --deployment-target 13.0 \
  --arch arm64
```

The script does not use Homebrew libraries and fails if a produced dylib
contains `/opt/homebrew`, `/usr/local`, or a developer `/Users/...` path.

Before compiling a newly extracted libmtp source archive, the script also
fails unless the pinned source still contains the Garmin-relevant MTP transport
behaviors verified for Terento: automatic 12-byte split-header detection, the
matching split-send path, and a zero-length terminating USB write for
packet-aligned transfers. This is a source-level dependency upgrade gate, not
a substitute for a real-device transfer test.

The script also fails unless the pinned libmtp source still contains the exact
send-failure error-stack texts that the bridge reads to name the step of a
failed map send and keep its PTP response (`verify-send-failure-texts.py`).
That check patches nothing; without it a libmtp upgrade that rewords them
would silently turn every step into `unknown`.

The `partial-read-diagnostics-v1` local libmtp patch preserves a failed
`GetPartialObject` PTP response in the existing error stack. The bridge exports
only its numeric code in `read_ptp_response`; no raw error text is shared. USB
requests, retries and return values are unchanged. The exact-source patch is
idempotent and rejects source drift. A patch-versioned prefix and cache marker
force rebuilding libmtp even when an older unpatched runtime is cached.

The local `usb-session-v1` patch corrects five failed-open paths in libmtp's
USB glue so that an opened USB handle is closed before its wrapper is freed;
a claimed interface is released before that close. Descriptor/claim failures
do not attempt to release an unclaimed interface. These are resource-lifecycle
fixes, not map-file cleanup operations.

The bundled patch suppresses the inherited
`FORCE_RESET_ON_CLOSE` quirk only on macOS for Garmin VID/PID `091e:51b8`
(fēnix 8 AMOLED). The guard applies whenever `close_usb` would perform that
flag-driven reset, including recovery closes; the explicit reset after a failed
OpenSession remains. Other flags and device IDs retain upstream behavior.
Sample coverage, transfer verification and ownership rules are unchanged.
The cache revision is `partial-read-diagnostics-v1-usb-session-v1`.
These changes are bundled in the public app, but they do not establish a fix
for the initiating USB transaction error. Synthetic profile checks exercise
transformed C lifecycle paths and source-drift rejection. Real hardware
reliability remains a separate gate.

## Bundled recovery behavior

The additional `patch-usb-recovery.py` runs against checksum-verified pristine
upstream files after the existing lifecycle patch. Cache revision `recovery-v1`
forces a newly linked library and exports two explicit Terento extension symbols.
Bundled Xcode builds define `TERENTO_BUNDLED_MTP`; legacy Homebrew SwiftPM tests
do not claim this runtime behavior. The operation gate ends the exact idle
libmtp context before releasing its native lock. All bridge device objects must
have been released before that boundary. Failed sampled reads abort host USB
resources before ordinary object destruction, without CloseSession or endpoint
recovery I/O. On macOS091e:51b8, failed OpenSession returns without automatic
reset; healthy close and other devices retain their policy. No verification
coverage, map mutation rules, or native dependency versions changed.

The bundled recovery behavior is public; it is not a proven fix for
the initiating USB transaction error. Context reinitialization, resource abort,
platform/product scope and gate ordering have synthetic regression coverage.

## Validated partial reads

Upstream `LIBMTP_GetPartialObject` calls `LIBMTP_Get_Filemetadata` before
every chunk. Without a cached property list each call adds
`GetObjectPropsSupported` and `GetObjectPropValue(ObjectSize)` transactions, and
`obj2file()` silently continues after a failed `GetObjectPropsSupported`. The
Garmin entries in libmtp's device table carry
`DEVICE_FLAG_BROKEN_MTPGETOBJPROPLIST`, so this applies to every chunk. A full
433 MB map read in 64 KiB chunks needs about three USB transactions per chunk
instead of one.

`patch-validated-partial-read.py` runs after the other patches and exports
`LIBMTP_Terento_GetPartialObject_Validated`, which issues only the
`GetPartialObject`/`GetPartialObject64` transaction and records a failed PTP
response with the same `Terento partial read response` text. Bundled builds use
it for full-object reads on every Garmin model; it has no model or product-ID
condition. Callers must already have resolved the exact object and its size in
the same session. They must bound every request by that size, require the exact
requested byte count and keep full-content hashing. Read sizes keep their
existing device policy. The cache revision suffix is `validated-partial-v1`.
Legacy Homebrew harnesses keep the upstream call. This reduces transaction
count but is not a proven fix for the observed post-upload `02ff` failure; a
real Update hardware run remains the gate.

## Read transfer timeout

libmtp gives every Garmin `DEVICE_FLAG_LONG_TIMEOUT`: each bulk transfer may
wait 60 seconds. `patch-read-transfer-timeout.py` runs last and exports
`LIBMTP_Terento_Set_Transfer_Timeout`, which only shortens the timeout of one
open session, and `LIBMTP_Terento_Take_Transfer_Timed_Out`, which reports (and
clears) whether a bulk data or response transfer of this process timed out. The
bridge uses them only in read-only sessions (detection snapshot, inventory, map
headers), after OpenSession, with 20 seconds: libmtp's own timeout for devices
without the long-timeout flag. A timed-out read then releases the USB
interface without CloseSession (`LIBMTP_Terento_Abort_Device`). Opening a
session, writes, deletes and the sampled read-back keep libmtp's timeout. USB
requests, retries and resets are unchanged. Upstream
`LIBMTP_Get_Files_And_Folders` skips an object whose metadata read failed and
asks for the next one, so a watch that stopped answering cost one timeout per
remaining object (1.3.1 hardware test: about 14 minutes on "Preparing" in the
detection snapshot). From `read-timeout-v2` the patch also changes that one
branch in `libmtp.c`: when a transfer timeout is pending (read without clearing
it, via the library-internal `LIBMTP_Terento_Transfer_Timed_Out_Pending`) the
listing frees what it built, adds an error and returns NULL, so the bridge ends
the read as stalled at the first timeout. Without a timeout an unreadable
object is still skipped. The cache revision suffix is `read-timeout-v2`.
Synthetic patch checks (`ReadTransferTimeoutPatchTests.py`, including a
compiled run of the patched listing loop) and the offline prefix-session
fixture cover the patch and the bridge; a real-watch read remains the gate.

## SDK availability and startup gate

The macOS build forces `ac_cv_func_pipe2=no`, selecting upstream libusb's
`pipe` plus `fcntl` fallback. Xcode 27's SDK allowed configure to detect a
weak `pipe2` import although macOS 26.7 did not export it; the resulting
build31 candidate crashed during USB presence initialization. A minimum-OS
load command and notarization did not detect this runtime failure.

The `macos-portable-pipe-v1` prefix and cache marker rebuild libusb, including
cleaning old objects after reconfiguration. Every build rejects a remaining
`pipe2` import and runs three initialize/exit cycles against the actual bundled
library, including cached builds. This check opens/claims no USB device and
performs no transfers. Final packaged-app launch checks remain mandatory;
the host check does not establish compatibility with every supported OS.
