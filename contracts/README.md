# Shared contracts

These JSON Schemas (Draft 2020-12) describe the public payloads of the Terento API.
They are documentation and test inputs. The running code does not load them.

| Schema | Payload | Body version |
| --- | --- | --- |
| `map-catalog.schema.json` | `GET /maps/catalog.json` and `/maps/catalog-v3.json` to `/maps/catalog-v8.json` | `schemaVersion: 2`, `catalogVersion: 1` |
| `device-catalog.schema.json` | `GET /devices/catalog.json` | `catalogVersion: 2` |
| `installation-policy.schema.json` | `GET /devices/installation-policy.json` | `schemaVersion: 3` |
| `compatibility-event.schema.json` | `POST /compatibility/events` | 1 to 4; the app sends 4 |
| `map-event.schema.json` | `POST /map-events` | `schemaVersion: 1` |
| `app-funnel-event.schema.json` | `POST /app-funnel/events` | `schemaVersion: 1` |
| `support-report.schema.json` | `POST /support/reports` | `schemaVersion: 1` |
| `map-preview-manifest.schema.json` | `GET /maps/previews/manifest.json` | `schemaVersion: 1` |
| `map-preview-areas.schema.json` | `map-preview-areas.json`, not an HTTP payload | `schemaVersion: 1` |

The web installer server payloads have fixtures (`web-installer-*.json`) and no
schema.

The meaning of the data is in these documents:

| Document | Subject |
| --- | --- |
| [App and API compatibility](APP_API_RELEASE_CONTRACT.md) | Release order, supported clients, delivery |
| [Installation authorization](INSTALLATION_AUTHORIZATION.md) | Who may write a map |
| [Statistics](STATISTICS_CONTRACT.md) | Populations, formulas, deduplication |
| [First run](APP_FUNNEL_CONTRACT.md) | Steps before the first installation |
| [Support reports](SUPPORT_REPORT_CONTRACT.md) | Reports that a person sends |
| [Web installer statistics](WEB_INSTALLER_STATISTICS_CONTRACT.md) | Records of the web installer |

## Map catalog versions

The body version stays the same. The route decides which providers a client sees,
because an old client can reject a catalog with a provider that it does not know.

| Route | Adds | Used by |
| --- | --- | --- |
| `catalog.json` | Freizeitkarte, OpenTopoMap | Early betas |
| `catalog-v3.json` | MapRando | Later betas |
| `catalog-v4.json` | BBBike with two map types | 1.0.x |
| `catalog-v5.json` | OSMapaPL, `conflictGroup`, the BBBike OpenTopoMap type | 1.1.0 to 1.2.x |
| `catalog-v6.json` | OpenFietsMap | 1.3.0 |
| `catalog-v7.json` | Lucky Maps, which needs one redirect that 1.3.0 refuses | 1.3.1 |
| `catalog-v8.json` | T-MZ | 1.4.0 and later |

Rules for clients:

- Two packages with the same `conflictGroup` share a map ID and cannot be on one
  device. The client blocks the second one and never deletes the first.
- Clients from 1.0.0 drop a package that they cannot validate and use the rest. An
  optional file of an unknown `kind` is ignored. A catalog without a usable package is
  reported as "update Terento".
- Clients ignore unknown fields. `required` describes what the server always sends.
- Map-level `sizeBytes` is the old download size. Use `downloadSizeBytes` and
  `installSizeBytes`.

`released-catalog-clients.json` pins the source revision of the published clients. The
daily check and the deployment check run their decoders against the live catalog.

The bundled `Resources/Maps/catalog.json` in the app has its own older shape. Do not
rewrite it to match the public schema.

`map-preview-areas.json` is the only list of places on the Map styles page, most
opened places first. The preview job and the site generator read it. Each language opens
on the first place in its own country, English on the first place, and lists that place
first. Use `scripts/select-preview-areas.py`
before you change it.

## Event rules

- Event schemas accept only listed fields. Do not add Unit IDs, serial numbers,
  accounts, local paths, raw logs, map files or permanent device identifiers.
- `id` and `operationId` are random UUIDs in the canonical text form.
- `canonicalDeviceId` is a candidate. The server decides the model.
- A custom map sends only the label `custom` and no map event.
- Current events need a strict SemVer `releaseLabel`. A label that ends in `-local`
  marks test data, which stays out of all statistics. One old beta shape without the
  label is still accepted.
- A value that the typed database columns cannot store gives `400`.
- Compatibility events are limited to 16 KiB and map events to 8 KiB. The server also
  checks rules that a schema cannot express, for example
  `mapResultIndex < selectedMapCount`.

Compatibility events can have `garminModelDescription` (1 to 160 characters) and
`garminModelPartNumber` (1 to 64 letters, digits or hyphens), read from
`GarminDevice.xml`. Codes `006-B…` and retail codes `010-…` use separate registries.

## Failure context

A version 4 compatibility event can have `failureContext` and
`originalFailureContext`. Both objects have the same closed shape. Null means absent.
Versions 1 to 3 reject the fields.

Required fields: `boundary`, `classificationSource` (`native` or `derived`) and
`devicePresence` (`unknown`, `present` or `absent`). A read error alone does not prove
that the device is absent.

`boundary` and the optional `lastSuccessfulBoundary` use one list:
`initial_snapshot`, `initial_inventory`, `prewrite_inventory`,
`prewrite_protection`, `write`, `readback`, `postwrite_inventory`,
`postwrite_snapshot`, `target_validation`, `postwrite_protection`, `cleanup`,
`manifest`, `source_validation_complete`, `preflight_policy_passed`.

