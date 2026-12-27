#!/usr/bin/env python3
"""Build the six static Terento map style comparison pages.

English is the meaning source. Areas come from the canonical preview area
contract, and the style descriptions are the home page provider-card copy
(`scripts/normalize-home-ia.py`), so the two pages cannot contradict each
other. Header, footer and page metadata are filled in afterwards by
`normalize-public-shell.py` and `normalize-site-metadata.py`.
"""

from __future__ import annotations

import html
import json
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLUG = "map-styles/"
AREAS = json.loads((ROOT / "contracts/map-preview-areas.json").read_text(encoding="utf-8"))
HOME = runpy.run_path(str(ROOT / "scripts/normalize-home-ia.py"))
SHELL = runpy.run_path(str(ROOT / "scripts/normalize-public-shell.py"))
SCHEMA = runpy.run_path(str(ROOT / "scripts/page_schema.py"))
COMPONENTS = runpy.run_path(str(ROOT / "scripts/site_components.py"))
PROVIDER_COPY = HOME["PROVIDER_CARD_COPY"]
# Crawlable per-map guide below the viewer (v2, 2026-11-05). Facts come from the
# live catalog (coverage, contour packages, release dates) and provider notes;
# summaries stay the home provider-card copy so the two pages cannot disagree.
GUIDE_COPY = json.loads((ROOT / "scripts/templates/map-styles-copy.json").read_text(encoding="utf-8"))
# (section id, home provider-card key, /assets/home/maps-<thumb>.webp)
GUIDE_MAPS = (
    ("opentopomap", "opentopomap", "opentopomap"),
    ("freizeitkarte", "freizeitkarte", "freizeitkarte"),
    ("maprando", "maprando", "maprando"),
    ("bbbike", "bbbike-all", "bbbike-ontrail"),
    ("osmapa", "osmapa", "osmapa-podstawowa"),
    ("openfietsmap", "openfietsmap", "openfietsmap"),
    ("luckymaps", "luckymaps", "luckymaps"),
    ("tmz", "tmz", "tmz"),
)
LEAFLET_VERSION = "1.9.4"
SCRIPT_VERSION = "20261227-map-styles-v20"
MANIFEST_URL = "https://api.terento.app/maps/previews/manifest.json"
# Each language opens on the first place of the area list (most opened first) in
# its own country; English opens on the first place. That place also leads the
# list on the page. Both compared styles have previews in all of these places
# (OSMapaPL waits for the manifest, so never a default).
LOCALE_COUNTRIES = {"de": "DE", "fr": "FR", "pl": "PL", "cs": "CZ", "it": "IT"}
DEFAULT_STYLES = {"a": "opentopomap", "b": "freizeitkarte"}
# BBBike stopped publishing its classic "bbbike" Garmin style for regular
# regions in October 2026, so its Ontrail and OpenTopoMap styles are compared.
STYLE_IDS = ("freizeitkarte", "opentopomap", "maprando", "bbbike-ontrail", "bbbike-opentopo")
# Optional styles appear only while the preview manifest lists them, which the
# API does once their provider is offered and its previews are switched on.
OPTIONAL_STYLES = {
    "osmapa": {
        "osmapa-podstawowa": ("OSMapaPL Podstawowa", {
            "en": "Labels without Polish letters.",
            "de": "Beschriftungen ohne polnische Sonderzeichen.",
            "fr": "Libellés sans lettres polonaises.",
            "pl": "Opisy bez polskich znaków.",
            "cs": "Popisky bez polských znaků.",
            "it": "Etichette senza lettere polacche.",
        }),
        "osmapa-ogonki": ("OSMapaPL Ogonki", {
            "en": "Labels with Polish letters.",
            "de": "Beschriftungen mit polnischen Sonderzeichen.",
            "fr": "Libellés avec les lettres polonaises.",
            "pl": "Opisy z polskimi znakami.",
            "cs": "Popisky s polskými znaky.",
            "it": "Etichette con le lettere polacche.",
        }),
        "osmapa-light": ("OSMapaPL Light", {
            "en": "A lighter map that uses less storage.",
            "de": "Eine leichtere Karte, die weniger Speicher braucht.",
            "fr": "Une carte plus légère qui prend moins de place.",
            "pl": "Lżejsza mapa, która zajmuje mniej miejsca.",
            "cs": "Lehčí mapa, která zabere méně místa.",
            "it": "Una mappa più leggera che occupa meno spazio.",
        }),
    },
    # Catalog-v6 to v8 providers; each stays out of the viewer until the manifest lists its style.
    "openfietsmap": {
        "openfietsmap": ("OpenFietsMap", {
            "en": "A cycling map with routes and node networks.",
            "de": "Eine Radkarte mit Radrouten und Knotenpunktnetzen.",
            "fr": "Une carte vélo avec itinéraires et réseaux de points-nœuds.",
            "pl": "Mapa rowerowa z trasami i sieciami węzłów.",
            "cs": "Cyklomapa s trasami a uzlovými sítěmi.",
            "it": "Una mappa per la bici con percorsi e reti a nodi.",
        }),
    },
    "luckymaps": {
        "luckymaps": ("Lucky Maps", {
            "en": "A hiking and cycling map with trails marked in red.",
            "de": "Eine Wander- und Radkarte mit rot markierten Wegen.",
            "fr": "Une carte de randonnée et de vélo aux sentiers marqués en rouge.",
            "pl": "Mapa piesza i rowerowa ze szlakami zaznaczonymi na czerwono.",
            "cs": "Turistická a cyklistická mapa s červeně vyznačenými stezkami.",
            "it": "Una mappa per escursioni e bici con i sentieri segnati in rosso.",
        }),
    },
    "tmz": {
        "tmz": ("T-MZ", {
            "en": "A map of Japan with names in English or romaji.",
            "de": "Eine Karte von Japan mit Namen auf Englisch oder in Rōmaji.",
            "fr": "Une carte du Japon avec les noms en anglais ou en romaji.",
            "pl": "Mapa Japonii z nazwami po angielsku lub w romaji.",
            "cs": "Mapa Japonska s názvy v angličtině nebo romaji.",
            "it": "Una mappa del Giappone con i nomi in inglese o in romaji.",
        }),
    },
}

