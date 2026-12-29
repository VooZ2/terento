"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const data = require(path.join(root, "site", "map-styles", "map-styles-data.js"));
const locales = ["en", "de", "fr", "pl", "cs", "it"];
const read = (file) => fs.readFileSync(file, "utf8");
const localeFile = (locale, suffix) => path.join(root, "site", locale === "en" ? "" : locale, suffix, "index.html");
const contract = JSON.parse(read(path.join(root, "contracts", "map-preview-areas.json")));
const decode = (text) => text
  .replace(/&#x27;|&#39;/g, "'")
  .replace(/&quot;/g, "\"")
  .replace(/&lt;/g, "<")
  .replace(/&gt;/g, ">")
  .replace(/&amp;/g, "&");

function pageData(locale) {
  const match = read(localeFile(locale, "map-styles")).match(/<script type="application\/json" id="map-styles-data">([\s\S]*?)<\/script>/);
  assert.ok(match, `${locale}: embedded page data is missing`);
  return JSON.parse(match[1]);
}

function homeCards(locale) {
  const source = read(localeFile(locale, ""));
  const cards = [];
  const pattern = /<article class="provider-card[^"]*" data-provider-card="([^"]+)"[^>]*>([\s\S]*?)<\/article>/g;
  let match;
  while ((match = pattern.exec(source))) {
    const body = match[2];
    cards.push({
      name: decode(body.match(/<h3>([\s\S]*?)<\/h3>/)[1].trim()),
      summary: decode(body.match(/<p class="provider-summary">([\s\S]*?)<\/p>/)[1].trim()),
      benefits: [...body.matchAll(/<li>([\s\S]*?)<\/li>/g)].map((item) => decode(item[1].trim())),
      note: (body.match(/<p class="provider-language-note">[\s\S]*?<\/p>/) || [null])[0],
    });
  }
  return cards;
}

function testHelpers() {
  const area = {kind: "place", center: [12.3, 46.62], sizeKm: [16, 16], zoom: [12, 16]};
  const [west, south, east, north] = data.bbox(area);
  assert.ok(west < 12.3 && east > 12.3 && south < 46.62 && north > 46.62);
  assert.ok(Math.abs((north - south) * 111.32 - 16) < 0.01);
  assert.equal(data.defaultZoom(area), 13);
  assert.equal(data.defaultZoom({...area, kind: "city", zoom: [12, 17]}), 14);

  assert.equal(data.plural("en", {one: "{n} map", other: "{n} maps"}, 1), "1 map");
  assert.equal(data.plural("pl", {one: "{n} mapa", few: "{n} mapy", many: "{n} map", other: "{n} mapy"}, 5), "5 map");
  assert.ok(data.matches({name: "Tre Cime", routeName: null, countryCodes: ["IT"], tags: ["alpine"]}, "italy", () => "Italy"));
  assert.ok(data.matches({name: "Krkonoše", routeName: null, countryCodes: ["CZ"], tags: []}, "krkonose"));
  assert.ok(!data.matches({name: "Zermatt", routeName: null, countryCodes: ["CH"], tags: []}, "fuji"));

  // A border place is listed under each of its countries (Tatras under Slovakia and Poland).
  const names = {SK: "Slovakia", PL: "Poland", CZ: "Czechia"};
  const grouped = data.groupByCountry([
    {id: "high-tatras", countryCodes: ["SK", "PL"]},
    {id: "krkonose", countryCodes: ["CZ", "PL"]},
    {id: "bieszczady", countryCodes: ["PL"]},
  ], (code) => names[code]);
  assert.deepEqual(Object.fromEntries(Object.entries(grouped).map(([name, items]) => [name, items.map((item) => item.id)])),
    {Slovakia: ["high-tatras"], Poland: ["high-tatras", "krkonose", "bieszczady"], Czechia: ["krkonose"]});
  assert.deepEqual(Object.keys(data.groupByCountry([{id: "x", countryCodes: ["XX", "YY"]}], () => "Same")), ["Same"]);

  const state = {area: "zermatt", a: "opentopomap", b: "bbbike", mode: "swipe"};
  assert.deepEqual(data.parseHash(data.serializeHash(state)), {area: "zermatt", style: "opentopomap", compare: "bbbike", mode: "swipe"});
  assert.equal(data.serializeHash({...state, mode: "single"}), "#area=zermatt&style=opentopomap");
  assert.equal(data.parseHash("#mode=bogus").mode, null);

  const manifest = {
    tileUrlTemplate: "https://api.terento.app/assets/previews/20261006T010000Z/{area}/{style}/{z}/{x}/{y}.webp",
    areas: [{id: "zermatt", diffScore: 0.4, layers: [{style: "bbbike", status: "NOT_COVERED"}, {style: "opentopomap", status: "AVAILABLE"}]}],
  };
  assert.equal(data.layerStatus(manifest, "zermatt", "opentopomap"), "AVAILABLE");
  assert.equal(data.layerStatus(manifest, "zermatt", "maprando"), "PENDING");
  assert.equal(data.layerStatus(null, "zermatt", "opentopomap"), "PENDING");
  // Only styles that are drawn count: not a missing map and not a preview in preparation.
  assert.equal(data.availableCount(manifest, "zermatt", ["opentopomap", "bbbike", "maprando"]), 1);
  assert.equal(data.availableCount(null, "zermatt", ["opentopomap"]), 0);
  // A place joins the list once one style is drawn; without a manifest every place is offered.
  assert.ok(data.hasPreview(manifest, "zermatt"));
  assert.ok(data.hasPreview(null, "bieszczady-polonina-wetlinska"));
  assert.ok(!data.hasPreview(manifest, "bieszczady-polonina-wetlinska"));
  assert.ok(!data.hasPreview({areas: [{id: "x", layers: [{style: "opentopomap", status: "PENDING"}, {style: "bbbike", status: "NOT_COVERED"}]}]}, "x"));
  assert.equal(data.tileUrl(manifest, "zermatt", "opentopomap"), "https://api.terento.app/assets/previews/20261006T010000Z/zermatt/opentopomap/{z}/{x}/{y}.webp");
  assert.equal(data.tileUrl({tileUrlTemplate: "https://example.com/{area}/{style}/{z}/{x}/{y}.webp"}, "zermatt", "opentopomap"), null);

  // Style list keyboard: arrows stop at the ends, letters jump and repeat through matches.
  const ids = ["freizeitkarte", "maprando", "bbbike-ontrail", "bbbike-opentopo"];
  assert.equal(data.menuMove(ids, "freizeitkarte", "ArrowDown"), "maprando");
  assert.equal(data.menuMove(ids, "freizeitkarte", "ArrowUp"), "freizeitkarte");
  assert.equal(data.menuMove(ids, "bbbike-opentopo", "ArrowDown"), "bbbike-opentopo");
  assert.equal(data.menuMove(ids, "maprando", "Home"), "freizeitkarte");
  assert.equal(data.menuMove(ids, "maprando", "End"), "bbbike-opentopo");
  assert.equal(data.menuMove([], null, "ArrowDown"), null);
  const options = [["freizeitkarte", "Freizeitkarte"], ["maprando", "MapRando"], ["bbbike-ontrail", "BBBike (Ontrail)"], ["bbbike-opentopo", "BBBike (OpenTopoMap)"]].map(([id, name]) => ({id, name}));
  assert.equal(data.menuFind(options, "freizeitkarte", "b"), "bbbike-ontrail");
  assert.equal(data.menuFind(options, "bbbike-ontrail", "b"), "bbbike-opentopo");
  assert.equal(data.menuFind(options, "bbbike-ontrail", "bbb"), "bbbike-ontrail");
  assert.equal(data.menuFind(options, "maprando", "x"), "maprando");
}

function testPages() {
  const titles = new Set();
  const metadata = JSON.parse(read(path.join(root, "site", "metadata.json")));
  for (const locale of locales) {
    const source = read(localeFile(locale, "map-styles"));
    const page = pageData(locale);
    assert.equal(page.locale, locale);
    assert.equal(page.manifestUrl, "https://api.terento.app/maps/previews/manifest.json");
    assert.equal(page.areas.length, contract.areas.length, `${locale}: every contract area is offered`);
    // The list keeps the contract order (most opened first) after the place the page opens on.
    assert.equal(page.areas[0].id, page.defaults.area, `${locale}: the default place leads the list`);
    assert.deepEqual(page.areas.slice(1).map((area) => area.id), contract.areas.map((area) => area.id).filter((id) => id !== page.defaults.area));
    assert.ok(page.areas.some((area) => area.id === page.defaults.area), `${locale}: default area exists`);
    // BBBike no longer publishes its classic style for regular regions, so the
    // page compares its Ontrail and OpenTopoMap styles and opens on one that has previews.
    assert.deepEqual(page.styles.filter((style) => !style.optional).map((style) => style.id),
      ["freizeitkarte", "opentopomap", "maprando", "bbbike-ontrail", "bbbike-opentopo"], `${locale}: public styles are always listed`);
    assert.deepEqual(page.styles.filter((style) => style.optional).map((style) => style.id),
      ["osmapa-podstawowa", "osmapa-ogonki", "osmapa-light", "openfietsmap", "luckymaps", "tmz"], `${locale}: OSMapaPL, OpenFietsMap, Lucky Maps and T-MZ styles wait for the manifest`);
    assert.ok(page.styles.every((style) => style.name && style.summary), `${locale}: every style has a name and summary`);
    assert.ok(!("styles_of" in page.copy) && !("details" in page.copy), `${locale}: no place details copy left`);
    assert.ok(page.copy.change, `${locale}: the place card names its action`);
    assert.deepEqual([...source.matchAll(/role="tab" aria-selected="(true|false)" data-tab="([^"]+)"/g)].map((item) => `${item[2]}:${item[1]}`),
      ["all:true", "routes:false", "cities:false", "country:false"], `${locale}: the list opens on every place`);
    for (const count of [1, 3, 5, 7]) assert.match(data.plural(locale, page.copy.count.style, count), new RegExp(`^${count} \\S+$`), `${locale}: style count`);
    // Each language opens on the most opened place of its own country, OpenTopoMap beside Freizeitkarte.
    const country = {de: "DE", fr: "FR", pl: "PL", cs: "CZ", it: "IT"}[locale];
    const defaultArea = contract.areas.find((area) => !country || area.countryCodes.includes(country)).id;
    assert.deepEqual(page.defaults, {area: defaultArea, a: "opentopomap", b: "freizeitkarte"}, `${locale}: default view`);
    const always = page.styles.filter((style) => !style.optional);
    assert.ok(always.some((style) => style.id === page.defaults.a) && always.some((style) => style.id === page.defaults.b), `${locale}: default styles are always on the page`);
    assert.match(read(path.join(root, "site/map-styles/map-styles.js")), /const defaults = data\.defaults;/, "the viewer opens on the page's default view");

    const h1 = source.match(/<h1 id="map-styles-title">([^<]+)<\/h1>/);
    assert.ok(h1 && h1[1].trim() && !h1[1].trim().endsWith("."), `${locale}: H1 is present without a trailing full stop`);
    const title = source.match(/<title>([^<]+)<\/title>/)[1];
    assert.ok(title.length < 70 && !title.includes("|"), `${locale}: title fits the SEO contract`);
    titles.add(title);
    const meta = metadata.pages.find((item) => item.file === path.relative(root, localeFile(locale, "map-styles")));
    assert.ok(meta && meta.alternates === true && meta.indexable !== false, `${locale}: metadata entry is indexable`);

    assert.ok(/<a [^>]*href="[^"]*map-styles\/"[^>]*aria-current="page"/.test(source), `${locale}: navigation marks the current page`);
    for (const suffix of ["", "about", "download", "compatibility"]) {
      assert.ok(read(localeFile(locale, suffix)).includes("map-styles/\""), `${locale}/${suffix}: navigation links to Map styles`);
    }
    assert.ok(!/\sstyle="/.test(source), `${locale}: no inline style attributes under the CSP`);
    assert.ok(!/<script(?![^>]*\bsrc=)(?![^>]*type="application\/(?:json|ld\+json)")[^>]*>/.test(source), `${locale}: no inline executable scripts`);
    assert.ok(source.includes("/assets/vendor/leaflet-1.9.4/leaflet.js"), `${locale}: self-hosted Leaflet`);
    assert.ok(!/unpkg|cdnjs|jsdelivr|tile\.openstreetmap/.test(source), `${locale}: no third-party map hosts`);

    // The overlays stay small: no captions or zoom percentage, no place details and a folded view menu.
    assert.ok(!/map-styles-caption|map-styles-zoom-level|map-styles-side/.test(source), `${locale}: no caption, zoom level or Left/Right words over the map`);
    // The whole place card is one button that opens the place list: no separate details toggle.
    assert.match(source, /<button type="button" class="map-styles-place-head" id="map-styles-open-places" aria-expanded="false" aria-controls="map-styles-browser" aria-label="[^"]+: [^"]+" title="[^"]+">/, `${locale}: the place card opens the place list`);
    const placeCard = source.match(/<div class="map-styles-place-card" id="map-styles-place-card">([\s\S]*?)<\/button>\s*<\/div>/);
    assert.ok(placeCard && (placeCard[1].match(/<button/g) || []).length === 1, `${locale}: one control in the place card`);
    assert.match(placeCard[1], /<span class="map-styles-place-name" id="map-styles-area-title">/, `${locale}: place name inside the button`);
    assert.ok(!/map-styles-place-toggle|map-styles-area-meta/.test(source), `${locale}: no place details toggle`);
    assert.match(source, /id="map-styles-view-toggle" aria-expanded="false" aria-controls="map-styles-view-menu"/, `${locale}: view modes sit in a menu`);
    assert.match(source, /id="map-styles-view-menu"[^>]*hidden>/, `${locale}: view menu starts closed`);
    assert.match(source, /class="map-styles-viewer"[^>]*data-mode="split"/, `${locale}: Side by side is the default view`);
    assert.match(source, /data-mode="split" aria-pressed="true"/, `${locale}: Side by side is marked current`);

    // Both style selectors are the same named list button, and neither is a native select.
    assert.ok(!/<select/.test(source), `${locale}: no native style list`);
    for (const side of ["a", "b"]) {
      const id = `map-styles-style-${side}`;
      assert.match(source, new RegExp(`<span class="sr-only" id="${id}-label">[^<]+</span><button type="button" class="map-styles-select-button" id="${id}" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-controls="${id}-list" aria-labelledby="${id}-label">`), `${locale}: style selector ${side}`);
      assert.match(source, new RegExp(`<ul class="map-styles-select-list" id="${id}-list" role="listbox" aria-labelledby="${id}-label" hidden></ul>`), `${locale}: style list ${side}`);
    }

    const cards = homeCards(locale);
    assert.ok(cards.length >= 4, `${locale}: home provider cards found`);
    // One section per free map (2026-11 redesign), each opening with the home card summary.
    const sections = [...source.matchAll(/<section class="map-styles-v2-map" id="([^"]+)" aria-labelledby="\1-title">([\s\S]*?)<\/section>/g)];
    assert.deepEqual(sections.map((item) => item[1]), ["opentopomap", "freizeitkarte", "maprando", "bbbike", "osmapa", "openfietsmap", "luckymaps", "tmz"], `${locale}: one section per map`);
    for (const [, id, body] of sections) {
      const name = decode(body.match(/<h2 id="[^"]+">([^<]+)<\/h2>/)[1].trim());
      const card = cards.find((item) => item.name === name);
      assert.ok(card, `${locale}/${id}: section matches a home provider card`);
      assert.equal(decode(body.match(/<p class="map-styles-v2-map-summary">([^<]+)<\/p>/)[1]), card.summary, `${locale}/${id}: summary matches the home page`);
      assert.match(body, /<dl class="map-styles-v2-facts">/, `${locale}/${id}: facts list`);
      assert.ok(source.includes(`href="#${id}"`), `${locale}/${id}: picker or table links to the section`);
    }
    assert.equal((source.match(/<tr>\s*<th scope="row">/g) || []).length, 8, `${locale}: comparison table has a row per map`);
    const faq = source.match(/<section class="faq section map-styles-v2-faq"[\s\S]*?<\/section>/);
    assert.ok(faq, `${locale}: FAQ section`);
    const questions = (faq[0].match(/<details/g) || []).length;
    assert.ok(questions >= 3 && questions <= 5, `${locale}: 3 to 5 FAQ questions`);
    for (const suffix of ["download/", "install/", "guides/install-garmin-maps-mac/", "guides/install-garmin-maps-edge-mac/", "compatibility/"]) {
      assert.ok(source.includes(`${suffix}"`), `${locale}: links to ${suffix}`);
    }
    // Only page sections are H2s; the place name over the map is not a heading.
    const viewer = source.match(/class="map-styles-viewer"[\s\S]*?<p class="shell map-styles-v2-note">/);
    assert.ok(viewer && !/<h[1-6]\b/.test(viewer[0]), `${locale}: no headings inside the map viewer`);
  }
  assert.equal(titles.size, locales.length);
}

// A shared Side by side link must not sync the second map before the first has a view.
function testController() {
  const controller = read(path.join(root, "site", "map-styles", "map-styles.js"));
  const syncs = controller.split("\n").filter((line) => line.includes("mapB.setView(mapA.getCenter()"));
  assert.ok(syncs.length >= 1, "Side by side keeps both maps in sync");
  syncs.forEach((line) => assert.match(line, /\bframed\b/, "Side by side sync waits for the first view"));
  // A page left open across a new preview release must move to it, not show removed tiles.
  assert.match(controller, /\.on\("tileerror", refreshRelease\)/, "failed tiles recheck the release");
  assert.match(controller, /fetchJson\(data\.manifestUrl, "no-cache"\)/, "the recheck bypasses the browser cache");
  assert.match(controller, /visibilitychange/, "returning to the tab rechecks the release");
  // The view stays inside the drawn area: no padding beyond it, 100% is the minimum zoom.
  assert.match(controller, /map\.setMaxBounds\(bounds\);/);
  assert.match(controller, /getBoundsZoom\(boundsOf\(current\), true\)/);
  assert.match(controller, /map\.setMinZoom\(baseZoom\)/);
  assert.doesNotMatch(controller, /bounds\.pad\(/);
  // Side by side is the default on every screen; a shared link still chooses its own view.
  assert.match(controller, /mode: fromHash\.mode \|\| "split"/);
  assert.doesNotMatch(controller, /max-width/, "narrow screens do not force another view");
  // By country lists a border place under every country it covers, not only the first.
  assert.match(controller, /D\.groupByCountry\(inContinent, countryName\)/);
  assert.doesNotMatch(controller, /countryCodes\[0\]/);
  // The list order is the page data order in every tab: nothing is moved to the top.
  assert.doesNotMatch(controller, /featured|diffScore|\.concat\(/);
  // Places without a drawn style stay out of the list; the selected place (a shared link) stays.
  assert.match(controller, /item\.id === state\.area \|\| D\.hasPreview\(manifest, item\.id\)/);
  // Optional styles (OSMapaPL) are listed only when a fetched manifest lists them, on first load and on every recheck.
  const listedLine = controller.split("\n").find((line) => line.includes("const listed = "));
  assert.match(listedLine, /!style\.optional \|\| manifestStyleIds\(manifest\)\.includes\(style\.id\)/);
  assert.doesNotMatch(listedLine, /fromHash/, "a shared link cannot list an optional style before the manifest");
  assert.equal((controller.match(/updateStyles\(\);/g) || []).length, 3, "both manifest loads refresh the style list");
  assert.match(controller, /if \(first\) openLinkedStyles\(\);/, "a shared link opens its style once the manifest confirms it");
  assert.match(controller, /latest\.release === manifest\.release\s*&& manifestStyleIds\(latest\)\.join\(" "\) === manifestStyleIds\(manifest\)\.join\(" "\)\) return;/,
    "a recheck applies style list changes within the same release");
}

// A shared link opens both of its styles, also when one of them is optional
// and the page has to wait for the manifest.
function testLinkedStyles() {
  const controller = read(path.join(root, "site", "map-styles", "map-styles.js"));
  const setup = controller.slice(controller.indexOf("const fromHash ="), controller.indexOf("// Maps ---"));
  assert.ok(setup.includes("function openLinkedStyles()"), "the selection code is found");
  const page = pageData("en");
  const open = (hash, change) => new Function("D", "window", "document", "data", "allStyles", "areaById", "change", `${setup}
    change(state);
    manifest = {styles: allStyles};
    updateStyles(); openLinkedStyles(); keepSelection();
    return [state.a, state.b];`)(data, {location: {hash}}, {querySelectorAll: () => []}, page, page.styles, {}, change || (() => {}));
  for (const [a, b] of [["tmz", "opentopomap"], ["opentopomap", "tmz"], ["tmz", "freizeitkarte"], ["freizeitkarte", "tmz"], ["tmz", "luckymaps"], ["tmz", "maprando"], ["freizeitkarte", "opentopomap"]]) {
    assert.deepEqual(open(`#area=tokyo&style=${a}&compare=${b}&mode=split`), [a, b], `a link opens ${a} beside ${b}`);
  }
  assert.deepEqual(open(""), ["opentopomap", "freizeitkarte"], "no link: the default styles");
  assert.deepEqual(open("#style=tmz&compare=opentopomap", (state) => { state.a = "maprando"; }), ["maprando", "opentopomap"], "a style picked while waiting stays");
}

// While new tiles load, a faded copy of the last view covers the map; a map
// whose own style did not change keeps its tiles.
function testHeldView() {
  const controller = read(path.join(root, "site", "map-styles", "map-styles.js"));
  const code = controller.slice(controller.indexOf("  const HOLD_LIMIT ="), controller.indexOf("  function updateClip()"));
  assert.ok(code.includes("function rebuildLayers(hold)"), "the layer code is found");
  let timers = [];
  const run = (limit) => { const due = timers.filter((item) => item.ms <= limit); timers = timers.filter((item) => item.ms > limit); due.forEach((item) => item.fn()); };
  const events = (target) => Object.assign(target, {
    handlers: {},
    on(names, fn) { names.split(" ").forEach((name) => { this.handlers[name] = [...(this.handlers[name] || []).filter((item) => item !== fn), fn]; }); return this; },
    fire(name) { (this.handlers[name] || []).slice().forEach((fn) => fn()); },
  });
  const made = [];
  const L = {tileLayer: (url, options) => {
    const layer = events({url, options, loading: true, on_: null, isLoading() { return this.loading; }, addTo(map) { this.on_ = map; return this; }, remove() { this.on_ = null; }});
    made.push(layer);
    return layer;
  }};
  const newMap = () => {
    const stills = [];
    const inputs = {};
    const map = events({stills, inputs, getContainer: () => ({
      addEventListener: (type, fn) => { inputs[type] = fn; },
      querySelector: () => ({}),
      cloneNode: () => ({
        style: {}, classList: {add() {}}, removeAttribute() {}, setAttribute() {}, getBoundingClientRect() {},
        querySelector: () => ({style: {}}), remove() { stills.splice(stills.indexOf(this), 1); },
      }),
      after: (node) => stills.push(node),
    })});
    return map;
  };
  const mapA = newMap();
  const mapB = newMap();
  const state = {area: "zermatt", a: "one", b: "two", mode: "split"};
  const layers = {a: null, b: null, split: null};
  const rebuild = new Function("L", "D", "mapA", "mapB", "state", "layers", "manifest", "reduceMotion", "area", "boundsOf", "status", "refreshRelease", "updateClip", "setTimeout", "clearTimeout",
    `${code}\nreturn rebuildLayers;`)(L, {tileUrl: (_, place, style) => `${place}/${style}`}, mapA, mapB, state, layers, {}, {matches: false},
    () => ({zoom: [12, 16]}), () => null, () => "AVAILABLE", () => {}, () => {},
    (fn, ms) => { const item = {fn, ms}; timers.push(item); return item; }, (item) => { timers = timers.filter((other) => other !== item); });
  const loaded = (layer) => { layer.loading = false; layer.fire("load"); };

  rebuild(false);
  assert.deepEqual([mapA.stills.length, mapB.stills.length], [0, 0], "nothing to keep on the first view");
  made.forEach(loaded);
  run(200);

  const left = layers.a;
  state.b = "three";
  rebuild(true);
  assert.equal(layers.a, left, "another compared style leaves the other map alone");
  assert.equal(left.on_, mapA);
  assert.deepEqual([mapA.stills.length, mapB.stills.length], [0, 1], "only the changed map keeps its last view");
  state.b = "four";
  rebuild(true);
  assert.equal(mapB.stills.length, 1, "a quick second choice keeps one picture");
  run(200);
  assert.equal(mapB.stills.length, 1, "the picture stays while tiles load");
  loaded(layers.split);
  run(200);
  run(200);
  assert.equal(mapB.stills.length, 0, "loaded tiles replace the picture");

  state.area = "tokyo";
  rebuild(true);
  assert.deepEqual([mapA.stills.length, mapB.stills.length], [1, 1], "a new place keeps both");
  mapA.fire("zoomstart");
  run(200);
  assert.deepEqual([mapA.stills.length, mapB.stills.length], [1, 1], "the page's own zoom to the place does not end it");
  mapA.inputs.pointerdown();
  run(200);
  assert.deepEqual([mapA.stills.length, mapB.stills.length], [0, 0], "moving the map shows the live maps at once");

  made.filter((layer) => layer.on_).forEach(loaded);
  run(200);
  state.area = "zermatt";
  rebuild(true);
  assert.equal(mapB.stills.length, 1);
  run(3000);
  run(200);
  assert.equal(mapB.stills.length, 0, "a slow connection ends it after 3 s");
}

// The last view is copied before anything zooms the map to the new place: a
// closer zoom drops the old tiles, and then there is nothing left to copy.
function testHoldOrder() {
  const controller = read(path.join(root, "site", "map-styles", "map-styles.js"));
  const start = controller.indexOf("  function refresh({frame = false} = {}) {");
  const code = controller.slice(start, controller.indexOf("\n  }\n", start) + 4);
  assert.ok(start > 0 && code.includes("renderMode();"), "the refresh code is found");
  const steps = (mode, shown, options, framed = true) => {
    const done = [];
    const names = ["releaseViews", "renderMode", "frameArea", "rebuildLayers", "renderPlace", "renderStyles", "updateZoom", "updateHash"];
    new Function("framed", "stage", "state", "mapA", "mapB", "holdView", ...names, `${code}\nreturn refresh;`)(framed, {dataset: {mode: shown}}, {mode}, "A", "B",
      (map) => done.push(`hold ${map}`), ...names.map((name) => () => done.push(name)))(options);
    return done.slice(0, done.indexOf("rebuildLayers"));
  };
  assert.deepEqual(steps("split", "split", {frame: true}), ["hold A", "hold B", "renderMode", "frameArea"], "a new place: both maps are copied first");
  assert.deepEqual(steps("single", "single", {frame: true}), ["hold A", "renderMode", "frameArea"], "one map in view: one copy");
  assert.deepEqual(steps("split", "single", {frame: true}), ["releaseViews", "renderMode", "frameArea"], "another view: no copy");
  assert.deepEqual(steps("split", "split", {frame: true}, false), ["releaseViews", "renderMode", "frameArea"], "first view: no copy");
}

function testViewerHeight() {
  // The desktop map keeps its original height (80% of the
  // screen); a screen-minus-intro height made the map too short.
  const css = read(path.join(root, "site", "styles.css"));
  const rule = css.match(/\.map-styles-viewer \{[^}]*\}/);
  assert.ok(rule, "map viewer rule is missing");
  assert.match(rule[0], /height: clamp\(540px, 80vh, 840px\);/);
  // The style lists open upward from the bottom of the map; a native list could open past the screen edge.
  assert.match(css, /\.map-styles-select-list \{[^}]*bottom: calc\(100% \+ 12px\);/);
  assert.match(css, /\.map-styles-select-value \{[^}]*text-overflow: ellipsis;/);
  // On a phone the selectors name the maps: no wide arrow gap.
  const phone = css.match(/@media \(max-width: 720px\) \{\n  \.map-styles-frame[\s\S]*?\n\}/);
  assert.ok(phone, "phone map viewer rules are missing");
  assert.match(phone[0], /\.map-styles-select-button \{[^}]*width: 100%; padding: 8px 5px 8px 8px;/);
}

testHelpers();
testPages();
testController();
testLinkedStyles();
testHeldView();
testHoldOrder();
testViewerHeight();
console.log("Map styles page tests passed for all six locales.");
