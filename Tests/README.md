# Tests and CI

`test-suites.json` lists every test runner by suite. `ci-test-inventory-tests.py` rejects a
runner that is missing, duplicate, not executable or in no suite. Run one suite with
`python3 Tests/run-test-suite.py <suite>`; a local run stops at the first failure.

## Which suites run

`select-test-suites.py` picks the suites for a pull request:

| Change | Required checks |
| --- | --- |
| Ordinary Markdown, including component READMEs | shared/CI documentation and inventory checks |
| Root README, release notes, `VERSIONING.md`, packaging/native dependency docs, third-party notices | release plus shared/CI; the root README also site |
| Markdown read as a contract by a suite test (`contracts/README.md`) or owned by one (`contracts/STATISTICS_CONTRACT.md`: backend) | that suite plus shared/CI |
| Admin boundary check and its test (`scripts/infra/check-admin-boundary.py`, `Tests/admin-access-boundary-tests.py`) | shared/CI |
| Legal web source | site, release, shared/CI |
| App shell or presentation | app, shared/CI |
| Native core or lifecycle | app, native, shared/CI |
| `app/TerentoCore/` `Views/` source or a `run-app-*` runner | app, shared/CI; `ConnectScreen.swift` also native |
| `run-native-*` runner | native, shared/CI |
| Backend implementation | backend, shared/CI |
| Public update manifest, release candidate record, `release.sh`, published client list, hardware gate decisions | release, shared/CI; the manifest also site |
| Contract schemas, and fixtures no Swift test decodes | the suites listed in `CONTRACT_SUITES`, shared/CI |
| Unprefixed `Tests/` script | all suites except macOS app and native |
| Brand tokens | site, backend, shared/CI; the regenerated app token file selects app |
| Site deploy workflow or `site-deploy/` container files | site, shared/CI |
| Other `.github/` automation or non-site/release `scripts/` | all suites except macOS app and native |
| Test inventory | all suites except macOS app and native; a new or changed macOS runner selects its suite by its own path |
| `ci_scripts/` | app, native, shared/CI |
| A contract fixture Swift tests decode, shared test runtime or unknown path | all suites |

A server or schema change does not start the macOS suites. The backend suite checks it
against saved event fixtures. The macOS suites check the app against it on the next app
change, weekly and in `release.sh`.

`scripts/check-pull-request.py` checks the rules for pull requests in `AGENTS.md`. A wrong
branch name, target or title fails before any suite starts. The level, the reviews and
the documentation line are checked after the suites, in `build-and-test`. After you correct
the pull request, re-run the failed job; the suites do not run again. The check of a
batch covers every pull request in it. The levels come from the target branch. A pull
request of a bot is skipped while only bots commit to it. CI can see that a GO is written
and covers the last commit, not who gave it, and a pull request can change the check
itself: the review covers both.

A pull request to a batch does not run the app and native suites. The pull request of the
batch to `main` runs them. In a batch and in a manual run on a branch the required job is
named `build-and-test (not for main)`, so its result does not count for `main`. After you
change the target of a pull request to `main`, close and reopen it to start the checks.

Every suite runs weekly, on a release tag and on a full manual run. A manual run with
`selection_base=main` picks the suites of a branch instead. The required check
`build-and-test` fails when a selected suite fails or is cancelled. A new commit cancels the
older run of the same pull request. A deployment is never cancelled midway.

### App and native suites

These two suites run in Xcode Cloud, everything else runs on Linux.
`ci_scripts/ci_post_clone.sh` selects the suite by the workflow name, `App tests` or
`Native tests`. The GitHub jobs `macOS app tests` and `Native safety tests` wait for that
result (`scripts/wait-for-xcode-cloud.py`).

- A result also counts for a commit that differs only in files no macOS suite reads:
  `site/` except `site/updates/`, `site-deploy/`, `.github/`, the main README, this file and
  the release notes.
- The weekly run takes the newest result of the last day and a half on `main`, also when
  `main` has changed since that Monday build.
- Both workflows start by themselves for a pull request to `main` that changes `app/` or
  `Packaging/`, and weekly on `main`.
- When only another file selects a macOS suite, such as `Terento.xcodeproj` or
  `ci_scripts/`, or a build did not start, start the workflow for the branch in Xcode and
  rerun the failed job.
- Pull requests from forks are not built. A maintainer pushes the reviewed commit to a
  branch in this repository.
- When the monthly Xcode Cloud hours are used up, pull requests that need a macOS suite wait
  until the hours renew.

## What the suites cover

- **App:** screens, wiring and text rules.
- **Native:** manifests, provider identity, downloads, storage, installation, update,
  removal and recovery. The runners use the real coordinators and the real C bridge with an
  offline libmtp and a temporary support folder. No device is needed.
- **Backend:** unit tests, migrations on PostgreSQL (applied twice, to prove that a repeat is
  safe) and read models on PGlite. CI installs the pinned PGlite and sets
  `PGLITE_MODULE_PATH`. Without it, a local run skips these tests and says so.
- **Deployment helper:** the image and migration gates, the lock, rollback and the allowed
  SSH arguments, all with fakes. It never connects to a server.
- **Site:** content in six languages, layout rules, structured data and generated files.
- **Release:** version identity, notes, manifest and hardware gate records.

A simulated device does not replace a test on a real one.

## Catalog checks for released apps

`validate-released-map-catalog.sh` runs the catalog decoder of every app in
`contracts/released-catalog-clients.json` against the live catalogs, daily and after an API
deployment. It compiles the published sources on Linux with the stand-ins in
`scripts/linux-swift/`. `validate-live-map-catalog.sh` does the same for the current source.
The paths `app/TerentoCore/Tests/run-native-provider-neutral-tests.sh` and
`Stage1ProviderNeutralTests.swift` are read from released sources: do not move them.

Two optional checks read a saved live response: `TERENTO_POLICY_CONTRACT_PATH` for the native
authorization runner and `TERENTO_COMPATIBILITY_CONTRACT_PATH` for the compatibility runner.
`TERENTO_MAP_EVENT_FIXTURE_OUTPUT` exports map events encoded by Swift for the API tests.

## Rules for tests

- Test behavior and structure, not function names, spacing or exact sentences.
- A test never bypasses the installation authorization gate and never sends an event.
- A bug fix comes with a test that fails without the fix, or with the reason why that is not
  possible.
- Keep migrations, contracts and fixtures of released apps, also when they name old versions.
- `run-test-suite.py` sets `TERENTO_LOG_DIRECTORY` to a temporary folder. Set it when you
  start a runner directly, so that the logs of the installed app are not overwritten.
- The filter speed is only reported. Set `TERENTO_ENFORCE_FILTER_BENCHMARK=1` on a quiet Mac
  to enforce the 16 ms p95 limit.

## Failures

Each runner saves its log in `test-results/` (ignored by Git). GitHub keeps it for 14
days. The logs of the macOS suites are in Xcode, Report navigator, Cloud. No
test is repeated automatically. Find the cause before a rerun: a green rerun is not a fix.
[CI_HTTP.md](CI_HTTP.md) says which network requests can be repeated.