COPY: dict[str, dict[str, object]] = {
    "en": {
        "skip": "Skip to content",
        "region": "Map style comparison",
        "kind": {"place": "Place", "route": "Trail", "city": "City"},
        "tabs": {"all": "All", "routes": "Trails", "cities": "Cities", "country": "Countries"},
        "browse": "Browse places",
        "choose": "Choose a place",
        "search_label": "Search places",
        "search_placeholder": "Search a place or country",
        "change": "Change place",
        "close": "Close place list",
        "count": {"place": {"one": "{n} place", "other": "{n} places"}, "route": {"one": "{n} trail", "other": "{n} trails"}, "city": {"one": "{n} city", "other": "{n} cities"}, "style": {"one": "{n} style", "other": "{n} styles"}},
        "no_match": "No places match “{q}”. Try a country name, such as Italy or Nepal.",
        "view": "View",
        "modes": {"single": "One map", "split": "Side by side", "swipe": "Swipe"},
        "copy_link": "Copy link to this view",
        "copied": "Link copied",
        "copy_fallback": "Copy this link:",
        "style_group": "Map style",
        "left_style": "Left map style",
        "right_style": "Right map style",
        "swap": "Swap left and right styles",
        "not_covered": "{style} has no map for {place}",
        "not_covered_detail": "Pick another style to compare this place.",
        "pending": "The {style} preview for {place} is being prepared",
        "pending_detail": "Check back soon or pick another style.",
        "pending_short": "Preview coming soon",
        "not_covered_short": "No map here",
        "not_here": "not available here",
        "load_error": "Map previews could not be loaded. Check your connection and try again.",
        "retry": "Try again",
        "zoom_in": "Zoom in",
        "zoom_out": "Zoom out",
        "zoom": "Zoom",
        "divider": "Divider position",
        "map_label": "Map preview. Drag or use the arrow keys to move, plus and minus to zoom.",
        "showing": "Showing {style} for {place}",
        "about_note": "Previews are close, not exact: your watch draws the map itself, so colours and detail can differ with the watch model and its map settings.",
        "noscript": "Turn on JavaScript to compare the map styles on the map.",
        "continents": {"europe": "Europe", "north-america": "North America", "south-america": "South America", "africa": "Africa", "asia": "Asia", "oceania": "Oceania"},
        "tags": {"mountains": "Mountains", "glaciers": "Glaciers", "lakes": "Lakes", "coast": "Coast", "forest": "Forest", "volcano": "Volcano", "canyon": "Canyon", "dunes": "Dunes", "river": "River", "highlands": "Highlands", "island": "Island", "rocks": "Rock formations", "city": "City", "cycling": "Cycling", "parks": "Parks", "old-town": "Old town", "non-latin-labels": "Non-Latin labels", "long-distance-trail": "Long-distance trail", "pilgrim-route": "Pilgrim route"},
    },
    "de": {
        "skip": "Zum Inhalt springen",
        "region": "Vergleich der Kartenstile",
        "kind": {"place": "Ort", "route": "Weg", "city": "Stadt"},
        "tabs": {"all": "Alle", "routes": "Wege", "cities": "Städte", "country": "Länder"},
        "browse": "Orte durchsuchen",
        "choose": "Ort wählen",
        "search_label": "Orte suchen",
        "search_placeholder": "Ort oder Land suchen",
        "change": "Ort ändern",
        "close": "Ortsliste schließen",
        "count": {"place": {"one": "{n} Ort", "other": "{n} Orte"}, "route": {"one": "{n} Weg", "other": "{n} Wege"}, "city": {"one": "{n} Stadt", "other": "{n} Städte"}, "style": {"one": "{n} Stil", "other": "{n} Stile"}},
        "no_match": "Keine Orte passen zu „{q}“. Versuche einen Ländernamen wie Italien oder Nepal.",
        "view": "Ansicht",
        "modes": {"single": "Eine Karte", "split": "Nebeneinander", "swipe": "Schieberegler"},
        "copy_link": "Link zu dieser Ansicht kopieren",
        "copied": "Link kopiert",
        "copy_fallback": "Diesen Link kopieren:",
        "style_group": "Kartenstil",
        "left_style": "Kartenstil links",
        "right_style": "Kartenstil rechts",
        "swap": "Stile links und rechts tauschen",
        "not_covered": "{style} hat keine Karte für {place}",
        "not_covered_detail": "Wähle einen anderen Stil, um diesen Ort zu vergleichen.",
        "pending": "Die {style}-Vorschau für {place} wird vorbereitet",
        "pending_detail": "Schau bald wieder vorbei oder wähle einen anderen Stil.",
        "pending_short": "Vorschau folgt bald",
        "not_covered_short": "Hier keine Karte",
        "not_here": "hier nicht verfügbar",
        "load_error": "Die Kartenvorschauen konnten nicht geladen werden. Prüfe deine Verbindung und versuche es erneut.",
        "retry": "Erneut versuchen",
        "zoom_in": "Vergrößern",
        "zoom_out": "Verkleinern",
        "zoom": "Zoom",
        "divider": "Position der Trennlinie",
        "map_label": "Kartenvorschau. Ziehen oder Pfeiltasten zum Bewegen, Plus und Minus zum Zoomen.",
        "showing": "{style} für {place} wird angezeigt",
        "about_note": "Vorschauen sind nah dran, aber nicht exakt: Deine Uhr zeichnet die Karte selbst, daher können Farben und Details je nach Modell und Karteneinstellungen abweichen.",
        "noscript": "Aktiviere JavaScript, um die Kartenstile auf der Karte zu vergleichen.",
        "continents": {"europe": "Europa", "north-america": "Nordamerika", "south-america": "Südamerika", "africa": "Afrika", "asia": "Asien", "oceania": "Ozeanien"},
        "tags": {"mountains": "Berge", "glaciers": "Gletscher", "lakes": "Seen", "coast": "Küste", "forest": "Wald", "volcano": "Vulkan", "canyon": "Schlucht", "dunes": "Dünen", "river": "Fluss", "highlands": "Hochland", "island": "Insel", "rocks": "Felsformationen", "city": "Stadt", "cycling": "Radfahren", "parks": "Parks", "old-town": "Altstadt", "non-latin-labels": "Nicht-lateinische Beschriftung", "long-distance-trail": "Fernwanderweg", "pilgrim-route": "Pilgerweg"},
    },
    "fr": {
        "skip": "Aller au contenu",
        "region": "Comparaison des styles de carte",
        "kind": {"place": "Lieu", "route": "Sentier", "city": "Ville"},
        "tabs": {"all": "Tous", "routes": "Sentiers", "cities": "Villes", "country": "Pays"},
        "browse": "Parcourir les lieux",
        "choose": "Choisir un lieu",
        "search_label": "Rechercher des lieux",
        "search_placeholder": "Rechercher un lieu ou un pays",
        "change": "Changer de lieu",
        "close": "Fermer la liste des lieux",
        "count": {"place": {"one": "{n} lieu", "other": "{n} lieux"}, "route": {"one": "{n} sentier", "other": "{n} sentiers"}, "city": {"one": "{n} ville", "other": "{n} villes"}, "style": {"one": "{n} style", "other": "{n} styles"}},
        "no_match": "Aucun lieu ne correspond à « {q} ». Essayez un nom de pays, comme Italie ou Népal.",
        "view": "Affichage",
        "modes": {"single": "Une carte", "split": "Côte à côte", "swipe": "Curseur"},
        "copy_link": "Copier le lien de cette vue",
        "copied": "Lien copié",
        "copy_fallback": "Copiez ce lien :",
        "style_group": "Style de carte",
        "left_style": "Style de la carte de gauche",
        "right_style": "Style de la carte de droite",
        "swap": "Inverser les styles gauche et droite",
        "not_covered": "{style} n’a pas de carte pour {place}",
        "not_covered_detail": "Choisissez un autre style pour comparer ce lieu.",
        "pending": "L’aperçu {style} pour {place} est en préparation",
        "pending_detail": "Revenez bientôt ou choisissez un autre style.",
        "pending_short": "Aperçu bientôt disponible",
        "not_covered_short": "Pas de carte ici",
        "not_here": "non disponible ici",
        "load_error": "Les aperçus de carte n’ont pas pu être chargés. Vérifiez votre connexion et réessayez.",
        "retry": "Réessayer",
        "zoom_in": "Zoom avant",
        "zoom_out": "Zoom arrière",
        "zoom": "Zoom",
        "divider": "Position du séparateur",
        "map_label": "Aperçu de carte. Faites glisser ou utilisez les flèches pour vous déplacer, plus et moins pour zoomer.",
        "showing": "Affichage de {style} pour {place}",
        "about_note": "Les aperçus sont proches, mais pas exacts : votre montre dessine elle-même la carte, les couleurs et le niveau de détail peuvent donc varier selon le modèle et ses réglages de carte.",
        "noscript": "Activez JavaScript pour comparer les styles sur la carte.",
        "continents": {"europe": "Europe", "north-america": "Amérique du Nord", "south-america": "Amérique du Sud", "africa": "Afrique", "asia": "Asie", "oceania": "Océanie"},
        "tags": {"mountains": "Montagnes", "glaciers": "Glaciers", "lakes": "Lacs", "coast": "Côte", "forest": "Forêt", "volcano": "Volcan", "canyon": "Canyon", "dunes": "Dunes", "river": "Rivière", "highlands": "Hautes terres", "island": "Île", "rocks": "Formations rocheuses", "city": "Ville", "cycling": "Vélo", "parks": "Parcs", "old-town": "Vieille ville", "non-latin-labels": "Libellés non latins", "long-distance-trail": "Grande randonnée", "pilgrim-route": "Chemin de pèlerinage"},
    },
    "pl": {
        "skip": "Przejdź do treści",
        "region": "Porównanie stylów map",
        "kind": {"place": "Miejsce", "route": "Szlak", "city": "Miasto"},
        "tabs": {"all": "Wszystkie", "routes": "Szlaki", "cities": "Miasta", "country": "Kraje"},
        "browse": "Przeglądaj miejsca",
        "choose": "Wybierz miejsce",
        "search_label": "Szukaj miejsc",
        "search_placeholder": "Szukaj miejsca lub kraju",
        "change": "Zmień miejsce",
        "close": "Zamknij listę miejsc",
        "count": {"place": {"one": "{n} miejsce", "few": "{n} miejsca", "many": "{n} miejsc", "other": "{n} miejsca"}, "route": {"one": "{n} szlak", "few": "{n} szlaki", "many": "{n} szlaków", "other": "{n} szlaku"}, "city": {"one": "{n} miasto", "few": "{n} miasta", "many": "{n} miast", "other": "{n} miasta"}, "style": {"one": "{n} styl", "few": "{n} style", "many": "{n} stylów", "other": "{n} stylu"}},
        "no_match": "Brak miejsc pasujących do „{q}”. Spróbuj nazwy kraju, np. Włochy lub Nepal.",
        "view": "Widok",
        "modes": {"single": "Jedna mapa", "split": "Obok siebie", "swipe": "Suwak"},
        "copy_link": "Kopiuj link do tego widoku",
        "copied": "Link skopiowany",
        "copy_fallback": "Skopiuj ten link:",
        "style_group": "Styl mapy",
        "left_style": "Styl lewej mapy",
        "right_style": "Styl prawej mapy",
        "swap": "Zamień style lewej i prawej mapy",
        "not_covered": "{style} nie ma mapy dla miejsca {place}",
        "not_covered_detail": "Wybierz inny styl, aby porównać to miejsce.",
        "pending": "Podgląd {style} dla miejsca {place} jest w przygotowaniu",
        "pending_detail": "Zajrzyj wkrótce lub wybierz inny styl.",
        "pending_short": "Podgląd wkrótce",
        "not_covered_short": "Brak mapy w tym miejscu",
        "not_here": "niedostępne tutaj",
        "load_error": "Nie udało się wczytać podglądów map. Sprawdź połączenie i spróbuj ponownie.",
        "retry": "Spróbuj ponownie",
        "zoom_in": "Przybliż",
        "zoom_out": "Oddal",
        "zoom": "Powiększenie",
        "divider": "Położenie separatora",
        "map_label": "Podgląd mapy. Przeciągnij lub użyj strzałek, aby przesuwać, plus i minus, aby zmieniać powiększenie.",
        "showing": "Wyświetlono {style} dla miejsca {place}",
        "about_note": "Podglądy są zbliżone, ale nie dokładne: zegarek sam rysuje mapę, więc kolory i szczegóły mogą się różnić w zależności od modelu i ustawień mapy.",
        "noscript": "Włącz JavaScript, aby porównać style na mapie.",
        "continents": {"europe": "Europa", "north-america": "Ameryka Północna", "south-america": "Ameryka Południowa", "africa": "Afryka", "asia": "Azja", "oceania": "Oceania"},
        "tags": {"mountains": "Góry", "glaciers": "Lodowce", "lakes": "Jeziora", "coast": "Wybrzeże", "forest": "Las", "volcano": "Wulkan", "canyon": "Kanion", "dunes": "Wydmy", "river": "Rzeka", "highlands": "Wyżyny", "island": "Wyspa", "rocks": "Formacje skalne", "city": "Miasto", "cycling": "Rower", "parks": "Parki", "old-town": "Stare miasto", "non-latin-labels": "Opisy niełacińskie", "long-distance-trail": "Szlak długodystansowy", "pilgrim-route": "Szlak pielgrzymkowy"},
    },
    "cs": {
        "skip": "Přejít k obsahu",
        "region": "Porovnání stylů map",
        "kind": {"place": "Místo", "route": "Stezka", "city": "Město"},
        "tabs": {"all": "Vše", "routes": "Stezky", "cities": "Města", "country": "Země"},
        "browse": "Procházet místa",
        "choose": "Vyberte místo",
        "search_label": "Hledat místa",
        "search_placeholder": "Hledat místo nebo zemi",
        "change": "Změnit místo",
        "close": "Zavřít seznam míst",
        "count": {"place": {"one": "{n} místo", "few": "{n} místa", "many": "{n} místa", "other": "{n} míst"}, "route": {"one": "{n} stezka", "few": "{n} stezky", "many": "{n} stezky", "other": "{n} stezek"}, "city": {"one": "{n} město", "few": "{n} města", "many": "{n} města", "other": "{n} měst"}, "style": {"one": "{n} styl", "few": "{n} styly", "many": "{n} stylu", "other": "{n} stylů"}},
        "no_match": "Hledání „{q}“ neodpovídá žádné místo. Zkuste název země, například Itálie nebo Nepál.",
        "view": "Zobrazení",
        "modes": {"single": "Jedna mapa", "split": "Vedle sebe", "swipe": "Posuvník"},
        "copy_link": "Kopírovat odkaz na toto zobrazení",
        "copied": "Odkaz zkopírován",
        "copy_fallback": "Zkopírujte tento odkaz:",
        "style_group": "Styl mapy",
        "left_style": "Styl levé mapy",
        "right_style": "Styl pravé mapy",
        "swap": "Prohodit styly vlevo a vpravo",
        "not_covered": "{style} nemá mapu pro {place}",
        "not_covered_detail": "Vyberte jiný styl a porovnejte toto místo.",
        "pending": "Náhled {style} pro {place} se připravuje",
        "pending_detail": "Vraťte se brzy nebo vyberte jiný styl.",
        "pending_short": "Náhled brzy",
        "not_covered_short": "Zde není mapa",
        "not_here": "zde není k dispozici",
        "load_error": "Náhledy map se nepodařilo načíst. Zkontrolujte připojení a zkuste to znovu.",
        "retry": "Zkusit znovu",
        "zoom_in": "Přiblížit",
        "zoom_out": "Oddálit",
        "zoom": "Přiblížení",
        "divider": "Poloha dělicí čáry",
        "map_label": "Náhled mapy. Posouvejte tažením nebo šipkami, přibližujte plusem a minusem.",
        "showing": "Zobrazeno {style} pro {place}",
        "about_note": "Náhledy jsou blízké, ale ne přesné: hodinky kreslí mapu samy, takže barvy a podrobnosti se mohou lišit podle modelu a nastavení mapy.",
        "noscript": "Zapněte JavaScript a porovnejte styly na mapě.",
        "continents": {"europe": "Evropa", "north-america": "Severní Amerika", "south-america": "Jižní Amerika", "africa": "Afrika", "asia": "Asie", "oceania": "Oceánie"},
        "tags": {"mountains": "Hory", "glaciers": "Ledovce", "lakes": "Jezera", "coast": "Pobřeží", "forest": "Les", "volcano": "Sopka", "canyon": "Kaňon", "dunes": "Duny", "river": "Řeka", "highlands": "Vysočina", "island": "Ostrov", "rocks": "Skalní útvary", "city": "Město", "cycling": "Cyklistika", "parks": "Parky", "old-town": "Staré město", "non-latin-labels": "Nelatinkové popisky", "long-distance-trail": "Dálková trasa", "pilgrim-route": "Poutní cesta"},
    },
    "it": {
        "skip": "Vai al contenuto",
        "region": "Confronto degli stili di mappa",
        "kind": {"place": "Luogo", "route": "Sentiero", "city": "Città"},
        "tabs": {"all": "Tutti", "routes": "Sentieri", "cities": "Città", "country": "Paesi"},
        "browse": "Sfoglia i luoghi",
        "choose": "Scegli un luogo",
        "search_label": "Cerca luoghi",
        "search_placeholder": "Cerca un luogo o un paese",
        "change": "Cambia luogo",
        "close": "Chiudi l’elenco dei luoghi",
        "count": {"place": {"one": "{n} luogo", "other": "{n} luoghi"}, "route": {"one": "{n} sentiero", "other": "{n} sentieri"}, "city": {"one": "{n} città", "other": "{n} città"}, "style": {"one": "{n} stile", "other": "{n} stili"}},
        "no_match": "Nessun luogo corrisponde a “{q}”. Prova con il nome di un paese, come Italia o Nepal.",
        "view": "Vista",
        "modes": {"single": "Una mappa", "split": "Affiancate", "swipe": "Cursore"},
        "copy_link": "Copia il link a questa vista",
        "copied": "Link copiato",
        "copy_fallback": "Copia questo link:",
        "style_group": "Stile di mappa",
        "left_style": "Stile della mappa a sinistra",
        "right_style": "Stile della mappa a destra",
        "swap": "Scambia gli stili di sinistra e destra",
        "not_covered": "{style} non ha una mappa per {place}",
        "not_covered_detail": "Scegli un altro stile per confrontare questo luogo.",
        "pending": "L’anteprima {style} per {place} è in preparazione",
        "pending_detail": "Torna presto o scegli un altro stile.",
        "pending_short": "Anteprima in arrivo",
        "not_covered_short": "Nessuna mappa qui",
        "not_here": "non disponibile qui",
        "load_error": "Non è stato possibile caricare le anteprime delle mappe. Controlla la connessione e riprova.",
        "retry": "Riprova",
        "zoom_in": "Ingrandisci",
        "zoom_out": "Riduci",
        "zoom": "Zoom",
        "divider": "Posizione del divisore",
        "map_label": "Anteprima della mappa. Trascina o usa le frecce per spostarti, più e meno per lo zoom.",
        "showing": "Visualizzazione di {style} per {place}",
        "about_note": "Le anteprime sono vicine, ma non identiche: l’orologio disegna la mappa da sé, quindi colori e dettagli possono variare in base al modello e alle impostazioni della mappa.",
        "noscript": "Attiva JavaScript per confrontare gli stili sulla mappa.",
        "continents": {"europe": "Europa", "north-america": "Nord America", "south-america": "Sud America", "africa": "Africa", "asia": "Asia", "oceania": "Oceania"},
        "tags": {"mountains": "Montagne", "glaciers": "Ghiacciai", "lakes": "Laghi", "coast": "Costa", "forest": "Foresta", "volcano": "Vulcano", "canyon": "Canyon", "dunes": "Dune", "river": "Fiume", "highlands": "Altopiani", "island": "Isola", "rocks": "Formazioni rocciose", "city": "Città", "cycling": "Bici", "parks": "Parchi", "old-town": "Centro storico", "non-latin-labels": "Etichette non latine", "long-distance-trail": "Sentiero a lunga percorrenza", "pilgrim-route": "Cammino di pellegrinaggio"},
    },
}


