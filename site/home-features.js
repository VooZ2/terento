(() => {
  document.querySelectorAll("[data-map-switch]").forEach((root) => {
    const image = root.querySelector("[data-map-image]");
    const buttons = [...root.querySelectorAll("[data-map-style]")];
    if (!image || buttons.length < 2) return;

    const source = (style) => image.src.replace(/(hero|edge)-[a-z-]+\.webp/, (_, scene) => `${scene}-${style}.webp`);
    // Warm the cache so switching styles does not flash an empty screen, but only after the page
    // has loaded or when the reader first reaches a style button: the other styles are not part of
    // the first view (2026-12-12 audit: about 350 kB fetched with the hero image).
    let warmed = false;
    const warm = () => {
      if (warmed) return;
      warmed = true;
      buttons.forEach((button) => { new Image().src = source(button.dataset.mapStyle); });
    };
    if (document.readyState === "complete") setTimeout(warm, 0);
    else window.addEventListener("load", warm, { once: true });
    buttons.forEach((button) => {
      button.addEventListener("pointerenter", warm, { once: true });
      button.addEventListener("focus", warm, { once: true });
    });

    buttons.forEach((button) => {
      button.addEventListener("click", () => {
        buttons.forEach((other) => other.setAttribute("aria-pressed", String(other === button)));
        image.src = source(button.dataset.mapStyle);
        image.alt = button.dataset.mapAlt;
      });
    });
  });
})();
