# Third-party notices

Terento currently bundles the following fonts for the public website and the macOS app. They remain under their upstream licenses; the Terento source code is licensed under GPL-3.0-or-later.

## Instrument Sans

- Version/source: upstream commit `7fa22308a3d0c94ee2b3cd537a1196b65db34a3e`, downloaded on 2026-08-20
- File: `site/assets/fonts/instrument-sans.woff2`
- Upstream: <https://github.com/Instrument/instrument-sans>
- Source file: `fonts/webfonts/InstrumentSans[wdth,wght].woff2`
- License: SIL Open Font License 1.1
- License notice: `site/assets/fonts/Instrument-Sans-OFL.txt`
- Site file is a Latin subset (2026-12-12, fontTools 4.69), both axes kept, no glyph changes:
  `pyftsubset <upstream file> --unicodes="U+0020-007E,U+00A0-00FF,U+0100-017F,U+0218-021B,U+0300-036F,U+2000-206F,U+20AC,U+2122,U+2190-2199,U+2212,U+2264-2265,U+2318,U+25B2,U+25BC,U+FFFD" --layout-features="kern,liga,calt,ccmp,locl,mark,mkmk,tnum,case" --flavor=woff2`
- Use: Terento brand and marketing headings
- macOS app files: `app/TerentoCore/Sources/TerentoPoC/Resources/Fonts/InstrumentSans-Regular.ttf`
  and `InstrumentSans-SemiBold.ttf`, static instances (width 100, weight 400
  and 600) made with fontTools from the same `instrument-sans.woff2`; no glyph
  changes. No Reserved Font Name is declared.
- macOS app license file: `app/TerentoCore/Sources/TerentoPoC/Resources/Fonts/Instrument-Sans-OFL.txt`

## Inter

- Version: 4.1
- File: `site/assets/fonts/inter-variable.woff2`
- Upstream: <https://github.com/rsms/inter>
- Source distribution: <https://rsms.me/inter/inter.css>
- License: SIL Open Font License 1.1
- Upstream file: `web/InterVariable.woff2` in the upstream release archive `Inter-4.1.zip`
- Site file is a Latin subset (2026-12-12, fontTools 4.69), both axes kept, no glyph changes:
  `pyftsubset <upstream file> --unicodes="U+0020-007E,U+00A0-00FF,U+0100-017F,U+0218-021B,U+0300-036F,U+2000-206F,U+20AC,U+2122,U+2190-2199,U+2212,U+2264-2265,U+2318,U+25B2,U+25BC,U+FFFD" --layout-features="kern,liga,calt,ccmp,locl,mark,mkmk,tnum,case" --flavor=woff2`
  It covers every character on the site, the web installer, the map and device
  catalogs; other scripts fall back to the system font.
- License notice: `site/assets/fonts/Inter-OFL.txt` (upstream `LICENSE.txt`); no
  Reserved Font Name is declared
- Use: body copy and UI text
- macOS app files: `app/TerentoCore/Sources/TerentoPoC/Resources/Fonts/Inter-Regular.ttf`,
  `Inter-Medium.ttf` and `Inter-SemiBold.ttf`, unmodified from `extras/ttf/`
  in the upstream release archive `Inter-4.1.zip`
- macOS app license file: `app/TerentoCore/Sources/TerentoPoC/Resources/Fonts/Inter-OFL.txt`
  (upstream `LICENSE.txt`)

## Umami analytics

The production site loads the Umami tracker supplied by the project owner for
all public-site visitors:

`https://stats.enduristas.lt/script.js`

Website ID: `d8097a98-ffe4-478e-b212-9f06b5bcccbe`

