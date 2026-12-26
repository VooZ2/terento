(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TerentoMapStylesData = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const KM_PER_DEGREE = 111.32;
  const STATUSES = new Set(["AVAILABLE", "NOT_COVERED", "PENDING"]);

  function bbox(area) {
    const [lon, lat] = area.center;
    const [width, height] = area.sizeKm;
    const halfLat = height / 2 / KM_PER_DEGREE;
    const halfLon = width / 2 / (KM_PER_DEGREE * Math.max(Math.cos(lat * Math.PI / 180), 0.01));
    return [lon - halfLon, lat - halfLat, lon + halfLon, lat + halfLat];
  }

  function defaultZoom(area) {
    return Math.min(area.zoom[1], area.zoom[0] + (area.kind === "city" ? 2 : 1));
  }

  function format(template, values) {
    return String(template).replace(/\{(\w+)\}/g, (match, key) => (key in values ? String(values[key]) : match));
  }

  function plural(locale, forms, count) {
    let rule = "other";
    try { rule = new Intl.PluralRules(locale).select(count); } catch (error) { rule = count === 1 ? "one" : "other"; }
    return format(forms[rule] || forms.other, {n: count});
  }

  function normalize(text) {
    return String(text || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }

  function matches(area, query, countryName) {
    const needle = normalize(query).trim();
    if (!needle) return true;
    const names = area.countryCodes.map((code) => (countryName ? countryName(code) : "") + " " + code);
    const haystack = normalize([area.name, area.routeName || "", names.join(" "), area.tags.join(" ")].join(" "));
    return haystack.includes(needle);
  }

  // A place that spans a border is listed under each of its countries.
  function groupByCountry(items, countryName) {
    const groups = {};
    items.forEach((item) => {
      new Set(item.countryCodes.map(countryName)).forEach((name) => {
        (groups[name] = groups[name] || []).push(item);
      });
    });
    return groups;
  }

  function parseHash(hash) {
    const params = new URLSearchParams(String(hash || "").replace(/^#/, ""));
    const mode = params.get("mode");
    return {
      area: params.get("area"),
      style: params.get("style"),
      compare: params.get("compare"),
      mode: ["single", "split", "swipe"].includes(mode) ? mode : null,
    };
  }

  function serializeHash(state) {
    const params = new URLSearchParams();
    params.set("area", state.area);
    params.set("style", state.a);
    if (state.mode !== "single") {
      params.set("compare", state.b);
      params.set("mode", state.mode);
    }
    return "#" + params.toString();
  }

  function manifestArea(manifest, areaId) {
    if (!manifest || !Array.isArray(manifest.areas)) return null;
    return manifest.areas.find((item) => item.id === areaId) || null;
  }

  function layerStatus(manifest, areaId, styleId) {
    const area = manifestArea(manifest, areaId);
    const layer = area && Array.isArray(area.layers) ? area.layers.find((item) => item.style === styleId) : null;
    return layer && STATUSES.has(layer.status) ? layer.status : "PENDING";
  }

  // Until a place has at least one drawn style it stays out of the list; without
  // a manifest nothing is known yet, so every place is offered.
  function hasPreview(manifest, areaId) {
    if (!manifest) return true;
    const area = manifestArea(manifest, areaId);
    return Boolean(area && Array.isArray(area.layers) && area.layers.some((layer) => layer.status === "AVAILABLE"));
  }

  function availableCount(manifest, areaId, styleIds) {
    return styleIds.filter((styleId) => layerStatus(manifest, areaId, styleId) === "AVAILABLE").length;
  }

  function tileUrl(manifest, areaId, styleId) {
    if (!manifest || typeof manifest.tileUrlTemplate !== "string") return null;
    if (!/^https:\/\/api\.terento\.app\//.test(manifest.tileUrlTemplate)) return null;
    return manifest.tileUrlTemplate.replace("{area}", encodeURIComponent(areaId)).replace("{style}", encodeURIComponent(styleId));
  }

  // Keyboard use of a style list: arrows, Home and End move between the styles
  // that can be picked; typed letters jump to the next style that starts with them.
  function menuMove(ids, active, key) {
    if (!ids.length) return null;
    const index = ids.indexOf(active);
    if (key === "Home") return ids[0];
    if (key === "End") return ids[ids.length - 1];
    if (key === "ArrowDown") return ids[Math.min(index + 1, ids.length - 1)];
    if (key === "ArrowUp") return ids[index < 0 ? ids.length - 1 : Math.max(index - 1, 0)];
    return active;
  }

  function menuFind(options, active, typed) {
    const needle = normalize(typed);
    const start = options.findIndex((option) => option.id === active) + (needle.length === 1 ? 1 : 0);
    const ordered = options.slice(Math.max(start, 0)).concat(options.slice(0, Math.max(start, 0)));
    const found = ordered.find((option) => normalize(option.name).startsWith(needle));
    return found ? found.id : active;
  }

  return {
    bbox, defaultZoom, format, plural, normalize, matches, groupByCountry, parseHash, serializeHash,
    layerStatus, hasPreview, availableCount, tileUrl, menuMove, menuFind,
  };
});