# Lucide 0.460.0 icons (ISC, see THIRD_PARTY_NOTICES.md): original paths, keyed by role.
ICONS = {
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "close": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "single": '<rect width="18" height="18" x="3" y="3" rx="2"/>',
    "split": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M12 3v18"/>',
    "swipe": '<path d="m9 7-5 5 5 5"/><path d="m15 7 5 5-5 5"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "swap": '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>',
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "minus": '<path d="M5 12h14"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "pin": '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
    "chevron": '<path d="m9 18 6-6-6-6"/>',
}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def style_menu(side: str, label: str) -> str:
    """A style selector whose list always opens upward: a native one can open past the bottom of the screen."""
    ref = f"map-styles-style-{side}"
    return (f'<div class="map-styles-select" data-side="{side}"><span class="sr-only" id="{ref}-label">{esc(label)}</span>'
            f'<button type="button" class="map-styles-select-button" id="{ref}" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-controls="{ref}-list" aria-labelledby="{ref}-label"><span class="map-styles-select-value" id="{ref}-value"></span>{icon("chevron")}</button>'
            f'<ul class="map-styles-select-list" id="{ref}-list" role="listbox" aria-labelledby="{ref}-label" hidden></ul></div>')


def icon(name: str) -> str:
    return f'<svg class="map-styles-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><!-- @license lucide-static v0.460.0 - ISC -->{ICONS[name]}</svg>'


