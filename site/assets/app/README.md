# Website application screenshots

## December 23, 2026 (1.4.0) refresh

Seven screenshots from Terento 1.4.0 replace the corresponding masters:
installing-maps, install-maps, manage-maps, map-selected, maps-done,
your-garmin and ready-to-install. They were converted from Display P3 to sRGB
and are otherwise unedited. Each master keeps the same format: 2358 × 1575
pixels with transparent rounded corners. Placements and file names are
unchanged (see the September 12 table below). map-selected searches for Alps
and shows one region with its maps under it. maps-done shows two OpenTopoMap
maps, Iceland and Switzerland. The repository README alt texts match.

`scripts/optimize-app-images.mjs` regenerated only these seven masters, and
`scripts/build-social-image.py` rebuilt the share image from map-selected. The
image query version is now `20261223-app-screens-v5`. `about.png`,
`map-styles-compare.png` and `web-installer-connect.png` are unchanged.

## November 22, 2026 (1.3.0) refresh (published, superseded)

The owner-supplied PNGs from Terento 1.3.0 replace the corresponding
screenshot masters without pixel edits or resizing: installing-maps,
install-maps, manage-maps, map-selected, maps-done, your-garmin and
ready-to-install. Each master keeps the same format: 2358 × 1575 pixels with
transparent rounded corners. Placements and file names are unchanged (see the
September 12 table below). The selected and installed map in the Guide
screenshots is now OpenTopoMap Iceland, so the repository README alt texts for
map-selected and maps-done name OpenTopoMap instead of BBBike. The Install
maps screenshot searches for Germany and lists OpenFietsMap, which is new in
1.3.0.

`scripts/optimize-app-images.mjs` regenerated only these seven masters. The
image query version is now `20261122-app-screens-v4`, owned by
`scripts/normalize-public-shell.py` and synchronized with the Guide, Home
template and Download sources. `about.png`, `map-styles-compare.png`,
`web-installer-connect.png` and social artwork are unchanged.

## November 20, 2026 refresh (published, superseded)

The seven owner-supplied PNGs from Terento 1.2.2 (49) replace the
corresponding screenshot masters without pixel edits or resizing. The
screenshots show Iceland instead of Lithuania. Each master keeps the same
format: 2358 × 1575 pixels with 48px transparent rounded corners. Placements,
file names and alt-text meaning are unchanged (see the September 12 table
below); only the repository README alt texts named Lithuania and now name
Iceland.

`scripts/optimize-app-images.mjs` regenerated only these seven masters. The
image query version is now `20261120-app-screens-v3`, owned by
`scripts/normalize-public-shell.py` and synchronized with the Guide, Home
template and Download sources. `about.png`, `map-styles-compare.png`,
`web-installer-connect.png` and social artwork are unchanged.

## September 12, 2026 refresh (published, superseded)

The seven owner-supplied prepared PNGs replace the corresponding screenshot
masters without pixel edits or resizing. Each new master is 2358 × 1575 pixels
with transparent rounded corners. `maps-installed.png` retains the existing
website stem `maps-done.png` to keep the asset mapping stable.

| Placement (all six locales) | Master | Context |
| --- | --- | --- |
| Home hero | installing-maps.png | Installation progress |
| Home Install maps tab | install-maps.png | Provider and region catalog |
| Home Manage maps tab | manage-maps.png | Installed maps grouped by provider |
| Guide map selection step | map-selected.png | Search and a selected map; replaces the catalog screenshot |
| Guide completion step | maps-done.png | Completed installation |
| Download and Guide connection step | your-garmin.png | New September 12 connection screenshot, cropped and rounded to match |

`ready-to-install.png` is refreshed for future use but is not added to the
current three-step Guide. `about.png` and social artwork remain unchanged.

`scripts/optimize-app-images.mjs` produces the existing responsive AVIF/WebP
sizes (640, 960, 1280, 1600) and largest-width PNG fallback. Original masters
are unchanged; responsive derivatives use the existing resizing/compression
settings. Pass master filenames to regenerate only those screenshots without
regenerating social artwork. Full runs retain their existing social output.
The image query version for this refresh was `20260912-app-screens-v2`, owned
by `scripts/normalize-public-shell.py` and synchronized with the Guide source.
The connection screenshot now uses the same cache version.

Validation: all 11 site test runners, six-locale generator parity, structured
data checks, and existence/decoding of all 52 referenced screenshot assets pass.
Browser checks: Home (including both tabs) and Guide images load at 1440px and
390px viewport widths. Desktop Home and mobile Guide captures visually reviewed.
The six supplied prepared masters match byte for byte. The additional Your Garmin
source was cropped at (31, 94) to 2358 × 1575 and given the same 48px alpha mask;
retained RGB pixels match the original crop exactly.

Published by PR #181, commit `3afb88bc745400e795df974f0e115e1bc6dc2c1b`,
through deployment run 34714851653 (successful second attempt after an SSH timeout).
Post-deploy validation matched image markup and JSON-LD across 18 public pages
and SHA-256 hashes for all 52 referenced screenshot files.

This asset task does not change native behavior, release metadata, provider
support claims, or hardware evidence.

## October 11, 2026 README additions

`map-styles-compare.png` (map style comparison) and
`web-installer-connect.png` (web installer start screen) are owner-supplied
screenshots used only by the repository README. They are resized to 1600px
wide and reduced to a 256-colour palette. They are not website screenshots,
so `scripts/optimize-app-images.mjs` does not list them.
