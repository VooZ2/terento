# Terento project structure

## Repository areas

| Area | Purpose |
| --- | --- |
| `app/Terento/` | macOS application shell, `Info.plist`, entitlements and resources |
| `app/TerentoCore/` | Production SwiftPM package: native core, libmtp bridge, resources and tests |
| `Terento.xcodeproj/` | macOS application target and build configurations |
| `Packaging/` | Build, signing, notarization and App Store scripts. No certificates, credentials or release files |
| `backend/catalog-api/` | Catalog, devices, compatibility evidence, diagnostics and Admin. Metadata only, no map hosting |
| `contracts/` | [Shared JSON schemas, fixtures and behavior contracts](contracts/README.md) read by the Python, Swift and Node tests |
| `site/` | Public website, localized pages and public assets |
| `site-deploy/` | Website container configuration |
| `legal/` | Sources of the public legal pages |
| `brand/` | Brand assets, tokens and guidelines |
| `scripts/` | Site generators, maintenance and deployment helpers |
| `Tests/` | [Test inventory, suite selection and cross-component checks](Tests/README.md) |
| `.github/workflows/` | CI and deployment workflows |
| `ci_scripts/` | Scripts that Xcode Cloud runs before and after a build |

## Documentation ownership

Each durable behavior has one canonical document. Other documents link to it and
do not repeat it. Generated public pages are output, not a source.

| Domain | Canonical document |
| --- | --- |
| Native app behavior | `app/TerentoCore/README.md` |
| Admin behavior | `backend/catalog-api/docs/admin-behavior-contract.md` |
| API routes and payloads | `backend/catalog-api/docs/api.md` |
| API operation and deployment | `backend/catalog-api/docs/operations.md` |
| Map-write authorization | `contracts/INSTALLATION_AUTHORIZATION.md` |
| Statistics populations and formulas | `contracts/STATISTICS_CONTRACT.md` |
| App and API release order | `contracts/APP_API_RELEASE_CONTRACT.md` |
| Versions, tags and channels | `VERSIONING.md` |
| Packaging and publication | `Packaging/README.md` |
| Website content | Generators and localized sources in `scripts/` and `site/` |
| Published release | `site/updates/macos-arm64.json`, `RELEASE_NOTES.md` and the GitHub Release |
| Product overview | `README.md` |

## Local and generated files

- `internal/`, `docs/`, `deploy/` and `AGENTS.override.md` are ignored
  local material. A durable rule belongs in the canonical document above.
- `app/TerentoCore/.build/`, `app/TerentoCore/.swiftpm/` and `dist/` are ignored
  build output.
- Committed files that a generator rewrites, such as `site/**/index.md` and
  `site/sitemap.xml`, are marked `linguist-generated` in `.gitattributes`, which
  names the generator.

## Build

The Xcode target uses the source in `app/TerentoCore/`. Build the package alone
with `swift build --package-path app/TerentoCore`. The Swift module name
`TerentoPoC` is an old internal identifier. It is not a product status.

## CI

`swift-ci.yml` selects the suites for a pull request and reports the required
check `build-and-test`. `reusable-catalog-api-quality.yml` holds the backend
tests, the PostgreSQL migration checks and the Docker build. The selected backend
job and `deploy-catalog-api.yml` both use it. See [CI policy](Tests/README.md).