def localized_path(locale: str, suffix: str = "") -> str:
    return "/" + ("" if locale == "en" else f"{locale}/") + suffix


def style_copy(locale: str) -> list[dict[str, object]]:
    styles = []
    for style_id in STYLE_IDS:
        provider = PROVIDER_COPY[locale][style_id]
        styles.append({
            "id": style_id,
            "name": provider["name"],
            "summary": provider["summary"],
            "benefits": list(provider["benefits"]),
        })
    for provider_id, provider_styles in OPTIONAL_STYLES.items():
        provider = PROVIDER_COPY[locale][provider_id]
        for style_id, (name, summaries) in provider_styles.items():
            styles.append({
                "id": style_id,
                "name": name,
                "summary": summaries[locale],
                "optional": True,
                "card": provider_id,
                "card_name": provider["name"],
                "card_summary": provider["summary"],
                "benefits": list(provider["benefits"]),
            })
    return styles


def ordered_areas(locale: str) -> list[dict]:
    """The area list with the place this language opens on first."""
    areas = AREAS["areas"]
    country = LOCALE_COUNTRIES.get(locale)
    first = next(area for area in areas if country is None or country in area["countryCodes"])
    return [first] + [area for area in areas if area is not first]


def area_name(area: dict, locale: str) -> str:
    return area["name"].get(locale) or area["name"]["en"]


