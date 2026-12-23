# Terento v1.4.0 (build 52)
<!-- DRAFT: staged 1.4.0 build 52; not published until the signed, notarized DMG is on GitHub. -->

Terento 1.4.0 is an update to Terento 1.3.1, the free, open-source app for installing community maps on map-capable Garmin smartwatches and Edge bike computers from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

Installed 1.3.1 and earlier builds are offered it by the in-app update check. The Mac App Store version is updated separately.

## WHAT'S NEW?

- Most downloads now resume, even after you quit Terento. Downloaded maps are kept for up to 7 days or until you install them.
- You can delete kept downloads on the Install maps page.
- Install maps shows each region once, with its maps under it.
- The whole app has a cleaner design, with a larger picture of your device and a simpler page after an installation.

## WHAT'S FIXED?

- When another app such as Garmin Express is using the device, Terento now connects by itself after you quit that app.
- When the device is plugged in but doesn't connect and no such app is running, Terento no longer says another app is using it and shows steps to try instead.
- When the device doesn't show up on USB, Terento now also reminds you to click Allow if your Mac asks to allow the accessory to connect.

# Terento v1.3.1 (build 51)

Terento 1.3.1 is a fix release for Terento 1.3.0, the free, open-source app for installing community maps on map-capable Garmin smartwatches and Edge bike computers from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

Installed 1.3.0 and earlier builds are offered it by the in-app update check. The Mac App Store version is updated separately.

## WHAT'S NEW?

- No new features in this release.

## WHAT'S FIXED?

- When the device is busy, Terento now names the app that may be using it, such as Garmin Express. If no such app is running, it asks you to unplug the device, restart it and plug it back in.
- A map file you imported now also waits while you reconnect the same device, and the installation continues without importing it again.
- If the device is still busy after you reconnect it, Terento stops and shows what to do instead of waiting again.
- Device storage now says "available" instead of "free".
- If the device stops responding, Terento now says so within a couple of minutes instead of staying on "Preparing" or "Reading your maps" for much longer.
- Dialogs are shorter: one clear line, two buttons at most, and button labels that no longer wrap.
- Remove and Update now name the map source when two installed maps have the same name.

<!-- DMG SHA-256: 3b8c64391418dad8103ec3885caf85a3c4eb91d8bd03e6d80efdd5dd51433a1b -->

# Terento v1.3.0 (build 50)

Terento 1.3.0 is an update to Terento 1.2.2, the free, open-source app for installing community maps on map-capable Garmin smartwatches and Edge bike computers from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

Installed 1.2.2 and earlier builds are offered it by the in-app update check. The Mac App Store version is updated separately.

## WHAT'S NEW?

- New map source: OpenFietsMap, cycling maps for the Netherlands, Belgium and the rest of Europe.
- A polished design: Terento's own fonts and one consistent look throughout the app.
- Import map file is now a button next to Refresh.

## WHAT'S FIXED?

- A downloaded map is kept for 6 hours, so Try again doesn't download it again.
- Cancel during a download keeps your selection.
- Manage maps rows no longer jump while a map is removed.
- When maps can't be downloaded, the message is shown once instead of under every map.

<!-- DMG SHA-256: d2f4bc23d8a2c871e439efb5df709ccf00ec413720caee84605f3d759cfb20cb -->

# Terento v1.2.2 (build 49)

Terento 1.2.2 is an update to Terento 1.2.1, the free, open-source app for installing community maps on map-capable Garmin smartwatches and Edge bike computers from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

This release makes the app clearer to use, tells you how to turn a new map on, and lets the check after writing a map recover from one short read error. The new screens were tried on a real watch with a test build. The repeated check after writing can't be triggered on purpose and has not yet been seen on a real watch. Installed 1.2.1 and earlier builds are offered it by the in-app update check. The Mac App Store version is updated separately.

## WHAT'S NEW?