This is a runtime service reference, not a bundled dependency or secret. It is
included on production pages for all visitors; test and lab environments must
use a no-tracking build. See the [Umami documentation](https://docs.umami.is/docs)
for the service's privacy model and configuration details.

## Simple Icons

- Version: 13.x, downloaded on 2026-09-05
- Upstream: <https://github.com/simple-icons/simple-icons>
- License: CC0 1.0
- Files: `site/assets/social/linkedin.svg`, `site/assets/social/reddit.svg`,
  and `site/assets/social/buymeacoffee.svg`
- Use: small, recognizable profile and donation link marks on the About page
- Trademark note: LinkedIn, Reddit, and Buy Me a Coffee names and marks remain
  the property of their respective owners.

## Native core dependencies

The production SwiftPM native core under
`app/TerentoCore/` links to Homebrew-installed libraries during
development. The production Xcode target rebuilds these libraries from the
pinned upstream sources recorded below and bundles the resulting dynamic
libraries in `Terento.app/Contents/Frameworks`.

### libmtp

- Version: 1.1.23
- Upstream: <https://github.com/libmtp/libmtp>
- License: GNU Lesser General Public License 2.1 or later (LGPL-2.1-or-later)
- Copyright: libmtp contributors
- Use: Garmin MTP detection, device/storage information and guarded map transfers
- Distribution: bundled in the production `Terento.app` under `Contents/Frameworks`; SwiftPM development builds may still use a local Homebrew prefix.
- Build: pinned upstream source archive and checksum are recorded in `Packaging/NativeDependencies/build.sh`.
- Compatibility: Terento code is GPL-3.0-or-later; the dynamically linked libmtp remains under LGPL-2.1-or-later. Terento does not relicense libmtp.
- Local modification: `Packaging/NativeDependencies/patch-partial-read-diagnostics.pl` adds the otherwise discarded partial-read PTP response to libmtp's existing error stack. The patch changes diagnostics only, retains LGPL-2.1-or-later for the modified library, and is distributed as source alongside the pinned upstream source reference.
- Local modification (local candidate): `Packaging/NativeDependencies/patch-usb-session-lifecycle.pl` closes USB handles on failed initialization/session paths and suppresses the inherited reset-on-close quirk on macOS only for Garmin VID/PID `091e:51b8`. Explicit failed-session recovery resets remain. The modified library retains LGPL-2.1-or-later; this patch is supplied as source alongside the pinned upstream reference. Hardware acceptance remains pending.

- Local build23 candidate: `Packaging/NativeDependencies/patch-usb-recovery.py` adds explicit shutdown of libmtp's own idle libusb context under Terento's operation gate, host-only abort of a failed read session, and suppresses automatic failed-OpenSession reset only on macOS Garmin `091e:51b8`. The two additional library entry points are used only by bundled app builds. LGPL-2.1-or-later and the upstream notices remain; patch source is included with this test package. Hardware acceptance is pending. This supersedes the preceding candidate's retained explicit reset for that exact device.

- Local build24 correction: `Packaging/NativeDependencies/patch-usb-device-references.py` balances enumeration, retained MTP-list and open-handle references before context shutdown. It also releases lists on specific-device and allocation-failure exits. This fixes build23-local's reproducible library reinitialization failure. LGPL-2.1-or-later remains; patch source accompanies the local package. Read-only connection/inventory evidence does not establish installation acceptance.

### libusb

- Version: 1.0.30
- Upstream: <https://github.com/libusb/libusb>
- License: GNU Lesser General Public License 2.1 or later (LGPL-2.1-or-later)
- Copyright: libusb contributors
- Use: transitive runtime dependency of libmtp
- Distribution: bundled in the production `Terento.app` under `Contents/Frameworks`; SwiftPM development builds may still use a local Homebrew prefix.
- Build: pinned upstream source archive and checksum are recorded in `Packaging/NativeDependencies/build.sh`.
- Compatibility: the dynamically linked libusb remains under LGPL-2.1-or-later and is not relicensed by Terento.

## Caddy static web server

- Image: `caddy:2.11-alpine`
- Image digest used for the Hostinger deployment: `sha256:d8542f48d34a9cf4e4c11a478865229840e87e4c96ea3f439101f31a5d35f75f`
- Upstream: <https://github.com/caddyserver/caddy>
- License: Apache License 2.0
- Use: serve the static landing page inside the private Docker network behind the existing Traefik reverse proxy
- The image is pulled at deployment time and is not redistributed in the Terento repository.

## psycopg

- Version: 3.3.8 (`psycopg[binary]`, as pinned by the backend package)
- Upstream: <https://www.psycopg.org/psycopg3/>
- License: GNU Lesser General Public License 3.0 or later
- Use: PostgreSQL connection and migration access for the metadata-only
  catalog service
- Distribution: installed in the catalog API Docker image; the dependency's
  own license and notice requirements remain applicable

## google-auth

- Version: 2.50.0 (`google-auth[urllib3]`, as pinned by the backend package),
  with urllib3 2.8.0
- Upstream: <https://github.com/googleapis/google-auth-library-python>,
  <https://github.com/urllib3/urllib3>
- License: Apache License 2.0 (google-auth); MIT (urllib3)
- Use: server-side service account token for the read-only Search Console
  block in Admin Web visits
- Distribution: installed in the catalog API Docker image; it also resolves
  cryptography (Apache-2.0 OR BSD-3-Clause), pyasn1 and pyasn1-modules
  (BSD-2-Clause). Their own license and notice requirements remain applicable.

## cryptography

- Version: 50.0.1 (pinned by the backend package)
- Upstream: <https://github.com/pyca/cryptography>
- License: Apache License 2.0 OR BSD 3-Clause
- Use: server-side ES256 signing of App Store Connect API tokens for the
  Admin App Store statistics (the same package google-auth already installs)
- Distribution: installed in the catalog API Docker image. Its own license and
  notice requirements remain applicable.

## JSON Schema test validation

- Dependency: jsonschema 4.26.0, pinned in the backend `test` optional group
- Upstream: <https://github.com/python-jsonschema/jsonschema>
- License: MIT
- Use: offline Draft 2020-12 public contract and fixture checks only
- Distribution: installed in CI/developer test environments, not added to the
  production API image, macOS bundle or website
- Redistribution: permitted by MIT with copyright and license notice retained;
  no copyleft linking or source-disclosure obligation is introduced
- Keep upstream license files if redistributing the test environment. Test
  installation also resolves jsonschema's MIT-licensed dependencies: attrs
  (<https://github.com/python-attrs/attrs>), jsonschema-specifications
  (<https://github.com/python-jsonschema/jsonschema-specifications>), referencing
  (<https://github.com/python-jsonschema/referencing>) and rpds-py
  (<https://github.com/crate-py/rpds>). Their own notices remain applicable.

## OpenStreetMap country geometry

- Source: <https://github.com/Zaczero/osm-countries-geojson>; generated country
  export: <https://osm-countries-geojson.monicz.dev/osm-countries-0-001.geojson>
- Snapshot: 2026-09-11; exact input SHA-256 is recorded in
  `backend/catalog-api/src/terento_catalog/admin_world_map.py`.
- License: Open Data Commons Open Database License (ODbL), with attribution to
  © OpenStreetMap contributors.
- Use: local, simplified SVG country boundaries in private admin statistics;
  no runtime dependency, external tile service, or OSM request is used.
- Reproduction: `backend/catalog-api/tools/build_admin_world_map.py`; the Web
  visits map (`admin_visits_map.py`, Equal Earth projection) is derived from it
  by `backend/catalog-api/tools/build_admin_visits_map.py`.
- Presentation policy: OpenStreetMap's overlapping disputed country relations
  are rendered deterministically with Ukraine above Russia for Crimea. This is a
  display policy only; catalog and event identities remain unchanged.

## Leaflet 1.9.4

- Upstream: https://github.com/Leaflet/Leaflet/tree/v1.9.4
- License: BSD-2-Clause; redistribution and modification permitted with copyright, conditions and disclaimer retained.
- Use: admin country-statistics navigation (pan, zoom, keyboard and SVG overlay), and the public website Map styles comparison page.
- Bundled files: original minified JS and CSS in `backend/catalog-api/src/terento_catalog/static/map/` and `site/assets/vendor/leaflet-1.9.4/`; full notice in `LEAFLET-LICENSE.txt` / `LICENSE.txt` alongside them.
- No runtime npm dependencies, third-party tile servers or CDN calls; the public page loads only Terento-rendered preview tiles from `api.terento.app`. No native application linking or source-disclosure requirement is introduced by Leaflet.

## GPXSee Garmin IMG renderer (vendored subset)

- Upstream: <https://github.com/tumic0/GPXSee>, commit
  `65291cf455793d7d997a885301cb16f3a69cc77c` (2026-10-02)
- Copyright: Martin Tůma and the GPXSee contributors
- License: GNU GPL version 3; full text in
  `backend/catalog-api/renderer/third_party/gpxsee/LICENSE`
- Use: the Garmin IMG decoder and raster renderer compiled into
  `terento-preview-render`, which draws map style preview tiles inside the
  catalog API image. Only the files listed in
  `backend/catalog-api/renderer/third_party/gpxsee/FILES` are vendored,
  unmodified; see `VENDORED.md` there.
- Combined with Terento's GPL-3.0-or-later code, the renderer binary is
  distributed under GPL version 3.

## Qt 6, libwebp and DejaVu fonts (catalog API image runtime)

- Qt 6 Core, Gui, Concurrent, the offscreen platform plugin and the WebP image
  format plugin: LGPL-3.0 (Debian bookworm packages, dynamically linked).
- libwebp (through the Qt WebP plugin): BSD-3-Clause.
- DejaVu fonts (`fonts-dejavu-core`): Bitstream Vera / DejaVu free license;
  used to draw map labels in preview tiles.
- These are installed from Debian packages in the catalog API image only; they
  are not bundled with the macOS app or the website.

## GitHub Actions upload-artifact (CI only)

- Version: 4.6.2, pinned commit `ea165f8d65b6e75b540449e92b4886f43607fa02`.
- Upstream: https://github.com/actions/upload-artifact
- License: MIT; copyright GitHub, Inc. and contributors.
- Purpose: retain first-attempt CI test output for failure diagnosis.
- Distribution: executed by GitHub Actions; no action source or binary is bundled
  with Terento or redistributed by the site. MIT permits redistribution with the
  copyright and permission notice retained if a future copy is distributed.
- No application linking or source-availability obligation is introduced.

### Device identifier reference data

The optional server-only identifier import tool can read a Garmin Connect IQ
`deviceTypes` snapshot and libmtp's `src/music-players.h`. It stages factual
model/code associations for review, records the source URL and SHA-256, and
does not ship the registry or upstream snapshots in the macOS app. Garmin's
endpoint is <https://apps.garmin.com/api/appsLibraryExternalServices/api/asw/deviceTypes>;
no blanket redistribution permission for its complete response has been
established by this work. Keep raw snapshots private and retain Garmin naming
and independence notices; imported names/codes do not imply Garmin approval.

The libmtp reference header explicitly declares LGPL-2.0-or-later and names
Richard A. Low, Linus Walleij, Marcus Meissner, Ted Bullock and Sony Mobile
Communications AB among its copyright holders. If redistributing that header
or a derivative, retain its notices, applicable LGPL text and source obligations.
This does not change the existing libmtp runtime dependency/license above.

OpenMTP and go-mtpfs were inspected for metadata resilience only. No OpenMTP
or Go dependency or source code is incorporated. Reference:
<https://github.com/ganeshrvel/go-mtpfs/pull/1> (optional USB descriptors).

## Lucide icons

- Source: [lucide-static](https://github.com/lucide-icons/lucide) v0.460.0,
  original 24 px outline SVGs from
  `https://unpkg.com/lucide-static@0.460.0/icons/<name>.svg`.
- License: ISC License.
- Copyright: Copyright (c) for portions of Lucide are held by Cole Bemis
  2013-2022 as part of Feather (MIT). All other copyright (c) for Lucide are
  held by Lucide Contributors 2022.
- One icon system for the public website, the web installer and Admin (owner
  decision 2026-11-05), and the Mac app's sidebar Device icon. Path data is
  unchanged; only the stroke width (1.75 px, the brand icon spec) and
  presentation and accessibility attributes are set. No Lucide font, package or runtime and no external icon origin is
  used.

### Public website

- Icons used: `laptop` and `globe` (Compatibility successful installs, in
  `scripts/build-compatibility-pages.py` and
  `site/compatibility/compatibility.js`), `x` (Compatibility clear filters) and
  `copy` and `check` (Linux guide command copy, in
  `scripts/build-guide-pages.py`) and the Map styles controls (`search`,
  `x`, `map-pin`, `square`, `columns-2`, `chevrons-left-right`, `link`,
  `arrow-left-right`, `plus`, `minus`, `info`, `chevron-right`, `star`,
  `circle-minus`, `clock`, in `scripts/build-map-style-pages.py` and
  `site/map-styles/map-styles.js`) and `heart` (footer Support link, in
  `scripts/normalize-public-shell.py`) and the shared page components
  (`shield-check`, `layers` and `bike` for the Home feature cards, `laptop`
  and `globe` for the Home "Mac app or browser" cards and the secondary
  web-installer button, `send` for the Home "Send this link to your computer"
  button, `download` for the primary Download button, `info` and
  `triangle-alert` for `.callout` notes and warnings, in
  `scripts/site_components.py`).
- Each SVG carries the `@license lucide-static v0.460.0 - ISC` comment
  (except the footer heart and the Download button icon, which also appear on
  the Download page whose HTML must carry only the release version).

### Web installer

The web installer at terento.app/install/ (source in `terento-internal`,
`lab/web-installer/public/index.html`) uses the same lucide-static v0.460.0
original SVGs: `map`, `circle-check`, `triangle-alert`, `info`, `unplug`, `refresh-cw`, `check`, `clock`,
`trash-2`, `circle-arrow-down`, `layers`, `laptop`, `loader-circle`, `usb`, `cable`,
`lock-open`, `square-x`, `chevron-right`, `heart` and `github`. They are `<symbol>` elements
of the page's inline sprite under the comment
`@license lucide-static v0.460.0 - ISC`, with unchanged path data and
viewBox; stroke (`currentColor`, 1.75, round caps and joins) and size come
from the page CSS, and each use sets `aria-hidden="true"` and
`focusable="false"`. No Lucide font, package or runtime is loaded.

### Admin

- Icons used: every Admin interface icon (replacing the 2026-10-06 Font
  Awesome decision; no hand-drawn icons): `external-link`, `arrow-right`,
  `arrow-left`, `arrow-left-right`, `check`, `clock`, `x`, `circle-x`, `triangle-alert`,
  `info`, `circle-help`, `circle-minus`, `download`, `message-square`,
  `circle-check`, `circle-alert`, `chevron-down`, `chevron-right`,
  `chevron-up`, `chevrons-up-down`, `image`, `ellipsis`, `layers`, `laptop`,
  `globe`, `archive` (historical catalog entries) and `hourglass`,
  `loader-circle`, `ban` and `refresh-cw` (download history and map activity).
- The child elements are copied unchanged into `_LUCIDE_ICONS` in
  `backend/catalog-api/src/terento_catalog/admin.py` under the Lucide licence
  comment and rendered as inline SVG or as outline `data:` CSS masks.

### Mac app

- Icon used: `watch` (the sidebar Device row; SF Symbols has no round watch
  for macOS 13). The SVG, with the Lucide licence comment, is
  `app/Terento/Assets.xcassets/Watch.imageset/watch.svg`; path data is
  unchanged, the stroke is set to 1.75 px and a solid colour so the asset
  catalog can render it as a template image that the app tints.

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS
OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER
TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE.

## Font Awesome Free

- Version: 7.3.1, upstream commit `14c65a3747d0f3b751f15831fc719236aea8729d`
- Upstream: https://github.com/FortAwesome/Font-Awesome/tree/14c65a3747d0f3b751f15831fc719236aea8729d/svgs
- Copyright 2026 Fonticons, Inc.
- License: CC BY 4.0, https://creativecommons.org/licenses/by/4.0/
- Bundling/redistribution is permitted with attribution. Paths are unchanged;
  only presentation and accessibility attributes are added. No Font Awesome
  font, CSS or runtime and no external icon origin is used.

### Admin brand logos

Brand logos are not interface icons and stay the original Font Awesome Free
brands SVGs: `app-store-ios` for the App Store source and `chrome`, `edge`,
`opera`, `brave`, `firefox-browser` and `safari` for the Web installer browser
column. Their unchanged viewBox and path data live in `_FA_BRAND_ICONS` in
`backend/catalog-api/src/terento_catalog/admin.py` under the Font Awesome
attribution comment. App Store, Google Chrome, Microsoft Edge, Opera, Brave,
Firefox and Safari names and marks remain the property of their respective
owners.

The Admin Web visits referrer list uses further unchanged Font Awesome Free
7.3.1 brands SVGs (`google`, `reddit`, `youtube`, `github`, `x-twitter`,
`facebook`, `hacker-news`, `linkedin`, `mastodon`, `bluesky`, `wikipedia-w`,
`telegram`, `discord`, `strava`, `instagram`, `pinterest`, `threads`, `openai`,
`brave`, `yandex`, `whatsapp`, `slack`, `medium`, `stack-overflow`, `tiktok`),
inlined in `backend/catalog-api/src/terento_catalog/admin_referrer_icons.py`.
These names and marks remain the property of their respective owners.

## Simple Icons

- Version: 16.30.0 (npm `simple-icons`)
- Upstream: https://github.com/simple-icons/simple-icons
- License: CC0 1.0 Universal, https://creativecommons.org/publicdomain/zero/1.0/
- Used for Admin Web visits referrer logos that Font Awesome Free does not
  have (`duckduckgo`, `perplexity`, `lemmy`), inlined unchanged in
  `backend/catalog-api/src/terento_catalog/admin_referrer_icons.py`. No
  Simple Icons package, CSS or external icon origin is used. DuckDuckGo,
  Perplexity and Lemmy names and marks remain the property of their
  respective owners.

### Mac App Store installation icon

The Mac App Store build of the app marks a successful installation with the
original solid `circle-check` SVG from the same pinned Font Awesome Free 7.3.1
revision, under CC BY 4.0. The unchanged SVG, with its attribution comment, is
`app/Terento/Assets.xcassets/CircleCheck.imageset/circle-check.svg`; the app
only tints it. No Font Awesome font, CSS or runtime is bundled.

## Apple "Download on the Mac App Store" badge

- Files: `site/assets/app-store/download-on-the-mac-app-store-{en,de,fr,it}.svg`,
  Apple's black badge artwork, byte-for-byte as served by Apple's App Store
  marketing tools (https://toolbox.marketingtools.apple.com/app-store) on
  2026-11-18. Never redraw, edit, recolor, angle or animate it; replace a file
  only with a newer download from Apple.
- Terms: Apple's App Store Marketing Guidelines,
  https://developer.apple.com/app-store/marketing/guidelines/. The artwork is
  Apple's property; it is not covered by this repository's GPL licence.
- Use on the public website: one badge per page (Home and Download), at least
  40 px tall with clear space of a quarter of its height, linked to the Mac
  App Store listing. Apple provides no Polish or Czech Mac App Store badge, so
  those locales show the English artwork. Locale mapping, alt text and the
  campaign link live in `scripts/templates/app-store-badge.json`.
- Mac App Store is a service mark of Apple Inc.