| Optional field | Accepted values |
| --- | --- |
| `operation` | `snapshot`, `inventory`, `file_prefix`, `file_range`, `write`, `readback`, `cleanup`, `manifest`, `protection_check` |
| `executionMode` | `in_process`, `worker` |
| `resultKind` | `native_error`, `timeout`, `cancelled`, `process_launch_error`, `process_exit`, `request_io_error`, `response_io_error`, `decode_error`, `invalid_response`, `app_error`, `protection_failed` |
| `nativeCategory` | `detection`, `session_open`, `storage_read`, `inventory_read`, `object_read`, `allocation`, `invalid_argument`, `unspecified` |
| `nativeCodeNamespace` | `terento_snapshot`, `terento_inventory`, `terento_file_prefix`, `terento_file_range`, `terento_map_write`, `terento_map_verify` |
| `nativeResultCode` | Signed 32-bit integer, only together with `nativeCodeNamespace` |
| `retryCount` | 0 to 255. Repeats of the operation, not of the upload |
| `componentKind` | `main`, `contours` |
| `writeFailureStep` | `unknown`, `source_open`, `object_info`, `object_data`, `cancelled`, `object_metadata`. Only with `terento_map_write` -7 |
| `ptpResponseCode` | 1 to 65535. Only with step `object_info` or `object_data` |
| `conflictingApps` | `garmin_express`, `garmin_express_service`, `openmtp`, `macdroid`, `android_file_transfer`, `image_capture`. Only with `terento_snapshot` -5 |

Meaning of common native codes:

| Code | Meaning |
| --- | --- |
| `terento_map_write` -4 | No device session could be opened |
| `terento_map_write` -7 | libmtp started the send and it failed |
| `terento_map_write` -25 | The last permission check refused the send. Clients through 1.1.0 report -7 |
| `terento_map_verify` -8 | The session for the read-back could not be opened |
| `terento_map_verify` -9 | A sample could not be read. Clients from 1.2.2 repeat it once |
| `terento_map_verify` -11 | The bytes on the device differ from the source |

In `conflictingApps`, an empty list means that no listed app was running, and a
missing field means that the app did not check. A running app is a possible cause, not
proof. `ptpResponseCode` is the device's MTP response, or a transport error on the Mac
such as `0x02FF` (USB) and `0x02FA` (timeout).

### Protection details

The optional `protection` object needs `protectionBoundary` (`pre-write` or
`post-write`) and `protectionReason`:

| Reason | Allowed boundary |
| --- | --- |
| `target-present-before-write` | `prewrite_protection` |
| `non-target-object-added`, `preexisting-object-removed`, `preexisting-object-changed`, `inventory-ambiguous` | `prewrite_protection`, `postwrite_protection` |
| `target-missing`, `target-duplicate`, `target-invalid`, `target-filename-mismatch`, `target-size-mismatch` | `target_validation`, `postwrite_protection` |

Optional fields:

- `stableIdentityComparisonVersion`: 1 or 2, only when the comparison ran.
- `beforeObjectCount`, `afterObjectCount`, `addedObjectCount`, `removedObjectCount`,
  `changedObjectCount`: 0 to 16384. Leave out a count that is not known. Do not clamp.
- `affectedFolder`: with an added, removed or changed object only. One of the standard
  `/GARMIN` folder names in the schema, `map-file`, `garmin-root`, `garmin-other` or
  `outside-garmin`.
- `inventoryRule` with `inventory-ambiguous` only: `malformed-location`,
  `ambiguous-handle`, `ambiguous-location`, `missing-ancestor` or
  `ancestor-not-directory`, each with `inventorySide` (`baseline` or `live`). The value
  `unresolved-difference` has no side.
- `targetPresent`, `targetUnique`, `targetKindMatches`, `targetFilenameMatches`,
  `targetSizeMatches`, `targetPathMatches`, `targetItemIDMatches`: true, false or null.
  Null is unknown. Compare item IDs only inside one session.

A reason must not contradict these facts. For example, `target-missing` needs
`targetPresent=false`.

### Cleanup and contours

- A failed cleanup has `failureContext.boundary=cleanup` and
  `cleanupAttempted=true`. `originalFailureContext` keeps the first failure unchanged
  and is valid only in this case. When both contexts name a `componentKind`, the values
  must match.
- A successful cleanup does not change the original failure.
- Clients through 1.0.0 report a refused cleanup as a cleanup failure with
  `cleanupAttempted=false`. It is accepted only in the exact shape of
  `compatibility-event.valid-context-cleanup-declined.json`.
- A successful main map can have a context only for failed contours:
  `componentKind=contours`, `optionalComponentSelected=true` and
  `optionalComponentOutcome=FAILED`.

The context is diagnostic. It never changes a result, a classification or a
permission. It contains no text from the device, path, file name, serial number, Unit
ID, object ID, hash or map content.

## Inventory metrics

A version 4 event can have `inventoryMetrics`: `scope` (`FULL` or `GARMIN`),
`prewriteObjectCount` (0 to 10,000,000), `prewriteDurationMs` (0 to 86,400,000), and
the optional `postwriteObjectCount` and `postwriteDurationMs`. They are diagnostic and
are never counted.

## Change a contract

1. Read the serializer, the validator, the API document and every consumer.
2. Add a response field as optional. A breaking change needs a new version or route,
   and the server must support it before a client uses it.
3. A new event field needs a privacy review and a place in the server's list of
   accepted fields.
4. Update the schema, its `required` list, the fixtures and the document in the same
   change.
5. Run all suites with `Tests/run-all-tests.sh`. [Tests/README.md](../Tests/README.md)
   lists the suites that CI selects for each contract file.

Fixtures in `fixtures/` are read by the Python, Swift and Node tests. They contain
synthetic data only. The name of an invalid fixture says which error it must give.
