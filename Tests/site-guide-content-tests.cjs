"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const baseUrl = "https://terento.app";
const slug = "guides/install-garmin-maps-mac/";
const locales = ["en", "de", "fr", "pl", "cs", "it"];
const breadcrumbNames = {
  en: ["Home", "Install third-party maps on Garmin from a Mac"],
  de: ["Startseite", "Drittanbieter-Karten auf Garmin vom Mac installieren"],
  fr: ["Accueil", "Installer des cartes tierces sur Garmin depuis un Mac"],
  pl: ["Strona główna", "Instalowanie map innych firm na Garminie z Maca"],
  cs: ["Domů", "Instalace map třetích stran do Garminu z Macu"],
  it: ["Home", "Installare mappe di terze parti su Garmin da Mac"],
};
const localePath = (locale, suffix) => locale === "en" ? "/" + (suffix || "") : "/" + locale + "/" + (suffix || "");
const read = (file) => fs.readFileSync(file, "utf8");
const guideFile = (locale) => path.join(root, "site", locale === "en" ? slug : path.join(locale, slug), "index.html");
const metadata = JSON.parse(read(path.join(root, "site", "metadata.json")));
const release = JSON.parse(read(path.join(root, "site", "updates", "macos-arm64.json")));
const guideContentReviewed = fs.readFileSync(path.join(__dirname, "..", "scripts", "build-guide-pages.py"), "utf8").match(/^GUIDE_CONTENT_REVIEWED = "([^"]+)"/m)[1];
const metadataByPath = new Map(metadata.pages.map((page) => [page.path, page]));
const downloadLabels = {
  en: "Download for Mac",
  de: "Für Mac herunterladen",
  fr: "Télécharger pour Mac",
  pl: "Pobierz na Maca",
  cs: "Stáhnout pro Mac",
  it: "Scarica per Mac",
};

const availabilityHelp = {
  "en": "Install or Update is unavailable",
  "de": "Installieren oder Aktualisieren ist nicht verfügbar",
  "fr": "L’installation ou la mise à jour est indisponible",
  "pl": "Instalacja lub aktualizacja jest niedostępna",
  "cs": "Instalace nebo aktualizace není dostupná",
  "it": "L’installazione o l’aggiornamento non è disponibile"
};

function visibleText(fragment) {
  return fragment.replace(/<[^>]+>/g, "").replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&apos;/g, "'").replace(/\s+/g, " ").trim();
}

