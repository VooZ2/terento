# Terento versioning

Terento uses semantic versions: `MAJOR.MINOR.PATCH`.

- **MAJOR**: an intentionally incompatible public change.
- **MINOR**: a new capability.
- **PATCH**: a backward-compatible fix.

A public Git tag combines the version and the build:
`v<version>-build<CFBundleVersion>`, for example `v1.4.0-build52`.

`CFBundleVersion` is the ordering value of the in-app update check. It rises
with every public build and is never reset or reused. API schema and catalog
versions are separate numbers.

A new version is published at most once in 10 days. A critical bug (crash, maps
do not install, data loss) is the exception.

## Stable release

A stable release has a plain `X.Y.Z` label, uses the `stable` update channel and
is the Latest GitHub Release. It is built from `main`. Installed apps are offered
stable releases from the update manifest `site/updates/macos-arm64.json`.

The manifest version, build, label, tag, channel, minimum macOS, DMG URL, summary
and release notes URL must match the published release.

After `X.Y.Z` the next stable label is the same label with a higher build,
`X.Y.(Z+1)`, `X.(Y+1).0` or `(X+1).0.0`.

### Real-device gates

[`contracts/release-hardware-gates.json`](contracts/release-hardware-gates.json)
lists the checks that need a real watch. A gate is `PASS`, `FAIL` or `DEFERRED`.
`FAIL` blocks a stable release. A deferred gate has a dated maintainer decision
and is never described as passed.

## Pre-releases

A pre-release label is `X.Y.Z-beta.N` or `X.Y.Z-rc.N`. It is packaged from
`main`, uses the `beta` update channel and is published only as a GitHub
prerelease. It does not change the update manifest, so a stable installation is
not offered it. There is no `rc` channel, because installed apps know only
`stable` and `beta`.

| From | To | Manifest |
| --- | --- | --- |
| stable `X.Y.Z` | `beta.1` or `rc.1` of a newer version | unchanged |
| `beta.N` | the same label (rebuild), `beta.N+1` or `rc.1` | unchanged |
| `rc.N` | the same label (rebuild) or `rc.N+1` | unchanged |
| `rc.N` | `X.Y.Z` | `stable` |

Between release candidates only fixes are accepted.

## Release source

1. Merge the release source into `main` through the normal checks.
2. Package from that exact clean commit. GitHub must show it as a verified signed
   commit. `Packaging/release.sh` checks this through
   `Packaging/verify-github-release-source.py`. `--no-notarize` is only for local
   checks.
3. Create a new lightweight tag at that commit and check the remote tag before
   publishing.
4. Record the source commit with the checksums.

Published tags and releases are immutable. Never move, reuse, delete or recreate
one.

## Candidate file

`Packaging/release-candidate.json` lets the next build be merged before its
artifacts exist. It holds the version, a label that is the same or one step
ahead, and a higher build. The Xcode settings must match it, while public
downloads keep pointing to the published release. Release notes can hold a draft
section for the staged label. Remove the candidate file in the change that
updates the public metadata.

`Tests/release-documentation-tests.cjs` and `Packaging/release.sh` enforce these
rules. See [packaging](Packaging/README.md) for the steps.