def link(locale: str, suffix: str, text: str, event: str, location: str, extra_class: str = "text-link") -> str:
    return f'<a class="{extra_class}" href="{localized_path(locale, suffix)}" data-umami-event="{event}" data-umami-event-location="{location}">{esc(text)}</a>'


def fill_links(locale: str, template: str, location: str) -> str:
    """Escape a copy sentence and replace its {placeholders} with tracked links."""
    names = GUIDE_COPY[locale]["links"]
    targets = {
        "download": ("download/", "download-cta-click"),
        "web": ("install/", "web-installer-link-click"),
        "mac_guide": ("guides/install-garmin-maps-mac/", "guide-link-click"),
        "edge_guide": ("guides/install-garmin-maps-edge-mac/", "guide-link-click"),
        "compat": ("compatibility/", "compatibility-link-click"),
    }
    text = esc(template)
    for key, (suffix, event) in targets.items():
        text = text.replace("{" + key + "}", link(locale, suffix, names[key], event, location))
    return text


def picker_markup(locale: str) -> str:
    """Thumbnail links to the map sections: labels, not headings."""
    v2 = GUIDE_COPY[locale]
    items = "".join(
        f'<li><a class="map-styles-v2-pick" href="#{map_id}" data-umami-event="internal-link-click" data-umami-event-location="map-styles-picker">'
        f'<img src="/assets/home/maps-{thumb}.webp?v={HOME["ASSET_VERSION"]}" width="640" height="400" alt="" decoding="async">'
        f'<span class="map-styles-v2-pick-name">{esc(PROVIDER_COPY[locale][card]["name"])}</span>'
        f'<span class="map-styles-v2-pick-best">{esc(v2["maps"][map_id]["row"][2])}</span></a></li>'
        for map_id, card, thumb in GUIDE_MAPS
    )
    return f'<nav class="shell map-styles-v2-picker" aria-label="{esc(v2["picker_label"])}"><ul>{items}</ul></nav>'


