# Privacy

This notice covers the Terento website, the macOS app and the web installer. No account is needed. Your maps and device records stay on your Mac or in your browser; the limited diagnostics and statistics described below are shared separately.

## Who to contact

Data controller: private individual. Read [About Terento](/about/) or contact [privacy@terento.app](mailto:privacy@terento.app) about your data.

## App diagnostics

In the app downloaded from terento.app, two diagnostic streams are enabled by default to improve installation reliability and compatibility. There is no sharing choice during installation. Turn either stream off in **Terento → Diagnostics** without limiting the app. This stops future sharing and clears that stream’s unsent queue; uploaded reports cannot be deleted from the app. Privacy-rights requests can be sent to the contact above.

- **Compatibility:** watch model and firmware, app and macOS versions, selected provider/maps, installation result and limited technical error information, plus short notes on how connecting the watch, checking its model and loading the map catalog went and why an installation could not start, grouped by a random code created at each app launch.
- **Compatibility, from version 1.4.0:** also why the watch did not connect or the map catalog did not load. If the watch is busy: which of these apps are running on your Mac (Garmin Express or its background service, OpenMTP, MacDroid, Android File Transfer, Image Capture) and whether macOS shows that a program is holding the watch; no other apps are reported. If the watch is connected in a mode Terento cannot use: the USB product code, which stands for a type of product and not for your watch, and the type of USB connection. If the catalog did not load: one reason from a fixed list (catalog unavailable or incompatible, no internet connection, timeout, server error, unreadable response).
- **Map usage:** provider, map/region, download or installation outcome, time, app build and random operation/event IDs. Custom `.img` imports are excluded from this stream.

Reports exclude Garmin Unit IDs, serial-number values, account details, local paths, map files and raw logs. Individual reports are private; only reviewed aggregate compatibility results are published. The basis is legitimate interests in improving reliability and device coverage, under GDPR Article 6(1)(f).

**Mac App Store version.** Both streams are off until you choose to share. After a successful map installation or update, Terento asks whether to share install results with Terento; nothing is pre-selected. **Share** turns both streams on and shares that installation or update too; **Don't share** leaves both off. After **Not now** nothing is shared, and Terento asks once more after the next successful installation or update, then no more. Versions up to and including 1.2.2 ask only after an installation, offer only **Share** and **Not now**, and record **Not now** as not sharing; from 1.3.0 Terento asks once more if you declined in one of those versions. You can change this at any time in **Terento → Diagnostics**. For this version the basis is your consent, under GDPR Article 6(1)(a); withdrawing it stops future sharing and does not affect what was already sent. Its reports carry an App Store label in the app version.

## Web installer

The web installer lets you install maps on your watch from Google Chrome, Microsoft Edge, Opera or Brave on a computer, without the app. The browser reads what it needs from the watch, such as its model, free space and maps, on your computer.

When you choose a map, Terento’s server downloads it from the original provider and passes it to your browser. The copy is made for your request only, is not shared and is deleted once your browser has it, or after two hours if it is not collected. The provider sees Terento’s server, not you. For each copy, the server keeps a record of the map (provider, map, region and release), its size, how much of it reached your browser, the times, the result and the web installer’s version, with nothing about you, your browser or your watch. These records are kept for 24 months.

The page sends Terento short notes that do not identify you, one for each step: whether this browser can be used, whether the watch connected and how each map installation, update or removal ended. They include:

- the watch model, its software version and its USB model code (the same for every watch of that model)
- the operating system and browser, with their main version numbers
- the version of the web installer, the same for everyone who uses it
- the map provider, the map, its size range and whether it was a new installation or an update
- the step that failed, a fixed reason code, standard error codes from the browser, our server or the watch, and how long writing and checking took
- a random code created each time the page opens, so the steps of one visit can be grouped

They never include your watch’s serial number or Unit ID, your IP address, file names, the list of maps on your watch or error text. Your IP address is used in server memory to limit how many requests one computer can make; it is not written to the database and is cleared periodically and when the server restarts. The notes show us which watches, systems and browsers work and help us fix what fails. Successful and failed map installations and updates are also counted in Terento’s install statistics, together with those made with the app; the [Compatibility page](/compatibility/) shows how many successful installations were made with each. The basis is legitimate interests under GDPR Article 6(1)(f). There is no switch on the page; contact us to object. Individual notes are private and kept for 24 months.

Some data stays in your browser, not on our server: which maps the web installer installed and on which watch, so it can update or remove them safely later; a temporary copy of a map until it is installed; and the language you choose. To recognise the watch, it stores a one-way code made from the watch details and a random value, which cannot be turned back into the serial number. Clearing the web installer’s site data in your browser removes all of this. Like the rest of the website, the web installer page also loads Umami website statistics, described below.

## Website and app connections

