# Garmin device catalog

## Source and scope

The sources are Garmin's official [smartwatch category](https://www.garmin.com/en-US/c/wearables-smartwatches/) and, for Edge
cycling computers only, Garmin's official [cycling category](https://www.garmin.com/en-US/c/sports-fitness/cycling-bike-computers-bike-radar-power-meter-headlights/)
(owner decision 2026-11-02), each read through the official category JSON
endpoint used by that page. The collector runs weekly on Monday
at 03:00 UTC after the map-collection phase (currently the reference provider
collector; future provider collectors run through their reviewed adapters). It
never scrapes or fetches external sources during an API request.

From the cycling category the collector keeps only Edge products; radars,
lights, power meters, pedals and sensors are not catalogued. The smartwatch
category is the required source: if it fails the run fails. A failed or empty
Edge scan is a warning, so the run is `PARTIAL`, watch rows still update and
no row is counted as missed. The collector does not expand into automotive,
marine, handheld, dog, or other product categories. Garmin's retail category is not a
complete historical device database, so known older models may be inserted
from separately reviewed sources.

The current official JSON request is:

```text
https://www.garmin.com/c/api/getCategoryProducts?categoryKey=10002&locale=en-US&storeCode=US&appName=www-category-pages
https://www.garmin.com/c/api/getCategoryProducts?categoryKey=Cycling&locale=en-US&storeCode=US&appName=www-category-pages
```

This is an implementation detail of Garmin's own category page, so a changed
response shape fails closed and preserves the previous catalog.

## Device catalog versus compatibility

