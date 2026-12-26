# Test and CI policy

`test-suites.json` is the inventory; suite names describe ownership, not individual
test counts. `ci-test-inventory-tests.py` rejects unassigned, missing, duplicate
and non-executable runners. `select-test-suites.py` selects affected suites.

Operation-diagnostics engine fixtures first verify that missing authorization
produces no installation attempt, then supply the shared approved catalog
fixture before exercising downstream preflight failures. Tests must not bypass
the production authorization gate or depend on a live policy request.

Release audits may additionally pass a freshly downloaded read-only response via
`TERENTO_POLICY_CONTRACT_PATH` to the native authorization runner and
`TERENTO_COMPATIBILITY_CONTRACT_PATH` to the compatibility-status runner. These
optional checks use the real Swift clients and temporary test caches, never
upload events or contact a Garmin device. Ordinary CI remains fixture-based.
The policy check requires schema 3, policy version at least 3, a known approved
fēnix 8, an approved MTP Edge 840 (migration 090), an approved older Edge 830
(Garmin Maps=Yes, migration 093) and pending unknown and Edge 520 (Maps
Unknown, migrations 091 and 093) identities. Update the audit assertions
explicitly if the live catalog scope changes; do not reinterpret a failed check
as success. Local Docker skips require separate actual CI runtime evidence.
The map-statistics runner accepts `TERENTO_MAP_EVENT_FIXTURE_OUTPUT` to export
fresh Swift-encoded current and legacy-shaped events for API validation, including
present and absent `mapResultIndex`. Export only synthetic fixtures, never live
device telemetry; the audit must pass them through API validation locally.

| Change | Required checks |
| --- | --- |
| Ordinary Markdown, including component READMEs | shared/CI documentation and inventory checks |
| Root README, release notes, `VERSIONING.md`, packaging/native dependency docs, third-party notices | release plus shared/CI; the root README also site |
| Markdown read as a contract by a suite test (`contracts/README.md`, `site-deploy/README.md`) or owned by one (`contracts/STATISTICS_CONTRACT.md`: backend) | that suite plus shared/CI |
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
| Site deploy workflow, `site-deploy/` container files or IndexNow publication state | site, shared/CI |
| Other `.github/` automation or non-site/release `scripts/` | all suites except macOS app and native |
| Test inventory | all suites except macOS app and native; a new or changed macOS runner selects its suite by its own path |
| `ci_scripts/` | app, native, shared/CI |
| A contract fixture Swift tests decode, shared test runtime or unknown path | all suites |

A server or schema change does not run the macOS suites: the backend suite checks
it against the retained event fixtures, and the macOS suites check the
current app against it on the next app change, weekly and in `release.sh`.

The app and native suites run in Xcode Cloud, everything else on Linux.
`ci_scripts/ci_post_clone.sh` selects the suite by the workflow name, `App tests` or
`Native tests`. The GitHub jobs `macOS app tests` and `Native safety tests` only wait
for that result (`scripts/wait-for-xcode-cloud.py`), so `build-and-test` stays the one
required check and a pull request without app changes waits for nothing. A result also
counts for a commit that differs only in files no macOS suite reads (`site/` except
`site/updates/`, `site-deploy/`, `.github/`, the main README, this file and the release notes), for
example the merge to `main` or a release tag. The weekly run needs a result from the
last day.

Xcode Cloud starts both workflows for pull requests to `main` that change `app/` or
`Packaging/`, and weekly on `main`. When only another file selects a macOS suite, such
as `Terento.xcodeproj` or `ci_scripts/`, or a build did not start, start the workflow for
the branch in Xcode and rerun the failed job. Pull requests from forks are not built: a
maintainer pushes the reviewed commit to a branch in this repository. When the monthly
Xcode Cloud hours are used up, no build starts, and pull requests that need a macOS
suite wait until the hours renew.

