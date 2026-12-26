# Catalog API and Admin instructions

These rules add to the root `AGENTS.md` for `backend/catalog-api/`.

## Documents

| Subject | Owner |
| --- | --- |
| Routes and payloads | `docs/api.md` |
| Admin pages and actions | `docs/admin-behavior-contract.md` |
| Populations and formulas | `contracts/STATISTICS_CONTRACT.md` |
| Deployment and operation | `docs/operations.md` |
| Tables | `docs/schema.md` |

Update the owner document in the same pull request as the behavior. Replace the old rule
and the tests that encode it. Do not leave two versions of a rule.

## Changes

- Do not change the API, the database, authentication or data collection as a side effect
  of visual work. Keep visual changes and data changes in separate commits.
- Admin uses the Terento colors, type and existing components. It can be denser than the
  public website.
- Warning, danger, success and information states have text and an icon.
- A new font, script or image origin needs a review of the content security policy,
  privacy and third-party notices.
- Do not add explanatory text or tooltips to Admin.

## Deployment

Production has one path: one immutable-image request, `deploy <digest> <full revision>`,
from the deploy-only principal. Migrations run inside it, from the same image, before the
services are replaced. Do not add a second path, a manual SQL step or a migration input to
the workflow.

A migration must be backward-compatible with the running revision and with a rollback to
it. Prefer expand/contract changes: new tables, nullable columns or columns with a safe
default, and new indexes. A drop, a rename, a changed meaning, a large backfill or a step
that needs downtime requires a separate review.