- After an installation, the Done page shows the next step: disconnect your Garmin, open its map settings and turn the new map on. If the map isn't listed, restart the device.
- Install maps also recommends each provider's whole-country map for your Mac's country.
- Search in Install maps lists the exact name first, then names that contain your text, then maps that only cover the place.
- Install maps shows when a map is already installed and whether an update for it is waiting in Manage maps. Manage maps says why Update isn't offered for a map.
- When there isn't enough space, the message shows how much space is needed and how much is free, including the 1 GiB that Terento keeps free.
- Waiting for the device to reconnect, the app update offer and the question about sharing an installation now appear on the page instead of in a separate window. Separate windows are used only for errors and confirmations.
- Remove shows Removing, then Checking, and says when the map is removed. Other map actions wait until a removal or update has finished.
- Buttons, corners, progress bars and dialogs match the Terento website, and the sidebar shows a round watch icon.
- The Diagnostics and Send report windows are easier to read. Send report says which saved report it holds.
- The app says "device" instead of "watch", because Edge bike computers are supported too.
- The Device page no longer shows a Testing, Tested, Supported or Verified label.

## WHAT'S FIXED?

- If part of a map can't be read back right after it was written, Terento waits 5 seconds and repeats the same check once over a new connection instead of stopping. A second failure stops the installation as before.
- Maps from other sources, for example MapForge, no longer have their names cut after 20 characters.
- The failure message keeps its reason when the device is unplugged while the message is open.
- "Reading your maps…" is shown while the maps on the device are being read, instead of only greyed-out buttons.
- Terento notices a connected Garmin as soon as macOS reports it. The busy message names Garmin Express when it is running in the background.
- The installation steps no longer jump back to Downloading, the Finishing step no longer goes backwards, and no "0%" is shown before anything is measured.
- Manage maps shows the Update and Remove buttons together with the rows, and the list stays on screen while it is refreshed after a removal.
- Progress bars no longer turn grey when the window is in the background.
- Removing a map whose ownership was imported from a file no longer reads the whole map again.
- A ZIP file that is too large to unpack on the Mac is refused before it is unpacked.

<!-- DMG SHA-256: 908836b1218af8aabeab66b4e02b12d4f8aeb5be30abb5a3aaa38d9d9e5f3f19 -->

# Terento v1.2.1 (build 48)

Terento 1.2.1 is a fix release for Terento 1.2.0, the free, open-source app for installing community maps on map-capable Garmin smartwatches and Edge bike computers from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

When the watch is busy or can't be reached before anything is written to it, Terento now asks you to reconnect it and continues with the map it already downloaded. This was checked on a real watch. Installed 1.2.0 and earlier builds are offered it by the in-app update check. The Mac App Store version is updated separately.

## WHAT'S NEW?

- No new features in this release.

## WHAT'S FIXED?

- If the watch is busy or can't be reached before anything is written to it, Terento no longer ends the installation. It asks you to unplug the watch and plug it back in, waits up to 5 minutes, checks that it is the same watch and continues with the map it already downloaded, without downloading it again. Cancel stops the installation and nothing is written.
- If a different watch is connected while Terento waits, it stops and nothing is written.
- A download kept for Try again is no longer deleted when the watch is unplugged.

<!-- DMG SHA-256: 06bedd5c494b2788a6764a93aa7d7a00134c134eb052e357961881ecc021ff51 -->

# Terento v1.2.0 (build 47)

Terento 1.2.0 is an update to Terento 1.1.0, the free, open-source app for installing community maps on map-capable Garmin smartwatches and Edge bike computers from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

This release fixes several ways an installation, a map read or a removal could stop or wait without a clear message, and adds a small invitation to support Terento. Installed 1.0.x and 1.1.0 builds are offered it by the in-app update check. The Mac App Store version is updated separately.

## WHAT'S NEW?

- After a complete installation, from the third one and at most once per version, Maps installed shows one line inviting you to support Terento with a donation. It unlocks nothing and sends nothing. The Mac App Store version does not show it.

## WHAT'S FIXED?

- An installation no longer stops when the watch rewrites its own log file in the Garmin Debug folder while the map is being written.
- If the watch stops answering while Remove checks it, Remove ends after a minute or two with a message to reconnect the watch, instead of waiting for minutes without a message.
- Closing the custom map warning while the maps on the watch are being read no longer leaves the app stuck on "Reading your maps". A map read that is stopped now shows Refresh.
- When an installation stops and the map file may still be on the watch, Terento first asks you to unplug and reconnect the watch, then to remove the file in Manage maps.
- Problem reports for a map that could not be sent to the watch now say at which step it stopped and how the watch answered.
- The built-in map list, used when the online catalog can't be reached, no longer offers the Canada contour lines that the provider shares between both Canada regions.