The full release matrix runs on tags, manual full checks, weekly CI and release
packaging. A manual dispatch with `selection_base` (`main`, task
branches only) instead selects suites from the branch's changes since that
base and skips the live catalog gate; the compatibility refresh and the site
deploy use it for their snapshot and IndexNow state PRs. The required `build-and-test` aggregate rejects failed/cancelled jobs;
only intentionally unselected suites may be skipped. In CI (`CI=true`) a suite
runs every runner and lists all failing runners at the end; local runs stop at
the first failure. A newer PR commit cancels older PR CI. Deployment jobs are serialized, not cancelled mid-mutation.

## Purpose of each check

App checks cover presentation behavior and wiring. Native checks cover manifests,
provider identity/acquisition, storage, safe install/update/removal and failure
recovery. Text/layout checks are not hardware evidence. Prefer behavior and
structural assertions to exact function names, spacing values or prose sentences.
The native prefix-session runner executes the production C bridge and Swift
transport against an offline libmtp fixture, including current-handle reuse and
batch result correlation. It never requires a connected device. Update regression
tests apply the canonical raw protected-inventory transition before manifest commit.
Keep privacy, trusted destinations, release identity and safety guards explicit.

Backend checks include unit tests and a real PostgreSQL migration/health round
trip. Migration versions must be unique before any DB connection is opened.
Applying migrations twice deliberately tests idempotency; do not remove the
second execution. Deployment repeats backend checks on its own exact commit;
removing that repeat requires a verified same-SHA quality artifact handoff, not
trust in an earlier PR head. The current explicit rerun is retained.

PostgreSQL read-model regressions run production SQL against PGlite
(PostgreSQL/WASM) with every catalog migration applied. CI installs the pinned
`@electric-sql/pglite@0.5.8` with `npm install --no-save --ignore-scripts`,
checks the lockfile integrity hash, and exports `PGLITE_MODULE_PATH`. With
`CI=true` a missing module fails those tests instead of skipping them; local
runs without the module skip them and say so.

The production-operations contract runner exercises the fixed root helper,
generic image-inventory/ledger-prefix migration gate, one deploy lock spanning
migration and service replacement, deploy rollback guards, the deploy-only SSH
argument allowlist, and owner installer preflight/apply behavior using offline
fakes and temporary files. It never connects to a production host, database,
registry, or Docker daemon. A passing run does not prove the helper is
installed or authorize its installer apply mode.

The deployment contract deliberately covers the forward cases 001..063 with a
database ledger through 062, 001..065 with a ledger through 063, equal
inventory, ledger gaps/ahead states, candidate gaps/aliases/duplicates,
migration failure, and postcondition mismatch. It also asserts that GitHub
sends only `deploy <digest> <revision>` and that no remote migration command
or target-specific workflow remains.

Backend test modules are named by current ownership: provider acquisition and
catalog projection live in `test_provider_catalog.py` and `test_maprando.py`,
event validation/lifecycle tests live in their respective modules, and Admin
map activity/API tests live in `test_admin_map_activity.py` and
`test_catalog_api.py`. The shared `FakeProviderDatabase` lives in the
non-discoverable `api_test_fixtures.py` helper; it is not an additional test
suite.

`validate-live-map-catalog.sh` tests the current checkout decoder against live
routes for a candidate. Daily monitoring and API deployment additionally use
`validate-released-map-catalog.sh` with immutable published source commits from
`contracts/released-catalog-clients.json`. In CI both run on Linux: the
unchanged Swift sources compile against the stand-ins in `scripts/linux-swift/`
(OpenSSL hashing, no logging). `release.sh` runs the live check on macOS.
Those tests execute source decoders,
not the downloaded application or Garmin hardware. The known historical
Freizeitkarte synthetic IMG fixture is adapted in the temporary test file to
use each catalog row's release instead of a fixed May 2026 date. Historical
identity matrices always verify all bundled rows, then separately verify the
unchanged live catalog. Clients that intentionally hide unavailable providers
must decode zero live rows for an explicitly blocked provider; missing providers
and unexpected counts still fail. Diagnostics name the bundled/live matrix,
installation eligibility and actual/expected counts. Current clients preserve
unavailable rows and their fixtures are left unchanged. Production
sources and decoder validation remain pinned and unmodified; unknown fixture
layouts fail closed. The current fixture also verifies that the production
source validator still rejects a mismatched release. Weekly CI does not duplicate
the daily live monitor. CodeQL scans Python on affected paths and weekly.