def fact_markup(facts: dict, key: str) -> str:
    """A fact as text; the licence may link named phrases (licence_links: phrase -> https URL)."""
    text = esc(facts[key])
    if key != "licence":
        return text
    for phrase, url in facts.get("licence_links", {}).items():
        if not url.startswith("https://") or text.count(esc(phrase)) != 1:
            raise ValueError(f"licence link {phrase!r} must be an https URL and appear once")
        text = text.replace(esc(phrase), f'<a class="text-link" href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(phrase)}</a>')
    return text


def map_sections(locale: str) -> str:
    """One H2 section per map. The summary line is the home provider-card summary, so both pages agree."""
    v2 = GUIDE_COPY[locale]
    sections = []
    for map_id, card, thumb in GUIDE_MAPS:
        facts = v2["maps"][map_id]
        name = PROVIDER_COPY[locale][card]["name"]
        variants = "".join(
            f'<li><h3>{esc(title)}</h3><p>{esc(text)}</p></li>' for title, text in facts.get("variants", [])
        )
        rows = "".join(
            f'<div><dt>{esc(v2["fields"][key])}</dt><dd>{fact_markup(facts, key)}</dd></div>'
            for key in ("covers", "contours", "updates", "licence") if key in facts
        )
        sections.append(
            f'<section class="map-styles-v2-map" id="{map_id}" aria-labelledby="{map_id}-title">'
            f'<img class="map-styles-v2-map-image" src="/assets/home/maps-{thumb}.webp?v={HOME["ASSET_VERSION"]}" width="640" height="400" alt="{esc(facts.get("image_alt", v2["image_alt"]).replace("{name}", name))}" loading="lazy" decoding="async">'
            f'<div class="map-styles-v2-map-copy"><h2 id="{map_id}-title">{esc(name)}</h2>'
            f'<p class="map-styles-v2-map-summary">{esc(PROVIDER_COPY[locale][card]["summary"])}</p>'
            + (f'<p class="map-styles-v2-app-note">{esc(HOME["PROVIDER_APP_NOTES"][card][locale])}</p>' if card in HOME["PROVIDER_APP_NOTES"] else "")
            + f'<p>{esc(facts["look"])}</p>'
            + (f'<ul class="map-styles-v2-variants">{variants}</ul>' if variants else "")
            + f'<dl class="map-styles-v2-facts">{rows}</dl></div></section>'
        )
    return "".join(sections)


def table_markup(locale: str) -> str:
    v2 = GUIDE_COPY[locale]
    head = "".join(f'<th scope="col">{esc(label)}</th>' for label in v2["table_head"])
    body = "".join(
        f'<tr><th scope="row"><a class="text-link" href="#{map_id}" data-umami-event="internal-link-click" data-umami-event-location="map-styles-table">{esc(PROVIDER_COPY[locale][card]["name"])}</a></th>'
        + "".join(f'<td data-label="{esc(label)}">{esc(cell)}</td>' for label, cell in zip(v2["table_head"][1:], v2["maps"][map_id]["row"]))
        + "</tr>"
        for map_id, card, _ in GUIDE_MAPS
    )
    return (
        f'<section class="shell map-styles-v2-table" aria-labelledby="map-styles-table-title">'
        f'<h2 id="map-styles-table-title">{esc(v2["table_title"])}</h2>'
        f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></section>'
    )