## KNOWN ISSUES

- The fixes in this release have not yet been checked on a real watch.
- Updating an OSMapaPL map has not yet been confirmed on a real watch, because no newer OSMapaPL release has been published since it was added.
- Map Update has not yet been confirmed on a real watch for Freizeitkarte and OpenTopoMap maps.
- Updating or removing a map installed with an earlier version still uses the full check and can stay at a high displayed percentage for a while before it finishes.
- The check after writing a map reads parts of the map back from the watch and can take from about 10 seconds to more than 2 minutes for very large maps.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- A watch connected to a phone over Bluetooth may not connect over USB. Turn off Bluetooth on the phone, wait until the watch shows that the phone is disconnected, then connect the watch again ([issue #257](https://github.com/VooZ2/terento/issues/257)).
- Garmin Edge bike computers are evaluated model by model like watches. Older Edge models that connect as a USB drive instead of a file-transfer (MTP) device can't be reached by Terento.

<!-- DMG SHA-256: b8db780ef87a1477bb83544f461b8df08a28b9eca2ab8b69da2263edd982e0e2 -->

# Terento v1.1.0 (build 46)

Terento 1.1.0 is an update to Terento 1.0.1, the free, open-source app for installing community maps on map-capable Garmin smartwatches from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

This release adds OSMapaPL maps of Poland and the BBBike (OpenTopoMap) style, and makes installations more reliable when the watch is busy. Installed 1.0.x builds are offered it by the in-app update check.

## WHAT'S NEW?

- OSMapaPL maps of Poland, for Poland alone or with border areas, in three styles: Podstawowa (labels without Polish letters), Ogonki (with Polish letters) and Light (uses less storage), plus contour lines. Only one area of the same style can be on the watch at a time; remove the other one in Manage maps first.
- BBBike (OpenTopoMap), a new BBBike map style based on OpenTopoMap. Only one BBBike style can be installed for the same region.
- Install maps also lists the maps already on the watch, marked "Already installed", so you can see which installed map blocks another one.

## WHAT'S FIXED?

- When the watch is still busy as an installation starts, Terento waits for it for up to about 12 seconds instead of stopping at once.
- When Terento can't read the maps on the watch, it now saves a problem report that you can send from the Help menu.
- Problem reports now include the exact cause when the check after writing a map fails, and name the watch folder that changed when the watch changes one of its own files during an installation. File names are never sent.

## KNOWN ISSUES

- Checked on a real watch: installing each OSMapaPL map, installing BBBike (OpenTopoMap) and the one-style-per-region block, and the installed maps in Install maps. The waiting for a busy watch and the new problem-report details have not yet been checked on a real watch.
- Updating an OSMapaPL map has not yet been confirmed on a real watch, because no newer OSMapaPL release has been published since it was added.
- Map Update has not yet been confirmed on a real watch for Freizeitkarte and OpenTopoMap maps.
- The recovery fixes from rc.3 and the faster Update checks from rc.1 have not yet been confirmed on a real watch. Of the connection messages from rc.2, only the busy-watch message has been checked on a real watch.
- Updating or removing a map installed with an earlier version still uses the full check and can stay at a high displayed percentage for a while before it finishes.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- A watch connected to a phone over Bluetooth may not connect over USB. Turn off Bluetooth on the phone, wait until the watch shows that the phone is disconnected, then connect the watch again ([issue #257](https://github.com/VooZ2/terento/issues/257)).
- Garmin Edge devices remain outside the current supported scope. This release does not broaden device compatibility claims.

<!-- DMG SHA-256: a5c06992d1289adab36c894dad68cee249a4311bd8057c34aea0d5a83bc4a0c7 -->

# Terento v1.0.1 (build 45)

Terento 1.0.1 is a fix release for Terento 1.0.0, the free, open-source app for installing community maps on map-capable Garmin smartwatches from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

This release makes map downloads sturdier and the messages after a stopped installation more accurate. Installed 1.0.0 builds are offered it by the in-app update check.

## WHAT'S NEW?

- No new features in this release; it contains fixes only.

## WHAT'S FIXED?

- A map download that loses its connection or stalls is retried automatically up to three times, continuing where it stopped when the map provider allows it, before Terento shows an error.
- When MacDroid or another menu bar app is using the watch, the "Your Garmin is busy" message names that app.
- An imported `.img` map larger than 4 GB is refused right away with a clear message. A Garmin watch can't store a single map file that large; before, the installation failed while writing.
- When another file on the watch changes during an installation, Terento shows that cause instead of saying a partial map may remain. The map stays on the watch, and Manage maps lists it as "Installation not finished" with Remove.
- Problem reports for a failed download or map write now include the exact cause, so these problems can be diagnosed.

## KNOWN ISSUES

- Of the fixes in this release, only the busy-watch message naming MacDroid has been checked on a real watch.
- Map Update has not yet been confirmed on a real watch for Freizeitkarte and OpenTopoMap maps.
- The recovery fixes from rc.3 and the faster Update checks from rc.1 have not yet been confirmed on a real watch. Of the connection messages from rc.2, only the busy-watch message has been checked on a real watch.
- Updating or removing a map installed with an earlier version still uses the full check and can stay at a high displayed percentage for a while before it finishes.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- A watch connected to a phone over Bluetooth may not connect over USB. Turn off Bluetooth on the phone, wait until the watch shows that the phone is disconnected, then connect the watch again ([issue #257](https://github.com/VooZ2/terento/issues/257)).
- Garmin Edge devices remain outside the current supported scope. This release does not broaden device compatibility claims.

<!-- DMG SHA-256: c1237c668c4aa62f263670a4d421ad198fd2cb6b0d5e79bb1313923416ec65c6 -->

# Terento v1.0.0 (build 44)

Terento 1.0.0 is the first stable release of the free, open-source app for installing community maps on map-capable Garmin smartwatches from Apple Silicon Macs running macOS 13 or later. Compatibility is still evaluated model by model.

This release contains the fixes from the release candidates and clearer messages when an installation stops. Installed beta and release-candidate builds are offered it by the in-app update check.

## WHAT'S NEW?

- Terento 1.0.0 is on the stable update channel. It is offered stable releases only, not beta versions.

## WHAT'S FIXED?

- When the watch's file-transfer session can't be opened before a map is written, Terento says the watch may be in use by another app and links to the matching troubleshooting step.
- After such a stop, Terento says that no map was written only when nothing from that installation reached the watch.
- When BBBike has just rebuilt a map, Terento says so and that the new version usually appears within a day. Other download errors keep the general message.
- The built-in map list, used when the online catalog can't be reached, no longer shows maps that can't be installed.

## KNOWN ISSUES

- Map Update has not yet been confirmed on a real watch for Freizeitkarte and OpenTopoMap maps.
- The recovery fixes from rc.3 and the faster Update checks from rc.1 have not yet been confirmed on a real watch. Of the connection messages from rc.2, only the busy-watch message has been checked on a real watch.
- Updating or removing a map installed with an earlier version still uses the full check and can stay at a high displayed percentage for a while before it finishes.
- When MacDroid is using the watch, Terento shows the general "Your Garmin is busy" message without naming MacDroid. Quit MacDroid, then connect the watch again.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- A watch connected to a phone over Bluetooth may not connect over USB. Turn off Bluetooth on the phone, wait until the watch shows that the phone is disconnected, then connect the watch again ([issue #257](https://github.com/VooZ2/terento/issues/257)).
- Garmin Edge devices remain outside the current supported scope. This release does not broaden device compatibility claims.

<!-- DMG SHA-256: 1c2285c775a59925b5d7d9520e687e654944cc967ce234ba4bf0bbaf01e17fef -->

# Terento v1.0.0-rc.3 (build 43)

Terento 1.0.0-rc.3 is the third release candidate for Terento 1.0.0, the free, open-source app for installing community maps on map-capable Garmin smartwatches from Apple Silicon Macs running macOS 13 or later. Terento remains a Public beta until 1.0.0, release candidates only contain fixes, and compatibility is still evaluated model by model.

This candidate makes recovery after an interrupted Update or installation safer and map downloads sturdier. The fixes passed automated tests; an interrupted Update has not been reproduced on a real watch.

## WHAT'S NEW?

- No new features in this release; release candidates only contain fixes.

## WHAT'S FIXED?

- If the watch is unplugged during an Update after the new map was verified, Terento still recognizes the new map the next time the watch connects.
- Removing an unfinished installation removes only the parts Terento wrote. A map that was already on the watch, such as the current map of an unfinished Update, is kept.
- A damaged record of unfinished installations no longer blocks new installations. Terento sets it aside and never deletes it.
- A downloaded map archive that contains links to other files is refused before it is unpacked.
- Unpacking a map archive with many files can no longer stall.
- Terento no longer quits if one of its background helpers stops unexpectedly during a watch operation.

## KNOWN ISSUES

- The recovery fixes in this release passed automated tests but have not yet been checked with a real watch.
- The connection messages from rc.2 and the faster Update checks from rc.1 have not yet been confirmed on a real watch.
- Updating or removing a map installed with an earlier version still uses the full check and can stay at a high displayed percentage for a while before it finishes.
- Real-watch Update validation for OpenTopoMap is still pending.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- OpenTopoMap India remains under investigation in [issue #278](https://github.com/VooZ2/terento/issues/278).
- Garmin Edge devices remain outside the current supported scope. This release does not broaden device compatibility claims.

<!-- DMG SHA-256: 95232983e5dd10f471e943420de1bfd0c1b3d396be410bcc7f44faa67c7756bb -->

# Terento v1.0.0-rc.2 (build 42)

Terento 1.0.0-rc.2 is the second release candidate for Terento 1.0.0, the free, open-source app for installing community maps on map-capable Garmin smartwatches from Apple Silicon Macs running macOS 13 or later. Terento remains a Public beta until 1.0.0, release candidates only contain fixes, and compatibility is still evaluated model by model.

This candidate changes only what the Device page shows when a watch doesn't connect; map installation, Update, Remove and their safeguards are unchanged from rc.1. The new messages passed automated tests and have not yet been checked with a real watch.

## WHAT'S NEW?

- No new features in this release; release candidates only contain fixes.

## WHAT'S FIXED?

- When your watch doesn't connect, the Device page names the cause, shows what Terento found and lists what to do, with a link to the matching section of the troubleshooting guide.
- If another app such as Android File Transfer or OpenMTP may be using the watch, Terento names that app.
- The watch's USB Mode setting is named with its usual location (Settings › System).
- If no watch is plugged in for 2 minutes, the Device page shows more steps to try while Terento keeps looking.
- Each connection status in the sidebar has an icon as well as text.

## KNOWN ISSUES

- The new connection messages passed automated tests but have not yet been checked with a real watch.
- The faster Update checks from rc.1 have not yet been confirmed on a real watch.
- Updating or removing a map installed with an earlier version still uses the full check and can stay at a high displayed percentage for a while before it finishes.
- Real-watch Update validation for OpenTopoMap is still pending.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- OpenTopoMap India remains under investigation in [issue #278](https://github.com/VooZ2/terento/issues/278).
- Garmin Edge devices remain outside the current supported scope. This release does not broaden device compatibility claims.

<!-- DMG SHA-256: 22e965f4d4ecdfe193ea12a662cb2140010c0f15c9514197149b11f56f0a99b7 -->

# Terento v1.0.0-rc.1 (build 41)

Terento 1.0.0-rc.1 is the first release candidate for Terento 1.0.0, the free, open-source app for installing community maps on map-capable Garmin smartwatches from Apple Silicon Macs running macOS 13 or later. Terento remains a Public beta until 1.0.0, later release candidates only contain fixes, and compatibility is still evaluated model by model.

Map Update was validated on real watches with BBBike and MapRando maps during the beta. (Corrected 2026-10-14: an earlier version of these notes also listed Freizeitkarte; a real Freizeitkarte Update has not been confirmed.) Fast removal was validated on a real watch with this release candidate. Protected-map, ownership, safe Update and explicit Remove safeguards and the installation authorization rules are unchanged.

## WHAT'S NEW?

- Removing a map installed with this version takes seconds instead of minutes. Terento checks the exact map object and a recorded fingerprint of the map it wrote and verified.
- Updating such a map is much faster: Terento no longer reads the installed map and the new map in full. The new map is checked the same way as a fresh installation, and the current map stays on the watch until the new one is verified.
- Maps installed with earlier versions and maps not installed by Terento keep the full check. After their first Update with this version, later Updates and removals use the fast check.
- The map list shows each map's download size and estimated download time. On a watch without Terento maps yet, it also recommends a map for your region.
- After an interrupted download, Try again continues where it stopped when the map server supports it, instead of starting over (BBBike downloads still start over). Every map is still fully checked.
- Download, write, read-back and Update/Remove checks show an estimated time left once enough progress has been measured. Terento never shows a guessed time. Update and Remove show measured progress throughout.
- Cancel is available while maps are downloaded and checked on the Mac.
- Your Mac stays awake during map transfers, and Terento asks before quitting while it writes to the watch.
- With no Garmin connected, the Device page shows a short checklist instead of a connection error. It also shows whether maps can be installed on this model; if Terento couldn't check, Try again checks again.
- Error dialogs link to the matching section of the new Troubleshooting guide on terento.app, and Help → Troubleshooting opens the guide.
- Send report to Terento sends a sanitised failure report without a GitHub account. You review exactly what is sent, and the report is sent only when you choose Send. Reporting on GitHub remains available.

## WHAT'S FIXED?

- Clear messages when another app is using the watch, when more than one Garmin is connected, or when the watch is not in file-transfer (USB) mode.
- After a timeout or an unexpected disconnect, plugging the watch back in starts a new connection automatically.
- An unexpected disconnect is shown as such. An interrupted Update or Remove explains what was kept: nothing is removed before the content check finishes, and the current map stays until the new one is verified.
- If an installation fails before anything is written, Try again keeps your selection and reuses the maps already downloaded and checked.
- The safety check before writing is faster on watches with a lot of music or other non-map content.
- When the map catalog or installation policy needs a newer app, Terento asks you to update Terento instead of showing a misleading connection error. One invalid catalog entry no longer hides the rest of the catalog.
- If Terento's record of the maps it installed on a watch can't be read, it is set aside, never deleted, before the next installation instead of the installation failing after the write.
- Optional compatibility and usage reports are delivered more reliably: a rejected report no longer blocks later ones, and results are kept when a long transfer finishes while the Mac is locked.

## KNOWN ISSUES

- The faster Update checks passed automated tests but have not yet been confirmed on a real watch.
- Updating or removing a map installed with an earlier version still uses the full check and can stay at a high displayed percentage for a while before it finishes.
- Real-watch Update validation for OpenTopoMap is still pending.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- OpenTopoMap India remains under investigation in [issue #278](https://github.com/VooZ2/terento/issues/278).
- Garmin Edge devices remain outside the current supported scope. This release does not broaden device compatibility claims.

<!-- DMG SHA-256: f051c7a781c1180c5e673a7c1a0d09914faca9ec2e4ed7b9db544776cc33bbbb -->

# Terento v1.0.0-beta.18 (build 40)

Terento is a free, open-source Public beta for installing community maps on map-capable Garmin smartwatches from Apple Silicon Macs running macOS 13 or later. Compatibility is evaluated model by model.

## App improvements

- Fixed a map-folder detection inconsistency that could block installation before the transfer started on supported Garmin watches.
- Applied consistent target checks to map installation, custom map import and managed map updates, while preserving existing map and device safety checks.
- Improved preparation failure messages and local diagnostics when Terento cannot verify a safe installation target.

## Please test again

If an earlier version stopped before transferring your map, update to beta.18, reconnect your watch and retry the installation. If it still fails, report the new result with the app version and diagnostic report.

The fix passes automated regression tests, including installation and update simulations. Confirmation on the affected watches is still needed; this release does not claim that every previously reported failure is resolved.

## Known issues and beta limits

- Update and remove operations can remain at a high displayed percentage for a noticeable period before completion.
- Intermittent USB/MTP stalls are not claimed fixed. Reconnect and try again if the connection does not become ready.
- OpenTopoMap India remains under investigation in [issue #278](https://github.com/VooZ2/terento/issues/278).
- Real newer-release update validation remains pending for Freizeitkarte and OpenTopoMap.
- Garmin Edge devices remain outside the current supported scope. This release does not broaden device compatibility claims.

Existing protected-map, ownership, safe Update and explicit Remove safeguards remain in place.

<!-- DMG SHA-256: 17dc52b1c213add8217ad6f2bee4e392e1264fb1ecccc62477c52ca5c9270755 -->
