# Catalog database

PostgreSQL. The forward-only migrations in `src/terento_catalog/migrations/` are the
exact definition of every table, constraint and index. This page explains what each
table is for and the rules that the SQL does not show.

No table holds map files, Unit IDs, serial numbers, accounts, local paths, manifests,
raw logs, raw request bodies or client addresses.

## Maps and providers

| Table | Holds |
| --- | --- |
| `map_provider` | One row per provider with a known adapter: state, license, attribution, previews switch, health interval, first activation |
| `provider_source` | Reviewed source addresses. HTTPS only |
| `map_package` | One map of a provider: provider ID, region, country codes, map type, availability |
| `map_artifact` | The `main` or `contours` file of a package: address, sizes, checksum, proof, validation state |
| `map`, `map_version` | The same maps in the older shape that the first catalog route uses |
| `provider_health_check` | Results of health checks. Kept for 30 days, and always the latest |
| `catalog_collection_run` | Collections with their counts of new and changed packages |
| `provider_recheck`, `provider_artifact_check` | Rechecks requested in Admin and their results |

- `download_size_bytes` is the network size and `install_size_bytes` the final IMG size.
  Null is unknown. A map with an unknown download size is not published.
- A failed collection keeps the previous rows. Only a complete collection retires a
  package.
- `first_activated_at` decides whether a provider can appear in a catalog at all.
- `managed_by_terento` is about the catalog. It is not ownership of a file on a device.

## Map style previews

`map_preview_layer` has one row per place and style with its status, package, release and
last error. `map_preview_release` lists the published tile sets.
`map_preview_package_bounds` remembers the area of a map version, so a map that does not
cover a place is not downloaded again. `map_preview_area_score` holds how different the
styles look. `map_preview_lease` lets one renderer work at a time. Tiles are files on the
asset volume, not rows.

## Devices

| Table | Holds |
| --- | --- |
| `device_family`, `device_model` | Garmin models and their variants |
| `device_identity_mapping` and its audit | Links from XML, USB and retail codes to models, each approved, rejected or pending |
| `device_usb_identity` | Reviewed USB identity of a model |
| `device_asset` | Terento-hosted images and their approval |
| `device_collection_run` | Collections of the Garmin catalog |

Important columns of `device_model`:

| Column | Meaning |
| --- | --- |
| `map_capable` | Yes, No or null for unknown. It decides the [installation policy](../../../contracts/INSTALLATION_AUTHORIZATION.md) |
| `active` | False only for a deliberate withdrawal |
| `consecutive_missed_collections` | 3 or more means retired from retail |
| `record_source` | `CURRENT_RETAIL`, `HISTORICAL_REVIEWED` or `EVIDENCE_DISCOVERED` |
| `collector_managed` | Whether the weekly collector may update the row |
| `support_status` | Internal note. It gives no permission |
| `specification_evidence` | Source and time of reviewed facts |

## Results from the app

| Table | Holds | Kept |
| --- | --- | --- |
| `compatibility_evidence_event` | One result of a map on a device | 24 months |
| `map_update_diagnostic` | One report of a map update | 24 months |
| `map_download_event` | Download, install and update events of catalog maps | 24 months |
| `app_funnel_event` | First-run steps | 24 months |
| `support_report` and its audit | Reports that people sent | 12 months |

- The event UUID is the key, so repeated delivery changes nothing.
- Original values are never changed. Assessments, corrections, assignments, lifecycle
  changes and publication decisions are in separate audit tables. The newest identity
  audit row of a result is the decision that applies.
- `failure_context`, `original_failure_context` and `inventory_metrics` are JSONB columns
  with a closed shape ([contract](../../../contracts/README.md#failure-context)). Absent
  is SQL null.
- `diagnostic_status` (`ACTIVE` or `RESOLVED`) is about the review, not about the result.
  `diagnostic_workflow_status` is `OPEN`, `IN_PROGRESS` or `PLANNED` (`UNDER_REVIEW` only
  in old rows). `PLANNED` needs `planned_version`, and `planned_note` says what the fix
  solves.
- `statistics_exclusion_code` marks a result outside the scope. It stays stored.
- `is_local_test` rows are left out of all statistics and can be deleted in Admin.
- `reported_map_id` keeps a map ID that was not in the catalog when the event arrived.

Views and functions:

- `terento_fresh_result_classification` decides whether a result is a success, a failure
  or not started. Every read model uses it.
- `terento_is_app_store_release` separates App Store results.
- `compatibility_model_statistics` gives the counts per model. Admin and the public
  compatibility routes read it. These reads turn off PostgreSQL JIT, because compiling
  takes longer than the query.

`compatibility_model_review` holds the publication decision. Its key is the reported
identity, or `device:<model ID>` for a model that has web installer results only.

## Web installer

`web_installer_event` holds page events and `web_installer_relay_job` holds server jobs,
both for 24 months. The view `web_installer_map_result` lists the results that count.
`web_installer_identity_audit` holds model decisions. `installer_version` is the web
installer's own version, or null when the record did not say. See the
[contract](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md).

## Downloads of the app

- `github_download_snapshot` has one row per hour with the `.dmg` and `.zip` totals and a
  fingerprint of the counted files. `github_release_marker` has the published releases.
- `app_store_daily_metric` and `app_store_daily_update` have Apple's daily totals.
  `app_store_report_instance` and `app_store_report_day` make sure that a report is used
  once and that a newer report replaces a day. `app_store_sync_state` has the last read.

## Admin and operation

`admin_user` and `admin_session` hold sign-in data. Passwords, session tokens and CSRF
tokens are stored only as hashes. `admin_audit_log` holds every administrative action.
`operational_observation` (180 days) and `scheduler_heartbeat` feed the Health page.
`schema_migrations` lists the applied versions.

## Migrations

- Files are applied in order, once, inside a transaction, by `terento-catalog-migrate`.
- A migration must work with the running version and with a rollback to it. Add tables,
  nullable columns and indexes. Do not drop, rename or change the meaning of data that is
  in use.
- Never edit the SQL of an applied migration. Add a new one.
- Data migrations change only rows that still have the expected old value.
- Test a migration on PostgreSQL, not only on SQLite.
