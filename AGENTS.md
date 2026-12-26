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
- Put temporary notes in the pull request, not in a new file.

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
| `release-<version>` | The Mac app and what ships inside it, one branch per version |
| `hotfix-<version>-<topic>` | A critical Mac app bug: crash, maps do not install, data loss |
| `api/<topic>` | Backend, catalog API and Admin |
| `web/<topic>` | Website and web installer |
| `docs/<topic>` | Documentation only |

- `<topic>` is short, lowercase and says what changes. No random suffixes and no
  `v2`, `final` or `deploy` branches.
- Collect all app changes of one version in its release branch and merge it with
  one pull request. Merge `main` into it; do not force-push.
- Split a change that touches more than one area.
- Continue an existing task on its branch. Delete a branch after its work is on
  `main` and nothing unique is left in it.
- Never stash or discard changes you did not make. Check staged, unstaged,
  untracked and ignored files before a reset, clean or branch removal.
- Keep machine-specific instructions in the ignored `AGENTS.override.md`.