def install_markup(locale: str) -> str:
    """"Install a map" after the last map: the heading and two buttons, no text."""
    v2, prefix = GUIDE_COPY[locale], "" if locale == "en" else f"/{locale}"
    # The shared primary button, with the same "Download for Mac" words as every other page.
    download_button = COMPONENTS["primary_action"](
        f"{prefix}/download/", esc(COMPONENTS["END_CTA"][locale][1]), "",
        'data-umami-event="download-cta-click" data-umami-event-location="map-styles-install"')
    web_button = COMPONENTS["secondary_action"](
        f"{prefix}/install/", esc(v2["install_web"]), "",
        'data-umami-event="web-installer-link-click" data-umami-event-location="map-styles-install"', "globe")
    return (
        f'<section class="shell map-styles-v2-install" aria-labelledby="map-styles-install-title">'
        f'<h2 id="map-styles-install-title">{esc(v2["install_title"])}</h2>'
        f'<div class="map-styles-v2-actions">{download_button}{web_button}</div></section>'
    )


def faq_markup(locale: str) -> str:
    v2 = GUIDE_COPY[locale]
    items = "".join(
        f'<details><summary>{esc(question)}</summary><p>{fill_links(locale, answer, "map-styles-faq")}</p></details>'
        for question, answer in v2["faq"]
    )
    return (
        f'<section class="faq section map-styles-v2-faq" aria-labelledby="map-styles-faq-title"><div class="shell faq-grid">'
        f'<div class="section-heading"><h2 id="map-styles-faq-title">{esc(v2["faq_title"])}</h2></div>'
        f'<div class="faq-list">{items}</div></div></section>'
    )


