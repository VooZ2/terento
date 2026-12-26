---
title: "Privacy — Terento"
canonical: https://terento.app/privacy/
---

# Privacy

This notice covers the Terento website, the macOS app and the web installer. No account is needed. Your maps and device records stay on your Mac or in your browser; the limited diagnostics and statistics described below are shared separately.

## Who to contact

Data controller: private individual. Read [About Terento](https://terento.app/about/) or contact [privacy@terento.app](mailto:privacy@terento.app) about your data.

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

They never include your watch’s serial number or Unit ID, your IP address, file names, the list of maps on your watch or error text. Your IP address is used in server memory to limit how many requests one computer can make; it is not written to the database and is cleared periodically and when the server restarts. The notes show us which watches, systems and browsers work and help us fix what fails. Successful and failed map installations and updates are also counted in Terento’s install statistics, together with those made with the app; the [Compatibility page](https://terento.app/compatibility/) shows how many successful installations were made with each. The basis is legitimate interests under GDPR Article 6(1)(f). There is no switch on the page; contact us to object. Individual notes are private and kept for 24 months.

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

# Datenschutz

Dieser Hinweis gilt für die Terento-Website, die macOS-App und den Web-Installer. Ein Konto ist nicht nötig. Karten und Gerätedaten bleiben auf deinem Mac oder in deinem Browser; die unten beschriebenen begrenzten Diagnosen und Statistiken werden getrennt übermittelt.

## Kontakt

Verantwortlicher: Privatperson. Lies [Über Terento](https://terento.app/de/about/) oder kontaktiere [privacy@terento.app](mailto:privacy@terento.app) bei Fragen zu deinen Daten.

## App-Diagnose

In der App von terento.app sind zwei Diagnoseströme standardmäßig aktiviert, um Installation und Kompatibilität zu verbessern. Während der Installation gibt es keine Freigabeauswahl. Deaktiviere jeden Strom unter **Terento → Diagnostics**, ohne die App einzuschränken. Dies beendet künftige Übermittlungen und leert die jeweilige ungesendete Warteschlange. Hochgeladene Berichte können nicht in der App gelöscht werden; Datenschutzanfragen sind über den Kontakt oben möglich.

- **Kompatibilität:** Uhrenmodell und Firmware, App- und macOS-Version, gewählte Anbieter/Karten, Installationsergebnis und begrenzte technische Fehlerinformationen, dazu kurze Meldungen, wie das Verbinden der Uhr, die Modellprüfung und das Laden des Kartenkatalogs verliefen und warum eine Installation nicht starten konnte, gruppiert über einen Zufallscode, der bei jedem App-Start neu entsteht.
- **Kompatibilität, ab Version 1.4.0:** auch, warum die Uhr nicht verbunden oder der Kartenkatalog nicht geladen wurde. Wenn die Uhr belegt ist: welche dieser Apps auf deinem Mac laufen (Garmin Express oder sein Hintergrunddienst, OpenMTP, MacDroid, Android File Transfer, Image Capture) und ob macOS anzeigt, dass ein Programm die Uhr belegt; andere Apps werden nicht gemeldet. Wenn die Uhr in einem Modus verbunden ist, den Terento nicht nutzen kann: der USB-Produktcode, der für eine Produktart steht und nicht für deine Uhr, und die Art der USB-Verbindung. Wenn der Katalog nicht geladen wurde: ein Grund aus einer festen Liste (Katalog nicht verfügbar oder nicht kompatibel, keine Internetverbindung, Zeitüberschreitung, Serverfehler, nicht lesbare Antwort).
- **Kartennutzung:** Anbieter, Karte/Region, Download- oder Installationsergebnis, Zeit, App-Build und zufällige Vorgangs-/Ereignis-IDs. Eigene `.img`-Importe sind ausgeschlossen.

Berichte enthalten keine Garmin Unit IDs, Seriennummernwerte, Kontodaten, lokalen Pfade, Kartendateien oder Rohprotokolle. Einzelberichte sind privat; nur geprüfte zusammengefasste Kompatibilitätsergebnisse werden veröffentlicht. Grundlage sind berechtigte Interessen an Zuverlässigkeit und Geräteabdeckung nach Art. 6 Abs. 1 lit. f DSGVO.

**Mac App Store-Version.** Beide Ströme sind aus, bis du dich für das Teilen entscheidest. Nach einer erfolgreichen Karteninstallation oder -aktualisierung fragt Terento, ob du Installationsergebnisse mit Terento teilen möchtest; nichts ist vorausgewählt. **Share** schaltet beide Ströme ein und teilt auch diese Installation oder Aktualisierung; **Don't share** lässt beide aus. Nach **Not now** wird nichts geteilt, und Terento fragt nach der nächsten erfolgreichen Installation oder Aktualisierung noch einmal, danach nicht mehr. Versionen bis einschließlich 1.2.2 fragen nur nach einer Installation, bieten nur **Share** und **Not now** an und werten **Not now** als Nicht-Teilen; ab 1.3.0 fragt Terento noch einmal, wenn du in einer dieser Versionen abgelehnt hast. Du kannst das jederzeit unter **Terento → Diagnostics** ändern. Grundlage ist bei dieser Version deine Einwilligung nach Art. 6 Abs. 1 lit. a DSGVO; ein Widerruf beendet künftige Übermittlungen und berührt bereits Gesendetes nicht. Ihre Berichte tragen in der App-Version eine App-Store-Kennzeichnung.

## Web-Installer

Mit dem Web-Installer installierst du Karten aus Google Chrome, Microsoft Edge, Opera oder Brave auf einem Computer auf deine Uhr, ohne die App. Der Browser liest auf deinem Computer, was er von der Uhr braucht, etwa Modell, freien Speicher und Karten.

Wenn du eine Karte wählst, lädt der Terento-Server sie vom ursprünglichen Anbieter und gibt sie an deinen Browser weiter. Die Kopie entsteht nur für deine Anfrage, wird nicht geteilt und gelöscht, sobald dein Browser sie hat, oder nach zwei Stunden, wenn sie nicht abgeholt wird. Der Anbieter sieht den Terento-Server, nicht dich. Zu jeder Kopie speichert der Server einen Eintrag über die Karte (Anbieter, Karte, Region und Version), ihre Größe, wie viel davon deinen Browser erreicht hat, die Zeiten, das Ergebnis und die Version des Web-Installers, ohne Angaben zu dir, deinem Browser oder deiner Uhr. Diese Einträge werden 24 Monate aufbewahrt.

Die Seite sendet Terento zu jedem Schritt kurze Meldungen, die dich nicht identifizieren: ob dieser Browser nutzbar ist, ob die Uhr verbunden wurde und wie jede Installation, Aktualisierung oder Entfernung einer Karte ausging. Sie enthalten:

- Uhrenmodell, seine Softwareversion und seinen USB-Modellcode (bei allen Uhren dieses Modells gleich)
- Betriebssystem und Browser mit ihrer Hauptversion
- die Version des Web-Installers, die für alle Nutzer gleich ist
- Kartenanbieter, Karte, Größenbereich und ob es eine neue Installation oder ein Update war
- den fehlgeschlagenen Schritt, einen festen Grundcode, Standard-Fehlercodes von Browser, Server oder Uhr und die Dauer von Schreiben und Prüfen
- einen zufälligen Code, der bei jedem Öffnen der Seite neu entsteht, damit die Schritte eines Besuchs zusammengehören

Sie enthalten nie die Seriennummer oder Unit ID deiner Uhr, deine IP-Adresse, Dateinamen, die Liste der Karten auf deiner Uhr oder Fehlertexte. Deine IP-Adresse wird im Arbeitsspeicher des Servers verwendet, um zu begrenzen, wie viele Anfragen ein Computer stellen kann; sie wird nicht in die Datenbank geschrieben und regelmäßig sowie beim Neustart des Servers gelöscht. Die Meldungen zeigen uns, welche Uhren, Systeme und Browser funktionieren, und helfen, Fehler zu beheben. Erfolgreiche und fehlgeschlagene Installationen und Updates von Karten zählen außerdem zusammen mit denen aus der App zu Terentos Installationsstatistik; die Seite [Kompatibilität](https://terento.app/de/compatibility/) zeigt, wie viele erfolgreiche Installationen jeweils mit der App und mit dem Web-Installer erfolgten. Grundlage sind berechtigte Interessen nach Art. 6 Abs. 1 lit. f DSGVO. Auf der Seite gibt es keinen Schalter; für einen Widerspruch kontaktiere uns. Einzelne Meldungen sind privat und werden 24 Monate aufbewahrt.

Einige Daten bleiben in deinem Browser, nicht auf unserem Server: welche Karten der Web-Installer auf welcher Uhr installiert hat, damit er sie später sicher aktualisieren oder entfernen kann, eine vorübergehende Kopie einer Karte bis zur Installation und die gewählte Sprache. Um die Uhr wiederzuerkennen, speichert er einen Einwegcode aus Uhrendaten und einem Zufallswert, aus dem sich die Seriennummer nicht zurückgewinnen lässt. Wenn du in deinem Browser die Websitedaten des Web-Installers löschst, wird all das entfernt. Wie der Rest der Website lädt auch die Seite des Web-Installers die Umami-Website-Statistik, die unten beschrieben ist.

## Verbindungen von Website und App

Bei Website-, Web-Installer-, API-, Katalog- und Update-Anfragen können Hosting- und Sicherheitsanbieter deine IP-Adresse und Anfrage-Metadaten erhalten. In der App werden Katalogkarten direkt von Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps oder T-MZ geladen; deren Datenschutzregeln gelten für diese Verbindungen. Die Update-Prüfung beim App-Start lädt Veröffentlichungsdaten, nicht die App selbst. Die Mac App Store-Version hat keine Update-Prüfung; Updates liefert Apple. Downloads, Updates und Bewertungen im App Store verarbeitet Apple nach der [Datenschutzrichtlinie von Apple](https://www.apple.com/legal/privacy/). Apple stellt Terento Download-Statistiken bereit und, nur wenn du dem Teilen von Analysedaten mit App-Entwicklern zugestimmt hast, Absturzberichte und Nutzungsstatistiken.

**Gerätebild.** Wenn ein Garmin-Gerät verbunden ist, zeigt die App ein Bild des Modells. Die von terento.app geladene App lädt dieses Bild vom Terento-Server oder vom Bildserver von Garmin (`res.garmin.com`); bei manchen Modellen ruft sie zuerst die öffentliche Produktseite des Modells auf `garmin.com` auf, um das Bild zu finden. Garmin erhält dabei deine IP-Adresse und übliche Anfragedaten, darunter Name und Version der App; aus der angefragten Adresse geht hervor, für welches Modell das Bild ist. Die Server von Garmin können Cookies setzen; sie bleiben im eigenen Speicher der App und werden nur an Garmin gesendet. Die Anfrage enthält keine Seriennummer, keine Unit ID und keine Konto- oder Kartendaten. Das Bild wird auf deinem Mac gespeichert. Für diese Verbindungen gilt die [Datenschutzrichtlinie von Garmin](https://www.garmin.com/en-US/privacy/global/). Mac App Store-Versionen bis einschließlich 1.2.1 senden keine Anfragen an Garmin und zeigen ein eigenes Bild von Terento; neuere Versionen laden das Bild wie die von terento.app geladene App.

Diese Verbindungen liefern Inhalte, ermöglichen angeforderte Funktionen und schützen vor Missbrauch. Die Sicherheitsverarbeitung beruht auf berechtigten Interessen nach Art. 6 Abs. 1 lit. f DSGVO.

## Hilfe und öffentliche Meldungen

Wenn du uns schreibst, erhalten wir deine E-Mail-Adresse, Nachricht und Anhänge, um zu antworten und das Problem zu untersuchen. Sende keine Kartendateien, Zugangsdaten oder privaten Gerätekennungen. Die Bearbeitung beruht auf berechtigten Interessen an der Beantwortung von Anfragen und der Wartung der App.

Ein GitHub-Issue ist von automatischer Diagnose getrennt: Du prüfst und sendest es selbst; Inhalt und GitHub-Kontoname können öffentlich sein. Es gilt [GitHubs Datenschutzerklärung](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Freiwillige Spenden erfolgen über [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), das Zahlungsinformationen nach eigenen Bedingungen verarbeitet.

## Supportberichte

Wenn die App anbietet, einen Supportbericht an Terento zu senden, wird er nur gesendet, wenn du dich dafür entscheidest, nachdem du seinen Inhalt gesehen hast. Er enthält die bereinigten Fehlerangaben, die auch für GitHub-Berichte verwendet werden: App- und macOS-Version, Uhrenmodell und -variante, den fehlgeschlagenen Schritt, Fehlerkategorie und -meldung, Kartenanbieter und Region sowie Zeitangaben, dazu eine optionale Beschreibung. Seriennummern, Unit IDs, Kontodaten, lokale Pfade, Rohprotokolle und Kartendateien sind ausgeschlossen; ein GitHub-Konto ist nicht nötig. Gib in der Beschreibung keine personenbezogenen Daten an. Ab Version 1.3.0 bietet die Mac App Store-Version das nach einer fehlgeschlagenen Installation an, solange du keine Installationsergebnisse teilst.

Supportberichte dienen nur der Diagnose des gemeldeten Problems, fließen nicht in Statistiken ein und werden 12 Monate aufbewahrt. Zugriff hat nur die Projektverwaltung; sie sieht einen Bericht zusammen mit den Diagnosen derselben Installation oder Aktualisierung, um das Problem zu untersuchen. Deine IP-Adresse wird im Arbeitsspeicher des Servers verwendet, um wiederholtes Senden zu begrenzen; sie wird weder mit dem Bericht noch in der Datenbank gespeichert und regelmäßig sowie beim Neustart des Servers gelöscht. Grundlage sind berechtigte Interessen an der Beantwortung deiner Anfrage und der Wartung der App nach Art. 6 Abs. 1 lit. f DSGVO.

## Website-Statistik und Browserspeicher

Umami wird für alle Besucher geladen, um Seitenaufrufe, Linkklicks, Kartenstil-Vergleiche, Downloads und die Schritte des Web-Installers (Browserprüfung, Uhr verbunden, Installationsergebnis) zu messen, ohne Angaben zu deiner Uhr oder den Karten darauf. Außerdem misst es, wie schnell Seiten laden, und erfasst Fehler in den Skripten der Website; lokale Ordnernamen, E-Mail-Adressen, Seriennummern und andere Kennungen werden vor dem Senden aus den Fehlerdetails entfernt. Es nutzt keine Tracking-Cookies. Verarbeitet werden können Seiten-/Referrer-URLs, Browser, Betriebssystem, Gerät und ungefähre Standortdaten. UTM-Werte in Links beschreiben Kampagnenquellen. Terento reicht sie über URLs weiter, ohne Kampagnen im Browser zu speichern. Die Statistik dient Website-Verbesserung und Kampagnenmessung auf Grundlage berechtigter Interessen nach Art. 6 Abs. 1 lit. f DSGVO. Es gibt weder ein Analyse-Einwilligungsbanner noch einen Analyseschalter auf der Website; für einen Widerspruch kontaktiere uns. Website-Statistik und App-Diagnoseeinstellungen sind getrennt.

Eine von dir gewählte Sprache wird als `terento-language` im lokalen Speicher gespeichert. Diese angeforderte Einstellung ist von der Analytik getrennt. Cloudflare kann je nach Schutzeinstellungen Sicherheits-Cookies einsetzen.

## Empfänger und Speicherung

Website, Web-Installer, API und Datenbank nutzen Hostinger; Cloudflare liefert und schützt Website-, Web-Installer- und API-Verkehr. Umami läuft unter `stats.enduristas.lt`. Informationen der Anbieter findest du bei [Cloudflare](https://www.cloudflare.com/privacypolicy/) und [Hostinger](https://www.hostinger.com/legal/privacy-policy). Je nach Konfiguration kann eine Verarbeitung außerhalb des EWR stattfinden; kontaktiere uns zu den geltenden Regelungen.

Die Aufbewahrungsrichtlinie für hochgeladene App-Diagnosen und Meldungen des Web-Installers beträgt 24 Monate. Zugriff hat nur die Projektverwaltung. Verschlüsselte Sicherungen der API-Datenbank und der Serverkonfiguration werden bis zu 14 Tage auf separater, vom Projekt kontrollierter Hardware aufbewahrt. Support-Nachrichten werden so lange aufbewahrt, wie sie zur Klärung der Anfrage, damit verbundener Streitigkeiten oder gesetzlicher Pflichten nötig sind. Frage uns nach weiteren dienstspezifischen Fristen oder einem bestimmten Bericht.

## Auswahl und Rechte

Du kannst Auskunft, Berichtigung, Löschung oder Einschränkung verlangen und einer Verarbeitung aufgrund berechtigter Interessen widersprechen. Datenübertragbarkeit gilt, wenn ihre gesetzlichen Voraussetzungen erfüllt sind.

Kontaktiere [privacy@terento.app](mailto:privacy@terento.app). Wir antworten normalerweise innerhalb eines Monats und erklären eine gesetzlich zulässige Verlängerung. Berichte sind nicht mit einem Konto oder einer direkten Gerätekennung verknüpft; wir benötigen eventuell Angaben, um deinen Bericht zu finden. Du kannst dich bei der [litauischen Datenschutzaufsicht VDAI](https://vdai.lrv.lt/) oder einer anderen zuständigen Aufsichtsbehörde beschweren.

## Technische Diagnosefelder

Kompatibilitätsberichte können außerdem eine bereinigte MTP-Modellbezeichnung, USB VID/PID, Transport, Identitätsquellenkategorie (nie den Kennungswert), Kartenausgaben, Zeitstempel, zufällige Ereignis-/Vorgangs-IDs, Fehlerphase, zugelassene App-/native Fehlercodes, Schreib-/Bereinigungsstatus und groben Fortschritt enthalten. Eigene Importe nutzen grobe Quellenbezeichnungen. Keiner der Ströme sendet Manifeste, MTP-Objekt-IDs, Karten-Hashes oder ungefilterte Fehlertexte.

Berichte können zusätzlich die ursprüngliche XML-Modellbeschreibung (bis zu 160 Zeichen) und den Modellproduktcode (bis zu 64 ASCII-Buchstaben, Ziffern oder Bindestrichen) enthalten. Diese beschreiben ein Produktmodell, keine einzelne Uhr. Vollständige XML-Dokumente, Unit IDs und Seriennummern sind ausgeschlossen. Modellcode-Zuordnungen und administrative Korrekturen werden getrennt vom ursprünglichen Bericht gespeichert.

Aktualisiert: 27. Dezember 2026.

# Confidentialité

Cet avis concerne le site Terento, l’application macOS et l’installateur web. Aucun compte n’est nécessaire. Vos cartes et données d’appareil restent sur votre Mac ou dans votre navigateur ; les diagnostics et statistiques limités décrits ci-dessous sont transmis séparément.

## Contact

Responsable du traitement : particulier. Consultez [À propos de Terento](https://terento.app/fr/about/) ou contactez [privacy@terento.app](mailto:privacy@terento.app) au sujet de vos données.

## Diagnostics de l’application

Dans l’application téléchargée depuis terento.app, deux flux sont activés par défaut pour améliorer la fiabilité et la compatibilité. Il n’y a pas de choix de partage pendant l’installation. Désactivez chaque flux dans **Terento → Diagnostics** sans limiter l’application. Cela arrête les futurs envois et vide la file correspondante non envoyée. Les rapports transmis ne peuvent pas être supprimés depuis l’application ; utilisez le contact ci-dessus pour vos demandes.

- **Compatibilité :** modèle et micrologiciel de la montre, versions de l’application et de macOS, fournisseur/cartes sélectionnés, résultat et informations techniques limitées sur les erreurs, ainsi que de brèves notes sur le déroulement de la connexion de la montre, de la vérification de son modèle et du chargement du catalogue, et sur la raison pour laquelle une installation n’a pas pu démarrer, regroupées par un code aléatoire créé à chaque lancement de l’application.
- **Compatibilité, à partir de la version 1.4.0 :** aussi la raison pour laquelle la montre ne s’est pas connectée ou le catalogue de cartes ne s’est pas chargé. Si la montre est occupée : lesquelles de ces applications sont en cours d’exécution sur votre Mac (Garmin Express ou son service en arrière-plan, OpenMTP, MacDroid, Android File Transfer, Image Capture) et si macOS indique qu’un programme occupe la montre ; aucune autre application n’est signalée. Si la montre est connectée dans un mode que Terento ne peut pas utiliser : le code produit USB, qui désigne un type de produit et non votre montre, et le type de connexion USB. Si le catalogue ne s’est pas chargé : une raison tirée d’une liste fixe (catalogue indisponible ou incompatible, pas de connexion internet, délai dépassé, erreur du serveur, réponse illisible).
- **Utilisation des cartes :** fournisseur, carte/région, résultat du téléchargement ou de l’installation, heure, build et identifiants aléatoires d’opération/événement. Les imports `.img` personnels sont exclus.

Les rapports excluent les Garmin Unit IDs, valeurs de numéros de série, comptes, chemins locaux, cartes et journaux bruts. Les rapports individuels sont privés ; seuls des résultats agrégés de compatibilité vérifiés sont publiés. Le fondement est l’intérêt légitime à améliorer la fiabilité et la couverture des appareils, selon l’article 6(1)(f) du RGPD.

**Version Mac App Store.** Les deux flux sont désactivés tant que vous n’avez pas choisi de partager. Après une installation ou une mise à jour de carte réussie, Terento demande si vous souhaitez partager les résultats d’installation avec Terento ; rien n’est présélectionné. **Share** active les deux flux et partage aussi cette installation ou mise à jour ; **Don't share** les laisse désactivés. Après **Not now**, rien n’est partagé et Terento repose la question une seule fois après la prochaine installation ou mise à jour réussie, puis plus jamais. Les versions jusqu’à 1.2.2 incluse ne posent la question qu’après une installation, proposent seulement **Share** et **Not now**, et enregistrent **Not now** comme un refus de partager ; à partir de la 1.3.0, Terento repose la question une fois si vous avez refusé dans l’une de ces versions. Vous pouvez modifier ce choix à tout moment dans **Terento → Diagnostics**. Pour cette version, le fondement est votre consentement, selon l’article 6(1)(a) du RGPD ; le retirer arrête les envois futurs sans affecter ceux déjà effectués. Ses rapports portent une mention App Store dans la version de l’application.

## Installateur web

L’installateur web permet d’installer des cartes sur votre montre depuis Google Chrome, Microsoft Edge, Opera ou Brave sur un ordinateur, sans l’application. Le navigateur lit sur votre ordinateur ce dont il a besoin, comme le modèle de la montre, l’espace libre et les cartes.

Quand vous choisissez une carte, le serveur de Terento la télécharge depuis le fournisseur d’origine et la transmet à votre navigateur. Cette copie est faite pour votre seule demande, n’est pas partagée et est supprimée dès que votre navigateur l’a reçue, ou après deux heures si elle n’est pas récupérée. Le fournisseur voit le serveur de Terento, pas vous. Pour chaque copie, le serveur conserve un enregistrement de la carte (fournisseur, carte, région et version), de sa taille, de la part reçue par votre navigateur, des horaires, du résultat et de la version de l’installateur web, sans rien sur vous, votre navigateur ou votre montre. Ces enregistrements sont conservés 24 mois.

La page envoie à Terento, à chaque étape, de courtes notes qui ne vous identifient pas : si ce navigateur peut être utilisé, si la montre s’est connectée et comment chaque installation, mise à jour ou suppression de carte s’est terminée. Elles contiennent :

- le modèle de la montre, sa version logicielle et son code de modèle USB (identique pour toutes les montres de ce modèle)
- le système d’exploitation et le navigateur, avec leur version principale
- la version de l’installateur web, la même pour tous ses utilisateurs
- le fournisseur, la carte, sa tranche de taille et s’il s’agit d’une nouvelle installation ou d’une mise à jour
- l’étape en échec, un code de motif fixe, des codes d’erreur standard du navigateur, de notre serveur ou de la montre, et la durée d’écriture et de vérification
- un code aléatoire créé à chaque ouverture de la page, pour regrouper les étapes d’une même visite

Elles ne contiennent jamais le numéro de série ou l’Unit ID de votre montre, votre adresse IP, des noms de fichiers, la liste des cartes de votre montre ni de texte d’erreur. Votre adresse IP est utilisée dans la mémoire du serveur pour limiter le nombre de requêtes d’un même ordinateur ; elle n’est pas écrite dans la base de données et est effacée régulièrement ainsi qu’au redémarrage du serveur. Ces notes nous montrent quelles montres et quels systèmes et navigateurs fonctionnent et nous aident à corriger les échecs. Les installations et mises à jour de cartes, réussies ou échouées, sont aussi comptées dans les statistiques d’installation de Terento, avec celles faites depuis l’application ; la page [Compatibilité](https://terento.app/fr/compatibility/) indique combien d’installations réussies ont été faites avec l’application et avec l’installateur web. La base est l’intérêt légitime selon l’article 6(1)(f) du RGPD. La page n’a pas d’interrupteur ; contactez-nous pour vous opposer. Les notes individuelles sont privées et conservées 24 mois.

Certaines données restent dans votre navigateur, pas sur notre serveur : les cartes installées par l’installateur web et sur quelle montre, pour pouvoir les mettre à jour ou les supprimer en toute sécurité, une copie temporaire d’une carte jusqu’à son installation et la langue choisie. Pour reconnaître la montre, il enregistre un code à sens unique tiré des données de la montre et d’une valeur aléatoire, qui ne permet pas de retrouver le numéro de série. Effacer dans votre navigateur les données du site de l’installateur web supprime tout cela. Comme le reste du site, la page de l’installateur web charge aussi les statistiques du site Umami, décrites ci-dessous.

## Connexions du site et de l’application

Les requêtes au site, à l’installateur web, à l’API, au catalogue et aux mises à jour peuvent communiquer votre adresse IP et des métadonnées aux hébergeurs et services de sécurité. Dans l’application, les cartes du catalogue sont téléchargées directement depuis Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps ou T-MZ ; leurs règles de confidentialité s’appliquent à ces connexions. La vérification au démarrage récupère des informations de version, pas l’application. La version Mac App Store n’a pas de vérification des mises à jour ; Apple fournit ses mises à jour. Apple traite les téléchargements, mises à jour et évaluations de l’App Store selon sa [politique de confidentialité](https://www.apple.com/legal/privacy/). Apple fournit à Terento des statistiques de téléchargement et, seulement si vous avez accepté de partager les données d’analyse avec les développeurs d’apps, des rapports de plantage et des statistiques d’utilisation.

**Image de l’appareil.** Lorsqu’un appareil Garmin est connecté, l’application affiche une image de son modèle. L’application téléchargée depuis terento.app charge cette image depuis le serveur de Terento ou depuis le serveur d’images de Garmin (`res.garmin.com`) ; pour certains modèles, elle ouvre d’abord la page produit publique du modèle sur `garmin.com` pour trouver l’image. Garmin reçoit alors votre adresse IP et les informations habituelles de la requête, dont le nom et la version de l’application ; l’adresse demandée indique le modèle concerné. Les serveurs de Garmin peuvent déposer des cookies ; ils restent dans le stockage propre à l’application et ne sont envoyés qu’à Garmin. La requête ne contient ni numéro de série, ni Unit ID, ni informations de compte ou de cartes. L’image est conservée sur votre Mac. La [politique de confidentialité de Garmin](https://www.garmin.com/en-US/privacy/global/) s’applique à ces connexions. Les versions Mac App Store jusqu’à la 1.2.1 incluse n’envoient aucune requête à Garmin et affichent une image propre à Terento ; les versions plus récentes chargent l’image comme l’application téléchargée depuis terento.app.

Ces connexions fournissent le contenu et les fonctions demandées et protègent contre les abus. Le traitement de sécurité repose sur l’intérêt légitime selon l’article 6(1)(f) du RGPD.

## Assistance et signalements publics

Si vous nous écrivez, nous recevons votre adresse, message et pièces jointes pour répondre et examiner le problème. N’envoyez pas de cartes, d’identifiants de connexion ou d’identifiants privés d’appareil. L’assistance repose sur l’intérêt légitime à répondre aux demandes et maintenir l’application.

Un ticket GitHub est distinct des diagnostics automatiques : vous le vérifiez et l’envoyez ; son contenu et votre nom de compte peuvent être publics. La [politique de GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement) s’applique. Les dons facultatifs passent par [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), qui traite les données de paiement selon ses conditions.

## Rapports d’assistance

Lorsque l’application propose d’envoyer un rapport d’assistance à Terento, le rapport n’est envoyé que si vous choisissez de l’envoyer, après en avoir vu le contenu. Il contient les détails nettoyés également utilisés pour les rapports GitHub : versions de l’application et de macOS, modèle et variante de la montre, étape en échec, catégorie et message d’erreur, fournisseur et région de la carte, durées, ainsi que la description que vous ajoutez. Il exclut les numéros de série, Unit IDs, comptes, chemins locaux, journaux bruts et cartes ; aucun compte GitHub n’est nécessaire. N’indiquez pas de données personnelles dans la description. À partir de la version 1.3.0, la version Mac App Store le propose après une installation échouée, tant que vous ne partagez pas les résultats d’installation.

Les rapports d’assistance servent uniquement à diagnostiquer le problème signalé, ne sont pas utilisés pour les statistiques et sont conservés 12 mois. L’accès est réservé à l’administration du projet, qui voit un rapport avec les diagnostics de la même installation ou mise à jour pour étudier le problème. Votre adresse IP est utilisée dans la mémoire du serveur pour limiter les envois répétés ; elle n’est enregistrée ni avec le rapport ni dans la base de données, et est effacée régulièrement ainsi qu’au redémarrage du serveur. Le fondement est l’intérêt légitime à répondre à votre demande et maintenir l’application, selon l’article 6(1)(f) du RGPD.

## Statistiques et stockage du navigateur

Umami est chargé pour tous les visiteurs pour mesurer les pages vues, clics, comparaisons de styles de carte, téléchargements et les étapes de l’installateur web (vérification du navigateur, montre connectée, résultat de l’installation), sans détails sur votre montre ni sur ses cartes. Il mesure aussi la vitesse de chargement des pages et enregistre les erreurs des scripts du site ; les noms de dossiers locaux, adresses e-mail, numéros de série et autres identifiants sont retirés des détails d’erreur avant l’envoi. Il n’utilise pas de cookies de suivi. Il peut traiter les URL de page/provenance, navigateur, système, appareil et localisation approximative. Les valeurs UTM des liens décrivent les sources de campagne. Terento les transmet dans les URL sans stocker les campagnes dans votre navigateur. Les statistiques servent à améliorer le site et mesurer les campagnes sur la base de l’intérêt légitime, article 6(1)(f) du RGPD. Il n’y a ni bandeau de consentement analytique ni interrupteur sur le site ; contactez-nous pour vous opposer. Ces statistiques sont distinctes des réglages de diagnostic de l’app.

Une langue choisie est mémorisée sous `terento-language` dans le stockage local. Cette préférence demandée est distincte de l’analytique. Cloudflare peut utiliser des cookies de sécurité selon ses réglages.

## Destinataires et conservation

Le site, l’installateur web, l’API et la base de données utilisent Hostinger ; Cloudflare assure la diffusion et la protection du trafic. Umami fonctionne à `stats.enduristas.lt`. Consultez [Cloudflare](https://www.cloudflare.com/privacypolicy/) et [Hostinger](https://www.hostinger.com/legal/privacy-policy) pour leurs traitements. Les configurations peuvent impliquer des traitements hors EEE ; contactez-nous pour les modalités applicables.

La politique de conservation des diagnostics transmis et des notes de l’installateur web est de 24 mois. L’accès est réservé à l’administration du projet. Des sauvegardes chiffrées de la base de données de l’API et de la configuration du serveur sont conservées jusqu’à 14 jours sur un équipement distinct contrôlé par le projet. Les échanges d’assistance sont conservés tant que nécessaires au traitement de la demande, des litiges associés ou des obligations légales. Contactez-nous au sujet d’autres durées propres aux services ou d’un rapport précis.

## Vos choix et droits

Vous pouvez demander accès, rectification, effacement ou limitation et vous opposer aux traitements fondés sur l’intérêt légitime. La portabilité s’applique lorsque ses conditions légales sont réunies.

Écrivez à [privacy@terento.app](mailto:privacy@terento.app). Nous répondons normalement sous un mois et expliquons toute prolongation légale. Les rapports ne sont pas liés à un compte ou identifiant direct d’appareil ; des précisions peuvent être nécessaires pour retrouver le vôtre. Vous pouvez saisir l’ [autorité lituanienne VDAI](https://vdai.lrv.lt/) ou une autre autorité compétente.

## Champs techniques des diagnostics

La compatibilité peut aussi inclure un libellé MTP nettoyé, USB VID/PID, transport, catégorie de source d’identité (jamais sa valeur), versions des cartes, horodatages, identifiants aléatoires, étape d’échec, codes d’erreur autorisés, état d’écriture/nettoyage et progression approximative. Les imports personnels utilisent des catégories générales. Aucun flux n’envoie de manifestes, identifiants d’objets MTP, empreintes de cartes ou erreurs non filtrées.

Les rapports peuvent aussi contenir la description originale du modèle XML (160 caractères maximum) et son code produit (64 lettres ASCII, chiffres ou traits d’union maximum). Ces données désignent un modèle, pas une montre individuelle. Les documents XML complets, Unit IDs et numéros de série sont exclus. Les correspondances des codes et les corrections administratives sont conservées séparément du rapport original.

Mise à jour : 27 décembre 2026.

# Prywatność

Informacja dotyczy witryny Terento, aplikacji macOS i instalatora webowego. Korzystanie z nich nie wymaga konta. Mapy i dane urządzenia pozostają na Twoim Macu lub w przeglądarce; ograniczona diagnostyka i statystyki opisane poniżej są wysyłane oddzielnie.

## Kontakt

Administrator danych: osoba prywatna. Przeczytaj [O Terento](https://terento.app/pl/about/) lub napisz do [privacy@terento.app](mailto:privacy@terento.app) w sprawie danych.

## Diagnostyka aplikacji

W aplikacji pobranej z terento.app dwa strumienie są domyślnie włączone, aby poprawiać niezawodność i zgodność. Podczas instalacji nie ma wyboru udostępniania. Każdy strumień można wyłączyć w **Terento → Diagnostics** bez ograniczania aplikacji. Zatrzymuje to przyszłe wysyłanie i usuwa niewysłaną kolejkę tego strumienia. Wysłanych raportów nie można usunąć z aplikacji; żądania dotyczące prywatności kieruj na adres powyżej.

- **Zgodność:** model i oprogramowanie zegarka, wersje aplikacji i macOS, dostawca/mapy, wynik instalacji i ograniczone techniczne informacje o błędach, a także krótkie informacje o przebiegu łączenia zegarka, sprawdzania modelu i wczytywania katalogu map oraz o tym, dlaczego instalacja nie mogła się rozpocząć, grupowane losowym kodem tworzonym przy każdym uruchomieniu aplikacji.
- **Zgodność, od wersji 1.4.0:** także powód, dla którego zegarek się nie połączył lub katalog map się nie wczytał. Jeśli zegarek jest zajęty: które z tych aplikacji działają na Macu (Garmin Express lub jego usługa w tle, OpenMTP, MacDroid, Android File Transfer, Image Capture) i czy macOS wskazuje, że jakiś program zajmuje zegarek; inne aplikacje nie są zgłaszane. Jeśli zegarek jest połączony w trybie, którego Terento nie może użyć: kod produktu USB, który oznacza rodzaj produktu, a nie Twój zegarek, oraz rodzaj połączenia USB. Jeśli katalog się nie wczytał: jeden powód ze stałej listy (katalog niedostępny lub niezgodny, brak połączenia z internetem, przekroczony czas oczekiwania, błąd serwera, nieczytelna odpowiedź).
- **Użycie map:** dostawca, mapa/region, wynik pobrania lub instalacji, czas, build aplikacji i losowe identyfikatory operacji/zdarzeń. Własne importy `.img` są wyłączone z tego strumienia.

Raporty nie zawierają Garmin Unit IDs, wartości numerów seryjnych, kont, lokalnych ścieżek, map ani surowych logów. Raporty indywidualne są prywatne; publikowane są tylko sprawdzone zbiorcze wyniki zgodności. Podstawą jest uzasadniony interes w poprawie niezawodności i obsługi urządzeń, zgodnie z art. 6 ust. 1 lit. f RODO.

**Wersja z Mac App Store.** Oba strumienie są wyłączone, dopóki nie zdecydujesz się udostępniać danych. Po udanej instalacji lub aktualizacji mapy Terento pyta, czy udostępniać wyniki instalacji Terento; nic nie jest wybrane z góry. **Share** włącza oba strumienie i udostępnia także tę instalację lub aktualizację; **Don't share** pozostawia oba wyłączone. Po **Not now** nic nie jest udostępniane, a Terento zapyta jeszcze raz po następnej udanej instalacji lub aktualizacji, potem już nie. Wersje do 1.2.2 włącznie pytają tylko po instalacji, oferują tylko **Share** i **Not now** i zapisują **Not now** jako brak zgody na udostępnianie; od wersji 1.3.0 Terento zapyta jeszcze raz, jeśli w jednej z tych wersji odmówiono. Wybór można zmienić w dowolnym momencie w **Terento → Diagnostics**. W tej wersji podstawą jest zgoda, zgodnie z art. 6 ust. 1 lit. a RODO; jej wycofanie zatrzymuje przyszłe wysyłanie i nie wpływa na dane już wysłane. Raporty z tej wersji mają w wersji aplikacji oznaczenie App Store.

## Instalator webowy

Instalator webowy pozwala instalować mapy na zegarku z Google Chrome, Microsoft Edge, Opery lub Brave na komputerze, bez aplikacji. Przeglądarka odczytuje z zegarka na Twoim komputerze to, czego potrzebuje, np. model, wolne miejsce i mapy.

Gdy wybierzesz mapę, serwer Terento pobiera ją od pierwotnego dostawcy i przekazuje do Twojej przeglądarki. Kopia powstaje tylko dla Twojego żądania, nie jest udostępniana innym i jest usuwana, gdy przeglądarka ją otrzyma, albo po dwóch godzinach, jeśli nie zostanie odebrana. Dostawca widzi serwer Terento, nie Ciebie. Dla każdej kopii serwer zapisuje informację o mapie (dostawca, mapa, region i wydanie), jej rozmiarze, tym, ile dotarło do przeglądarki, czasach, wyniku i wersji instalatora webowego, bez danych o Tobie, Twojej przeglądarce czy zegarku. Te zapisy są przechowywane przez 24 miesiące.

Strona wysyła do Terento krótkie informacje o każdym kroku, które nie pozwalają Cię zidentyfikować: czy tej przeglądarki można użyć, czy zegarek się połączył i jak zakończyła się każda instalacja, aktualizacja lub usunięcie mapy. Zawierają one:

- model zegarka, wersję jego oprogramowania i kod modelu USB (taki sam dla każdego zegarka tego modelu)
- system operacyjny i przeglądarkę z ich główną wersją
- wersję instalatora webowego, taką samą dla wszystkich użytkowników
- dostawcę, mapę, przedział rozmiaru oraz to, czy była to nowa instalacja, czy aktualizacja
- krok, który się nie powiódł, stały kod przyczyny, standardowe kody błędów przeglądarki, naszego serwera lub zegarka oraz czas zapisu i sprawdzania
- losowy kod tworzony przy każdym otwarciu strony, aby połączyć kroki jednej wizyty

Nigdy nie zawierają numeru seryjnego ani Unit ID zegarka, Twojego adresu IP, nazw plików, listy map na zegarku ani tekstu błędów. Adres IP jest używany w pamięci serwera, aby ograniczyć liczbę żądań z jednego komputera; nie jest zapisywany w bazie danych i jest okresowo usuwany, także przy ponownym uruchomieniu serwera. Informacje te pokazują nam, które zegarki, systemy i przeglądarki działają, i pomagają naprawiać błędy. Udane i nieudane instalacje oraz aktualizacje map są też liczone w statystykach instalacji Terento, razem z tymi wykonanymi w aplikacji; strona [Kompatybilność](https://terento.app/pl/compatibility/) pokazuje, ile udanych instalacji wykonano aplikacją, a ile instalatorem webowym. Podstawą jest uzasadniony interes zgodnie z art. 6 ust. 1 lit. f RODO. Na stronie nie ma przełącznika; skontaktuj się, aby zgłosić sprzeciw. Pojedyncze informacje są prywatne i przechowywane przez 24 miesiące.

Część danych zostaje w Twojej przeglądarce, nie na naszym serwerze: które mapy instalator webowy zainstalował i na którym zegarku, aby później bezpiecznie je aktualizować lub usuwać, tymczasowa kopia mapy do czasu instalacji oraz wybrany język. Aby rozpoznać zegarek, zapisuje jednokierunkowy kod utworzony z danych zegarka i losowej wartości, z którego nie da się odtworzyć numeru seryjnego. Wyczyszczenie w przeglądarce danych witryny instalatora webowego usuwa to wszystko. Podobnie jak reszta witryny, strona instalatora webowego również ładuje statystyki witryny Umami, opisane poniżej.

## Połączenia witryny i aplikacji

Żądania do witryny, instalatora webowego, API, katalogu i aktualizacji mogą ujawniać adres IP i metadane dostawcom hostingu i zabezpieczeń. W aplikacji mapy są pobierane bezpośrednio z Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps lub T-MZ; do tych połączeń mają zastosowanie ich zasady prywatności. Kontrola aktualizacji przy uruchomieniu pobiera informacje o wydaniu, nie aplikację. Wersja z Mac App Store nie sprawdza aktualizacji; aktualizacje dostarcza Apple. Pobrania, aktualizacje i oceny w App Store przetwarza Apple zgodnie ze swoją [polityką prywatności](https://www.apple.com/legal/privacy/). Apple przekazuje Terento statystyki pobrań oraz, tylko jeśli zgodzisz się udostępniać dane analityczne twórcom aplikacji, raporty awarii i statystyki użycia.

**Obraz urządzenia.** Gdy urządzenie Garmin jest podłączone, aplikacja pokazuje obraz jego modelu. Aplikacja pobrana z terento.app pobiera ten obraz z serwera Terento albo z serwera obrazów Garmin (`res.garmin.com`); w przypadku niektórych modeli najpierw otwiera publiczną stronę produktu danego modelu w `garmin.com`, aby znaleźć obraz. Garmin otrzymuje wtedy Twój adres IP i standardowe dane żądania, w tym nazwę i wersję aplikacji, a z żądanego adresu wynika, którego modelu dotyczy obraz. Serwery Garmin mogą ustawiać pliki cookie; pozostają one w pamięci samej aplikacji i są wysyłane tylko do Garmin. Żądanie nie zawiera numeru seryjnego, Unit ID ani danych konta lub map. Obraz jest przechowywany na Twoim Macu. Do tych połączeń ma zastosowanie [polityka prywatności Garmin](https://www.garmin.com/en-US/privacy/global/). Wersje z Mac App Store do 1.2.1 włącznie nie wysyłają żądań do Garmin i pokazują własny obraz Terento; nowsze wersje pobierają obraz tak samo jak aplikacja pobrana z terento.app.

Połączenia dostarczają treści i żądane funkcje oraz chronią przed nadużyciami. Przetwarzanie dla bezpieczeństwa opiera się na uzasadnionym interesie zgodnie z art. 6 ust. 1 lit. f RODO.

## Pomoc i publiczne zgłoszenia

Gdy piszesz do nas, otrzymujemy adres, wiadomość i załączniki, aby odpowiedzieć i zbadać problem. Nie wysyłaj map, danych logowania ani prywatnych identyfikatorów urządzeń. Obsługa opiera się na uzasadnionym interesie w odpowiadaniu na prośby i utrzymaniu aplikacji.

Zgłoszenie GitHub jest oddzielne od automatycznej diagnostyki: sprawdzasz i wysyłasz je samodzielnie, a treść i nazwa konta mogą być publiczne. Obowiązuje [polityka GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Dobrowolne wsparcie odbywa się przez [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), przetwarzające dane płatnicze na własnych zasadach.

## Raporty pomocy

Gdy aplikacja oferuje wysłanie raportu pomocy do Terento, raport jest wysyłany tylko wtedy, gdy zdecydujesz się go wysłać po zapoznaniu się z jego treścią. Zawiera oczyszczone informacje o problemie używane także w raportach GitHub: wersje aplikacji i macOS, model i wariant zegarka, etap, który się nie powiódł, kategorię i komunikat błędu, dostawcę i region mapy oraz czasy, a także opcjonalny opis. Nie zawiera numerów seryjnych, Unit IDs, danych kont, lokalnych ścieżek, surowych logów ani map; konto GitHub nie jest potrzebne. Nie podawaj w opisie danych osobowych. Od wersji 1.3.0 wersja z Mac App Store proponuje to po nieudanej instalacji, dopóki nie udostępniasz wyników instalacji.

Raporty pomocy służą wyłącznie do diagnozy zgłoszonego problemu, nie są używane w statystykach i są przechowywane przez 12 miesięcy. Dostęp ma administracja projektu, która widzi raport razem z diagnostyką tej samej instalacji lub aktualizacji, aby zbadać problem. Adres IP jest używany w pamięci serwera, aby ograniczyć ponowne wysyłanie; nie jest zapisywany z raportem ani w bazie danych i jest okresowo usuwany, także przy ponownym uruchomieniu serwera. Podstawą jest uzasadniony interes w odpowiedzi na zgłoszenie i utrzymaniu aplikacji, zgodnie z art. 6 ust. 1 lit. f RODO.

## Statystyki i pamięć przeglądarki

Umami jest ładowane dla wszystkich odwiedzających, aby mierzyć odsłony, kliknięcia, porównania stylów map, pobrania i kroki instalatora webowego (sprawdzenie przeglądarki, podłączenie zegarka, wynik instalacji), bez danych o Twoim zegarku ani mapach na nim. Mierzy też szybkość ładowania stron i rejestruje błędy skryptów strony; nazwy lokalnych folderów, adresy e-mail, numery seryjne i inne identyfikatory są usuwane ze szczegółów błędu przed wysłaniem. Nie używa śledzących plików cookie. Może przetwarzać adresy stron i odsyłaczy, przeglądarkę, system, urządzenie i przybliżoną lokalizację. Wartości UTM w linkach opisują źródła kampanii. Terento przekazuje je w adresach URL bez zapisywania kampanii w przeglądarce. Statystyki służą ulepszaniu witryny i pomiarowi kampanii na podstawie uzasadnionego interesu, art. 6 ust. 1 lit. f RODO. Nie ma banera zgody ani przełącznika analityki w witrynie; skontaktuj się, aby zgłosić sprzeciw. Statystyki są oddzielne od ustawień diagnostyki aplikacji.

Wybrany język jest zapisywany jako `terento-language` w pamięci lokalnej. Ta żądana preferencja jest oddzielna od analityki. Cloudflare może używać plików cookie bezpieczeństwa zależnie od ustawień ochrony.

## Odbiorcy i przechowywanie

Witryna, instalator webowy, API i baza danych korzystają z Hostinger; Cloudflare dostarcza i chroni ruch. Umami działa pod `stats.enduristas.lt`. Informacje dostawców znajdziesz w [Cloudflare](https://www.cloudflare.com/privacypolicy/) i [Hostinger](https://www.hostinger.com/legal/privacy-policy). Konfiguracje mogą obejmować przetwarzanie poza EOG; zapytaj nas o stosowane rozwiązania.

Polityka przechowywania wysłanej diagnostyki i informacji z instalatora webowego wynosi 24 miesiące. Dostęp ma administracja projektu. Zaszyfrowane kopie zapasowe bazy danych API i konfiguracji serwera są przechowywane do 14 dni na osobnym sprzęcie kontrolowanym przez projekt. Korespondencja pomocy jest przechowywana tak długo, jak wymaga obsługa zgłoszenia, powiązanych sporów lub obowiązków prawnych. Zapytaj o inne okresy właściwe dla usług lub konkretny raport.

## Twoje wybory i prawa

Możesz żądać dostępu, sprostowania, usunięcia lub ograniczenia oraz sprzeciwić się przetwarzaniu opartemu na uzasadnionym interesie. Przenoszenie danych przysługuje po spełnieniu warunków prawnych.

Napisz do [privacy@terento.app](mailto:privacy@terento.app). Zwykle odpowiadamy w ciągu miesiąca i wyjaśniamy zgodne z prawem przedłużenie. Raporty nie są połączone z kontem lub bezpośrednim identyfikatorem urządzenia, więc możemy potrzebować informacji pozwalających odnaleźć Twój raport. Możesz złożyć skargę do [litewskiego organu VDAI](https://vdai.lrv.lt/) lub innego właściwego organu.

## Techniczne pola diagnostyczne

Zgodność może obejmować oczyszczoną nazwę modelu MTP, USB VID/PID, transport, kategorię źródła tożsamości (nigdy wartość identyfikatora), wydania map, czas, losowe identyfikatory, etap awarii, dozwolone kody błędów aplikacji/systemu, stan zapisu/czyszczenia i przybliżony postęp. Importy własne mają ogólne etykiety źródła. Żaden strumień nie wysyła manifestów, ID obiektów MTP, skrótów map ani nieprzefiltrowanych błędów.

Raporty mogą dodatkowo zawierać oryginalny opis modelu z XML (do 160 znaków) i kod produktu modelu (do 64 liter ASCII, cyfr lub łączników). Dane te określają model produktu, a nie pojedynczy zegarek. Pełne dokumenty XML, Unit ID i numery seryjne są wykluczone. Powiązania kodów modeli i poprawki administratora są przechowywane oddzielnie od oryginalnego raportu.

Aktualizacja: 27 grudnia 2026 r.

# Soukromí

Oznámení se vztahuje na web Terento, aplikaci macOS a webový instalátor. Nevyžadují účet. Mapy a záznamy zařízení zůstávají na vašem Macu nebo v prohlížeči; omezená diagnostika a statistiky popsané níže se sdílejí samostatně.

## Kontakt

Správce údajů: soukromá osoba. Přečtěte si [O Terento](https://terento.app/cs/about/) nebo napište na [privacy@terento.app](mailto:privacy@terento.app) ohledně svých údajů.

## Diagnostika aplikace

V aplikaci stažené z terento.app jsou dva proudy standardně zapnuté pro zlepšení spolehlivosti a kompatibility. Během instalace není volba sdílení. Každý proud vypnete v **Terento → Diagnostics** bez omezení aplikace. Zastaví se další sdílení a smaže jeho neodeslaná fronta. Odeslané zprávy nelze smazat v aplikaci; žádosti ohledně soukromí zašlete na kontakt výše.

- **Kompatibilita:** model a firmware hodinek, verze aplikace a macOS, poskytovatel/mapy, výsledek instalace a omezené technické údaje o chybách, a také krátké zprávy o průběhu připojení hodinek, kontroly modelu a načtení katalogu map a o tom, proč instalace nemohla začít, seskupené náhodným kódem vytvořeným při každém spuštění aplikace.
- **Kompatibilita, od verze 1.4.0:** také důvod, proč se hodinky nepřipojily nebo se nenačetl katalog map. Pokud jsou hodinky obsazené: které z těchto aplikací na Macu běží (Garmin Express nebo jeho služba na pozadí, OpenMTP, MacDroid, Android File Transfer, Image Capture) a zda macOS ukazuje, že hodinky drží jiný program; jiné aplikace se nehlásí. Pokud jsou hodinky připojené v režimu, který Terento nemůže použít: kód produktu USB, který označuje typ výrobku, nikoli vaše hodinky, a typ připojení USB. Pokud se katalog nenačetl: jeden důvod z pevného seznamu (katalog nedostupný nebo nekompatibilní, žádné připojení k internetu, vypršení časového limitu, chyba serveru, nečitelná odpověď).
- **Použití map:** poskytovatel, mapa/oblast, výsledek stažení či instalace, čas, build a náhodná ID operací/událostí. Vlastní importy `.img` jsou z tohoto proudu vyloučeny.

Zprávy neobsahují Garmin Unit IDs, hodnoty sériových čísel, účty, místní cesty, mapy ani surové protokoly. Jednotlivé zprávy jsou soukromé; zveřejňují se jen ověřené souhrnné výsledky kompatibility. Základem jsou oprávněné zájmy na spolehlivosti a pokrytí zařízení podle čl. 6 odst. 1 písm. f GDPR.

**Verze z Mac App Store.** Oba proudy jsou vypnuté, dokud se nerozhodnete sdílet. Po úspěšné instalaci nebo aktualizaci mapy se Terento zeptá, zda chcete sdílet výsledky instalace s Terento; nic není předvybráno. **Share** zapne oba proudy a sdílí i tuto instalaci nebo aktualizaci; **Don't share** ponechá oba vypnuté. Po **Not now** se nic nesdílí a Terento se zeptá ještě jednou po další úspěšné instalaci nebo aktualizaci, pak už ne. Verze do 1.2.2 včetně se ptají jen po instalaci, nabízejí jen **Share** a **Not now** a **Not now** zaznamenají jako nesdílení; od verze 1.3.0 se Terento zeptá ještě jednou, pokud jste v některé z těchto verzí odmítli. Volbu můžete kdykoli změnit v **Terento → Diagnostics**. U této verze je základem váš souhlas podle čl. 6 odst. 1 písm. a GDPR; jeho odvolání zastaví další sdílení a neovlivní to, co již bylo odesláno. Zprávy z této verze mají ve verzi aplikace označení App Store.

## Webový instalátor

Webový instalátor umožňuje instalovat mapy do hodinek z Google Chrome, Microsoft Edge, Opery nebo Brave na počítači, bez aplikace. Prohlížeč na vašem počítači přečte z hodinek, co potřebuje, například model, volné místo a mapy.

Když zvolíte mapu, server Terento ji stáhne od původního poskytovatele a předá ji vašemu prohlížeči. Kopie vzniká jen pro váš požadavek, nesdílí se a smaže se, jakmile ji prohlížeč má, nebo po dvou hodinách, pokud si ji nevyzvedne. Poskytovatel vidí server Terento, ne vás. Ke každé kopii server ukládá záznam o mapě (poskytovatel, mapa, oblast a vydání), její velikosti, kolik z ní dorazilo do prohlížeče, časech, výsledku a verzi webového instalátoru, bez údajů o vás, vašem prohlížeči nebo hodinkách. Tyto záznamy se uchovávají 24 měsíců.

Stránka posílá Terento o každém kroku krátké zprávy, které vás neidentifikují: zda lze tento prohlížeč použít, zda se hodinky připojily a jak skončila každá instalace, aktualizace nebo odebrání mapy. Obsahují:

- model hodinek, verzi jejich softwaru a kód modelu USB (stejný pro všechny hodinky daného modelu)
- operační systém a prohlížeč s jejich hlavní verzí
- verzi webového instalátoru, stejnou pro všechny uživatele
- poskytovatele, mapu, rozsah velikosti a zda šlo o novou instalaci, nebo aktualizaci
- krok, který selhal, pevný kód důvodu, standardní chybové kódy prohlížeče, našeho serveru nebo hodinek a dobu zápisu a kontroly
- náhodný kód vytvořený při každém otevření stránky, aby bylo možné spojit kroky jedné návštěvy

Nikdy neobsahují sériové číslo ani Unit ID hodinek, vaši IP adresu, názvy souborů, seznam map v hodinkách ani text chyb. IP adresa se používá v paměti serveru, aby se omezil počet požadavků z jednoho počítače; nezapisuje se do databáze a průběžně se maže, také při restartu serveru. Zprávy nám ukazují, které hodinky, systémy a prohlížeče fungují, a pomáhají opravovat chyby. Úspěšné i neúspěšné instalace a aktualizace map se také započítávají do statistik instalací Terento, spolu s těmi z aplikace; stránka [Kompatibilita](https://terento.app/cs/compatibility/) ukazuje, kolik úspěšných instalací proběhlo přes aplikaci a kolik přes webový instalátor. Základem jsou oprávněné zájmy podle čl. 6 odst. 1 písm. f GDPR. Stránka nemá přepínač; pro námitku nás kontaktujte. Jednotlivé zprávy jsou soukromé a uchovávají se 24 měsíců.

Některá data zůstávají ve vašem prohlížeči, ne na našem serveru: které mapy webový instalátor nainstaloval a do kterých hodinek, aby je později mohl bezpečně aktualizovat nebo odebrat, dočasná kopie mapy do dokončení instalace a zvolený jazyk. K rozpoznání hodinek ukládá jednosměrný kód vytvořený z údajů hodinek a náhodné hodnoty, ze kterého nelze zjistit sériové číslo. Vymazáním dat webu webového instalátoru v prohlížeči se to vše odstraní. Stejně jako zbytek webu načítá i stránka webového instalátoru statistiky webu Umami, popsané níže.

## Připojení webu a aplikace

Požadavky na web, webový instalátor, API, katalog a aktualizace mohou poskytovatelům hostingu a zabezpečení zpřístupnit IP adresu a metadata. V aplikaci se mapy stahují přímo od Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps či T-MZ; pro tato připojení platí jejich pravidla soukromí. Kontrola při spuštění načítá informace o vydání, nikoli aplikaci. Verze z Mac App Store nekontroluje aktualizace; aktualizace dodává Apple. Stahování, aktualizace a hodnocení v App Store zpracovává Apple podle svých [zásad ochrany soukromí](https://www.apple.com/legal/privacy/). Apple poskytuje Terento statistiky stahování a jen pokud jste souhlasili se sdílením analytických dat s vývojáři aplikací, také zprávy o pádech a statistiky používání.

**Obrázek zařízení.** Když je připojeno zařízení Garmin, aplikace zobrazí obrázek jeho modelu. Aplikace stažená z terento.app načítá tento obrázek ze serveru Terento nebo z obrázkového serveru Garmin (`res.garmin.com`); u některých modelů nejprve otevře veřejnou produktovou stránku modelu na `garmin.com`, aby obrázek našla. Garmin přitom získá vaši IP adresu a běžné údaje požadavku, včetně názvu a verze aplikace, a z požadované adresy je zřejmé, kterého modelu se obrázek týká. Servery Garmin mohou nastavit soubory cookie; zůstávají ve vlastním úložišti aplikace a odesílají se pouze společnosti Garmin. Požadavek neobsahuje sériové číslo, Unit ID ani údaje o účtu či mapách. Obrázek se ukládá ve vašem Macu. Pro tato připojení platí [zásady ochrany soukromí společnosti Garmin](https://www.garmin.com/en-US/privacy/global/). Verze z Mac App Store až do 1.2.1 včetně neposílají společnosti Garmin žádné požadavky a zobrazují vlastní obrázek Terento; novější verze načítají obrázek stejně jako aplikace stažená z terento.app.

Připojení poskytují obsah, požadované funkce a ochranu před zneužitím. Bezpečnostní zpracování se opírá o oprávněné zájmy podle čl. 6 odst. 1 písm. f GDPR.

## Pomoc a veřejná hlášení

Pokud nám napíšete, obdržíme adresu, zprávu a přílohy pro odpověď a prošetření problému. Neposílejte mapy, přihlašovací údaje ani soukromé identifikátory zařízení. Podpora se opírá o oprávněné zájmy na vyřizování požadavků a údržbě aplikace.

GitHub issue je oddělené od automatické diagnostiky: sami jej zkontrolujete a odešlete; obsah a jméno účtu mohou být veřejné. Platí [pravidla GitHubu](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Dobrovolné příspěvky probíhají přes [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), které zpracovává platební údaje podle vlastních podmínek.

## Zprávy podpoře

Pokud aplikace nabízí odeslání zprávy podpoře Terento, zpráva se odešle jen tehdy, když se tak rozhodnete po zobrazení jejího obsahu. Obsahuje očištěné údaje o problému, které se používají i pro hlášení na GitHubu: verze aplikace a macOS, model a variantu hodinek, neúspěšný krok, kategorii a zprávu chyby, poskytovatele a oblast mapy a časové údaje, spolu s volitelným popisem. Neobsahuje sériová čísla, Unit IDs, účty, místní cesty, surové protokoly ani mapy; účet na GitHubu není potřeba. Do popisu neuvádějte osobní údaje. Od verze 1.3.0 to verze z Mac App Store nabízí po neúspěšné instalaci, dokud nesdílíte výsledky instalace.

Zprávy podpoře slouží jen k diagnostice nahlášeného problému, nepoužívají se pro statistiky a uchovávají se 12 měsíců. Přístup má správa projektu, která vidí zprávu spolu s diagnostikou téže instalace nebo aktualizace, aby problém prošetřila. Vaše IP adresa se používá v paměti serveru k omezení opakovaného odesílání; neukládá se se zprávou ani do databáze a průběžně se maže, také při restartu serveru. Základem jsou oprávněné zájmy na vyřízení vašeho požadavku a údržbě aplikace podle čl. 6 odst. 1 písm. f GDPR.

## Statistiky a úložiště prohlížeče

Umami se načítá všem návštěvníkům pro měření zobrazení, kliknutí, porovnání stylů map, stažení a kroků webového instalátoru (kontrola prohlížeče, připojení hodinek, výsledek instalace), bez údajů o vašich hodinkách nebo mapách v nich. Měří také rychlost načítání stránek a zaznamenává chyby ve skriptech webu; názvy místních složek, e-mailové adresy, sériová čísla a další identifikátory se před odesláním z podrobností chyby odstraní. Nepoužívá sledovací cookies. Může zpracovávat URL stránky a odkazujícího webu, prohlížeč, systém, zařízení a přibližnou polohu. UTM v odkazech popisují zdroje kampaní. Terento je předává v URL bez ukládání kampaní do prohlížeče. Statistiky slouží zlepšování webu a měření kampaní na základě oprávněných zájmů, čl. 6 odst. 1 písm. f GDPR. Na webu není analytický souhlasový banner ani přepínač; pro námitku nás kontaktujte. Statistiky webu jsou oddělené od nastavení diagnostiky aplikace.

Vybraný jazyk se ukládá jako `terento-language` do místního úložiště. Tato vyžádaná preference je oddělena od analytiky. Cloudflare může podle nastavení ochrany používat bezpečnostní cookies.

## Příjemci a uchovávání

Web, webový instalátor, API a databáze využívají Hostinger; Cloudflare poskytuje a chrání provoz. Umami běží na `stats.enduristas.lt`. Podrobnosti poskytovatelů: [Cloudflare](https://www.cloudflare.com/privacypolicy/) a [Hostinger](https://www.hostinger.com/legal/privacy-policy). Konfigurace mohou zahrnovat zpracování mimo EHP; kontaktujte nás pro platná opatření.

Pravidlo uchovávání odeslané diagnostiky a zpráv webového instalátoru je 24 měsíců. Přístup má správa projektu. Šifrované zálohy databáze API a konfigurace serveru se uchovávají až 14 dní na samostatném zařízení pod kontrolou projektu. Korespondence podpory se uchovává po dobu potřebnou k vyřízení žádosti, souvisejících sporů nebo právních povinností. Zeptejte se na další lhůty konkrétních služeb nebo zprávu.

## Vaše volby a práva

Můžete žádat přístup, opravu, výmaz či omezení a vznést námitku proti zpracování založenému na oprávněných zájmech. Přenositelnost platí při splnění zákonných podmínek.

Kontaktujte [privacy@terento.app](mailto:privacy@terento.app). Běžně odpovíme do měsíce a případné zákonné prodloužení vysvětlíme. Zprávy nejsou spojeny s účtem ani přímým identifikátorem zařízení; k nalezení vaší zprávy můžeme potřebovat další údaje. Stížnost můžete podat u [litevského úřadu VDAI](https://vdai.lrv.lt/) nebo jiného příslušného dozorového úřadu.

## Technická diagnostická pole

Kompatibilita může zahrnovat očištěný název modelu MTP, USB VID/PID, transport, kategorii zdroje identity (nikdy hodnotu identifikátoru), vydání map, čas, náhodná ID, fázi selhání, povolené chybové kódy, stav zápisu/úklidu a hrubý průběh. Vlastní importy používají obecná označení zdroje. Žádný proud neposílá manifesty, ID objektů MTP, hashe map ani nefiltrované chyby.

Zprávy mohou navíc obsahovat původní popis modelu z XML (nejvýše 160 znaků) a produktový kód modelu (nejvýše 64 písmen ASCII, číslic nebo spojovníků). Tyto údaje označují model výrobku, nikoli jednotlivé hodinky. Celé dokumenty XML, Unit ID a sériová čísla jsou vyloučeny. Přiřazení kódů modelů a opravy správce se ukládají odděleně od původní zprávy.

Aktualizováno: 27. prosince 2026.

# Privacy

Questa informativa riguarda il sito Terento, l’app macOS e l’installer web. Non serve un account. Mappe e dati del dispositivo restano sul Mac o nel browser; la diagnostica e le statistiche limitate descritte sotto vengono condivise separatamente.

## Contatti

Titolare del trattamento: privato. Leggi [Informazioni su Terento](https://terento.app/it/about/) o scrivi a [privacy@terento.app](mailto:privacy@terento.app) per i tuoi dati.

## Diagnostica dell’app

Nell’app scaricata da terento.app due flussi sono attivi per impostazione predefinita per migliorare affidabilità e compatibilità. Durante l’installazione non c’è una scelta di condivisione. Disattiva ciascun flusso in **Terento → Diagnostics** senza limitare l’app. Questo interrompe gli invii futuri e cancella la relativa coda non inviata. I rapporti inviati non si eliminano dall’app; usa il contatto sopra per le richieste sui dati.

- **Compatibilità:** modello e firmware dell’orologio, versioni app/macOS, fornitore/mappe scelti, esito e informazioni tecniche limitate sugli errori, oltre a brevi note sull’esito di connessione dell’orologio, verifica del modello e caricamento del catalogo e sul motivo per cui un’installazione non è potuta partire, raggruppate da un codice casuale creato a ogni avvio dell’app.
- **Compatibilità, dalla versione 1.4.0:** anche il motivo per cui l’orologio non si è connesso o il catalogo delle mappe non si è caricato. Se l’orologio è occupato: quali di queste app sono in esecuzione sul Mac (Garmin Express o il suo servizio in background, OpenMTP, MacDroid, Android File Transfer, Image Capture) e se macOS indica che un programma sta occupando l’orologio; nessun’altra app viene segnalata. Se l’orologio è connesso in una modalità che Terento non può usare: il codice prodotto USB, che indica un tipo di prodotto e non il tuo orologio, e il tipo di connessione USB. Se il catalogo non si è caricato: un motivo da un elenco fisso (catalogo non disponibile o incompatibile, nessuna connessione a internet, tempo scaduto, errore del server, risposta illeggibile).
- **Uso delle mappe:** fornitore, mappa/regione, esito del download o installazione, ora, build e ID casuali di operazioni/eventi. Le importazioni `.img` personali sono escluse.

I rapporti escludono Garmin Unit IDs, valori dei numeri di serie, account, percorsi locali, mappe e log grezzi. I rapporti individuali sono privati; vengono pubblicati solo risultati aggregati di compatibilità verificati. La base è il legittimo interesse a migliorare affidabilità e copertura dei dispositivi, ai sensi dell’art. 6(1)(f) GDPR.

**Versione Mac App Store.** Entrambi i flussi sono disattivati finché non scegli di condividere. Dopo un’installazione o un aggiornamento di mappa riuscito, Terento chiede se condividere i risultati dell’installazione con Terento; nulla è preselezionato. **Share** attiva entrambi i flussi e condivide anche quell’installazione o quell’aggiornamento; **Don't share** li lascia disattivati. Dopo **Not now** non viene condiviso nulla e Terento lo chiede ancora una volta dopo la successiva installazione o aggiornamento riuscito, poi non più. Le versioni fino alla 1.2.2 inclusa lo chiedono solo dopo un’installazione, offrono solo **Share** e **Not now** e registrano **Not now** come rifiuto di condividere; dalla 1.3.0 Terento lo chiede ancora una volta se hai rifiutato in una di queste versioni. Puoi cambiare la scelta in qualsiasi momento in **Terento → Diagnostics**. Per questa versione la base è il tuo consenso, ai sensi dell’art. 6(1)(a) GDPR; revocarlo interrompe gli invii futuri e non incide su quanto già inviato. I suoi rapporti riportano un’indicazione App Store nella versione dell’app.

## Installer web

L’installer web ti permette di installare mappe sull’orologio da Google Chrome, Microsoft Edge, Opera o Brave su un computer, senza l’app. Il browser legge dall’orologio, sul tuo computer, ciò che gli serve, come modello, spazio libero e mappe.

Quando scegli una mappa, il server di Terento la scarica dal fornitore originale e la passa al tuo browser. La copia è creata solo per la tua richiesta, non viene condivisa ed è eliminata appena il browser l’ha ricevuta, o dopo due ore se non viene ritirata. Il fornitore vede il server di Terento, non te. Per ogni copia il server conserva un registro della mappa (fornitore, mappa, regione e versione), della sua dimensione, di quanto è arrivato al browser, degli orari, dell’esito e della versione dell’installer web, senza nulla su di te, sul browser o sull’orologio. Questi registri sono conservati per 24 mesi.

La pagina invia a Terento, per ogni passaggio, brevi note che non ti identificano: se questo browser può essere usato, se l’orologio si è collegato e come si è conclusa ogni installazione, aggiornamento o rimozione di mappa. Contengono:

- modello dell’orologio, versione del software e codice modello USB (uguale per tutti gli orologi di quel modello)
- sistema operativo e browser, con la loro versione principale
- la versione dell’installer web, uguale per tutti gli utenti
- fornitore, mappa, fascia di dimensione e se si trattava di una nuova installazione o di un aggiornamento
- il passaggio non riuscito, un codice di motivo fisso, codici di errore standard del browser, del nostro server o dell’orologio e la durata di scrittura e verifica
- un codice casuale creato a ogni apertura della pagina, per raggruppare i passaggi di una visita

Non contengono mai numero di serie o Unit ID dell’orologio, il tuo indirizzo IP, nomi di file, l’elenco delle mappe sull’orologio o testi di errore. L’indirizzo IP è usato nella memoria del server per limitare quante richieste può fare un computer; non viene scritto nel database e viene cancellato periodicamente e al riavvio del server. Le note ci mostrano quali orologi, sistemi e browser funzionano e ci aiutano a correggere gli errori. Le installazioni e gli aggiornamenti di mappe, riusciti o non riusciti, vengono conteggiati anche nelle statistiche di installazione di Terento, insieme a quelli fatti con l’app; la pagina [Compatibilità](https://terento.app/it/compatibility/) mostra quante installazioni riuscite sono state fatte con l’app e quante con l’installer web. La base è il legittimo interesse ai sensi dell’art. 6(1)(f) GDPR. La pagina non ha un interruttore; contattaci per opporti. Le singole note sono private e conservate per 24 mesi.

Alcuni dati restano nel tuo browser, non sul nostro server: quali mappe l’installer web ha installato e su quale orologio, per poterle aggiornare o rimuovere in sicurezza in seguito, una copia temporanea di una mappa fino all’installazione e la lingua scelta. Per riconoscere l’orologio salva un codice a senso unico ricavato dai dati dell’orologio e da un valore casuale, da cui non si può risalire al numero di serie. Cancellare nel browser i dati del sito dell’installer web rimuove tutto questo. Come il resto del sito, anche la pagina dell’installer web carica le statistiche del sito Umami, descritte più sotto.

## Connessioni del sito e dell’app

Le richieste al sito, all’installer web, API, catalogo e aggiornamenti possono comunicare IP e metadati ai fornitori di hosting e sicurezza. Nell’app le mappe si scaricano direttamente da Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps o T-MZ; a queste connessioni si applicano le loro regole privacy. Il controllo all’avvio recupera informazioni sulla versione, non l’app. La versione Mac App Store non controlla gli aggiornamenti; li fornisce Apple. Download, aggiornamenti e valutazioni nell’App Store sono gestiti da Apple secondo la sua [informativa sulla privacy](https://www.apple.com/legal/privacy/). Apple fornisce a Terento statistiche sui download e, solo se hai accettato di condividere i dati di analisi con gli sviluppatori, rapporti sugli arresti anomali e statistiche di utilizzo.

**Immagine del dispositivo.** Quando è collegato un dispositivo Garmin, l’app mostra un’immagine del suo modello. L’app scaricata da terento.app carica questa immagine dal server di Terento o dal server di immagini di Garmin (`res.garmin.com`); per alcuni modelli apre prima la pagina prodotto pubblica del modello su `garmin.com` per trovare l’immagine. Garmin riceve così il tuo indirizzo IP e i normali dati della richiesta, tra cui nome e versione dell’app; l’indirizzo richiesto indica a quale modello si riferisce l’immagine. I server di Garmin possono impostare cookie; restano nell’archivio dell’app e vengono inviati solo a Garmin. La richiesta non contiene numero di serie, Unit ID né dati di account o mappe. L’immagine viene conservata sul tuo Mac. A queste connessioni si applica l’ [informativa sulla privacy di Garmin](https://www.garmin.com/en-US/privacy/global/). Le versioni Mac App Store fino alla 1.2.1 inclusa non inviano richieste a Garmin e mostrano un’immagine propria di Terento; le versioni più recenti caricano l’immagine come l’app scaricata da terento.app.

Le connessioni forniscono contenuti e funzioni richieste e proteggono dagli abusi. Il trattamento per sicurezza si basa sul legittimo interesse ai sensi dell’art. 6(1)(f) GDPR.

## Assistenza e segnalazioni pubbliche

Se ci scrivi, riceviamo indirizzo, messaggio e allegati per rispondere e analizzare il problema. Non inviare mappe, credenziali o identificativi privati del dispositivo. L’assistenza si basa sul legittimo interesse a rispondere alle richieste e mantenere l’app.

Una issue GitHub è distinta dalla diagnostica automatica: la controlli e invii tu; contenuti e nome account possono essere pubblici. Si applica l’ [informativa GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Le donazioni facoltative avvengono tramite [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), che tratta i dati di pagamento secondo le proprie condizioni.

## Rapporti di assistenza

Quando l’app offre di inviare un rapporto di assistenza a Terento, il rapporto viene inviato solo se scegli di inviarlo, dopo averne visto il contenuto. Contiene i dettagli ripuliti usati anche per le segnalazioni GitHub: versioni dell’app e di macOS, modello e variante dell’orologio, passaggio non riuscito, categoria e messaggio di errore, provider e regione della mappa e tempi, oltre all’eventuale descrizione che aggiungi. Esclude numeri di serie, Unit IDs, account, percorsi locali, log grezzi e mappe; non serve un account GitHub. Non inserire dati personali nella descrizione. Dalla versione 1.3.0 la versione Mac App Store lo propone dopo un’installazione non riuscita, finché non condividi i risultati dell’installazione.

I rapporti di assistenza servono solo a diagnosticare il problema segnalato, non sono usati per statistiche e sono conservati per 12 mesi. L’accesso è riservato all’amministrazione del progetto, che vede un rapporto insieme alla diagnostica della stessa installazione o aggiornamento per indagare il problema. Il tuo indirizzo IP è usato nella memoria del server per limitare invii ripetuti; non viene salvato con il rapporto né nel database e viene cancellato periodicamente e al riavvio del server. La base è il legittimo interesse a rispondere alla tua richiesta e mantenere l’app, ai sensi dell’art. 6(1)(f) GDPR.

## Statistiche e memoria del browser

Umami viene caricato per tutti i visitatori per misurare visualizzazioni, clic, confronti tra stili di mappa, download e i passaggi dell’installer web (controllo del browser, orologio collegato, esito dell’installazione), senza dati sul tuo orologio o sulle sue mappe. Misura anche la velocità di caricamento delle pagine e registra gli errori negli script del sito; nomi di cartelle locali, indirizzi e-mail, numeri di serie e altri identificativi vengono rimossi dai dettagli dell’errore prima dell’invio. Non usa cookie di tracciamento. Può trattare URL di pagina/provenienza, browser, sistema, dispositivo e posizione approssimativa. I valori UTM nei link descrivono le fonti delle campagne. Terento li trasmette tramite URL senza salvare campagne nel browser. Le statistiche servono a migliorare il sito e misurare le campagne sulla base del legittimo interesse, art. 6(1)(f) GDPR. Non ci sono banner di consenso analitico o interruttori sul sito; contattaci per opporti. Le statistiche sono separate dalle impostazioni diagnostiche dell’app.

La lingua scelta viene memorizzata come `terento-language` nella memoria locale. Questa preferenza richiesta è separata dall’analisi. Cloudflare può usare cookie di sicurezza secondo le impostazioni di protezione.

## Destinatari e conservazione

Sito, installer web, API e database usano Hostinger; Cloudflare distribuisce e protegge il traffico. Umami opera su `stats.enduristas.lt`. Consulta [Cloudflare](https://www.cloudflare.com/privacypolicy/) e [Hostinger](https://www.hostinger.com/legal/privacy-policy) per i loro trattamenti. Le configurazioni possono comportare trattamenti fuori dallo SEE; contattaci per le disposizioni applicabili.

La politica di conservazione della diagnostica inviata e delle note dell’installer web è di 24 mesi. L’accesso è riservato all’amministrazione del progetto. I backup cifrati del database dell’API e della configurazione del server sono conservati fino a 14 giorni su un dispositivo separato controllato dal progetto. La corrispondenza di assistenza è conservata finché necessaria per la richiesta, controversie collegate o obblighi legali. Chiedici altri periodi specifici dei servizi o informazioni su un rapporto.

## Scelte e diritti

Puoi richiedere accesso, rettifica, cancellazione o limitazione e opporti ai trattamenti basati sul legittimo interesse. La portabilità si applica quando ricorrono i requisiti legali.

Scrivi a [privacy@terento.app](mailto:privacy@terento.app). Normalmente rispondiamo entro un mese e spieghiamo eventuali proroghe previste dalla legge. I rapporti non sono associati a un account o identificatore diretto del dispositivo; potrebbero servire informazioni per individuare il tuo. Puoi presentare reclamo all’ [autorità lituana VDAI](https://vdai.lrv.lt/) o a un’altra autorità competente.

## Campi tecnici della diagnostica

La compatibilità può includere un nome modello MTP ripulito, USB VID/PID, trasporto, categoria dell’origine dell’identità (mai il valore), versioni mappe, orari, ID casuali, fase dell’errore, codici autorizzati app/nativi, stato scrittura/pulizia e avanzamento approssimativo. Gli import personali usano categorie generiche. Nessun flusso invia manifesti, ID oggetti MTP, hash delle mappe o errori non filtrati.

I rapporti possono includere anche la descrizione originale del modello XML (fino a 160 caratteri) e il codice prodotto del modello (fino a 64 lettere ASCII, cifre o trattini). Questi dati identificano un modello, non un singolo orologio. Sono esclusi documenti XML completi, Unit ID e numeri di serie. Le associazioni dei codici e le correzioni amministrative sono conservate separatamente dal rapporto originale.

Aggiornamento: 27 dicembre 2026.