## Local mutation simulations

The native managed-update simulation executes production coordinators, source
validation, physical ownership, comparison, durable manifests, protected inventory
and ledger transitions with injected I/O and an isolated temporary application
support directory. Its mutation counts describe simulated device I/O. The native
authorization executable separately counts calls at the real C mutation boundary.
The installation runner also invokes the real cleanup-refusal path through an
offline native fixture and verifies durable recovery with zero native operations.
No simulated provider, fixture state or telemetry client enters the app target.
Release isolation checks run on compiler inputs and the actual packaged bundle.

## Test log isolation

`Tests/run-test-suite.py` points `TERENTO_LOG_DIRECTORY` at a fresh temporary
folder. The app's diagnostic log (`TerentoLogLocation`) and the finishing trace
(`FinishingTrace`) honor it, so test runs never overwrite the owner's
`~/Library/Logs/Terento` files (`log.txt`, `finishing.log`, `failure-report.*`)
that are used as real-watch evidence. Runners started outside the suite runner
must set it too; production builds never set it.

## Failures and retries

Each runner streams output and saves its first-attempt log under ignored
`test-results/`; GitHub keeps the logs for 14 days, and the macOS suite logs are in Xcode
under Report navigator, Cloud. No assertion is automatically retried.
The diagnostics test observes the actual scheduled upload task through a
compile-only test accessor. Waiting for completion replaces the old 180/100 ms
sleep assumptions. The manual-retry fixture deliberately takes 300 ms to
complete successfully, exceeding the old assertion window; a 30-second harness
timeout still fails a hung task.

Filter performance is reported without a machine-speed assertion in normal CI.
A controlled benchmark sets `TERENTO_ENFORCE_FILTER_BENCHMARK=1` and retains the
16 ms p95 target. All functional/catalog invariants remain mandatory.

A failed run report must state: failing step/assertion; evidenced cause; whether
runtime or the test changed; why the invariant was preserved; focused result;
and required integration gates. A green rerun alone is not a fix. Keep unresolved
race hypotheses open until a controlled reproduction supports the conclusion.

HTTP retry policy is documented in [CI_HTTP.md](CI_HTTP.md). Only bounded
transient transport failures may retry; malformed data, failed assertions and
authentication failures remain failures. SSH retries only a confirmed connection
timeout before the remote command can run. A dropped established connection
must be investigated before replaying a mutation.

Site publication comes from main once. Live manifest identity must match the
tested file, not merely report arm64. Operations-observation delivery is distinct
from deployment/test success; permanent reporting configuration errors are still
visible. Do not mute notifications to hide unexplained failures.

## Documentation hygiene

Keep current behavior in component READMEs and API contracts, release identity in
release notes/manifest, and dated evidence in `history/`. Do not accumulate local
candidate instructions in current build documentation. Public instructions must
work without private `internal/` files. Preserve legal sources, migrations,
legacy client contracts and regression fixtures even when they refer to old versions.

For a same-beta or next-numbered-beta candidate, release contracts separately validate the exact
Xcode/candidate build and the still-published manifest/notes/downloads. The
candidate must advance the build and preserve the public version/label; it
cannot carry distribution URLs or checksums. Removing it restores the direct
Xcode/public-manifest equality requirement.

Release documentation checks also protect the current Compatibility semantics:
the public page is a successful-installation directory, exact model/variant
entries require at least one successful shared installation, and a missing
model is not an unsupported claim. This public evidence threshold does not
grant or revoke native write authorization, which is determined separately
from catalog Maps capability. The release gate checks all six guide locales,
release identity parity, generator-produced help copy, and known retired
public wording without scanning internal status terminology.
