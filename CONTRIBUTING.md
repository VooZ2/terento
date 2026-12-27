# Contributing to Terento

Thank you for taking an interest in Terento. Contributions, bug reports, documentation improvements, and careful testing are welcome.

## Project status

Terento is a released, actively maintained open-source app for macOS. It is
available as a direct download and in the Mac App Store. The current version is
in `RELEASE_NOTES.md` and in GitHub Releases.

The app is the root Xcode target. It uses the SwiftPM package in
`app/TerentoCore/`, which also holds two developer tools for device write and
interruption checks. Do not use them to install maps.

## Before you start

- Read the root README and the README in app/TerentoCore.
- Search existing issues and pull requests before opening a new one.
- For security vulnerabilities, follow SECURITY.md instead of opening a public issue.
- Do not upload Garmin device dumps, map binaries, private logs, credentials, API keys, or personal data.

## Brand and user-facing changes

Before changing user-facing UI, public copy, CSS, admin UI, icons,
illustrations, screenshots, marketing documentation, or visual assets, read:

- `AGENTS.md`
- `brand/BRAND_GUIDELINES.md`
- `brand/DESIGN_TOKENS.json`
- the nearest scoped `AGENTS.md`

A normal feature PR must not silently introduce a new brand color, font, logo
variant, visual direction, or competing component language. Visual and copy
changes must preserve product truth, accessibility, clear status
communication, and the existing device-safety boundaries. A dedicated,
separately reviewed brand-system decision is required for exceptions.

## Development environment

The current native source module and production app expect:

- macOS 13 or newer;
- Swift 6 or newer and Xcode with SwiftUI support;
- Homebrew;
- Node.js 22 for JavaScript-backed web, native, admin, and release checks;
- Python 3.12 or 3.13 for backend tests;
- libmtp 1.1.23; and
- libusb 1.0.30, used by libmtp.

Build the SwiftPM source module from the repository root:

```sh
swift build --package-path app/TerentoCore
```

### Automated tests

Install backend test dependencies in a virtual environment before running backend
or full-repository checks:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -e 'backend/catalog-api[test]'
```

Run the suite relevant to your change from the repository root, or use
`Tests/run-all-tests.sh` for the complete release-equivalent matrix:

```sh
Tests/run-site-tests.sh
Tests/run-app-tests.sh
Tests/run-native-tests.sh
Tests/run-backend-tests.sh
Tests/run-release-tests.sh
Tests/run-shared-tests.sh
Tests/run-all-tests.sh
```

`Tests/test-suites.json` is the canonical inventory. Leaf runner names use
`site-`, `app-`, `native-`, `backend-`, `release-`, `shared-`, or `ci-` scope
prefixes. Inventory checks reject unassigned, missing, duplicated, or
incorrectly named tests.

Pull requests run the minimum safe suites selected from changed paths. Tags,
manual full runs, weekly runs, and `Packaging/release.sh` execute the complete
matrix.

If Node.js is not on `PATH`, set `TERENTO_NODE_BIN` to its executable before
running the checks. The repository's web, native, backend, and release
runners use the same override and do not depend on a machine-specific path.

Shared API contracts and fixtures live in [contracts/](contracts/README.md).
Read the fixtures directly; do not copy them into individual language packages.
[CI policy](Tests/README.md) lists the suites that a schema, fixture or
documentation change selects.

Hardware tests require an explicitly authorised personal Garmin device. They are not a substitute for automated tests and should not be run against a device containing irreplaceable data.

## Safe device testing

- Use only a device and account that you own or are explicitly authorised to use.
- Keep a current device backup before any test that can write or remove an object.
- Close other Garmin and MTP applications before testing.
- Use only the fixed test payloads for developer-only write and interruption tests.
- Never use a real map binary as a write-test payload.
- Confirm the target path and device identity before every write or removal test.
- Do not remove or overwrite files that Terento cannot prove it owns.
- Record the device model and test result without recording serial numbers or private device contents.

## Branches and pull requests

Target pull requests at the open `batch-<date>` branch. If there is none, target `main`,
and a maintainer moves the pull request to a batch. Name the branch by the area it
changes, for example `api/<topic>`, `web/<topic>` or `docs/<topic>`. Start the title with
the same area, for example `API:`. A branch in a fork can have any name. See
[branches and pull requests](AGENTS.md#branches-and-pull-requests).

Keep pull requests small and explain:

- what changed and why;
- which components are affected;
- how the change was tested;
- whether real-device testing was performed; and
- any remaining limitations or follow-up work.

Use clear, imperative commit messages. Do not mix unrelated refactors with a safety-sensitive device or map change.

## Review expectations

Changes should preserve the project's safety boundaries:

- fail closed when device identity, ownership, compatibility, or transfer verification is uncertain;
- never silently overwrite or remove unknown or unrelated device files;
- keep map downloads on the user's Mac and retain provider attribution;
- keep Garmin independence and trademark disclaimers intact;
- avoid collecting device data that the app does not need;
- add or update tests for behaviour changes; and
- document known limitations honestly.

## Maps, data, and third-party code

Do not commit map binaries or redistribute provider data unless the applicable licence explicitly allows it. Preserve source, attribution, and licence information for map providers and dependencies. Review THIRD_PARTY_NOTICES.md before adding a dependency, font, image, or external service.

## Questions

Use GitHub Issues for reproducible bugs and scoped feature requests. For security issues, follow SECURITY.md.

## CI dependency updates

All `github/codeql-action` steps must use the same pinned commit. Dependabot
groups these updates so initialization and analysis move together. The workflow
contract rejects mixed versions. Artifact uploads remain pinned and preserve
test output; CI dependency changes require successful checks before merging.
These tools run in GitHub Actions and are not bundled in the macOS app.
