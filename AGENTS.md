# Terento repository instructions

These rules apply to every contributor and coding agent. A scoped `AGENTS.md`
adds rules for its folder.

## Before you start

- Read the nearest scoped `AGENTS.md` and the canonical document of the area
  ([documentation ownership](PROJECT_STRUCTURE.md#documentation-ownership)).
- Run `scripts/check-workspace-state.sh`. `origin/main` is the canonical source
  and the only deployment source.
- For UI, public copy, CSS, icons, illustrations or screenshots, also read
  `brand/BRAND_GUIDELINES.md` and `brand/DESIGN_TOKENS.json`.

## Changes

- Make the smallest complete change. Do not add unrelated cleanup.
- Keep the safety, privacy, licensing, device-ownership and provider rules of the
  canonical documents.
- Update tests when behavior changes. Do not change application or API behavior
  as a side effect of documentation or visual work.
- State open limitations in the pull request.
- Add a file only when something reads or runs it and no existing file fits. Remove
  what your change makes unused in the same change. If it is unclear whether a file
  is used, remove it in a test copy and run the checks first. Applied migrations,
  released-client fixtures and license texts are never leftovers.

### Review levels

The riskiest path a change touches sets its level. When in doubt, take the higher one.

| Level | Changes | Before merge |
| --- | --- | --- |
| 1 | Text, documentation, visuals without a behavior change, patch dependency updates | Author self-check |
| 2 | Site, Admin, API or app behavior, CI rules, additive migrations | A separate review |
| 3 | USB/MTP, map writes, Update, Remove, manifests, download validation, installation authorization and model identity, data read by released clients, telemetry, deploy and release scripts, libmtp/libusb, new providers, every app version before release | Test scenarios written before the code, a separate review, and a real-device test when device behavior changes |

- A review follows the rules on `main`, not those on the reviewed branch, and
  approves one commit. A later commit needs a review of the difference only. A merge
  of the target branch without conflicts keeps the approval.
- A visible change also needs a design review: the rendered result at desktop and phone
  width, in light and dark where both exist, against `brand/BRAND_GUIDELINES.md`.
- The pull request template has a line for the level, each review and the documentation.
  CI rejects a level below `.github/review-levels.json`, which lists the lowest level for
  each path, a missing GO, and a GO that does not cover the last commit. A review of a
  change to these checks looks for a way around them.
- A finding is blocking or a note. A blocking finding needs evidence: a failing
  case, or a file and line.
- A bug fix includes a test that fails without it, or says why that is not possible.

## Documentation

- Update the canonical document in the same change as the behavior. Replace the
  old text. Do not append a second version of a rule.
- Describe the current product and the current rules only. Do not keep release
  history, dates of decisions, plans or test logs in documents. Git and GitHub
  Releases hold the history.
- Keep it short and exact. One fact has one home; link to it from other places.
- Do not write who decided something, personal names, private conversations,
  server addresses, backup details, credentials, or local paths.
- Do not describe working functions as untested, unreleased or not deployed. Check
  the published release and the live service before you write a status.
- Terento is a released app. Do not call it a proof of concept, a prototype, a test
  version or a beta.
- Put temporary notes in the pull request, not in a new file.

`Tests/ci-documentation-tests.py` rejects the wording it can recognize and long
documents. The review covers the rest.

## Product and brand

- Brand sources, in order: `brand/logo/logo.svg` (geometry never changes),
  `brand/DESIGN_TOKENS.json`, `brand/BRAND_GUIDELINES.md`, generated platform
  files, screenshots and mockups.
- Do not add brand colors, fonts or visual directions in a feature task.
  `Interactive Primary` is the only primary action. `Warm Stone` is never one.
- Instrument Sans is for brand and headings, Inter for UI and text, JetBrains Mono
  for diagnostics and technical identifiers.
- Normal UI describes outcomes, not MTP, IMG, USB handles or file systems.
- Every status has text and an icon. Color is never the only signal.
- Do not add explanatory text to the UI without a maintainer's approval.
- Keep keyboard focus and accessibility.
- Public claims match the published release. An internal compatibility status is
  not a public support claim.

## Source locations

- `app/TerentoCore/`: production native core and its tests.
- `app/Terento/`: application shell. `Terento.xcodeproj/` stays at the root.
- `contracts/`: shared payload schemas and fixtures. Tests read them from there.
- `backend/catalog-api/`: catalog API, scheduler and Admin.
- `site/`, `site-deploy/`: public website.

Map-write authorization is owned by `contracts/INSTALLATION_AUTHORIZATION.md`,
statistics by `contracts/STATISTICS_CONTRACT.md`. Support status, public
Compatibility and install counts never grant or revoke write permission.

## Production deployment

The API has one deployment path: one immutable-image request,
`deploy <digest> <full revision>`, from a deploy-only principal. Migrations run
inside it. They must be backward-compatible with the running revision and with a
rollback to it, so prefer expand/contract changes. Do not add a second path. See
[operations](backend/catalog-api/docs/operations.md).

## Branches and pull requests

| Branch | Use |
| --- | --- |
| `batch-<date>` | Finished changes that go to `main` together, for example `batch-2027-01-15` |
| `release-<version>` | The Mac app and what ships inside it, one branch per version |
| `hotfix-<version>-<topic>` | A critical Mac app bug: crash, maps do not install, data loss |
| `hotfix-<topic>` | A critical fault of the live website, API or Admin |
| `api/<topic>` | Backend, catalog API and Admin |
| `web/<topic>` | Website and web installer |
| `docs/<topic>` | Documentation only |
| `ci/<topic>` | GitHub workflows, test selection and repository scripts |

- `<topic>` is short, lowercase and says what changes. No random suffixes and no
  `v2`, `final` or `deploy` branches.
- Only batch, release and hotfix branches, reverts and bots merge into `main`. Every other
  pull request targets the open batch branch.
- Add a pull request to a batch with a merge commit or squash, not with a rebase. Resolve a
  conflict between the batch and `main` in a pull request to the batch.
- Merge a batch with one pull request, then deploy once. Before that, one review reads the
  documentation of the whole batch together: exact, no repetition, no leftovers.
- A hotfix does not wait for a batch. It needs the same level, reviews and tests.
- A pull request title starts with its area: `App:`, `API:`, `Admin:`, `Web:`,
  `Docs:` or `CI:`, and that of a batch with `Batch:`. CI rejects another title, branch
  name or target, except those of GitHub's Revert button and of bots.
- Collect all app changes of one version in its release branch and merge it with
  one pull request. Merge `main` into it; do not force-push.
- Split a change that touches more than one area.
- Continue an existing task on its branch. Delete a branch after its work is on
  `main` and nothing unique is left in it.
- Never stash or discard changes you did not make. Check staged, unstaged,
  untracked and ignored files before a reset, clean or branch removal.
- Keep machine-specific instructions in the ignored `AGENTS.override.md`.
