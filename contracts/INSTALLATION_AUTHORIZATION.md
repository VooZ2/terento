# Installation authorization

This contract decides when Terento may write a map to a device. The server owns the
decision data: the Garmin device catalog and its Maps value. The app and the web
installer apply the same rule to the connected device.

The following never give or remove write permission: the public Compatibility pages,
the evidence status (`TESTED`, `SUPPORTED`, `VERIFIED`), the number of installations,
and Admin `support_status`.

## The decision

1. The device must be a Garmin with a reliable base model name. The name is
   normalized and compared as a whole. There is no match by family, prefix or part
   of a name.
2. Take all active catalog rows of that base model.
3. Narrow them with reliable facts about the variant: size, screen, Solar, inReach.
   Each fact is used separately. A fact that is missing or has conflicting evidence
   is unknown, and it does not narrow the rows.
4. Look at the Maps value of every remaining row:

| Remaining rows | Result |
| --- | --- |
| All Maps = Yes | `APPROVED` |
| All Maps = No | `BLOCKED` |
| Mixed values, any unknown value, or no row | `PENDING` |

Conflicting evidence about the variant therefore widens the set of rows and does not
deny permission by itself. A conflict about the manufacturer or the base model is
different: the identity is unreliable and the result is `PENDING`.

`catalogDeviceID` is only a hint. An inactive row never gives permission. When the
policy cannot be fetched or is invalid, the result is `CATALOG_UNAVAILABLE`. It is a
temporary failure, not proof that the device is incompatible. Only `APPROVED` allows
a write.

## When it is checked

- **Install:** before the download and again at the write boundary.
- **Update:** at the start and immediately before the first write. The connected
  identity is compared around both checks.
- After writing starts, cleanup uses the safety facts of that operation and needs no
  new policy.

An earlier approval is not reused. Every check fetches a fresh policy. All other
checks still apply: live device, ownership, free space, no overwriting, and content
verification.

## Policy payload

`GET /devices/installation-policy.json` returns `schemaVersion: 3`, defined by
`installation-policy.schema.json`. Responses use `Cache-Control: no-store`.

- Do not add fields to schema 3 while beta clients that require its exact keys are
  supported. Clients from 1.0.0 ignore unknown fields.
- A field that can narrow or remove permission needs a new `schemaVersion`.
- A client that receives a higher `schemaVersion` reports `UPDATE_REQUIRED` and does
  not write.

## Reported names that differ from the catalog

Two reviewed tables in
`backend/catalog-api/src/terento_catalog/installation_policy.py` handle these names.
The server adds copies of real catalog rows to the policy, so the result still comes
from the Maps value of the real rows. Copies differ only in `baseModel` and in an
`id` with the suffix `@alias-<name>`.

**`GENERATION_LABEL_BASE_MODEL_ALIASES`**: a reported name that means exactly one
catalog model.

| Reported | Catalog base model |
| --- | --- |
| `epix pro` | `epix pro gen 2` |
| `fenix 5 plus apac` | `fenix 5 plus` |
| `fenix 6x pro asia` | `fenix 6x pro` |

An alias is not used when a real row has the reported name. No regional word is
removed in general. Add an alias only with evidence that the device reports the name
and that the name means one catalog model.

**`AMBIGUOUS_REPORTED_BASE_MODELS`**: a name that several generations report. All of
them become candidates. The entry is `epix`, reported by the original epix and by
epix (Gen 2). If any row of these models is inactive, nothing is added and the rows of
the reported name decide alone.

The [identity assessment](../backend/catalog-api/README.md#model-identification)
uses the same tables. It never gives write permission.

## Where the Maps value comes from

The collector reads Garmin's product specifications. It fills only an unknown value
and never replaces a stored Yes or No.

- **Yes:** a map row says `yes` (`MAP_POSITIVE_ROWS`).
- **No:** a row about map support as a whole says `no` and no row says `yes`
  (`MAP_NEGATIVE_ROWS`).
- **Unknown:** no such row, or conflicting values.

Both lists are in `collectors/garmin/specifications.py`; change them together. Rows in
a golf section are not evidence, because they describe golf-course maps. A model name
never sets the value. The source and the time are stored in `specification_evidence`.

Models that Garmin no longer sells are added by a reviewed migration as
`HISTORICAL_REVIEWED` rows:

- Maps = Yes needs an official Garmin specification or manual that states map
  support.
- Maps = No needs both of these: the specifications list no map row while a map model
  of the same generation has one, and the reviewed list in `map_capability.py` names
  the model as non-map.

Admin has no Maps editor. A stored value changes only with a migration.

`active=false` means a deliberate withdrawal. A model that leaves Garmin's shop is
retired from retail after three complete weekly collections without it. It stays
active, so its owners keep the same decision.

## Edge

Edge bike computers with map support follow the same rules, without a separate list.
A Solar edition has the base model of its series, so all rows of a series need the
same Maps value. Many older Edge models connect as USB storage. Terento uses only MTP
and cannot open them, even when their Maps value is Yes.

To withdraw a model that the collector manages, store Maps = `false`. The collector
could fill an empty value again.

## Write target

Permission from the server does not replace the check of the live device.

- The device must have exactly one root folder named `GARMIN` in any letter case, with
  a nonzero storage ID. A missing root, several roots, or an incomplete physical
  identity stops the operation. There is no fallback storage, no folder creation and
  no exception for a model.
- The profile is checked before the download and again in the inventory immediately
  before the write.
- Paths are compared as `/GARMIN/…`. The original root name is kept, so a renamed root
  during an operation is a difference.
- A profile failure is a preparation failure with `writeStarted=false`. Logs contain
  only a fixed `target_reason`: `root_missing`, `root_ambiguous`, `storage_invalid`,
  `root_invalid`, `identity_invalid` or `profile_mismatch`.

Content checks before an update or a removal are described in the
[native core](../app/TerentoCore/README.md#content-checks). They do not give
permission by themselves.

## Web installer

The web installer applies the same rule to the model name that the device reports over
WebUSB. The base model is the name up to its first variant word (size, Sapphire,
Solar, AMOLED, MIP, MicroLED, inReach, or a case or band material). It also requires
every remaining row to be `IN_SCOPE`.
