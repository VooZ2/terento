# Garmin device catalog

The catalog lists Garmin models and their facts. A model in the list was not necessarily
tested with Terento. The route and its fields are in the [API](api.md#device-catalog), and
the Maps value and permission in
[Installation authorization](../../../contracts/INSTALLATION_AUTHORIZATION.md).

## Sources

The scheduler collects the catalog every Monday after the map catalogs. It reads the JSON
that Garmin's own category pages use:

- The [smartwatch category](https://www.garmin.com/en-US/c/wearables-smartwatches/). The
  run fails without it.
- The [cycling category](https://www.garmin.com/en-US/c/sports-fitness/cycling-bike-computers-bike-radar-power-meter-headlights/),
  Edge computers only. If it fails, the run is `PARTIAL` and watches still update.

Product pages add specifications. A changed response shape stops the run and keeps the
previous catalog. An API request never reads Garmin.

Older models are added by reviewed migrations from Garmin's product pages, manuals and
Connect IQ device list. They are `HISTORICAL_REVIEWED`, and the collector does not touch
them.

A model that three complete collections in a row do not find is retired from retail. It
stays in the catalog with `active: true` and keeps its Maps value. Nothing is deleted.

## Identity of a model

- `id` is stable and uses plain letters, for example `garmin-fenix-8-47-amoled`.
  `model` keeps Garmin's spelling, for example `fēnix 8`.
- Color, band and material do not make a new model. Case size, screen, Solar and inReach
  do.
- A value that Garmin does not state stays null. The collector does not guess sizes,
  screens, part numbers or USB codes.
- Case size is the size of the case, not of the screen.

## Display names

Admin, the public pages and the app show names in the same way: the model with its
generation, then size, screen, Solar, inReach and special edition. Units and names are
written `47 mm`, `MicroLED`, `fēnix`, `inReach`. Missing facts are not filled in.
Formatting never changes an ID or a stored value. The shared examples are in
`contracts/fixtures/device-display-labels.json`.

## Images

Images only help a person recognize a device. They do not prove compatibility, and do not
mean support by Garmin.

| Order | Image | `source.type` |
| --- | --- | --- |
| 1 | `asset`: an approved image on `api.terento.app` | `OFFICIAL_PRODUCT_MEDIA` or `TERENTO_RENDER` |
| 2 | `sourceAsset`: Garmin's own image on `res.garmin.com` | `OFFICIAL_PRODUCT_MEDIA` |
| 3 | The neutral Terento image | `GENERIC_FALLBACK` |

- The catalog stores the address of a Garmin image. It does not download, copy or proxy
  the image. The Mac loads it directly after it checks the host.
- A photo of a bundle does not replace a photo of the device alone.
- An image matches at the level of its scope: `EXACT_VARIANT`, `MODEL_SIZE`, `MODEL`,
  `FAMILY` or `GENERIC`. Without a known size or screen, no more exact image is used.
- `terento-catalog-asset prepare` stores a private candidate and `approve` publishes it.
  Files are WebP, up to 8 MiB. States are `MISSING`, `PENDING_REVIEW`, `AVAILABLE` and
  `DEPRECATED`.
- Clients show this notice with Garmin images:

> Garmin and fēnix are trademarks of Garmin Ltd.
> Terento is an independent open-source project and is not affiliated with Garmin.