Website, web installer, API, catalog and app-update requests may expose your IP address and request metadata to hosting and security providers. In the app, catalog maps download directly from Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps or T-MZ, whose privacy practices apply to those connections. The app’s launch update check retrieves release metadata, not an app download. The Mac App Store version has no update check; Apple delivers its updates. Apple handles App Store downloads, updates and ratings under [Apple’s privacy policy](https://www.apple.com/legal/privacy/). Apple gives Terento download statistics and, only if you agreed to share analytics with app developers, crash reports and usage statistics.

**Device picture.** When a Garmin device is connected, the app shows a picture of its model. The app downloaded from terento.app loads that picture from Terento’s server or from Garmin’s image server (`res.garmin.com`); for some models it first opens the model’s public product page on `garmin.com` to find the picture. Garmin then receives your IP address and standard request details, including the app’s name and version, and the address requested shows which model the picture is for. Garmin’s servers may set cookies; they stay in the app’s own storage and are sent only to Garmin. The request contains no serial number, Unit ID, account or map details. The picture is kept on your Mac. [Garmin’s privacy policy](https://www.garmin.com/en-US/privacy/global/) applies to these connections. Mac App Store versions up to and including 1.2.1 make no requests to Garmin and show Terento’s own picture; newer versions load the picture in the same way as the app downloaded from terento.app.

These connections serve content, provide requested app functions and protect against abuse. Security processing relies on legitimate interests under GDPR Article 6(1)(f).

## Help and public issues

If you email us, we receive your address, message and anything you attach, to answer your request and investigate the problem. Do not send map files, credentials or private device identifiers. Support handling relies on legitimate interests in responding to requests and maintaining the app.

A GitHub issue is separate from automatic diagnostics: you review and submit it, and its content and GitHub account name may be public. [GitHub’s privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement) applies. Optional donations take place on [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), which processes payment-related information under its own terms.

## Support reports

Where the app offers to send a support report to Terento, a report is sent only when you choose to send it, after you have seen its content. It contains the sanitised issue details also used for GitHub reports: app and macOS versions, watch model and variant, the failed step, error category and message, map provider and region, and timings, plus any description you add. It excludes serial numbers, Unit IDs, account details, local paths, raw logs and map files, and no GitHub account is needed. Do not include personal information in the description. From version 1.3.0, the Mac App Store version offers it after a failed installation while you are not sharing install results.

Support reports are used only to diagnose the reported problem, are not used for statistics and are kept for 12 months. Access is restricted to project administration, which sees a report together with the diagnostics of the same installation or update to investigate the problem. Your IP address is used in server memory to limit repeated sending; it is not saved with the report or in the database and is cleared periodically and when the server restarts. The basis is legitimate interests in answering your request and maintaining the app, under GDPR Article 6(1)(f).

## Website statistics and browser storage

Umami loads for all visitors to measure page visits, link clicks, map style comparisons, download events and the web installer’s steps (browser check, watch connected, install result), without details of your watch or the maps on it. It also measures how fast pages load and records errors in the site’s scripts; local folder names, e-mail addresses, serial numbers and other identifiers are removed from error details before they are sent. It does not use tracking cookies. It may process page/referrer URLs, browser, operating system, device and approximate location information. UTM values in links describe campaign sources. Terento passes those values through URLs without storing campaigns in your browser. Statistics support site improvement and campaign measurement under legitimate interests, GDPR Article 6(1)(f). There is no analytics consent banner or on-site analytics switch; contact us to object. Website statistics are separate from the app’s diagnostic settings.

The site remembers a language you choose as `terento-language` in local storage. This requested preference is separate from analytics. Cloudflare may use security cookies depending on its protection settings.

## Recipients and storage

Website, web installer, API and database hosting use Hostinger; Cloudflare delivers and protects website, web installer and API traffic. Umami runs at `stats.enduristas.lt`. See [Cloudflare](https://www.cloudflare.com/privacypolicy/) and [Hostinger](https://www.hostinger.com/legal/privacy-policy) for their processing information. Provider configurations may involve processing outside the EEA; contact us for details of applicable arrangements.

The retention policy for uploaded app diagnostics and web installer notes is 24 months. Access is restricted to project administration. Encrypted backups of the API database and server configuration are kept on separate equipment controlled by the project for up to 14 days. Support correspondence is kept while needed to resolve the request and related disputes or legal obligations. Contact us about other service-specific storage periods or a particular report.

## Your choices and rights

You may request access, correction, erasure or restriction and object to processing based on legitimate interests. Portability applies where its legal conditions are met.

Contact [privacy@terento.app](mailto:privacy@terento.app). We normally respond within one month; if a lawful extension is needed, we will explain it. Reports are not linked to an account or direct device identifier, so we may need information that helps locate yours. You may complain to the [Lithuanian State Data Protection Inspectorate (VDAI)](https://vdai.lrv.lt/) or another competent supervisory authority.

## Technical diagnostic fields

Compatibility reports may also include a sanitized MTP model label, USB VID/PID, transport, identity-source category (never the identifier value), map releases, timestamps, random event/operation IDs, failure stage, approved app/native error codes, write/cleanup status and coarse transfer progress. Custom imports use coarse custom-source labels. Neither stream sends manifests, MTP object IDs, map hashes or unfiltered error text.

Reports may additionally include the original XML model description (up to 160 characters) and model product code (up to 64 ASCII letters, digits or hyphens). These identify a product model, not an individual watch. Whole XML documents, Unit IDs and serial numbers are excluded. Model-code mappings and any administrator corrections are kept separately from the original report.

Updated: 27 December 2026.