def page_data(locale: str, copy: dict[str, object], styles: list[dict[str, object]]) -> str:
    areas = ordered_areas(locale)
    document = {
        "locale": locale,
        "manifestUrl": MANIFEST_URL,
        "areas": [
            {
                "id": area["id"],
                "kind": area["kind"],
                "name": area_name(area, locale),
                "countryCodes": area["countryCodes"],
                "continent": area["continent"],
                "center": area["center"],
                "tags": area["tags"],
                "routeName": area.get("routeName"),
                "zoom": AREAS["zoom"][area["kind"]],
                "sizeKm": area.get("sizeKm") or AREAS["areaSizesKm"][area["kind"]],
            }
            for area in areas
        ],
        "styles": [
            {key: style[key] for key in ("id", "name", "summary", "optional") if key in style}
            for style in styles
        ],
        "defaults": {"area": areas[0]["id"], **DEFAULT_STYLES},
        "copy": {key: value for key, value in copy.items() if key not in {"skip", "noscript", "about_note"}},
    }
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def render(locale: str) -> str:
    copy = COPY[locale]
    styles = style_copy(locale)
    default = ordered_areas(locale)[0]
    tabs = "".join(
        f'<button type="button" role="tab" aria-selected="{"true" if key == "all" else "false"}" data-tab="{key}">{esc(label)}</button>'
        for key, label in copy["tabs"].items()
    )
    modes = "".join(
        f'<button type="button" class="map-styles-mode" data-mode="{key}" aria-pressed="{"true" if key == "split" else "false"}" aria-label="{esc(label)}">{icon(key)}<span class="map-styles-mode-text">{esc(label)}</span></button>'
        for key, label in copy["modes"].items()
    )
    return f'''<!doctype html>
<html lang="{locale}" data-language="{locale}" data-page="map-styles">
  <head>
    <script defer src="/site-shell.js?v={SHELL["SHELL_VERSION"]}"></script>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
    <meta name="theme-color" content="#F7F3EC">
    <meta name="theme-color" media="(prefers-color-scheme: dark)" content="#222A2B">
    <title>Terento</title>
{SCHEMA["json_ld_block"](locale, SLUG, "WebPage")}
    <link rel="icon" href="/favicon.ico?v=20260820-4" sizes="any">
    <link rel="icon" href="/favicon.svg?v=20260820-4" type="image/svg+xml">
    <link rel="apple-touch-icon" href="/apple-touch-icon.png?v=20260820-4">
    <link rel="mask-icon" href="/safari-pinned-tab.svg?v=20260820-4" color="#7898A8">
    <link rel="manifest" href="/manifest.webmanifest">
    <link rel="stylesheet" href="/styles.css?v={SHELL["STYLE_VERSION"]}">
    <link rel="stylesheet" href="/assets/vendor/leaflet-{LEAFLET_VERSION}/leaflet.css">
    <script defer src="/language.js?v={SHELL["LANGUAGE_VERSION"]}"></script>
    <script defer src="/privacy-consent.js?v={SHELL["UMAMI_SCRIPT_VERSION"]}"></script>
    <script defer src="/assets/vendor/leaflet-{LEAFLET_VERSION}/leaflet.js"></script>
    <script defer src="/map-styles/map-styles-data.js?v={SCRIPT_VERSION}"></script>
    <script defer src="/map-styles/map-styles.js?v={SCRIPT_VERSION}"></script>
  </head>
  <body>
    <a class="skip-link" href="#main-content">{esc(copy["skip"])}</a>
    <header class="site-header"></header>
    <main id="main-content" class="map-styles-main">
      <section class="map-styles-hero page-hero" aria-labelledby="map-styles-title">
        <div class="shell"><div class="hero-copy">
          <h1 id="map-styles-title">{esc(GUIDE_COPY[locale]["h1"])}</h1>
          <p class="hero-lede map-styles-lead">{esc(GUIDE_COPY[locale]["lead"])}</p>
          {COMPONENTS["hero_install_actions"](locale, "site-map-styles", "map-styles-hero", maps_link=False)}
        </div></div>
      </section>
      {picker_markup(locale)}

      <section class="map-styles-frame" aria-label="{esc(copy["region"])}">
        <div class="map-styles-viewer" id="map-styles" data-mode="split">
          <div class="map-styles-stage" id="map-styles-stage" data-mode="split">
            <div class="map-styles-pane map-styles-pane-a"><div class="map-styles-map" id="map-styles-map-a" role="application" aria-roledescription="map" aria-label="{esc(copy["map_label"])}"></div><span class="map-styles-pane-label" id="map-styles-label-a"></span><div class="map-styles-notice" id="map-styles-notice-a" hidden></div></div>
            <div class="map-styles-pane map-styles-pane-b"><div class="map-styles-map" id="map-styles-map-b" role="application" aria-roledescription="map" aria-label="{esc(copy["map_label"])}"></div><span class="map-styles-pane-label" id="map-styles-label-b"></span><div class="map-styles-notice" id="map-styles-notice-b" hidden></div></div>
            <div class="map-styles-divider" id="map-styles-divider"><div class="map-styles-knob" id="map-styles-knob" role="slider" tabindex="0" aria-label="{esc(copy["divider"])}" aria-valuemin="5" aria-valuemax="95" aria-valuenow="50">{icon("swipe")}</div></div>
          </div>

          <div class="map-styles-overlay map-styles-place" id="map-styles-place" data-open="false">
            <div class="map-styles-place-card" id="map-styles-place-card">
              <button type="button" class="map-styles-place-head" id="map-styles-open-places" aria-expanded="false" aria-controls="map-styles-browser" aria-label="{esc(copy["change"])}: {esc(area_name(default, locale))}" title="{esc(copy["change"])}">
                {icon("pin")}
                <span class="map-styles-place-title">
                  <span class="map-styles-place-name" id="map-styles-area-title">{esc(area_name(default, locale))}</span>
                  <span class="map-styles-place-meta" id="map-styles-place-meta"></span>
                </span>
                {icon("chevron")}
              </button>
            </div>
            <div class="map-styles-browser" id="map-styles-browser" hidden>
              <div class="map-styles-browser-head">
                <p class="map-styles-browser-title">{esc(copy["choose"])}</p>
                <button type="button" class="map-styles-icon-button" id="map-styles-close-places" aria-label="{esc(copy["close"])}">{icon("close")}</button>
              </div>
              <div class="map-styles-tabs" role="tablist" aria-label="{esc(copy["browse"])}">{tabs}</div>
              <div class="map-styles-search">
                {icon("search")}
                <label class="sr-only" for="map-styles-search">{esc(copy["search_label"])}</label>
                <input id="map-styles-search" type="search" placeholder="{esc(copy["search_placeholder"])}" autocomplete="off">
              </div>
              <p class="map-styles-count" id="map-styles-count" aria-live="polite"></p>
              <div class="map-styles-list" id="map-styles-list"></div>
            </div>
          </div>

          <div class="map-styles-overlay map-styles-tools" id="map-styles-tools" data-open="false">
            <button type="button" class="map-styles-mode map-styles-view-toggle" id="map-styles-view-toggle" aria-expanded="false" aria-controls="map-styles-view-menu" aria-label="{esc(copy["view"])}"><span class="map-styles-view-current" id="map-styles-view-current">{icon("split")}<span class="map-styles-mode-text">{esc(copy["modes"]["split"])}</span></span>{icon("chevron")}</button>
            <div class="map-styles-view-menu" id="map-styles-view-menu" role="group" aria-label="{esc(copy["view"])}" hidden>
              {modes}
              <span class="map-styles-tools-separator" aria-hidden="true"></span>
              <button type="button" class="map-styles-mode" id="map-styles-copy-link">{icon("link")}<span class="map-styles-mode-text">{esc(copy["copy_link"])}</span></button>
            </div>
          </div>

          <div class="map-styles-overlay map-styles-dock" id="map-styles-dock">
            <div class="map-styles-pills" role="radiogroup" aria-label="{esc(copy["style_group"])}" id="map-styles-pills" hidden></div>
            <div class="map-styles-compare" id="map-styles-compare">
              {style_menu("a", copy["left_style"])}
              <button type="button" class="map-styles-icon-button" id="map-styles-swap" aria-label="{esc(copy["swap"])}">{icon("swap")}</button>
              {style_menu("b", copy["right_style"])}
            </div>
          </div>

          <div class="map-styles-zoom" role="group" aria-label="{esc(copy["zoom"])}">
            <button type="button" id="map-styles-zoom-in" aria-label="{esc(copy["zoom_in"])}">{icon("plus")}</button>
            <button type="button" id="map-styles-zoom-out" aria-label="{esc(copy["zoom_out"])}">{icon("minus")}</button>
          </div>
          <p class="map-styles-attribution" id="map-styles-attribution"></p>
          <div class="map-styles-error" id="map-styles-error" hidden><p>{esc(copy["load_error"])}</p><button type="button" id="map-styles-retry">{esc(copy["retry"])}</button></div>
        </div>
        <p class="sr-only" id="map-styles-live" aria-live="polite"></p>
        <div class="map-styles-toast" id="map-styles-toast" role="status" hidden></div>
        <noscript><p class="shell map-styles-noscript">{esc(copy["noscript"])}</p></noscript>
      </section>

      <p class="shell map-styles-v2-note">{esc(copy["about_note"])}</p>
      {table_markup(locale)}
      <div class="shell map-styles-v2-maps">{map_sections(locale)}</div>
      {install_markup(locale)}
      {faq_markup(locale)}
      <div class="shell">{COMPONENTS["end_cta"](locale, "map-styles-bottom")}</div>
    </main>
    <footer class="site-footer"></footer>
    <script type="application/json" id="map-styles-data">{page_data(locale, copy, styles)}</script>
  </body>
</html>
'''


def main() -> None:
    for locale in COPY:
        path = ROOT / "site" / ("" if locale == "en" else locale) / SLUG / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(locale), encoding="utf-8")
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
