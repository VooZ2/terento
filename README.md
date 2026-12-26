<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo/logo-white.svg">
    <img src="brand/logo/logo-black.svg" height="72" alt="Terento logo">
  </picture>
</p>

<h1 align="center">Terento</h1>

<p align="center"><strong>Free maps for your Garmin, installed from your Mac.</strong></p>

<p align="center">
  Topo, hiking and cycling maps for Garmin watches and Edge bike computers.<br>
  Pick a region, install it, and head out.
</p>

<p align="center">
  <a href="https://terento.app/download/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_top_download"><strong>Download for Mac</strong></a>
  ·
  <a href="https://apps.apple.com/app/apple-store/id6828556832?pt=129348028&ct=readme&mt=8">Mac App Store</a>
  ·
  <a href="https://terento.app/install/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_top_web_installer">Install from your browser</a>
</p>

<p align="center">
  Free and open source · macOS 13 or later on Apple Silicon
</p>

<p align="center">
  <a href="https://github.com/VooZ2/terento/actions/workflows/swift-ci.yml"><img alt="Swift CI" src="https://github.com/VooZ2/terento/actions/workflows/swift-ci.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="License: GPL-3.0-or-later" src="https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg"></a>
</p>

<p align="center">
  <img src="site/assets/app/masters/map-selected.png"
       alt="Terento on a Mac with a search for Alps, six maps of the Alps listed and the OpenTopoMap one selected"
       width="100%">
</p>

## Why Terento

- **All the free maps in one place.** Search a country or region and choose
  from Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap,
  Lucky Maps and T-MZ. Each map downloads from its own source.
- **No Garmin Express or BaseCamp needed.** Plug in your Garmin, pick a map,
  install. Terento does the rest on your Mac.
- **Safe for your Garmin.** Terento checks the space first, checks each map
  after copying, always leaves at least 1 GB free, and never touches the maps
  Garmin installed.
- **Keep your maps current.** See what is on your Garmin, find newer editions
  of the maps Terento installed, and update or remove them.
- **Watches and Edge.** Works with Garmin smartwatches with map support and
  newer Edge bike computers such as Edge 540, 840, 1040 and 1050.
- **Your own maps, too.** Already have a compatible `.img` map? Import it from
  your Mac.

## How it works

1. **Connect.** Plug in your Garmin with a USB data cable. Terento recognizes
   it and shows how much space it has.
2. **Choose.** Search for where you're going and pick a map style.
3. **Install.** Terento downloads the map, installs it and checks it. Then
   eject your Garmin and turn the new map on in its map settings.

<p align="center">
  <img src="site/assets/app/masters/maps-done.png"
       alt="Terento confirming that the OpenTopoMap maps of Iceland and Switzerland are on the Garmin"
       width="100%">
</p>

<details>
<summary>See your Garmin and your installed maps</summary>

<p align="center">
  <img src="site/assets/app/masters/your-garmin.png"
       alt="Terento showing a connected Garmin fēnix 9 Pro, its firmware and available storage"
       width="100%">
</p>

<p align="center">
  <img src="site/assets/app/masters/manage-maps.png"
       alt="Terento showing the maps installed on the Garmin, each with a Remove button"
       width="100%">
</p>

</details>

## Pick the map that fits the trip

