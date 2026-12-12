(() => {
  // Windows and Linux computers get their own hero actions (styles.css, .platform-actions).
  // Phones and tablets are left alone: their rules are media queries.
  const agent = globalThis.navigator?.userAgent || "";
  const touch = globalThis.matchMedia?.("(hover: none) and (pointer: coarse)").matches;
  if (agent && !touch && !/Android|iPhone|iPad|Mobile/.test(agent)) {
    if (/Windows/.test(agent)) document.documentElement.dataset.platform = "windows";
    else if (/Linux|X11|CrOS/.test(agent)) document.documentElement.dataset.platform = "linux";
  }
  const menuButton = document.querySelector(".menu-toggle");
  const mobileNav = document.querySelector(".mobile-nav");
  const setMenu = (open) => {
    if (!menuButton || !mobileNav) return;
    menuButton.setAttribute("aria-expanded", String(open));
    menuButton.setAttribute("aria-label", open ? menuButton.dataset.closeLabel : menuButton.dataset.menuLabel);
    mobileNav.hidden = !open;
    document.documentElement.classList.toggle("mobile-menu-open", open);
  };
  menuButton?.addEventListener("click", () => setMenu(menuButton.getAttribute("aria-expanded") !== "true"));
  mobileNav?.addEventListener("click", event => {
    if (event.target.closest("a, [data-language-switch]")) setMenu(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && menuButton?.getAttribute("aria-expanded") === "true") {
      setMenu(false);
      menuButton.focus();
    }
  });
  // Keep the FAQ destination when switching between localized Home pages.
  if (window.location.hash === "#faq") {
    document.querySelectorAll("a[data-language-switch]").forEach(link => { link.hash = "faq"; });
  }
  const translations = JSON.parse(document.querySelector("#shell-translations")?.textContent || "{}");
  window.TerentoLanguageMenu = {
    update(language) {
      const copy = translations[language];
      if (!copy) return;
      const root = language === "en" ? "/" : `/${language}/`;
      const routes = {about: "about/", compatibility: "compatibility/", styles: "map-styles/", guide: "guides/install-garmin-maps-mac/", faq: "#faq", troubleshooting: "guides/troubleshooting/", download: "download/"};
      document.querySelectorAll("[data-shell-copy]").forEach(node => { node.textContent = copy[node.dataset.shellCopy]; });
      // The desktop language button starts its name with the visible code (WCAG 2.5.3).
      document.querySelectorAll("[data-shell-aria]").forEach(node => {
        const label = copy[node.dataset.shellAria];
        const visible = node.querySelector?.(".language-code") ? language.toUpperCase() : node.querySelector?.(".mobile-language-label") ? copy.name : "";
        node.setAttribute("aria-label", visible ? `${visible}, ${label}` : label);
      });
      document.querySelectorAll("[data-shell-root]").forEach(node => { node.href = root; });
      document.querySelectorAll("[data-shell-route]").forEach(node => { node.href = root + routes[node.dataset.shellRoute]; });
      document.querySelectorAll('[data-shell-copy="web_installer"]').forEach(node => { node.href = root + "install/"; });
      document.querySelectorAll(".language-code").forEach(node => { node.textContent = language.toUpperCase(); });
      document.querySelectorAll(".mobile-language-label").forEach(node => { node.textContent = copy.name; });
      if (menuButton) {
        menuButton.dataset.menuLabel = copy.menu;
        menuButton.dataset.closeLabel = copy.close;
      }
      setMenu(false);
    },
  };
  document.querySelectorAll("[data-copy-command]").forEach(button => {
    const text = button.querySelector("[data-copy-text]");
    const label = text.textContent;
    const code = button.parentElement.querySelector("code");
    button.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(code.textContent); } catch {
        // Clipboard blocked: select the command so the reader can copy it by hand.
        getSelection().selectAllChildren(code);
        return;
      }
      text.textContent = button.dataset.copiedLabel;
      button.classList.add("is-copied");
      setTimeout(() => { text.textContent = label; button.classList.remove("is-copied"); }, 2000);
    });
  });
  // Deep pages: when the browser asks for another of the six languages and this page has that
  // translation (hreflang), offer it once at the bottom of the screen. Never a redirect: only
  // "/" redirects (language.js). Hidden after a choice in the language menu or a dismissal.
  const languageHint = () => {
    const page = document.documentElement.lang;
    const hints = {
      en: ["This page is also in English.", "Read in English", "Close"],
      de: ["Diese Seite gibt es auch auf Deutsch.", "Auf Deutsch lesen", "Schließen"],
      fr: ["Cette page existe aussi en français.", "Lire en français", "Fermer"],
      pl: ["Ta strona jest też po polsku.", "Czytaj po polsku", "Zamknij"],
      cs: ["Tato stránka je i v češtině.", "Číst česky", "Zavřít"],
      it: ["Questa pagina è disponibile anche in italiano.", "Leggi in italiano", "Chiudi"],
    };
    if (!hints[page] || (window.location.pathname.replace(/\/+$/, "") || "/") === "/") return;
    let stored = null;
    try {
      stored = window.localStorage.getItem("terento-language") || window.localStorage.getItem("terento-language-hint");
    } catch {
      return;
    }
    if (stored) return;
    const wanted = (globalThis.navigator?.languages || [globalThis.navigator?.language])
      .filter(Boolean).map(tag => String(tag).toLowerCase().split("-")[0]).find(code => hints[code]);
    if (!wanted || wanted === page) return;
    const alternate = document.querySelector(`link[rel="alternate"][hreflang="${wanted}"]`);
    if (!alternate) return;
    const [text, action, close] = hints[wanted];
    const hint = document.createElement("div");
    hint.className = "language-hint";
    hint.lang = wanted;
    hint.setAttribute("role", "region");
    hint.setAttribute("aria-label", text);
    const message = document.createElement("p");
    message.textContent = text;
    const link = document.createElement("a");
    link.className = "language-hint-action";
    link.href = new URL(alternate.href).pathname + window.location.hash;
    link.textContent = action;
    link.dataset.umamiEvent = "language-switch-click";
    link.dataset.umamiEventLocation = "language-hint";
    link.addEventListener("click", () => {
      try { window.localStorage.setItem("terento-language", wanted); } catch {}
    });
    const dismiss = document.createElement("button");
    dismiss.type = "button";
    dismiss.className = "language-hint-close";
    dismiss.setAttribute("aria-label", close);
    dismiss.textContent = "×";
    dismiss.addEventListener("click", () => {
      try { window.localStorage.setItem("terento-language-hint", page); } catch {}
      hint.remove();
    });
    hint.append(message, link, dismiss);
    document.body.append(hint);
  };
  if (globalThis.document?.body) languageHint();
})();