`/devices/catalog.json` primarily answers: “This Garmin product exists in the
official current retail catalog.” Its additive nullable `mapCapable` field
reports the stored catalog Maps value (`true`, `false`, or `null` for Unknown),
the same value the installation policy uses (`null` → `PENDING`); it is not
public compatibility evidence and does not by itself authorize a write. New
collector rows take that value only from official specification evidence
([`INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md)). Compatibility status is deliberately absent from
this public contract. Retail rows are collector-managed; a model that leaves
Garmin's current category stays in this endpoint with `active: true` (retired
from retail, see below), while reviewed historical
rows have `record_source = HISTORICAL_REVIEWED` and
`collector_managed = false` and are intentionally excluded from this endpoint.
The existing validated fēnix 8 USB identity (`VID 0x091e`, `PID 0x51b8`) is
stored separately and is not copied to other devices.

The native write gate uses the separate `/devices/installation-policy.json`
projection. It requires a reliable Garmin base-model match and uses available
variant facts only to narrow the candidate rows. Evaluate each variant
attribute independently. If reliable signals for one variant attribute
conflict, treat that attribute as unknown and do not filter candidates on it.
**Conflicting variant evidence broadens the candidate set. It does not by
itself deny authorization. Authorization is determined from the Maps
capability of all remaining possible candidates.** All remaining active
candidates with `mapCapable=true` produce `APPROVED`; all with `false` produce
`BLOCKED`; mixed or any `null` capability produces `PENDING`. Unknown variant
facts are not mandatory when they do not change the candidate Maps result.
`support_status`, public Compatibility status, success counts, and USB/MTP
facts are not substitutes for this policy. Unknown base models, ambiguous
base-model identity, mixed/unknown candidate capabilities, blocked rows, and
temporarily unavailable policy results are read-only for map operations.
Matching is normalized exact base-model matching, never a family or substring
match. A conflict between base-model identities (unlike a variant-attribute
conflict) remains `PENDING`.
The policy payload's `baseModel` is derived from `model`, while
`canonicalModel` retains SKU detail; all active rows with the same exact
normalized base identity remain candidates until known variant facts narrow
them. A prior or stale `catalogDeviceID` is only a hint and cannot narrow or
select candidates by itself. A single variant may be selected only when
current connected-device facts independently establish it; otherwise, retain
all remaining candidates. Thus conflicting variant hints with all-Yes
candidates still produce `APPROVED`. Edge is not permanently excluded: an
Edge base model absent from the catalog is `PENDING`, and the MTP Edge rows of
migrations 090 and 091 (Maps=Yes) are authorized by the same rules; the older
Edge generations of migration 091 carry Garmin's Maps value since migration 093
(five without any published value stay `PENDING`). Safe Update
refreshes the policy at start and before its first write.

The historical registry in `terento_catalog.historical_devices` is versioned
and sourced from Garmin's official Connect IQ compatible-device references.
It includes fēnix 7/7S/7X, the fēnix 7 Pro/7S Pro/7X Pro identities (including
the reviewed no-Wi-Fi Solar editions), fēnix 6 variants, epix Gen 2, and
Forerunner 955. A shared evidence event can resolve to one of these rows even
when the current retail collector has never returned it. Historical rows are
never counted by retail absence. Migration 075 adds further reviewed
map-capable historical catalog rows for installation authorization (listed in
`docs/schema.md`); they are catalog rows only and are not added to this
evidence-resolution registry.

The private admin view is additive and is not part of this public contract.
`/admin/devices.json` is authenticated and may include catalogue sync
metadata, map-capability state, operator support state, installation
aggregates joined by the exact canonical device record ID, and image
observability fields (`asset`, `sourceAsset`, `image`). Admin `mapCapable` and
`Catalog Maps` expose the stored nullable `device_model.map_capable` value
without a Map Manager fallback. A classifier or installation observation is
reported separately as `observedMapCapability` and cannot authorize a write.
The HTML page may render an allowlisted `res.garmin.com` `sourceAsset` as a
thumbnail when no controlled `AVAILABLE` asset exists; that image is not
proxied by Terento. Public clients must continue to use
`/devices/catalog.json` for catalog data.

## Admin time display

Authenticated `/admin` pages keep API and storage timestamps in UTC ISO 8601,
then render them in the visitor's browser time zone by default. The header
includes a time-zone selector for manual IANA-zone changes; the choice is
stored only in that browser's local storage. This changes presentation only
and does not alter API fields, database values, or collector schedules. One
shared formatter renders admin timestamps as `YYYY-MM-DD HH:mm` in the selected
zone; the Dashboard trend query and bucket labels use that same selected zone,
including local midnight boundaries. The zone remains available from the
selector and timestamp tooltip rather than being repeated beside every value.

## Canonicalization

Display names retain official diacritics, for example `fēnix`. Stable identity
IDs use ASCII canonical slugs, while `canonicalModel` remains a readable ASCII
identity, for example:

```text
garmin-fenix-8-47-amoled

canonicalModel: "fenix 8"
```

The parser records explicit case sizes in millimetres and explicit display or
power labels such as AMOLED, Solar, and MicroLED. Color, band, material, and
similar cosmetic SKU differences collapse to one meaningful device record.
Functional variants such as Tactical Edition remain part of the stable ID.

If case size, display type, or part number is absent in the official source,
the corresponding field remains null. The collector does not guess values or
USB identities. Partial model-plus-size evidence must not be serialized or
matched as an exact display variant; for example, `fēnix 8 - 47mm` without
display evidence cannot claim an AMOLED-only exact variant.

## Asset policy

Garmin image URLs may appear in the official category response. The weekly
collector preserves only an HTTPS URL hosted by `res.garmin.com` as source
metadata; it does not download, mirror, or proxy the image. A bundle photo
(`/products/BUNDLE…` or `BNDL…`) never replaces a stored photo of the device
alone. A production API
response can contain a Terento-controlled `asset` only when a separate,
explicit `AVAILABLE` record exists in `device_asset`
with the necessary source, license, checksum, storage, and scope metadata, and
its URL is under the same API origin `https://api.terento.app/assets/devices/`.
Supported scopes are `EXACT_VARIANT`, `MODEL_SIZE`, `MODEL`, `FAMILY`, and
`GENERIC`. A new or unillustrated device is represented as:

```json
"asset": {"status": "MISSING"}
```

The internal lifecycle is `MISSING`, `PENDING_REVIEW`, `AVAILABLE`, or
`DEPRECATED`. `PENDING_REVIEW` and `DEPRECATED` candidates are not publicly
exposed as URLs. There is no public approval route; preparation and approval
are explicit operator actions.

### Device Assets and Attribution

Images are presentation metadata used only to identify the connected device.
They are not evidence of compatibility and do not imply Garmin endorsement,
partnership, certification, or official support. The asset and compatibility
systems remain independent: an asset may be `AVAILABLE` while compatibility is
`UNKNOWN`, and a device may be `VERIFIED` while its asset is `MISSING`.

Every public `AVAILABLE` asset contains a validated source declaration:

| `asset.source.type` | `brand` | `attributionRequired` | Meaning |
| --- | --- | --- | --- |
| `OFFICIAL_PRODUCT_MEDIA` | `Garmin` | `true` | Official Garmin media used only for identification |
| `TERENTO_RENDER` | `Terento` | `false` | Terento-created visual representation |
| `GENERIC_FALLBACK` | `Terento` | `false` | Neutral fallback illustration |

The catalog-level `legal` object is shared metadata rather than repeated legal
text in every device row. The required Garmin notice is:

> Garmin and fēnix are trademarks of Garmin Ltd.
> Terento is an independent open-source project and is not affiliated with Garmin.

The macOS client reads `asset.url`, `asset.version`, `asset.scope`,
`asset.source.type`, and `asset.source.attributionRequired` from this API. If
no applicable controlled `asset` exists, it may use `sourceAsset.url` only when
the URL is HTTPS, hosted by `res.garmin.com`, and carries valid Garmin source
metadata. If `sourceAsset` is not yet present, the macOS client may derive the
same official product-media path from a validated catalog part number. The
client downloads that source image directly to the user's Mac and caches it
locally; the catalog API never relays the image. Invalid or incomplete source
metadata is ignored and the generic fallback remains. Authenticated admin HTML
pages, including `/admin/devices`, may additionally load allowlisted
`https://res.garmin.com` URLs as thumbnails so operators can verify that a
catalog row has a model-matched official product image. The catalog API still
never downloads, mirrors, or proxies those bytes.

## Asset delivery and fallback contract

The intended flow is:

```text
weekly Garmin discovery → device catalog metadata
approved asset → api.terento.app asset storage → macOS local cache
no approved asset → official Garmin sourceAsset → macOS local cache
no applicable image → generic Terento watch fallback
```

For an available asset, the client matches in this order:
`EXACT_VARIANT`, `MODEL_SIZE`, `MODEL`, `FAMILY`, `GENERIC`. Missing display or
size evidence cannot select a more-specific asset. It uses a local cache key
derived from the asset checksum, or from URL plus version when no checksum is
present. A changed version or checksum downloads a new cache entry. A missing
catalog, insufficient identity precision, failed checksum, or missing asset
always falls back to the generic Terento watch. The collector creates the
`MISSING` baseline only; asset acquisition and approval remain separate
manual operations.

## Controlled asset workflow

The `terento-catalog-asset` operator command accepts a local file or HTTPS
source, validates a normalized WebP, and writes candidates into private review
storage. `prepare` creates `PENDING_REVIEW`; `approve` atomically publishes the
validated WebP under `/assets/devices/` and changes the record to `AVAILABLE`.
The public API never serves review storage. The runtime limit is 8 MiB and
dimensions must be valid and between 1 and 16384 pixels.

## Historical evidence and retail retirement

Compatibility ingestion resolves a reviewed historical identity in the same
database transaction as event insertion. If no reviewed identity matches, the
event remains stored under its privacy-minimised textual identity instead of
being rejected because it is absent from the retail catalog. This resolution
does not grant a device write and is not consulted by the native write safety
profile.

The collector writes only current retail rows. A historical row is not part of
the collector's absence counter and remains active in the database regardless
of how many weekly retail collections omit it. Current retail rows are never
deleted automatically. A model absent from three consecutive successful
complete collections is retired from retail but stays active, so installation
authorization keeps following its stored Maps value.

## Failure policy

The collector writes only after the category response has passed shape and
scope validation. A product-page enrichment failure keeps the successful
category record but marks that run partial. A category-source failure leaves
the previous catalog untouched and records a failed collection run.

Records are never deleted automatically and retail absence never deactivates
a model. After a model is absent from three consecutive successful full weekly
collections it is retired from retail (`consecutive_missed_collections >= 3`)
and keeps `active = true`; partial collections do not increment that counter,
and a model seen again is current retail once more. Retired records remain in
the catalog for identity, compatibility work and installation authorization.


## Display-only label contract

Admin inventory, installation/review lists, public compatibility cards and the
native connected-device heading use presentation labels, never replacement
identity keys. Model retains Pro, generation, 7S/7X, Mk3i and other official
model distinctions. Variant orders supplied facts as case size, screen
(AMOLED/MicroLED/MIP), Solar, inReach, then existing special-edition labels.
Use `47 mm`, `MicroLED`, `fēnix` and `inReach` consistently. Rectangular dimensions
already present in text stay rectangular (for example `41 × 46 mm`).

Only fields supplied by the displayed record are formatted. Assigned installation
rows display their exact linked catalog variant as described below. No family or
lookalike lookup fills missing size/display/features; null is not false. Conflicting
screen words do not choose one screen. Raw model/variant strings, canonical IDs,
source specs, event assignments, historical identities, approval decisions and
counts are preserved. The raw `/devices/catalog.json` model/variant contract
continues to support released clients. Shared presentation fixtures live in
`contracts/fixtures/device-display-labels.json`.

The fēnix 9 family is classified as map-capable in both backend and native
registries, based on Garmin's official [Map Manager instructions](https://www8.garmin.com/manuals/webhelp/GUID-708A8F4D-9A78-49CF-9528-DE109BBCC472/EN-US/GUID-501D6F25-266A-4913-8F18-35AEEB9335DE.html).
The public catalog no longer applies the model-name fallback: a stored NULL is
published as `mapCapable: null` (Unknown), so catalog, installation policy and
app agree; an explicit stored true/false remains authoritative. The classifier
remains only the native display registry mirror and the admin
`observedMapCapability` hint, never a stored or published Maps value. Native write authorization uses
the separate installation-policy projection and resolver above, including its
stored nullable capability and active-state checks. This task adds no other
unknown family without reviewed additional-map evidence.

Identity review presents the original XML model first. When explicitly
reported Solar/inReach features have matching catalog rows, operator suggestions
prefer those specific rows over rows whose corresponding feature is unknown;
likewise a reported case size prefers the rows that state that size over a
same-name row whose size is unknown (the legacy unsized epix Pro (Gen 2) row).
The complete authoritative assessment remains available and still controls
assignment. Remaining same-model choices display screen/Solar properties rather
than repeating model/SKU names. An unknown catalog feature is never treated as
false, and genuine AMOLED/MIP/Solar ambiguity remains unresolved.

The admin Installations table resolves its Variant label from the exact
`canonical_device_model_id` catalog record, matching the linked device card.
Unassigned rows retain their reported variant. This read-only presentation
lookup does not rewrite evidence identity, specifications, assignments or counts.


## Reviewed epix Pro size inventory

The historical registry includes epix Pro (Gen 2) in 42, 47 and 51 mm AMOLED
variants. These are case diameters, not display diameters. Garmin sources:
[42 mm](https://www.garmin.com/en-US/p/894039/),
[47 mm](https://www.garmin.com/en-US/p/894067/),
[51 mm](https://www.garmin.com/en-US/p/884088/). Each stores its own official
product-media URL; Sapphire Edition photos illustrate the size, without
claiming the connected watch's lens, finish or band. No media is mirrored.
The unsized historical record and existing assignments remain intact. New
records start NOT_EVALUATED and are not collector-managed retail entries.
Reported `EPIX PRO` is a narrow generation-label alias for `epix Pro (Gen 2)`
in evidence comparison. Size conflicts still exclude other candidates. The
alias does not approve XML/USB mappings or assign reports automatically. The
installation policy uses the same alias as a reviewed base-model alias. Alias
rows copy every `epix pro gen 2` row under `baseModel: "epix pro"`. The owning
rule is in [`INSTALLATION_AUTHORIZATION.md`](../../../contracts/INSTALLATION_AUTHORIZATION.md).


## Historical model photography

Reviewed official product-page media fills missing images for fēnix7/7S/7X,
fēnix7 Pro/7S Pro/7X Pro (including no-Wi-Fi rows), Forerunner965 and the
unsized epix Pro row. Regional Garmin product pages remain usable even when
the US retail category no longer lists a model. Product-page provenance is
retained under specification_evidence.source_image; URLs are linked directly.
Photos represent the model, not a connected watch's exact finish, band or
connectivity edition. Model/specification/approval data is unchanged. Admin
and public model views prefer this official model photo over a controlled
GENERIC asset. Generic artwork remains the last resort when no reviewed photo
is available; family imagery must be deliberately reviewed, never guessed from
an unrelated generation.

### Forerunner 955 photograph

Migration 052 fills the missing historical Forerunner 955 image from the
[official non-Solar product page](https://www.garmin.com/en-US/p/777655/).
The original Garmin-hosted photograph represents this model; it does not
assert the connected watch's band or color. Existing nonempty media, model
identity, specifications, approvals and evidence remain unchanged.

### Historical watch photo completeness — 2026-09-15

The current retail catalog contains 86 device rows and every row has an
allowlisted Garmin `sourceAsset` URL. The public compatibility catalog contains
14 model cards, all with a Garmin source image; no public card uses the generic
fallback image. The historical review registry had 12 additional map-capable
records without reviewed media. Migration 053 fills those records with direct
Garmin-hosted photographs for D2 Mach 1, Descent Mk1/Mk2, Enduro 2, fēnix 5X,
fēnix 5 Plus, Forerunner 945, quatix 6/7 and tactix Charlie/Delta/7.

The migration updates only `source_image_url` and the `source_image` evidence
object when the URL is empty. It preserves model IDs, display and size
specifications, approval state, assignments and installation statistics. The
photos remain remote Garmin assets; Terento does not mirror or repackage them.

### Photo review of the whole catalog (2026-12-24)

Every catalog photo was compared with Garmin's product pages and device list.
Migration 105 gives the 15 models without a photo a Garmin-hosted one and
replaces 5 photos: Forerunner 945 and tactix 8 51 mm AMOLED (bundles), quatix 7
Pro (badge), Edge Explore 820 (showed Edge 820) and fēnix 7 Pro without Wi-Fi
(showed the Sapphire edition). Dual Power editions use the photo of the Solar
watch with the same case, fēnix 6X uses fēnix 6X Pro, and quatix 8 Pro 51 mm
uses the 47 mm watch. Garmin hosts Edge Explore only at 150 px. After the
migration no catalog model needs the generic fallback image.
