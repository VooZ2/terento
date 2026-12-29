(() => {
  "use strict";

  const D = window.TerentoMapStylesData;
  const dataNode = document.getElementById("map-styles-data");
  const viewer = document.getElementById("map-styles");
  if (!D || !window.L || !dataNode || !viewer) return;

  const L = window.L;
  const data = JSON.parse(dataNode.textContent);
  const copy = data.copy;
  const locale = data.locale;
  const allStyles = data.styles;
  const styleById = Object.fromEntries(allStyles.map((style) => [style.id, style]));
  const areas = data.areas.map((area) => ({...area, bbox: D.bbox(area)}));
  const areaById = Object.fromEntries(areas.map((area) => [area.id, area]));
  const $ = (id) => document.getElementById(id);
  const stage = $("map-styles-stage");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[char]));
  // Lucide 0.460.0 icons (ISC, see THIRD_PARTY_NOTICES.md): original paths.
  const icon = (paths) => `<svg class="map-styles-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><!-- @license lucide-static v0.460.0 - ISC -->${paths}</svg>`;
  const ICON_CHECK = icon('<path d="M20 6 9 17l-5-5"/>');
  const ICON_MINUS = icon('<circle cx="12" cy="12" r="10"/><path d="M8 12h8"/>');
  const ICON_CLOCK = icon('<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>');
  const ICON_CHEVRON = icon('<path d="m9 18 6-6-6-6"/>');

  let regionNames = null;
  try { regionNames = new Intl.DisplayNames([locale], {type: "region"}); } catch (error) { regionNames = null; }
  const countryName = (code) => {
    try { return (regionNames && regionNames.of(code)) || code; } catch (error) { return code; }
  };

  const fromHash = D.parseHash(window.location.hash);
  let manifest = null;

  // Optional styles stay hidden until a fetched manifest lists them. A shared
  // link that names one opens it once the manifest confirms it.
  let styles = [];
  let styleIds = [];
  const manifestStyleIds = (document) => Array.isArray(document && document.styles)
    ? document.styles.filter((item) => item && typeof item.id === "string").map((item) => item.id)
    : [];
  const listed = (style) => !style.optional || manifestStyleIds(manifest).includes(style.id);
  function updateStyles() {
    styles = allStyles.filter(listed);
    styleIds = styles.map((style) => style.id);
    document.querySelectorAll("[data-style-ids]").forEach((card) => {
      card.hidden = !card.dataset.styleIds.split(" ").some((id) => styleIds.includes(id));
    });
  }
  updateStyles();

  const defaults = data.defaults;
  const state = {
    area: areaById[fromHash.area] ? fromHash.area : defaults.area,
    a: styleIds.includes(fromHash.style) ? fromHash.style : defaults.a,
    b: styleIds.includes(fromHash.compare) ? fromHash.compare : defaults.b,
    mode: fromHash.mode || "split",
    tab: "all",
    query: "",
    split: 50,
  };
  function keepSelection() {
    if (!styleIds.includes(state.a)) state.a = defaults.a;
    if (!styleIds.includes(state.b) || state.b === state.a) state.b = styleIds.find((id) => id !== state.a);
  }
  keepSelection();
  const initial = {a: state.a, b: state.b};
  function openLinkedStyles() {
    if (state.a === initial.a && fromHash.style !== state.a && styleIds.includes(fromHash.style)) state.a = fromHash.style;
    if (state.b === initial.b && fromHash.compare !== state.a && styleIds.includes(fromHash.compare)) state.b = fromHash.compare;
  }

  // Maps ----------------------------------------------------------------------
  const mapOptions = {
    zoomControl: false,
    attributionControl: false,
    zoomSnap: 1,
    keyboard: true,
    maxBoundsViscosity: 1,
    fadeAnimation: !reduceMotion.matches,
    zoomAnimation: !reduceMotion.matches,
    markerZoomAnimation: false,
  };
  const mapA = L.map("map-styles-map-a", mapOptions);
  const mapB = L.map("map-styles-map-b", mapOptions);
  const leftPane = mapA.createPane("terento-left");
  const rightPane = mapA.createPane("terento-right");
  leftPane.style.zIndex = "210";
  rightPane.style.zIndex = "200";
  const layers = {a: null, b: null, split: null};
  let syncing = false;

  function linkViews(source, target) {
    source.on("move", () => {
      if (syncing || state.mode !== "split") return;
      syncing = true;
      target.setView(source.getCenter(), source.getZoom(), {animate: false});
      syncing = false;
    });
  }
  linkViews(mapA, mapB);
  linkViews(mapB, mapA);

  const area = () => areaById[state.area];
  const boundsOf = (item) => L.latLngBounds([item.bbox[1], item.bbox[0]], [item.bbox[3], item.bbox[2]]);
  const status = (styleId) => D.layerStatus(manifest, state.area, styleId);

  // A new place or style loads for a moment. Until its tiles are in, a faded
  // still copy of the last view stays on top, so the map is never an empty area.
  // A slow connection or the visitor moving the map ends it early.
  const HOLD_LIMIT = 3000;
  const held = new Map();
  function releaseView(map) {
    const still = held.get(map);
    if (!still) return;
    held.delete(map);
    clearTimeout(still.timer);
    if (reduceMotion.matches) {
      still.node.remove();
      return;
    }
    still.node.style.opacity = "0";
    setTimeout(() => still.node.remove(), 200);
  }
  function releaseViews() {
    releaseView(mapA);
    releaseView(mapB);
  }
  function holdView(map) {
    const last = held.get(map);
    if (last) {
      // The next choice came before the tiles: the same picture waits on.
      clearTimeout(last.timer);
      last.timer = setTimeout(last.release, HOLD_LIMIT);
      return;
    }
    const source = map.getContainer();
    if (!source.querySelector(".leaflet-tile-loaded")) return;
    const node = source.cloneNode(true);
    node.removeAttribute("id");
    node.removeAttribute("tabindex");
    node.classList.add("is-held");
    node.setAttribute("aria-hidden", "true");
    node.inert = true;
    node.style.background = "var(--surface-muted)";
    const tiles = node.querySelector(".leaflet-map-pane");
    if (!reduceMotion.matches) {
      node.style.transition = "opacity .2s ease";
      tiles.style.transition = "opacity .12s ease";
    }
    source.after(node);
    node.getBoundingClientRect();
    tiles.style.opacity = "0.5";
    const release = () => releaseView(map);
    held.set(map, {node, release, timer: setTimeout(release, HOLD_LIMIT)});
  }
  // Called once the new layers are on the maps. The new tiles fade in for 200 ms.
  function releaseWhenLoaded() {
    held.forEach((still, map) => {
      const current = () => (map === mapA ? [layers.a, layers.b] : [layers.split]).filter(Boolean);
      const check = () => {
        if (held.get(map) === still && current().every((layer) => !layer.isLoading())) still.release();
      };
      current().forEach((layer) => layer.on("load", () => setTimeout(check, reduceMotion.matches ? 0 : 200)));
      check();
    });
  }

  // The page's own framing also zooms the maps, so only the visitor's input counts.
  [mapA, mapB].forEach((map) => ["pointerdown", "wheel", "keydown"].forEach((type) => map.getContainer().addEventListener(type, releaseViews, {passive: true})));

  function tileLayer(url, pane) {
    const current = area();
    return L.tileLayer(url, {
      pane,
      minZoom: current.zoom[0],
      maxZoom: current.zoom[1],
      bounds: boundsOf(current),
      noWrap: true,
      keepBuffer: 2,
    }).on("tileerror", refreshRelease);
  }

  // Only a layer whose tiles or pane change is replaced: a new compared style
  // leaves the other map as it is.
  function setLayer(key, map, styleId, pane, hold) {
    const url = styleId && status(styleId) === "AVAILABLE" ? D.tileUrl(manifest, state.area, styleId) : null;
    const old = layers[key];
    if (old && url && old.terentoUrl === url && old.options.pane === pane) return;
    if (old) {
      if (hold) holdView(map);
      old.remove();
    }
    layers[key] = null;
    if (!url) return;
    layers[key] = tileLayer(url, pane);
    layers[key].terentoUrl = url;
    layers[key].addTo(map);
  }

  function rebuildLayers(hold) {
    const mode = state.mode;
    setLayer("a", mapA, state.a, mode === "swipe" ? "terento-left" : "tilePane", hold);
    setLayer("b", mapA, mode === "swipe" ? state.b : null, "terento-right", hold);
    setLayer("split", mapB, mode === "split" ? state.b : null, "tilePane", hold);
    releaseWhenLoaded();
    updateClip();
  }

  function updateClip() {
    if (state.mode !== "swipe") {
      leftPane.style.clip = "";
      rightPane.style.clip = "";
      return;
    }
    const size = mapA.getSize();
    const topLeft = mapA.containerPointToLayerPoint([0, 0]);
    const bottomRight = mapA.containerPointToLayerPoint(size);
    const x = topLeft.x + size.x * state.split / 100;
    leftPane.style.clip = `rect(${topLeft.y}px, ${x}px, ${bottomRight.y}px, ${topLeft.x}px)`;
    rightPane.style.clip = `rect(${topLeft.y}px, ${bottomRight.x}px, ${bottomRight.y}px, ${x}px)`;
  }
  mapA.on("move zoom resize viewreset", updateClip);
  mapA.on("zoomend", updateZoom);

  // A shared link may open in Side by side mode before the maps have a view.
  let framed = false;
  // The view never leaves the drawn area. 100% is the widest zoom whose view
  // still fits inside it (no grey margins); zooming in goes to the deepest
  // drawn level. Both maps share the size of map A in every mode.
  let baseZoom = 0;
  function fitZoom() {
    const current = area();
    const cover = mapA.getBoundsZoom(boundsOf(current), true);
    return Math.min(current.zoom[1], Math.max(D.defaultZoom(current), current.zoom[0], cover));
  }

  function frameArea() {
    framed = true;
    const current = area();
    const bounds = boundsOf(current);
    baseZoom = fitZoom();
    [mapA, mapB].forEach((map) => {
      map.setMaxBounds(bounds);
      map.setMaxZoom(current.zoom[1]);
      map.setMinZoom(baseZoom);
      map.setView([current.center[1], current.center[0]], baseZoom, {animate: false});
    });
  }

  // A different map size (mode change, window resize) can need a closer 100%.
  function refit() {
    if (!framed) return;
    const next = fitZoom();
    if (next === baseZoom) return;
    baseZoom = next;
    [mapA, mapB].forEach((map) => {
      map.setMinZoom(baseZoom);
      if (map.getZoom() < baseZoom) map.setZoom(baseZoom, {animate: false});
    });
    updateZoom();
  }
  window.addEventListener("resize", refit);

  // Rendering -----------------------------------------------------------------
  function announce(message) {
    const live = $("map-styles-live");
    if (live) live.textContent = message;
  }

  // One line under a place name, the same on the map and in the list.
  function placeMeta(item) {
    const type = (item.kind === "place" && copy.tags[item.tags[0]]) || copy.kind[item.kind];
    return `${item.countryCodes.map(countryName).join(", ")} · ${type}`;
  }

  function renderPlace() {
    const current = area();
    $("map-styles-area-title").textContent = current.name;
    $("map-styles-place-meta").textContent = placeMeta(current);
    $("map-styles-open-places").setAttribute("aria-label", `${copy.change}: ${current.name}`);
  }

  // Style selectors: a button with its own list. The list always opens upward,
  // because the selectors sit at the bottom of the map. Focus stays on the button.
  function styleMenu(side, other, onPick) {
    const button = $(`map-styles-style-${side}`);
    const list = $(`map-styles-style-${side}-list`);
    const optionId = (id) => `map-styles-style-${side}-${id}`;
    const usable = () => styleIds.filter((id) => status(id) !== "NOT_COVERED" && id !== state[other]);
    let active = null;
    let typed = "";
    let typedTimer = 0;

    function setActive(id, scroll) {
      active = id;
      list.querySelectorAll("[role=option]").forEach((option) => option.classList.toggle("is-active", option.dataset.style === id));
      const option = id && $(optionId(id));
      if (!option) {
        button.removeAttribute("aria-activedescendant");
        return;
      }
      button.setAttribute("aria-activedescendant", option.id);
      // Scroll only the list, never the clipped viewer.
      if (scroll) list.scrollTop = Math.min(option.offsetTop, Math.max(list.scrollTop, option.offsetTop + option.offsetHeight - list.clientHeight));
    }

    function render() {
      $(`map-styles-style-${side}-value`).textContent = styleById[state[side]].name;
      const canUse = usable();
      list.innerHTML = styleIds.map((id) => {
        const covered = status(id) !== "NOT_COVERED";
        const selected = id === state[side];
        return `<li class="map-styles-option" role="option" id="${optionId(id)}" data-style="${id}" aria-selected="${selected}"${canUse.includes(id) ? "" : ' aria-disabled="true"'}><span>${escapeHtml(styleById[id].name)}${covered ? "" : ` (${escapeHtml(copy.not_here)})`}</span>${selected ? ICON_CHECK : ""}</li>`;
      }).join("");
      if (!list.hidden) setActive(canUse.includes(active) ? active : canUse[0], true);
    }

    function setOpen(open) {
      if (open === !list.hidden) return;
      list.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
      if (!open) {
        setActive(null);
        return;
      }
      button.focus({preventScroll: true});
      setActive(usable().includes(state[side]) ? state[side] : usable()[0], true);
      // Bring the top of the list on screen when the page is scrolled past it.
      const hidden = list.getBoundingClientRect().top - 8;
      if (hidden < 0) window.scrollBy(0, hidden);
    }

    function pick(id) {
      if (!usable().includes(id)) return;
      setOpen(false);
      if (id === state[side]) return;
      state[side] = id;
      onPick();
    }

    button.addEventListener("click", () => setOpen(list.hidden));
    button.addEventListener("keydown", (event) => {
      if (event.ctrlKey || event.metaKey) return;
      const move = ["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key);
      const letter = event.key.length === 1 && (event.key !== " " || typed);
      if (list.hidden) {
        // Enter and Space open the list as a click.
        if (!move && (!letter || event.key === " ")) return;
        setOpen(true);
        if (event.key === "Home" || event.key === "End") setActive(D.menuMove(usable(), active, event.key), true);
      } else if (event.key === "Tab") {
        setOpen(false);
        return;
      } else if (event.key === "Escape") {
        setOpen(false);
      } else if (event.key === "Enter" || (event.key === " " && !typed)) {
        pick(active);
      } else if (move) {
        setActive(D.menuMove(usable(), active, event.key), true);
      } else if (!letter) {
        return;
      }
      if (letter) {
        clearTimeout(typedTimer);
        typedTimer = setTimeout(() => { typed = ""; }, 600);
        typed += event.key;
        setActive(D.menuFind(usable().map((id) => ({id, name: styleById[id].name})), active, typed), true);
      }
      event.preventDefault();
    });
    // A press in the list keeps the focus on the button.
    list.addEventListener("mousedown", (event) => event.preventDefault());
    list.addEventListener("mousemove", (event) => {
      const option = event.target.closest("[role=option]");
      if (option && option.dataset.style !== active && usable().includes(option.dataset.style)) setActive(option.dataset.style);
    });
    list.addEventListener("click", (event) => {
      const option = event.target.closest("[role=option]");
      if (option) pick(option.dataset.style);
    });
    document.addEventListener("click", (event) => {
      if (!list.hidden && !button.contains(event.target) && !list.contains(event.target)) setOpen(false);
    });
    return {render};
  }
  const styleMenus = [styleMenu("a", "b", () => changed("style")), styleMenu("b", "a", () => changed("compare"))];

  function renderStyles() {
    const pills = $("map-styles-pills");
    pills.innerHTML = styles.map((style) => {
      const covered = status(style.id) !== "NOT_COVERED";
      const checked = style.id === state.a;
      return `<button type="button" class="map-styles-pill" role="radio" data-style="${style.id}" aria-checked="${checked}" tabindex="${checked ? 0 : -1}"${covered ? "" : ' aria-disabled="true"'} title="${escapeHtml(covered ? style.summary : copy.not_here)}">${covered ? "" : ICON_MINUS}${escapeHtml(style.name)}${covered ? "" : `<span class="sr-only"> (${escapeHtml(copy.not_here)})</span>`}</button>`;
    }).join("");
    styleMenus.forEach((menu) => menu.render());
    pills.hidden = state.mode !== "single";
    $("map-styles-compare").hidden = state.mode === "single";
    $("map-styles-label-a").textContent = styleById[state.a].name;
    $("map-styles-label-b").textContent = styleById[state.b].name;
    renderNotices();
    renderAttribution();
  }

  function renderNotices() {
    const current = area();
    [["map-styles-notice-a", state.a, true], ["map-styles-notice-b", state.b, state.mode !== "single"]].forEach(([id, styleId, visible]) => {
      const node = $(id);
      const value = status(styleId);
      if (!visible || value === "AVAILABLE") {
        node.hidden = true;
        return;
      }
      const values = {style: styleById[styleId].name, place: current.name};
      const title = value === "NOT_COVERED" ? D.format(copy.not_covered, values) : D.format(copy.pending, values);
      const detail = value === "NOT_COVERED" ? copy.not_covered_detail : copy.pending_detail;
      const short = value === "NOT_COVERED" ? copy.not_covered_short : copy.pending_short;
      node.innerHTML = `<div>${value === "NOT_COVERED" ? ICON_MINUS : ICON_CLOCK}<p><strong>${escapeHtml(title)}</strong><span>${escapeHtml(detail)}</span></p><p class="map-styles-notice-short">${escapeHtml(short)}</p></div>`;
      node.dataset.status = value === "NOT_COVERED" ? "not-covered" : "pending";
      node.hidden = false;
    });
  }

  function renderAttribution() {
    const active = state.mode === "single" ? [state.a] : [state.a, state.b];
    const credits = active
      .map((id) => manifest && Array.isArray(manifest.styles) ? manifest.styles.find((style) => style.id === id) : null)
      .filter(Boolean)
      .map((style) => /^https:\/\//.test(style.attributionUrl || "")
        ? `<a href="${escapeHtml(style.attributionUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(style.attribution)}</a>`
        : escapeHtml(style.attribution));
    $("map-styles-attribution").innerHTML = ['© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>', ...credits].join(" · ");
  }

  function updateZoom() {
    const current = area();
    const zoom = mapA.getZoom();
    $("map-styles-zoom-in").disabled = zoom >= current.zoom[1];
    $("map-styles-zoom-out").disabled = zoom <= baseZoom;
  }

  function renderMode() {
    viewer.dataset.mode = state.mode;
    stage.dataset.mode = state.mode;
    stage.style.setProperty("--map-styles-split", `${state.split}%`);
    $("map-styles-knob").setAttribute("aria-valuenow", String(Math.round(state.split)));
    document.querySelectorAll(".map-styles-tools [data-mode]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.mode === state.mode));
      if (button.dataset.mode === state.mode) $("map-styles-view-current").innerHTML = button.innerHTML;
    });
    mapA.invalidateSize({pan: false});
    mapB.invalidateSize({pan: false});
    refit();
    if (state.mode === "split" && framed) mapB.setView(mapA.getCenter(), mapA.getZoom(), {animate: false});
  }

  function updateHash() {
    const hash = D.serializeHash(state);
    if (window.location.hash !== hash) history.replaceState(null, "", hash);
  }

  // Statistics: the #fragment is not a page view (data-exclude-hash on the
  // Umami tag). A person's change of place, style, compared style or view is
  // one map-compare event once the view has been still for a second. Its
  // change says what the person changed: area, style, compare, swap or mode;
  // a place picked within that second wins over a style changed with it.
  let compareTimer = 0;
  let reportedView = null;
  let pendingChange = null;
  function reportCompare(change) {
    if (pendingChange !== "area") pendingChange = change;
    clearTimeout(compareTimer);
    compareTimer = setTimeout(() => {
      const view = D.serializeHash(state);
      const what = pendingChange;
      pendingChange = null;
      if (view === reportedView) return;
      reportedView = view;
      const umami = window.umami;
      if (!umami || typeof umami.track !== "function") return;
      try {
        umami.track("map-compare", {
          area: state.area,
          style: state.a,
          compare: state.mode === "single" ? "none" : state.b,
          mode: state.mode,
          change: what,
          location: "map-styles",
        });
      } catch (error) {
        // Statistics never stop the viewer.
      }
    }, 1000);
  }
  function changed(change, options) {
    refresh(options);
    reportCompare(change);
  }

  function refresh({frame = false} = {}) {
    // Another view has other map sizes, so the last picture would not fit it.
    const hold = framed && stage.dataset.mode === state.mode;
    if (!hold) releaseViews();
    // First of all: renderMode() may already zoom to the new place and drop the old tiles.
    if (frame && hold) [mapA, ...(state.mode === "split" ? [mapB] : [])].forEach(holdView);
    renderMode();
    if (frame) frameArea();
    rebuildLayers(hold);
    renderPlace();
    renderStyles();
    updateZoom();
    updateHash();
  }

  // Place list ------------------------------------------------------------------
  function areaButton(item) {
    const current = item.id === state.area;
    const drawn = D.availableCount(manifest, item.id, styleIds);
    return `<li><button type="button" class="map-styles-area" data-area="${item.id}" aria-pressed="${current}">`
      + `<span class="map-styles-area-name">${escapeHtml(item.name)}</span>${current ? ICON_CHECK : ""}`
      + `<span class="map-styles-area-meta">${escapeHtml(placeMeta(item))}</span>`
      + `${drawn ? `<span class="map-styles-area-styles">${escapeHtml(D.plural(locale, copy.count.style, drawn))}</span>` : ""}</button></li>`;
  }

  function renderList() {
    const list = $("map-styles-list");
    const matching = areas.filter((item) => (item.id === state.area || D.hasPreview(manifest, item.id))
      && D.matches(item, state.query, countryName));
    let markup = "";
    let shown = 0;
    if (state.tab === "country") {
      const continents = ["europe", "north-america", "south-america", "africa", "asia", "oceania"];
      continents.forEach((continent) => {
        const inContinent = matching.filter((item) => item.continent === continent);
        const byCountry = D.groupByCountry(inContinent, countryName);
        const names = Object.keys(byCountry).sort((a, b) => a.localeCompare(b, locale));
        if (!names.length) return;
        shown += inContinent.length;
        markup += `<p class="map-styles-group">${escapeHtml(copy.continents[continent])}</p>`;
        names.forEach((name) => {
          const items = byCountry[name];
          const open = state.query || items.some((item) => item.id === state.area);
          markup += `<details class="map-styles-country"${open ? " open" : ""}><summary><span>${escapeHtml(name)}</span><span class="map-styles-country-count">${items.length}${ICON_CHEVRON}</span></summary><ul>${items.map(areaButton).join("")}</ul></details>`;
        });
      });
    } else {
      const kind = {routes: "route", cities: "city"}[state.tab];
      const items = kind ? matching.filter((item) => item.kind === kind) : matching;
      shown = items.length;
      if (shown) markup += `<ul>${items.map(areaButton).join("")}</ul>`;
    }
    if (!shown) markup = `<p class="map-styles-empty">${escapeHtml(D.format(copy.no_match, {q: state.query}))}</p>`;
    list.innerHTML = markup;
    const unit = {routes: "route", cities: "city"}[state.tab] || "place";
    $("map-styles-count").textContent = D.plural(locale, copy.count[unit], shown);
  }

  // Scroll only the list: scrollIntoView and a plain focus() also scroll the
  // clipped viewer, which lifts the whole map and leaves an empty band below it.
  function showCurrent() {
    const list = $("map-styles-list");
    const current = list.querySelector('.map-styles-area[aria-pressed="true"]');
    list.scrollTop = 0;
    if (!current) return;
    const offset = current.getBoundingClientRect().top - list.getBoundingClientRect().top;
    list.scrollTop = offset - (list.clientHeight - current.offsetHeight) / 2;
  }

  function openPlaces() {
    $("map-styles-place").dataset.open = "true";
    $("map-styles-place-card").hidden = true;
    $("map-styles-browser").hidden = false;
    $("map-styles-open-places").setAttribute("aria-expanded", "true");
    renderList();
    showCurrent();
    // On a touch screen the search field would open the keyboard over the list.
    const touch = window.matchMedia("(pointer: coarse)").matches;
    $(touch ? "map-styles-close-places" : "map-styles-search").focus({preventScroll: true});
  }

  function closePlaces(focusBack) {
    $("map-styles-place").dataset.open = "false";
    $("map-styles-place-card").hidden = false;
    $("map-styles-browser").hidden = true;
    $("map-styles-open-places").setAttribute("aria-expanded", "false");
    state.query = "";
    $("map-styles-search").value = "";
    if (focusBack) $("map-styles-open-places").focus({preventScroll: true});
  }

  function selectArea(id) {
    if (!areaById[id]) return;
    state.area = id;
    if (status(state.a) === "NOT_COVERED") state.a = styleIds.find((styleId) => status(styleId) !== "NOT_COVERED") || state.a;
    if (status(state.b) === "NOT_COVERED" || state.b === state.a) {
      state.b = styleIds.find((styleId) => styleId !== state.a && status(styleId) !== "NOT_COVERED") || state.b;
    }
    closePlaces(true);
    changed("area", {frame: true});
    announce(D.format(copy.showing, {style: styleById[state.a].name, place: area().name}));
  }

  function selectStyle(styleId, focus) {
    if (status(styleId) === "NOT_COVERED") return;
    state.a = styleId;
    if (state.b === state.a) state.b = styleIds.find((id) => id !== state.a && status(id) !== "NOT_COVERED") || state.b;
    changed("style");
    announce(D.format(copy.showing, {style: styleById[state.a].name, place: area().name}));
    if (focus) {
      const button = document.querySelector(`.map-styles-pill[data-style="${styleId}"]`);
      if (button) button.focus();
    }
  }

  // Events ------------------------------------------------------------------------
  $("map-styles-open-places").addEventListener("click", openPlaces);
  $("map-styles-close-places").addEventListener("click", () => closePlaces(true));
  $("map-styles-place").addEventListener("keydown", (event) => {
    if (event.key === "Escape" && $("map-styles-place").dataset.open === "true") closePlaces(true);
  });
  const tabs = document.querySelectorAll(".map-styles-tabs [role=tab]");
  function selectTab(name) {
    state.tab = name;
    tabs.forEach((item) => item.setAttribute("aria-selected", String(item.dataset.tab === name)));
  }
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      selectTab(tab.dataset.tab);
      renderList();
      showCurrent();
    });
  });
  $("map-styles-search").addEventListener("input", (event) => {
    state.query = event.target.value;
    // A search looks across every place, so it leaves the Trails and Cities tabs.
    if (state.query.trim() && state.tab !== "country") selectTab("all");
    renderList();
    $("map-styles-list").scrollTop = 0;
  });
  $("map-styles-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-area]");
    if (button) selectArea(button.dataset.area);
  });
  $("map-styles-pills").addEventListener("click", (event) => {
    const button = event.target.closest("[data-style]");
    if (button) selectStyle(button.dataset.style);
  });
  $("map-styles-pills").addEventListener("keydown", (event) => {
    if (!["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"].includes(event.key)) return;
    event.preventDefault();
    const usable = styleIds.filter((id) => status(id) !== "NOT_COVERED");
    const index = usable.indexOf(state.a);
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : -1;
    selectStyle(usable[(index + step + usable.length) % usable.length], true);
  });
  $("map-styles-swap").addEventListener("click", () => {
    [state.a, state.b] = [state.b, state.a];
    changed("swap");
  });
  // The view menu stays folded to one button so it covers little of the map.
  const tools = $("map-styles-tools");
  const viewToggle = $("map-styles-view-toggle");
  function setViewMenu(open, focusBack) {
    tools.dataset.open = String(open);
    viewToggle.setAttribute("aria-expanded", String(open));
    $("map-styles-view-menu").hidden = !open;
    if (!open && focusBack) viewToggle.focus();
  }
  viewToggle.addEventListener("click", () => setViewMenu(viewToggle.getAttribute("aria-expanded") !== "true"));
  tools.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && tools.dataset.open === "true") {
      event.preventDefault();
      setViewMenu(false, true);
    }
  });
  document.addEventListener("click", (event) => {
    if (tools.dataset.open === "true" && !tools.contains(event.target)) setViewMenu(false);
    const place = $("map-styles-place");
    if (place.dataset.open === "true" && !event.composedPath().includes(place)) closePlaces(false);
  });
  document.querySelectorAll(".map-styles-tools [data-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      state.mode = button.dataset.mode;
      if (state.b === state.a) state.b = styleIds.find((id) => id !== state.a) || state.b;
      changed("mode");
      setViewMenu(false, true);
      announce(copy.modes[state.mode]);
    });
  });

  $("map-styles-zoom-in").addEventListener("click", () => { releaseViews(); mapA.zoomIn(); });
  $("map-styles-zoom-out").addEventListener("click", () => { releaseViews(); mapA.zoomOut(); });

  const knob = $("map-styles-knob");
  let dragging = false;
  function setSplit(value) {
    state.split = Math.max(5, Math.min(95, value));
    stage.style.setProperty("--map-styles-split", `${state.split}%`);
    knob.setAttribute("aria-valuenow", String(Math.round(state.split)));
    releaseView(mapA);
    updateClip();
  }
  knob.addEventListener("pointerdown", (event) => {
    dragging = true;
    knob.setPointerCapture(event.pointerId);
    event.preventDefault();
    event.stopPropagation();
  });
  knob.addEventListener("pointermove", (event) => {
    if (!dragging) return;
    const rect = stage.getBoundingClientRect();
    setSplit((event.clientX - rect.left) / rect.width * 100);
  });
  const stopDrag = () => { dragging = false; };
  knob.addEventListener("pointerup", stopDrag);
  knob.addEventListener("pointercancel", stopDrag);
  knob.addEventListener("keydown", (event) => {
    const moves = {ArrowLeft: -2, ArrowDown: -2, ArrowRight: 2, ArrowUp: 2};
    if (event.key in moves) setSplit(state.split + moves[event.key]);
    else if (event.key === "Home") setSplit(5);
    else if (event.key === "End") setSplit(95);
    else return;
    event.preventDefault();
  });

  let toastTimer = 0;
  function toast(markup) {
    const node = $("map-styles-toast");
    node.innerHTML = markup;
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { node.hidden = true; }, 3200);
  }
  $("map-styles-copy-link").addEventListener("click", () => {
    setViewMenu(false, true);
    const url = window.location.origin + window.location.pathname + D.serializeHash(state);
    const fallback = () => toast(`${escapeHtml(copy.copy_fallback)} <code>${escapeHtml(url)}</code>`);
    try {
      navigator.clipboard.writeText(url).then(() => toast(escapeHtml(copy.copied)), fallback);
    } catch (error) {
      fallback();
    }
  });

  window.addEventListener("hashchange", () => {
    const next = D.parseHash(window.location.hash);
    if (next.area && areaById[next.area] && next.area !== state.area) {
      state.area = next.area;
      refresh({frame: true});
    }
  });
  if (window.ResizeObserver) new ResizeObserver(() => { mapA.invalidateSize({pan: false}); mapB.invalidateSize({pan: false}); updateClip(); }).observe(stage);

  // Data ------------------------------------------------------------------------
  async function fetchJson(url, cache = "default") {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(url, {signal: controller.signal, credentials: "omit", cache});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function loadManifest() {
    $("map-styles-error").hidden = true;
    try {
      const document = await fetchJson(data.manifestUrl);
      if (!document || document.schemaVersion !== 1 || !Array.isArray(document.areas)) throw new Error("invalid manifest");
      const first = !manifest;
      manifest = document;
      updateStyles();
      if (first) openLinkedStyles();
      keepSelection();
      if (status(state.a) === "NOT_COVERED") state.a = styleIds.find((id) => status(id) !== "NOT_COVERED") || state.a;
      refresh();
    } catch (error) {
      $("map-styles-error").hidden = false;
    }
  }
  $("map-styles-retry").addEventListener("click", loadManifest);

  // The server keeps only the latest preview releases. A page left open across
  // a new release would ask for removed tiles, so a failed tile or a return to
  // the tab rechecks the manifest (at most once a minute) and switches release.
  let releaseCheckedAt = 0;
  async function refreshRelease() {
    if (!manifest || Date.now() - releaseCheckedAt < 60000) return;
    releaseCheckedAt = Date.now();
    try {
      const latest = await fetchJson(data.manifestUrl, "no-cache");
      if (!latest || latest.schemaVersion !== 1 || !Array.isArray(latest.areas)) return;
      if (latest.release === manifest.release
        && manifestStyleIds(latest).join(" ") === manifestStyleIds(manifest).join(" ")) return;
      manifest = latest;
      updateStyles();
      keepSelection();
      refresh();
    } catch (error) {
      // Keep the current view; the next failed tile tries again.
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refreshRelease();
  });

  viewer.classList.add("is-ready");
  refresh({frame: true});
  reportedView = D.serializeHash(state);
  loadManifest();
})();