All maps are made from [OpenStreetMap](https://www.openstreetmap.org/copyright)
data by independent map projects.

| Map | Best for | Covers |
| --- | --- | --- |
| [OpenTopoMap](https://garmin.opentopomap.org/) | Hikes where terrain matters, with shaded relief | Worldwide |
| [Freizeitkarte](https://www.freizeitkarte-osm.de/) | Walks, bike rides and days out | Europe |
| [MapRando](https://ravenfeld.gitlab.io/open-garmin-map/) | Small trails on foot | Many countries worldwide |
| [BBBike](https://garmin.bbbike.org) | Cycling and walking, updated every week | Worldwide |
| [OSMapaPL](https://osmapa-garmin.las.org.pl/) | Hiking and cycling in Poland | Poland |
| [OpenFietsMap](https://www.openfietsmap.nl/) | Cycling with numbered node networks | Europe |
| [Lucky Maps](https://luckymaps.ch/) | Walks, bike rides and driving, in high contrast | Worldwide |
| [T-MZ](https://tmz.skr.jp/data/gmap.html) | Trips to Japan, with names in English or romaji (Mac app only) | Japan |

Not sure which one? The
[map style comparison](https://terento.app/map-styles/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_map_styles)
shows how each map draws the same mountain, trail or city, side by side.

<p align="center">
  <img src="site/assets/app/masters/map-styles-compare.png"
       alt="Map style comparison showing Freizeitkarte and BBBike side by side on the South West Coast Path near Sennen, United Kingdom"
       width="100%">
</p>

## No Mac app? Use your browser

The [web installer](https://terento.app/install/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_web_installer)
installs, updates and removes catalog maps from Google Chrome, Microsoft Edge,
Opera or Brave on a Mac or a Linux computer, without installing anything.
[How it works](#web-installer-details).

## Requirements and compatibility

- A Mac with Apple Silicon and macOS 13 or later. Intel Macs and Windows are
  not supported.
- A Garmin smartwatch with map support, or a newer Garmin Edge bike computer
  with map support (such as Edge 540, 840, 1040 or 1050).
- A USB cable that supports data transfer.
- An Internet connection. Before every install, including your own `.img`
  file, Terento checks online that your Garmin model can install maps.

The [Compatibility page](https://terento.app/compatibility/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_compatibility)
is a successful-installation directory: it shows
exact Garmin models and variants with at least one
successful shared installation. The list grows as more successful
installations are shared, and a model missing from the list does not mean it
is unsupported. Terento is intended for Garmin smartwatches and newer Garmin
Edge bike computers with map support.

Older Edge models that connect as a USB drive, handheld GPS devices and car
navigation devices are not supported.

## Download

The latest release is **1.4.0 (build 52)**.

- **[Download for Mac](https://terento.app/download/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_download)**:
  the notarized app, nothing else to install. It tells you when a new version
  is out.
- **[Mac App Store](https://apps.apple.com/app/apple-store/id6828556832?pt=129348028&ct=readme&mt=8)**:
  updates through the App Store, so new versions can arrive later.
  [How the two differ](#mac-app-store-version).

DMG, ZIP, release notes and older versions are on
[GitHub Releases](https://github.com/VooZ2/terento/releases).

New to Terento? The
[Mac installation guide](https://terento.app/guides/install-garmin-maps-mac/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_guide)
walks you through your first map.

## Why I built Terento

I enjoy mountain hiking, and before a trip I like to get maps for the places
I'm visiting onto my Garmin. Finding the maps and the right Mac software was
often harder than it should have been. Terento grew out of wanting that to
feel simple. I'm keeping it free and open source so it can help the community.

[Read the story](https://terento.app/about/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_about)
· [Support Terento](https://buymeacoffee.com/vooz2)

Donations are optional and do not unlock features, maps, or provider access.

## Get help

- [Troubleshooting guide](https://terento.app/guides/troubleshooting/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_help_troubleshooting)
  for connection, storage, download or leftover-map problems.
- If an installation fails, Terento offers to open a GitHub issue with the
  details needed to look into it. You can also
  [open an issue](https://github.com/VooZ2/terento/issues) yourself.
  Include your exact Garmin model and variant, the Terento version, what you
  tried and what happened. A note that a map installed and works is useful
  too.

## Good to know

### Mac App Store version

The [Mac App Store](https://apps.apple.com/app/apple-store/id6828556832?pt=129348028&ct=readme&mt=8)
version updates through the App Store, so a new release reaches it only after
Apple's review and it can be behind the download. It has no update notice of
its own, no donation link and no in-app support report, and its diagnostics
stay off until you agree.

Use one version on each Mac: the first time the App Store version opens, macOS
moves the downloaded app's data to it, so the downloaded app no longer
recognises the maps it installed.

### Maps and updates

- Install several regions at once by choosing maps from the same provider.
- OpenTopoMap and Lucky Maps contour lines are an optional add-on you choose
  when installing; the main map works without them. OSMapaPL offers contour
  lines as a separate package.
- BBBike offers the smaller BBBike (Ontrail) packages and BBBike (OpenTopoMap)
  packages in the OpenTopoMap look, without contour lines. Only one BBBike map
  type can be installed for the same region.
- OSMapaPL covers Poland, alone or with border areas, in the Podstawowa,
  Ogonki and Light styles; only one area of the same style can be on the
  watch at a time.
- Some MapRando map labels are in French.
- Imported `.img` maps must be smaller than 4 GB, and Terento cannot check
  them for updates.
- Maps for Russia and Crimea are not offered. Maps already on a watch are not
  removed automatically.
- A map that is temporarily unavailable stays in the list with a reason.
  Install and Update come back when downloads work again; installed maps keep
  working.

During an update, Terento checks the new map before it removes the old version
it installed. If there is not enough space for both, it stops and keeps the
working map. Terento does not keep a backup of your maps on your Mac. Original
Garmin maps and unknown files stay protected, and updates replace only maps
Terento installed. Removing a recognized third-party map that Terento did not
install needs a separate confirmation.

Map updates have been confirmed on a real watch for BBBike and MapRando, not
yet for Freizeitkarte and OpenTopoMap. Some watches may need to be reconnected
if detection or map listing stalls.

### Web installer details

1. Plug in your Garmin with a USB data cable and unlock it. Quit Garmin
   Express and the Terento app.
2. Choose **Connect your Garmin**. The browser's list may stay empty for a
   minute or two. Leave it open until an entry with "Garmin" in its name
   appears, then choose it.
3. Choose maps and install them.

Firefox and Safari can't connect to USB devices. The web installer does not
work on Windows: with Windows' own watch driver, no browser can open the
watch. On Linux, the browser may first need USB access to the watch; the page
shows a one-time command for that. The web installer cannot add your own
`.img` maps and does not offer T-MZ. Successful web installations appear on
the Compatibility page for each exact model.

In the web installer, Terento's server downloads each map from its provider
and passes it to your browser; the copy is deleted once your browser has it.
The web installer's code is not part of this repository. If you try it,
please [tell us how it went](https://github.com/VooZ2/terento/issues), whether
it worked or not.

<p align="center">
  <img src="site/assets/app/masters/web-installer-connect.png"
       alt="Terento web installer asking you to plug in your Garmin, with the Connect your Garmin button and help for finding the Garmin in the browser's list"
       width="100%">
</p>

### Privacy

No account or cloud device profile is required.

In the downloaded app, compatibility reports and map-usage diagnostics are
enabled by default. The Mac App Store version shares them only if you agree
after your first successful installation. You can turn either off in
`Terento → Diagnostics` without affecting installation. Custom map imports
contribute only to compatibility diagnostics, never map-usage diagnostics.

Reports exclude Garmin Unit IDs, serial numbers, accounts, local file paths,
map files, and raw diagnostic logs. Infrastructure partners may process IP
addresses and request metadata. Uploaded reports cannot be deleted from the
app. See the
[Privacy Policy](https://terento.app/privacy/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_privacy)
for report fields, retention, privacy-rights requests and what the web
installer records.

## Contributing

Bug reports, compatibility testing, documentation improvements, and focused
pull requests are welcome.

- [Contributing](CONTRIBUTING.md): development setup, test suites, and safe device testing.
- [Brand guidelines](brand/BRAND_GUIDELINES.md): visual and user-facing rules.
- [Security](SECURITY.md): reporting security issues.
- [Packaging](Packaging/README.md): build, signing, and release details.
- [Repository structure](PROJECT_STRUCTURE.md): source code and component documentation.

## License and attribution

Terento source code is licensed under [GPL-3.0-or-later](LICENSE).
[Third-party notices](THIRD_PARTY_NOTICES.md) cover bundled dependencies;
provider maps and [OpenStreetMap data](https://www.openstreetmap.org/copyright)
retain their own licenses and attribution.

Terento is an independent open-source project and is not affiliated with,
endorsed by, or sponsored by Garmin.