function jsonLd(source, file) {
  const match = source.match(/<script\b[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/i);
  assert.ok(match, file + ": JSON-LD block");
  return JSON.parse(match[1].trim());
}

function oneEntity(data, type, file) {
  const entities = data["@graph"].filter((item) => item["@type"] === type);
  assert.equal(entities.length, 1, file + ": one " + type + " entity");
  return entities[0];
}

for (const locale of locales) {
  const file = guideFile(locale);
  const source = read(file);
  assert.ok(source.includes(availabilityHelp[locale]), `${locale}: availability troubleshooting`);
  const publicPath = localePath(locale, slug);
  const page = metadataByPath.get(publicPath);
  assert.ok(page, locale + ": metadata entry");
  assert.ok(source.includes('<html lang="' + locale + '"') && source.includes('data-page="guide"'), locale + ": localized guide html");
  assert.ok(source.includes("<title>" + page.title + "</title>"), locale + ": title");
  assert.ok(source.includes('<meta name="description" content="' + page.description + '">'), locale + ": description");
  assert.ok(source.includes('href="' + baseUrl + publicPath + '"'), locale + ": canonical");
  assert.equal((source.match(/hreflang=/g) || []).length, 7, locale + ": hreflang");
  assert.ok(source.includes('hreflang="x-default" href="' + baseUrl + "/" + slug + '"'), locale + ": x-default");
  assert.equal((source.match(/<h1>/g) || []).length, 1, locale + ": one H1");
  assert.match(source, /<h1>[^<]+<\/h1>/);
  assert.match(source, /<h2 id="before-you-start-title">[^<]+<\/h2>/);
  assert.match(source, /Apple Silicon/);
  assert.match(source, /macOS 13/);
  assert.match(source, /USB/);
  const needs = source.match(/<div class="guide-needs"><ul class="checklist">([\s\S]*?)<\/ul>/)?.[1];
  assert.ok(needs, locale + ": what-you-need checklist");
  assert.ok((needs.match(/<li>/g) || []).length >= 3, locale + ": at least three requirements");
  assert.doesNotMatch(source, /class="guide-actions"|class="guide-meta"|Last reviewed|Zuletzt geprüft|Dernière vérification|Ostatni przegląd|Naposledy ověřeno|Ultima verifica/);
  assert.match(source, /1–2 minutes?|1–2 Minuten|1 à 2 minutes|1–2 minuty|1–2 minuti/);
  assert.match(source, /Choose from the catalog|Aus dem Katalog wählen|Choisir dans le catalogue|Wybierz z katalogu|Vybrat z katalogu|Scegli dal catalogo/);
  assert.match(source, /\.img/ , locale + ": local map import guidance");
  assert.match(source, /Choose a provider and a region from the catalog|Wähle einen Anbieter und eine Region aus dem Katalog|Choisissez un fournisseur et une région dans le catalogue|Wybierz dostawcę i region z katalogu|Vyberte poskytovatele a oblast z katalogu|Scegli un provider e una regione dal catalogo/ , locale + ": active provider catalog guidance");
  assert.doesNotMatch(source, /four map providers|vier Kartenanbieter|quatre fournisseurs|czterech dostawców|čtyř poskytovatelů|quattro provider/ , locale + ": no fixed provider count");
  assert.doesNotMatch(source, /free storage|freier Speicher|espace libre|wolnego miejsca|volného místa|spazio libero|Not enough storage|Nicht genügend Speicher|Espace de stockage insuffisant|Za mało miejsca|Nedostatek úložiště|Spazio insufficiente/i, locale + ": no storage copy");
  assert.match(source, /map-selected-1600\.avif\?v=20261223-app-screens-v5[^\n]*width="2358" height="1575"/);
  assert.match(source, /maps-done-1600\.avif\?v=20261223-app-screens-v5[^\n]*width="2358" height="1575"/);
  assert.match(source, /your-garmin-1600\.avif\?v=20261223-app-screens-v5[^\n]*width="2358" height="1575"/);
  assert.equal((source.match(/<li class="guide-step[" ]/g) || []).length, 4, locale + ": four ordered steps");
  assert.match(source, /<nav class="chips guide-v2-switch"[^>]*>[\s\S]*?aria-current="page"[^>]*data-umami-event="guide-link-click"/, locale + ": guide switch marks the current guide");
  assert.equal((source.match(/<nav class="chips guide-v2-switch"[^>]*>([\s\S]*?)<\/nav>/)[1].match(/class="chip guide-v2-switch-link"/g) || []).length, 3, locale + ": switch links watch, Edge and Linux guides");
  assert.doesNotMatch(source, /HowTo|aria-hidden="true">→/, locale + ": no HowTo schema or arrow glyphs");
  assert.match(source, /<ol class="guide-timeline steps">/);
  assert.match(source, /<ol class="guide-substeps">/);
  assert.doesNotMatch(source, /class="guide-step-note"/);
  assert.equal([...source.matchAll(/<li><h4>[^<]+<\/h4><p>[^<]+<\/p><\/li>/g)].length, 2, locale + ": two install choices");
  assert.doesNotMatch(source, /class="guide-progress"|data-guide-progress/);
  for (const section of ["before-you-start", "steps", "troubleshooting"]) {
    assert.match(source, new RegExp(`id="${section}"`), `${locale}: progress target ${section}`);
  }
  assert.doesNotMatch(source, /\/guide-progress\.js\?v=/);
  assert.match(source, /\/reading-state\.js\?v=20260902-reading-state/);
  assert.equal((source.match(/class="guide-screenshot"/g) || []).length, 3, locale + ": three screenshots");
  assert.match(source, /your-garmin|install-maps|maps-done/);
  assert.doesNotMatch(source, /manage-maps|ready-to-install|object IDs?|MTP object trees?|transaction internals?|\/GARMIN|gmappmap\.img|gmaptz\.img|D\*\.img|hashes/i);
  assert.match(source, /<a class="text-link" href="mailto:hello&#64;terento\.app\?subject=Terento%20installation%20issue" data-umami-event="support-link-click" data-umami-event-location="guide-map-not-visible" data-umami-event-channel="email">hello&#64;terento\.app<\/a>/);
  assert.equal((source.match(/data-umami-event="support-link-click"/g) || []).length, 1, locale + ": one Guide support email event");
  assert.doesNotMatch(source, /mailto:hello@terento\.app/);
  assert.doesNotMatch(source, /mailto:hello@terento\.app\?subject=Terento%20installation%20issue/);
  assert.equal((source.match(/data-umami-event-location="guide-hero"/g) || []).length, 1, locale + ": one guide download CTA");
  // One primary button component everywhere: icon + "Download for Mac".
  const downloadButtons = [...source.matchAll(/<a class="download-action download-action--store"[^>]*data-umami-event-location="guide-hero"><svg class="download-action-icon"[\s\S]*?<\/svg><span>([^<]+)<\/span><\/a>/g)];
  assert.equal(downloadButtons.length, 1, locale + ": one rendered download button");
  for (const button of downloadButtons) assert.equal(button[1].trim(), downloadLabels[locale], locale + ": download button label");
  assert.match(source, /<p class="hero-actions guide-hero-action"><a class="download-action download-action--store"[^>]*data-umami-event-location="guide-hero"/, locale + ": download CTA in the guide intro");
  // One closing .cta-band; its title is a <p>, never a heading.
  assert.equal((source.match(/data-umami-event="download-cta-click" data-umami-event-location="guide-bottom"/g) || []).length, 1, locale + ": one closing call to action");
  assert.match(source, /<div class="cta-band end-cta"><div class="cta-band__copy"><p class="cta-band__title">/, locale + ": closing band title is a paragraph");
  assert.doesNotMatch(source, /guide-bottom-title/);
  assert.match(source, /data-umami-event="compatibility-link-click" data-umami-event-location="guide-preflight"/);
  assert.doesNotMatch(source, /guide-support-actions/);
  assert.doesNotMatch(source, /[?&]utm_/i);
  assert.doesNotMatch(source, /Written by|Byline|Gediminas|author photo/i);
  assert.doesNotMatch(source, /https:\/\/support\.garmin\.com|https:\/\/support\.apple\.com/);
  assert.doesNotMatch(source, /does not replace Garmin Express|ersetzt Garmin Express nicht|ne remplace pas Garmin Express|nie zastępuje Garmin Express|nenahrazuje Garmin Express|non sostituisce Garmin Express/i);
  assert.doesNotMatch(source, /class="breadcrumbs"|<nav\b[^>]*(?:breadcrumb|Brotkrümel|Fil d’Ariane|Okruszki|Drobečková)/i, locale + ": no visible Guide breadcrumb navigation");

  const data = jsonLd(source, file);
  assert.equal(data["@context"], "https://schema.org");
  const article = oneEntity(data, "Article", file);
  assert.equal(article.datePublished, "2026-08-28T00:00:00Z", `${file}: ISO publication datetime`);
  assert.equal(article.dateModified, `${[release.publishedAt, guideContentReviewed].sort().at(-1)}T00:00:00Z`, `${file}: ISO modified datetime, the later of release and content review`);
  assert.deepEqual(oneEntity(data, "Organization", file), {
    "@type": "Organization",
    "@id": baseUrl + "/#organization",
    name: "Terento",
    url: baseUrl + "/",
    logo: baseUrl + "/assets/logo-sky.svg",
    sameAs: ["https://github.com/VooZ2/terento"],
  }, `${file}: organization identity`);
  assert.equal(article.author["@id"], baseUrl + "/#organization");
  assert.equal(article.publisher["@id"], baseUrl + "/#organization");
  assert.equal(article.about["@id"], baseUrl + "/#software");
  assert.equal(article.inLanguage, locale);
  assert.equal(article.mainEntityOfPage["@id"], baseUrl + publicPath);
  assert.deepEqual(
    oneEntity(data, "BreadcrumbList", file).itemListElement.map(({ "@type": type, position, name, item }) => ({ type, position, name, item })),
    [
      { type: "ListItem", position: 1, name: breadcrumbNames[locale][0], item: baseUrl + localePath(locale) },
      { type: "ListItem", position: 2, name: breadcrumbNames[locale][1], item: baseUrl + publicPath },
    ],
    locale + ": two-item localized BreadcrumbList"
  );
  assert.equal(data["@graph"].filter((item) => item["@type"] === "FAQPage").length, 0, locale + ": Guide has no FAQ schema");
  assert.doesNotMatch(source, /<section class="guide-faq"\b|id="faq"/i, locale + ": Guide FAQ section removed");
  assert.doesNotMatch(source, /guide-faq-link|id="faq-help"|id="context"/);
}

for (const locale of locales) {
  const guideIndex = locale === "en"
    ? path.join(root, "site", "guides", "index.html")
    : path.join(root, "site", locale, "guides", "index.html");
  assert.equal(fs.existsSync(guideIndex), false, locale + ": no artificial Guides index page");
}

assert.match(read(path.join(root, "site", "site-shell.js")), /guides\/install-garmin-maps-mac\//);
for (const locale of locales) {
  const prefix = locale === "en" ? "" : locale + "/";
  for (const relative of [prefix + "index.html", prefix + "about/index.html", prefix + "download/index.html", prefix + "compatibility/index.html", prefix + slug + "index.html"]) {
    const source = read(path.join(root, "site", relative));
    const route = relative.includes("about") ? "about/" : relative.includes("compatibility") ? "compatibility/" : relative.includes("download") ? "download/" : relative.includes("guides/") ? slug : "";
    const rootPath = localePath(locale);
    const primary = source.match(/<nav class="primary-nav"[^>]*>([\s\S]*?)<\/nav>/)?.[1];
    const footer = source.match(/<nav class="footer-nav"[^>]*>([\s\S]*?)<\/nav>/)?.[1];
    assert.ok(primary && footer, relative + ": static shell navs");
    const hrefs = (fragment) => [...fragment.matchAll(/<a[^>]*href="([^"]+)"/g)].map((match) => match[1]);
    assert.deepEqual(hrefs(primary).slice(0, 5), [rootPath + "compatibility/", rootPath + "map-styles/", rootPath + slug, rootPath + "about/", rootPath + "download/"], relative + ": primary nav");
    assert.deepEqual(hrefs(footer), [rootPath + "download/", rootPath + "install/", rootPath + "map-styles/", rootPath + "compatibility/", rootPath + "guides/install-garmin-maps-mac/", rootPath + "guides/install-garmin-maps-edge-mac/", rootPath + "guides/install-garmin-maps-linux/", rootPath + "guides/troubleshooting/", rootPath + "#faq", rootPath + "about/", "/legal/", "/privacy/"], relative + ": footer nav");
    assert.match(source, /class="footer-support-link"[^>]*href="https:\/\/buymeacoffee\.com\/vooz2"/);
    const languageOptions = source.match(/<div class="language-options">([\s\S]*?)<\/div>/)?.[1];
    assert.ok(languageOptions, relative + ": language options");
    for (const candidate of locales) assert.ok(languageOptions.includes('href="' + localePath(candidate, route) + '"'), relative + ": language route");
    const mainPrimary = primary.split('<span class="language-switcher">')[0];
    if (route === "about/" || route === "compatibility/" || route === "download/" || route === slug) assert.match(mainPrimary, /aria-current="page"/);
    if (route !== "about/" && route !== "compatibility/" && route !== "download/" && route !== slug) assert.doesNotMatch(mainPrimary, /aria-current="page"/);
  }
  const prefixPath = prefix;
  const home = read(path.join(root, "site", prefixPath + "index.html"));
  const download = read(path.join(root, "site", prefixPath + "download/index.html"));
  const compatibility = read(path.join(root, "site", prefixPath + "compatibility/index.html"));
  assert.match(home, /guides\/install-garmin-maps-mac/);
  assert.ok(download.includes('href="' + localePath(locale, slug) + '"'), locale + ": Download guide link");
  assert.ok(compatibility.includes('href="' + localePath(locale, slug) + '"'), locale + ": Compatibility guide link");
}
const sitemap = read(path.join(root, "site", "sitemap.xml"));
for (const locale of locales) assert.ok(sitemap.includes(baseUrl + localePath(locale, slug)), locale + ": sitemap guide URL");
assert.doesNotMatch(sitemap, /utm_|#/i);
assert.match(read(path.join(root, "README.md")), /Mac installation guide/);
const styles = read(path.join(root, "site", "styles.css"));
assert.doesNotMatch(styles, /\.guide-content\s*\{[^}]*max-width\s*:/s, "Guide must use the shared shell width");
assert.match(styles, /\.guide-step\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\) 72px minmax\(300px, \.9fr\)/s);
assert.match(styles, /\.guide-step-copy\s*\{[^}]*grid-column:\s*3/s);
assert.match(styles, /\.guide-screenshot\s*\{[^}]*grid-column:\s*1/s);
assert.match(styles, /\.guide-step-content\s*\{[^}]*display:\s*contents/s);
assert.doesNotMatch(styles, /zigzag|zig-zag/i);
assert.match(styles, /\.guide-substeps\s*\{/);
assert.doesNotMatch(styles, /\.guide-progress\s*\{/);
const shell = read(path.join(root, "site", "site-shell.js"));
assert.doesNotMatch(shell, /replaceWith|createContextualFragment/, "Shared navigation uses generated HTML");
const pageLanguageScript = read(path.join(root, "site", "page-language.js"));
assert.match(pageLanguageScript, /document\.addEventListener\("click"/);
for (const file of ["site/legal/index.html", "site/privacy/index.html"]) {
  const source = read(path.join(root, file));
  assert.match(source, /data-page="(?:legal|privacy)"/);
  const scripts = [...source.matchAll(/<script defer src="([^"]+)"/g)].map((match) => match[1]);
  const controller = "/page-language.js?v=20261015-shared-page-language-v3";
  const copy = `/${file.split("/")[1]}-language.js?v=20261015-shared-page-language-v3`;
  assert.equal(scripts.filter((src) => src === controller).length, 1);
  assert.equal(scripts.filter((src) => src === copy).length, 1);
  assert.ok(scripts.findIndex((src) => src.startsWith("/language.js?")) < scripts.indexOf(controller));
  assert.equal(scripts.indexOf(copy), scripts.indexOf(controller) + 1);
  const primary = source.match(/<nav class="primary-nav"[^>]*>([\s\S]*?)<\/nav>/)?.[1];
  assert.ok(primary, file + ": static shell nav");
  assert.deepEqual([...primary.matchAll(/<a[^>]*href="([^"]+)"/g)].slice(0, 5).map((match) => match[1]), ["/compatibility/", "/map-styles/", "/guides/install-garmin-maps-mac/", "/about/", "/download/"], file + ": primary nav");
}
// Exercise in-page switching after the shell replaces every language link.
const vm = require("node:vm");
function checkLanguageControls(markup, inPage) {
  const controls = [...markup.matchAll(/<(a|button) class="language-option"([^>]+)>/g)];
  assert.equal(controls.length, 12, "Six desktop and six mobile language choices");
  for (const [index, [, tag, attributes]] of controls.entries()) {
    // Umami's capture listener explicitly navigates tracked anchors even when
    // another handler prevents default. Buttons keep tracking without a URL.
    assert.equal(tag, inPage ? "button" : "a");
    if (inPage) {
      assert.match(attributes, /type="button"/);
      assert.doesNotMatch(attributes, /href=/);
    } else assert.match(attributes, /href="\//);
    assert.match(attributes, new RegExp(`data-language-switch="${locales[index % 6]}"`));
    assert.match(attributes, /data-umami-event="language-switch-click"/);
    assert.match(attributes, /data-umami-event-location="(?:header|mobile)-language"/);
  }
}
for (const pageName of ["legal", "privacy", "home", "guide"]) {
  const inPage = pageName === "legal" || pageName === "privacy";
  const file = pageName === "home" ? "index.html" : pageName === "guide" ? `${slug}index.html` : `${pageName}/index.html`;
  const source = read(path.join(root, "site", file));
  checkLanguageControls(source, inPage);

}
// Exercise generated translations against existing nodes; switching must preserve node identity.
{
  const source = read(path.join(root, "site/legal/index.html"));
  const translations = JSON.parse(source.match(/id="shell-translations">([\s\S]*?)<\/script>/)[1]);
  const nodes = new Map();
  const makeNode = (dataset = {}) => ({dataset, attributes: {}, events: {},
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name]; },
    addEventListener(name, action) { this.events[name] = action; },
    focus() { this.focused = true; },
  });
  const menu = makeNode({menuLabel: "Menu", closeLabel: "Close menu"});
  const mobile = makeNode();
  for (const key of ["guide", "troubleshooting", "download", "privacy"]) {
    const node = makeNode({shellCopy: key, shellRoute: key});
    nodes.set(key, node);
  }
  const installer = makeNode();
  const aria = makeNode({shellAria: "primary"});
  const home = makeNode();
  const code = makeNode();
  const name = makeNode();
  const events = {};
  const htmlRoot = {classList: {toggle(key, value) { this[key] = value; }}};
  const document = {
    documentElement: htmlRoot,
    querySelector(selector) { return {".menu-toggle": menu, ".mobile-nav": mobile, "#shell-translations": {textContent: JSON.stringify(translations)}}[selector]; },
    querySelectorAll(selector) { return {"[data-shell-copy]": [...nodes.values()], "[data-shell-route]": [nodes.get("guide"), nodes.get("troubleshooting"), nodes.get("download")], '[data-shell-copy="web_installer"]': [installer], "[data-shell-aria]": [aria], "[data-shell-root]": [home], ".language-code": [code], ".mobile-language-label": [name]}[selector] || []; },
    addEventListener(name, action) { events[name] = action; },
  };
  const window = {location: new URL("https://terento.app/legal/")};
  vm.runInNewContext(shell, {document, window});
  for (const locale of locales) {
    window.TerentoLanguageMenu.update(locale);
    const prefix = locale === "en" ? "/" : `/${locale}/`;
    assert.equal(nodes.get("guide").textContent, translations[locale].guide);
    assert.equal(nodes.get("guide").href, prefix + "guides/install-garmin-maps-mac/");
    assert.equal(nodes.get("download").href, prefix + "download/");
    assert.equal(nodes.get("troubleshooting").textContent, translations[locale].troubleshooting);
    assert.equal(nodes.get("troubleshooting").href, prefix + "guides/troubleshooting/");
    assert.equal(aria.attributes["aria-label"], translations[locale].primary);
    assert.equal(home.href, prefix);
    assert.equal(installer.href, prefix + "install/");
    assert.equal(code.textContent, locale.toUpperCase());
    assert.equal(name.textContent, translations[locale].name);
    menu.events.click();
    assert.equal(mobile.hidden, false);
    events.keydown({key: "Escape"});
    assert.equal(mobile.hidden, true);
    assert.equal(menu.focused, true);
    assert.equal(htmlRoot.classList["mobile-menu-open"], false);
    menu.events.click();
    mobile.events.click({target: {closest() { return nodes.get("guide"); }}});
    assert.equal(mobile.hidden, true);
  }
}
const pageTitles = {
  legal: ["Legal notices", "Rechtliche Hinweise", "Mentions légales", "Informacje prawne", "Právní informace", "Note legali"],
  privacy: ["Privacy", "Datenschutz", "Confidentialité", "Prywatność", "Soukromí", "Privacy"],
};
for (const pageName of ["legal", "privacy"]) {
  for (const preference of [null, "invalid", ...locales, "unavailable"]) {
    let saved = preference;
    const nodes = new Map();
    const node = (selector) => {
      if (!nodes.has(selector)) nodes.set(selector, {dataset: {}, setAttribute(name, value) { this[name] = value; }});
      return nodes.get(selector);
    };
    const events = {};
    let links = [];
    const document = {
      documentElement: {}, querySelector: node,
      querySelectorAll(selector) { return selector === "[data-language-switch]" ? links : [node(selector)]; },
      addEventListener(type, callback) { assert.equal(events[type], undefined); events[type] = callback; },
    };
    node("[data-i18n]").dataset.i18n = "privacy";
    node("[data-i18n-aria]").dataset.i18nAria = "languageSelection";
    const window = {
      localStorage: {
        getItem() { if (preference === "unavailable") throw Error("Storage denied"); return saved; },
        setItem(key, value) { if (preference === "unavailable") throw Error("Storage denied"); assert.equal(key, "terento-language"); saved = value; },
      },
      TerentoLanguageMenu: {update() {
        links = locales.map((language) => ({
          dataset: {languageSwitch: language},
          toggleAttribute(name, enabled) { this[name] = enabled; },
        }));
      }},
    };
    const context = vm.createContext({document, window});
    vm.runInContext(pageLanguageScript, context);
    vm.runInContext(read(path.join(root, "site", `${pageName}-language.js`)), context);
    const check = (language) => {
      assert.equal(node(".page-lang").dataset.pageLanguage, language);
      assert.equal(document.documentElement.lang, language);
      assert.equal(document.title, `${pageTitles[pageName][locales.indexOf(language)]} — Terento`);
      assert.equal(node('meta[property="og:title"]').content, document.title);
      assert.equal(node('meta[name="twitter:title"]').content, document.title);
      assert.equal(node('meta[property="og:locale"]').content, {en:"en_US", de:"de_DE", fr:"fr_FR", pl:"pl_PL", cs:"cs_CZ", it:"it_IT"}[language]);
      assert.ok(node('meta[name="description"]').content.length > 20);
      assert.equal(node('meta[property="og:description"]').content, node('meta[name="description"]').content);
      assert.equal(node('meta[name="twitter:description"]').content, node('meta[name="description"]').content);
      assert.ok(node("[data-i18n]").textContent);
      assert.ok(node("[data-i18n-aria]")["aria-label"]);
      assert.deepEqual(links.filter((link) => link["aria-current"]).map((link) => link.dataset.languageSwitch), [language]);
    };
    check(locales.includes(preference) ? preference : "en");
    for (const language of [...locales, ...locales].reverse()) {
      const link = links.find((candidate) => candidate.dataset.languageSwitch === language);
      let prevented = false;
      events.click({target: {closest: () => link}, preventDefault() { prevented = true; }});
      assert.ok(prevented);
      check(language);
      if (preference !== "unavailable") assert.equal(saved, language);
    }
    events.click({target: {closest: () => null}, preventDefault() { assert.fail("Unrelated clicks must navigate normally"); }});
  }
}
// Troubleshooting guide: the app opens /guides/troubleshooting/#<anchor>, so
// every locale must render exactly these section ids in this order.
const troubleshootingSlug = "guides/troubleshooting/";
const troubleshootingAnchors = [
  "connect-watch", "garmin-busy", "multiple-garmin", "usb-mode", "connection-timeout",
  "watch-not-responding", "model-not-enabled", "couldnt-check", "catalog-unavailable",
  "download-failed", "mac-storage", "watch-storage", "leftover-map", "update-remove", "send-report",
];
assert.equal(new Set(troubleshootingAnchors).size, 15);
// Search-intent headings: each section is named after the symptom people search for.
const englishTroubleshootingHeadings = [
  "Garmin watch not showing up on Mac",
  "Garmin Express or another app is using the watch",
  "More than one Garmin device connected",
  "Garmin watch not recognized: USB mode (MTP)",
  "Garmin watch detected but not ready",
  "Garmin watch stopped responding",
  "Map installation not available for this Garmin model",
  "Terento couldn’t check your Garmin watch",
  "Garmin map list won’t load or Terento needs an update",
  "Garmin map download failed",
  "Not enough space on the Mac to download the map",
  "Not enough space for Garmin maps on the watch",
  "Map installation failed: leftover map on the watch",
  "Map update or removal takes a long time",
  "How to report a problem with Terento",
];
const guideTroubleshootingLinks = ["connect-watch", "garmin-busy", "usb-mode", "catalog-unavailable", "download-failed", "leftover-map", "send-report"];
const troubleshootingHeadingsByLocale = new Map();
const shellNav = (source, navClass) => source.match(new RegExp(`<nav class="${navClass}"[^>]*>([\\s\\S]*?)<\\/nav>`))?.[1];
const decodeHeading = (value) => value.replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&");
const troubleshootingDir = (locale) => path.join(root, "site", locale === "en" ? troubleshootingSlug : path.join(locale, troubleshootingSlug));
const llms = read(path.join(root, "site", "llms.txt"));
assert.ok(llms.includes(`](${baseUrl}/${troubleshootingSlug})`), "llms.txt lists the Troubleshooting guide");
const troubleshootingTitles = new Set();
for (const locale of locales) {
  const file = path.join(troubleshootingDir(locale), "index.html");
  const source = read(file);
  const publicPath = localePath(locale, troubleshootingSlug);
  const page = metadataByPath.get(publicPath);
  assert.ok(page, `${locale}: troubleshooting metadata entry`);
  assert.notEqual(page.indexable, false, `${locale}: troubleshooting guide is indexable`);
  troubleshootingTitles.add(page.title);
  assert.ok(source.includes(`<html lang="${locale}"`) && source.includes('data-page="troubleshooting"'), `${locale}: localized troubleshooting html`);
  assert.ok(source.includes(`<title>${page.title}</title>`), `${locale}: troubleshooting title`);
  assert.ok(source.includes(`<link rel="canonical" href="${baseUrl}${publicPath}">`), `${locale}: troubleshooting canonical`);
  assert.equal((source.match(/hreflang=/g) || []).length, 7, `${locale}: troubleshooting hreflang`);
  assert.ok(source.includes(`hreflang="x-default" href="${baseUrl}/${troubleshootingSlug}"`), `${locale}: troubleshooting x-default`);
  assert.equal((source.match(/<h1>/g) || []).length, 1, `${locale}: one troubleshooting H1`);

  const ids = [...source.matchAll(/<section class="troubleshooting-item" id="([^"]+)"/g)].map((match) => match[1]);
  assert.deepEqual(ids, troubleshootingAnchors, `${locale}: the 15 troubleshooting anchors`);
  for (const anchor of troubleshootingAnchors) {
    assert.equal((source.match(new RegExp(`\\sid="${anchor}"`, "g")) || []).length, 1, `${locale}: unique #${anchor}`);
  }
  const sections = [...source.matchAll(/<section class="troubleshooting-item" id="([^"]+)"[^>]*>([\s\S]*?)<\/section>/g)];
  assert.equal(sections.length, 15, `${locale}: troubleshooting sections`);
  const headings = sections.map(([, anchor, body]) => decodeHeading(body.match(new RegExp(`<h3 id="${anchor}-title">([^<]+)</h3>`))?.[1] || ""));
  troubleshootingHeadingsByLocale.set(locale, headings);
  assert.equal(new Set(headings).size, 15, `${locale}: distinct troubleshooting headings`);
  if (locale === "en") assert.deepEqual(headings, englishTroubleshootingHeadings, "en: search-intent troubleshooting headings");
  headings.forEach((heading, index) => {
    if (!["model-not-enabled", "couldnt-check", "catalog-unavailable", "mac-storage", "leftover-map", "update-remove", "send-report"].includes(troubleshootingAnchors[index])) {
      assert.match(heading, /Garmin/, `${locale}: #${troubleshootingAnchors[index]} heading names Garmin`);
    }
  });
  const sectionText = Object.fromEntries(sections.map(([, anchor, body]) => [anchor, visibleText(body)]));
  for (const app of ["Garmin Express", "Android File Transfer", "OpenMTP"]) {
    assert.ok(sectionText["garmin-busy"].includes(app), `${locale}: #garmin-busy names ${app}`);
  }
  assert.ok(sectionText["garmin-busy"].split(/[.:!?]\s/)[0].includes("Garmin Express"), `${locale}: #garmin-busy answers first`);
  assert.match(sectionText["usb-mode"], /\(MTP\)[\s\S]*\bMTP\b/, `${locale}: #usb-mode names the watch's MTP setting`);
  for (const [anchor, text] of Object.entries(sectionText)) {
    if (anchor !== "usb-mode" && anchor !== "garmin-busy") assert.doesNotMatch(text, /\bMTP\b/, `${locale}: #${anchor} avoids MTP jargon`);
  }
  for (const [, anchor, body] of sections) {
    assert.match(body, new RegExp(`<h3 id="${anchor}-title">[^<]+</h3>`), `${locale}: #${anchor} heading`);
    assert.match(body, /<p class="troubleshooting-answer">[^<]+/, `${locale}: #${anchor} one-line answer first`);
    const steps = body.match(/<ol class="troubleshooting-steps steps steps--compact">([\s\S]*?)<\/ol>/)?.[1] || "";
    assert.ok((steps.match(/<li>/g) || []).length >= 2, `${locale}: #${anchor} short steps`);
  }
  for (const [, target] of source.matchAll(/href="#([^"]+)"/g)) {
    // The symptom picker also links the H2 sections (Garmin Edge and the topic groups).
    const sectionTarget = new RegExp(`<section class="(?:troubleshooting|guide-preflight)" id="${target}"`).test(source);
    assert.ok(target === "main-content" || troubleshootingAnchors.includes(target) || sectionTarget, `${locale}: in-page link #${target}`);
  }
  const main = visibleText(source.match(/<main\b[\s\S]*?<\/main>/)[0]);
  assert.doesNotMatch(main, /\bIMG\b|\.img|\/GARMIN|object (?:handle|ID)|libmtp|manifest/i, `${locale}: outcome language without device internals`);
  const outsideMtpSections = visibleText(source.match(/<main\b[\s\S]*?<\/main>/)[0].replace(/<section class="troubleshooting-item" id="(?:usb-mode|garmin-busy)"[\s\S]*?<\/section>/g, "")
    // The topic index repeats the section titles, including the USB-mode one.
    .replace(/<nav class="troubleshooting-toc[^"]*"[\s\S]*?<\/nav>/, ""));
  assert.doesNotMatch(outsideMtpSections, /\bMTP\b/, `${locale}: MTP only in the USB-mode and app-conflict sections`);
  // Every picker card is one title (linking its section) and one line, no link lists.
  const picker = source.match(/<nav class="troubleshooting-toc[^"]*"[\s\S]*?<\/nav>/)?.[0] || "";
  const pickCards = [...picker.matchAll(/<div class="card troubleshooting-pick"><p class="troubleshooting-pick-title"><a href="#([a-z-]+)"[^>]*>[^<]+<\/a><\/p><p class="troubleshooting-pick-line">[^<]+<\/p><\/div>/g)];
  assert.equal(pickCards.length, 6, `${locale}: six picker cards, each a title and one line`);
  assert.equal((picker.match(/<a\b/g) || []).length, 6, `${locale}: one link per picker card`);
  assert.doesNotMatch(picker, /<ul|<li/, `${locale}: no link lists in the picker`);
  assert.doesNotMatch(source, /Send report to Terento|TR-[A-Z0-9]{6}|TODO/i, `${locale}: no unreleased support-report claims`);
  assert.doesNotMatch(main, /\bresum|min left|Request support|automatic(?:ally)? reconnect/i, `${locale}: no unreleased resume, estimate or reconnect claims`);
  assert.match(main, /Report issue/, `${locale}: current GitHub report flow`);
  assert.match(source, /href="mailto:hello&#64;terento\.app\?subject=Terento%20installation%20issue" data-umami-event="support-link-click" data-umami-event-location="troubleshooting-send-report" data-umami-event-channel="email"/, `${locale}: email fallback`);
  assert.ok(sitemap.includes(`<loc>${baseUrl}${publicPath}</loc>`), `${locale}: sitemap troubleshooting URL`);
  const markdown = read(path.join(troubleshootingDir(locale), "index.md"));
  assert.ok(markdown.includes(`canonical: ${baseUrl}${publicPath}`), `${locale}: troubleshooting Markdown representation`);
  assert.equal((markdown.match(/^### /gm) || []).length, 15, `${locale}: Markdown keeps the 15 sections`);

  const data = jsonLd(source, file);
  const article = oneEntity(data, "Article", file);
  assert.equal(article.inLanguage, locale);
  assert.equal(article.mainEntityOfPage["@id"], baseUrl + publicPath);
  assert.deepEqual(
    oneEntity(data, "BreadcrumbList", file).itemListElement.map(({ position, item }) => ({ position, item })),
    [{ position: 1, item: baseUrl + localePath(locale) }, { position: 2, item: baseUrl + publicPath }],
    `${locale}: troubleshooting BreadcrumbList`,
  );

  const primary = source.match(/<nav class="primary-nav"[^>]*>([\s\S]*?)<\/nav>/)?.[1];
  assert.ok(primary, `${locale}: troubleshooting static shell`);
  // Every guide page (watch, Edge, Linux, Troubleshooting) marks "Guide" as current.
  assert.equal((primary.split('<span class="language-switcher">')[0].match(/aria-current="page"/g) || []).length, 1, `${locale}: one nav item is current`);
  assert.match(primary, /data-shell-route="guide" aria-current="page"/, `${locale}: Guide is the current nav item on Troubleshooting`);
  const languageOptions = source.match(/<div class="language-options">([\s\S]*?)<\/div>/)?.[1];
  for (const candidate of locales) assert.ok(languageOptions.includes(`href="${localePath(candidate, troubleshootingSlug)}"`), `${locale}: troubleshooting language route`);

  const guide = read(guideFile(locale));
  assert.match(guide, new RegExp(`<a class="text-link" href="${publicPath}" data-umami-event="guide-link-click" data-umami-event-location="guide-troubleshooting">`), `${locale}: install guide links the troubleshooting guide`);
  assert.deepEqual(
    [...guide.matchAll(new RegExp(`<a href="${publicPath}#([a-z-]+)" data-umami-event="guide-link-click" data-umami-event-location="guide-troubleshooting-([a-z-]+)">([^<]+)</a>`, "g"))].map(([, anchor, location, label]) => {
      assert.equal(location, anchor, `${locale}: guide help link location #${anchor}`);
      assert.equal(decodeHeading(label), headings[troubleshootingAnchors.indexOf(anchor)], `${locale}: guide help link uses the #${anchor} heading`);
      return anchor;
    }),
    guideTroubleshootingLinks,
    `${locale}: install guide help items link specific troubleshooting anchors`,
  );
  assert.match(guide, new RegExp(`<a class="guide-step-link text-link" href="${publicPath}#connect-watch" data-umami-event="guide-link-click" data-umami-event-location="guide-step-connect-watch">`), `${locale}: Connect step links #connect-watch`);
  const home = read(path.join(root, "site", locale === "en" ? "index.html" : path.join(locale, "index.html")));
  assert.match(home, new RegExp(`<a href="${publicPath}" data-umami-event="guide-link-click" data-umami-event-location="home-faq-troubleshooting">`), `${locale}: Home FAQ links the troubleshooting guide`);
  assert.doesNotMatch(home, /guides\/troubleshooting\/#/, `${locale}: Home FAQ has no troubleshooting anchor links`);

  // The page is reached from the footer, FAQ, guide and app, never from the header navigation.
  const shellPages = ["", "about/", "compatibility/", "download/", slug, troubleshootingSlug].map((suffix) => path.join(root, "site", locale === "en" ? suffix : path.join(locale, suffix), "index.html"));
  if (locale === "en") shellPages.push(path.join(root, "site", "legal", "index.html"), path.join(root, "site", "privacy", "index.html"));
  for (const shellPage of shellPages) {
    const shellSource = read(shellPage);
    for (const navClass of ["primary-nav", "mobile-nav-links"]) {
      const nav = shellNav(shellSource, navClass);
      assert.ok(nav, `${shellPage}: ${navClass}`);
      assert.doesNotMatch(nav.split('<span class="language-switcher">')[0], /guides\/troubleshooting|data-shell-copy="troubleshooting"/, `${shellPage}: no ${navClass} Troubleshooting item`);
    }
    const footerLinks = [...shellNav(shellSource, "footer-nav").matchAll(/<a href="([^"]+)" data-shell-copy="troubleshooting" data-shell-route="troubleshooting"([^>]*)>([^<]+)<\/a>/g)];
    assert.equal(footerLinks.length, 1, `${shellPage}: one footer Troubleshooting link`);
    assert.equal(footerLinks[0][1], publicPath, `${shellPage}: footer Troubleshooting destination`);
    assert.equal(footerLinks[0][3], oneEntity(data, "BreadcrumbList", file).itemListElement[1].name, `${shellPage}: footer label matches the breadcrumb`);
    assert.match(footerLinks[0][2], /data-umami-event="guide-link-click" data-umami-event-location="footer-nav"/, `${shellPage}: footer Troubleshooting analytics`);
    if (shellPage.endsWith(path.join(troubleshootingSlug, "index.html"))) assert.match(footerLinks[0][2], /aria-current="page"/, `${shellPage}: footer marks the current page`);
  }
}
assert.equal(troubleshootingTitles.size, 6, "localized troubleshooting titles");
for (const locale of locales.filter((candidate) => candidate !== "en")) {
  troubleshootingHeadingsByLocale.get(locale).forEach((heading, index) => {
    assert.notEqual(heading, englishTroubleshootingHeadings[index], `${locale}: #${troubleshootingAnchors[index]} heading is localized`);
  });
}
assert.match(read(path.join(root, "scripts", "build-guide-pages.py")), /TROUBLESHOOTING_ANCHORS = \(\n(?:\s+"[a-z-]+",\n){15}\)/, "generator owns the anchor contract");
for (const locale of locales) {
  const source = read(path.join(root, "site" + localePath(locale, "guides/install-garmin-maps-linux/"), "index.html"));
  const help = source.match(/id="troubleshooting"([\s\S]*?)<\/section>/)[1];
  assert.deepEqual([...help.matchAll(/<code>([^<]+)<\/code>/g)].map((match) => match[1].split(" ")[0]), ["gio", "kquitapp6"], `${locale}: Linux guide frees the watch on GNOME, then on KDE Plasma`);
  assert.match(help, /KDE Plasma[^<]*Dolphin[^<]*<\/p><div class="guide-command-block"><pre[^>]*><code>kquitapp6 kiod6<\/code>/, `${locale}: KDE step`);
}
console.log("Guide and Legal/Privacy language contracts passed, including six-locale switching, rebuilt menus and unavailable storage.");
console.log("Troubleshooting guide contracts passed: 15 stable anchors in six locales, sitemap, llms, Markdown, links and shell.");
