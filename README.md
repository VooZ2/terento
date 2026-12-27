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

- **All the free maps in one place.** Search for a country or region and choose
  a map. Each one downloads from its own source.
- **No Garmin Express or BaseCamp needed.** Plug in your Garmin, pick a map and
  install it.
- **Safe for your Garmin.** Terento checks the space first, checks each map after
  copying and never touches the maps Garmin installed.
- **Easy to keep current.** Terento shows newer editions of the maps it installed,
  and updates or removes them.
- **Your own maps, too.** Import a compatible `.img` map from your Mac.

## How it works

1. **Connect** your Garmin with a USB data cable.
2. **Choose** a region and a map.
3. **Install.** Then eject your Garmin and turn the new map on in its map settings.

The [Mac installation guide](https://terento.app/guides/install-garmin-maps-mac/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_guide)
shows every step.

<p align="center">
  <img src="site/assets/app/masters/manage-maps.png"
       alt="Terento showing the maps installed on the Garmin, each with a Remove button"
       width="100%">
</p>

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

The [map style comparison](https://terento.app/map-styles/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_map_styles)
shows how they draw the same place, side by side.

<p align="center">
  <img src="site/assets/app/masters/map-styles-compare.png"
       alt="Map style comparison showing OpenTopoMap and Freizeitkarte side by side at Cinque Terre, Italy"
       width="100%">
</p>

## Requirements and compatibility

- A Mac with Apple Silicon and macOS 13 or later, or the
  [web installer](#install-from-your-browser).
- A USB cable that supports data transfer, and an Internet connection.
- A Garmin with map support. Terento works with Garmin smartwatches and newer Garmin
  Edge bike computers with map support, such as Edge 540, 840, 1040 and 1050.

Intel Macs, Windows, older Edge models that connect as a USB drive, handheld GPS
devices and car navigation are not supported.

The [Compatibility page](https://terento.app/compatibility/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_compatibility)
is a successful-installation directory. It lists
exact Garmin models and variants with at least one
successful shared installation. The list grows as more installations are shared, and
a model missing from the list does not mean it is unsupported.

## Download

The latest release is **1.4.0 (build 52)**.

- **[Download for Mac](https://terento.app/download/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_download)**:
  the notarized app. It tells you when a new version is out.
- **[Mac App Store](https://apps.apple.com/app/apple-store/id6828556832?pt=129348028&ct=readme&mt=8)**:
  updates through the App Store, so a new version can arrive later.

Use one of them on each Mac. When the App Store version opens for the first time,
macOS moves the downloaded app's data to it, and the downloaded app no longer
recognizes the maps it installed.

Release notes and older versions are on
[GitHub Releases](https://github.com/VooZ2/terento/releases).

### Install from your browser

The [web installer](https://terento.app/install/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_web_installer)
installs, updates and removes maps from Google Chrome, Microsoft Edge, Opera or Brave
on a Mac or a Linux computer. It does not import your own `.img` maps and does not
offer T-MZ. Terento's server downloads the map from its provider, passes it to your
browser and then deletes the copy. The web installer's code is not in this repository.

## Good to know

- During an update, Terento checks the new map before it removes the old one. If there
  is not enough space for both, it stops and keeps the old map.
- Terento does not keep a backup of the maps on your Garmin.
- Contour lines for OpenTopoMap and Lucky Maps are an optional add-on.
- Imported `.img` maps must be smaller than 4 GB and get no updates.
- Maps for Russia and Crimea are not offered.

## Privacy

No account is needed. The downloaded app sends compatibility reports and map-usage
diagnostics by default. The Mac App Store version sends them only if you agree. You can
turn them off in `Terento → Diagnostics` and still install maps.

Reports never include Garmin Unit IDs, serial numbers, accounts, local file paths or
map files. The
[Privacy Policy](https://terento.app/privacy/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_privacy)
has the details, also for the web installer.

## Get help

- The [troubleshooting guide](https://terento.app/guides/troubleshooting/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_help_troubleshooting)
  covers connection, storage, download and leftover-map problems.
- Still stuck? [Open an issue](https://github.com/VooZ2/terento/issues) with your
  exact Garmin model, the Terento version and what happened.

## Why I built Terento

I enjoy mountain hiking, and before a trip I like to put maps of the places I'm
visiting on my Garmin. Finding the maps and the right Mac software was often harder
than it should have been. Terento is free and open source so it can help others too.

[Read the story](https://terento.app/about/?utm_source=github&utm_medium=referral&utm_campaign=repository&utm_content=readme_about)
· [Support Terento](https://buymeacoffee.com/vooz2)

Donations are optional and do not unlock features or maps.

## Contributing

Bug reports, compatibility results and focused pull requests are welcome.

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
