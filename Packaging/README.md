# Terento macOS release packaging

`Packaging/release.sh` builds the release ZIP and DMG. It builds a fresh arm64
Release app, runs all tests, checks the bundled libmtp and libusb, signs, sends
the app to Apple for notarization, staples it, and checks both installers with
Gatekeeper and a launch test. It does not publish anything.

The App Store build is separate: see [App Store](AppStore/README.md). The rules for
versions, builds, tags and channels are in [versioning](../VERSIONING.md).

## Requirements

- A clean checkout of the GitHub-verified release commit on `main`, and an
  authenticated `gh`.
- Xcode, Node.js, `rg` (ripgrep) and Python 3.12 or 3.13. Set `TERENTO_NODE_BIN`
  if Node.js is not on `PATH`.
- Homebrew libmtp, or `LIBMTP_PREFIX`, for the SwiftPM tests only. The app bundles
  its own [native libraries](NativeDependencies/README.md).
- In the login Keychain: one Developer ID Application identity of team
  `VXALAZU3B5` and the notarytool profile `TerentoNotary`.

Certificates, keys and passwords are never stored in the repository.

## Build a release

```sh
RELEASE_TAG="v${release_label}-build${build_number}" Packaging/release.sh \
  --version "$marketing_version" --build "$build_number" \
  --release-version "$release_label"
```

The results are `dist/Terento-<release-label>-macOS-arm64.zip` and `.dmg`, with
their sizes and SHA-256 checksums printed at the end. The command stops when the
output exists. Use `--overwrite` only for output that was never distributed.

Dry run without Apple and without installers. The result is not for distribution:

```sh
Packaging/release.sh --no-notarize --version "$marketing_version" \
  --build "$build_number" --release-version "$release_label"
```

What the script enforces:

- The build number is higher than every tagged build, and the label, version and
  channel match the Xcode settings and the manifest or candidate file.
- Release inputs contain no test flags, fixtures or test hooks, and the bundled
  catalog equals the production catalog.
- Nested code is signed from the inside out with the Hardened Runtime. The app has
  no `get-task-allow` and no Homebrew or developer paths.
- The archives contain only `Terento.app`, and the DMG also an `Applications`
  shortcut. No resource forks, extended attributes or quarantine data.

A failed run keeps its folder under `/private/tmp`. If Apple rejects the app, read
the reason with
`xcrun notarytool log <submission-id> --keychain-profile TerentoNotary`.

## Release labels and test data

Every build that is not a public release has a label ending in `-local`, for
example `1.4.1-local`. The API stores its events as test data and keeps them out
of all statistics and public compatibility.

- `verify-release-label.sh` runs in the Xcode build. It refuses an empty,
  `development` or `-local` label in Release and in any AppStore build that can
  reach App Store Connect. An ad-hoc signed AppStore test build can keep `-local`.
- Do not install a test build with a public label. Do not create an installation
  only to check public counters. Do not relabel or delete old events by guessing.

Test launchers. Each one works only beside a `-local` build:

| Launcher | Use |
| --- | --- |
| `local-paused-provider-test.command` | Shows and unlocks providers that are `PAUSED` on the server, for a test before activation |
| `local-contour-test.command` | Limits optional OpenTopoMap contours to two regions (Debug) |
| `local-finishing-diagnostics.command` | Writes extra Finishing trace lines to `~/Library/Logs/Terento/` (Debug) |

They do not change the server, region policy or installation authorization.
Normal builds keep a bounded `finishing.log` without a launcher.

## Release checklist

Before packaging:

1. Set the version, build, label and `TERENTO_RELEASE_CHANNEL` in Xcode for every
   configuration.
2. Deploy and verify the API that accepts everything the new client sends
   ([contract](../contracts/APP_API_RELEASE_CONTRACT.md)).
3. Update every surface the release makes wrong: root README, app README, release
   notes, Download pages, Home, FAQ, guides, Compatibility, About, troubleshooting,
   screenshots, structured data, privacy and legal text. Leave correct ones alone.
4. Remove what this release made unused: files nothing reads or runs, replaced
   names, routes and flags, and text that still calls a replaced version current.
   Older leftovers go in a separate pull request. A hotfix checks only its own area.
5. Merge to `main` and package that exact commit on the newest available macOS.
   Before a new major macOS release, record a separate test. Until then report the
   future-OS result as pending.

Publishing:

1. Create the lightweight tag at the packaged commit. Create the GitHub Release
   with the ZIP and DMG. A stable release is Latest and not a prerelease.
2. Download both files again and compare the checksums.
3. Update `site/updates/macos-arm64.json`, `RELEASE_NOTES.md` and
   `contracts/released-catalog-clients.json`, and regenerate the site as below.
   The summary has at most 240 characters, a limit of old clients.
4. After the merge to `main`, confirm the live manifest, the download links and the
   checksums, and that System health shows the same release and website build.

If the release observation has to be sent again, run Swift CI on `main` with
`run_release_gate=true` and `send_health_report=false`.

The app only checks for updates and opens the official download page after the
person confirms. It does not download, mount or replace itself.

### Site generation

Use the complete order in `regenerate_site` of
`Tests/run-site-generator-parity-tests.sh`. A later step rewrites the output of an
earlier one, so one generator alone gives stale pages. Then:

1. `python3 scripts/build-markdown-pages.py --write`
2. `python3 scripts/normalize-structured-data.py --write`
3. Commit the pages, then `python3 scripts/generate-sitemap.py --write`. The
   sitemap dates come from Git history.

Raise `GUIDE_CONTENT_REVIEWED` in `scripts/build-guide-pages.py` when the text of a
guide changes.

### Release notes format

Each section of `RELEASE_NOTES.md` from `1.2.1` on has exactly:

1. The title `# Terento v<release label> (build <build>)`.
2. An introduction of one or two short paragraphs.
3. `## WHAT'S NEW?` with a bullet list.
4. `## WHAT'S FIXED?` with a bullet list.

An empty block keeps its heading and one bullet, for example
`- No fixes in this release.` Describe what people notice. Do not describe a
deferred device check as passed. `Tests/release-documentation-tests.cjs` enforces
the format. Older sections keep their original structure.

## Application icon

The icon PNG files are generated from `brand/logo/logo.svg`:

```sh
xcrun swift Packaging/generate-app-icon.swift
```
