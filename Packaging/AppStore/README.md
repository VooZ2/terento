# Mac App Store build

The `AppStore` Xcode configuration builds the Mac App Store version of Terento
([store page](https://apps.apple.com/app/terento-gps-watch-maps/id6828556832))
from the same `Terento` target. It runs in the App Sandbox. The GitHub build uses
`Release` and `Packaging/release.sh`.

## Settings

`AppStore` copies `Release` and differs only in:

| Setting | Value |
| --- | --- |
| `CODE_SIGN_ENTITLEMENTS` | `app/Terento/Terento-AppStore.entitlements` |
| `SWIFT_ACTIVE_COMPILATION_CONDITIONS` | adds `TERENTO_APP_STORE` |
| `TERENTO_APP_STORE_SANDBOX` | `YES`: runs the `Embed App Store sandbox helper` build phase |
| `TERENTO_CONTAINER_MIGRATION_MANIFEST` | empty, or a manifest to embed |
| `CODE_SIGN_IDENTITY` | `-` (ad-hoc). The archive script overrides it |
| `ENABLE_HARDENED_RUNTIME` | `NO`: the Mac App Store does not need it |

Change the version and build in this configuration together with `Release`.
`Tests/run-app-store-config-contract-tests.sh` fails on any other difference.

## Differences in the app

Compiled out with `TERENTO_APP_STORE`:

- the update check, its menu item, About button and prompt;
- the `Donate` links.

Support reports:

- The installation failure dialog offers `Send report` while results are not
  shared. It sends only that report, after review, and changes no sharing choice.
- Diagnostics and the Help menu offer the GitHub report.
- Help also has `Send Feedback…`, `Rate on App Store` and `Star on GitHub`.

### Diagnostics are opt-in

Compatibility and update diagnostics, map usage events and first-run events are
sent only after the person agrees.

- After a completed installation or a verified update, while there is no choice,
  the app shows `Help improve Terento` with three equal buttons. `Share` and
  `Don't share` record the choice for both streams. `Not now` records nothing. The
  question is shown at most twice (`AppStoreReviewPolicy`).
- Diagnostics always has both checkboxes.
- `AppStoreConsentNotice` owns the notice version (101). Only `accepted` under the
  current version allows sending. A refusal under version 101 is final. A refusal
  under version 100 is asked again, because its `Not now` was stored as a refusal.
  From the GitHub app only a refusal is kept; an acceptance there does not count.
- A queue without a standing opt-in is deleted at start.
- `releaseLabel` ends in `+appstore`, for example `1.4.0+appstore`, so the server
  can tell the two builds apart.

### Rating request

From the second successful operation, at most once per version, the app asks macOS
for its rating prompt, one second after the result page appears. An operation that
shows the sharing question does not also ask for a rating.

## Entitlements

App: `app-sandbox`, `device.usb` (the watch), `network.client` (catalog, downloads,
policy, images) and `files.user-selected.read-write` (importing a map file,
importing and exporting ownership files).

Helper `TerentoFinishingWorker`: only `app-sandbox` and `inherit`. There are no
temporary exceptions and no `get-task-allow`.

## Helper and nested signing

The app reads the watch in a child process. A sandboxed app cannot start itself as
that child, so `embed-sandbox-helper.sh` copies the app executable to
`Contents/MacOS/TerentoFinishingWorker` and signs it with the helper entitlements.
The helper only reads from the watch. It checks its parent every 0.2 seconds and
exits when the app is gone.

The same script signs `libusb-1.0.0.dylib`, `libmtp.9.dylib` and the helper with the
build's identity. Xcode then signs the app.

## Data from the GitHub app

At the first launch macOS moves the files listed in
`container-migration.plist` from `~/Library/Application Support/Terento` into the
app container. It is a move, not a copy, and it happens once per bundle ID. The
list holds the device key, the map manifests, recovery records, mutation evidence
and the three telemetry files. The app then removes the queues that have no opt-in.

- `xcodebuild archive` embeds this manifest. Other builds embed none, or the one in
  `TERENTO_CONTAINER_MIGRATION_MANIFEST`.
- A local build with the bundle ID `app.terento.mac` and no manifest creates the
  container without moving anything, and macOS does not try again on that Mac.
- Use one of the two apps per Mac. They do not share manifests. Back up
  `~/Library/Application Support/Terento` before the first launch of an archive or
  TestFlight build.

## Local sandbox test

No Apple account is needed:

```sh
Packaging/AppStore/build-local-sandbox-test.sh
```

It uses the bundle ID `app.terento.mac.sandboxtest` and a copy of the GitHub app
data. `--seed empty` tests a new user. `--reset` removes the test container. With a
real device, check that:

1. the connect screen appears without a device;
2. the model, free space and maps appear with it;
3. a small map installs to the end;
4. `pgrep -fl TerentoFinishingWorker` prints nothing within one second after the
   app ends, also after `Quit anyway` and a force quit;
5. maps installed by the GitHub app show as managed.

Install only a map that is not on the device, and remove it with the test app.

## Upload to App Store Connect

`archive-for-testflight.sh` needs Xcode signed in to team `VXALAZU3B5`. It archives
the app, exports a `.pkg`, checks it and then uploads it through Xcode. The checks
cover the release label, bundle ID, profile, migration manifest, signatures and the
exact entitlements of the app and the helper.

The first upload of a version has the Release build number. Each later upload needs
a sequence number: `archive-for-testflight.sh 1` builds `<build>.1`.

## CI

The app job runs `verify-app-store-build.sh`. It builds this configuration, checks
every nested signature and both entitlement sets, and checks that the app has no
update or donation address. The Debug app of the same job must have both.
