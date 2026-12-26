# Native dependencies

The app bundles two libraries, built from pinned source archives:

| Library | Version | License | Source |
| --- | --- | --- | --- |
| libmtp | 1.1.23 | LGPL-2.1-or-later | <https://github.com/libmtp/libmtp> |
| libusb | 1.0.30 | LGPL-2.1-or-later | <https://github.com/libusb/libusb> |

`build.sh` holds the archive URLs and SHA-256 values. It builds for `arm64` and the
deployment target of the Xcode project. Xcode runs it before the C bridge and copies
`libmtp.9.dylib` and `libusb-1.0.0.dylib` into `Terento.app/Contents/Frameworks`. System
libraries are not bundled.

Build the libraries alone:

```sh
Packaging/NativeDependencies/build.sh \
  --output /private/tmp/terento-native-dependencies \
  --deployment-target 13.0 \
  --arch arm64
```

The build fails if a library links to Homebrew, `/usr/local` or a home folder.

## Source checks

Before it compiles libmtp, the script checks that the pinned source still has:

- the transport behavior that Garmin devices need: 12-byte split-header detection, the split
  send path and a zero-length terminating USB write for packet-aligned transfers;
- the error texts that the bridge reads to name the step of a failed send
  (`verify-send-failure-texts.py`).

A new library version also needs a transfer test on a real device.

## Patches

Every patch works on the exact pinned source and stops if the source differs. The patch
names are part of the build cache key, so a changed patch forces a rebuild.

| Patch | Effect |
| --- | --- |
| `patch-partial-read-diagnostics.pl` | Keeps the MTP response code of a failed partial read |
| `patch-usb-session-lifecycle.pl` | Closes the USB handle on five failed-open paths. On macOS, a fēnix 8 AMOLED (`091e:51b8`) is not reset when a session closes |
| `patch-usb-recovery.py` | Ends the idle libmtp context before the operation lock is released, and stops a failed read without more device requests. On macOS, `091e:51b8` is not reset after a failed session open |
| `patch-usb-device-references.py` | Releases every USB device reference, so that the library can start again |
| `patch-validated-partial-read.py` | Reads a chunk with one request instead of three. The caller already knows the object and its size, and checks every byte count |
| `patch-read-transfer-timeout.py` | Lets the bridge use a 20 second timeout in read-only sessions. A listing stops at the first timeout instead of waiting for each remaining object |

The patches do not change writes, deletes, verification coverage or ownership rules. Opening
a session and writing keep the libmtp timeout of 60 seconds. SwiftPM tests can link the
Homebrew libmtp, which does not have these patches.

## Startup check

The build disables `pipe2` in libusb (`macos-portable-pipe-v1`), because the SDK offers it
and older macOS versions do not have it. Each build checks that `pipe2` is not imported, and
starts and stops the bundled library three times. The check opens no USB device. The packaged
app still needs its own launch check.
