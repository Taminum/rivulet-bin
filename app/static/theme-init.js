(function () {
  const root = document.documentElement;
  root.classList.add("js");
  const serverDefault = root.dataset.defaultTheme || "dark";
  let stored = serverDefault || "dark";
  try {
    stored = localStorage.getItem("colorTheme") || stored;
  } catch {
    stored = serverDefault || "dark";
  }
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const resolved = stored === "auto" ? (prefersDark ? "dark" : "light") : stored;
  root.dataset.theme = resolved;
  root.dataset.themePreference = stored;

  const palettes = ["classic", "workbench"];
  const defaultPalette = root.dataset.defaultPalette || "classic";
  let palette = palettes.includes(defaultPalette) ? defaultPalette : "classic";
  try {
    const storedPalette = localStorage.getItem("colorPalette");
    if (palettes.includes(storedPalette)) {
      palette = storedPalette;
    }
  } catch {
    palette = palettes.includes(defaultPalette) ? defaultPalette : "classic";
  }
  root.dataset.palette = palette;

  const themeColorMeta = document.querySelector('meta[name="theme-color"]');
  if (themeColorMeta) {
    const colors = palette === "workbench"
      ? { dark: "#10171b", light: "#edf1f0" }
      : { dark: "#08090a", light: "#f4f4f5" };
    themeColorMeta.setAttribute("content", resolved === "dark" ? colors.dark : colors.light);
  }
  const iconLink = document.querySelector('link[rel="icon"]');
  if (iconLink) {
    iconLink.setAttribute("href", palette === "workbench" ? "/static/brand-owl-workbench.svg" : "/static/brand-owl.svg");
  }
  try {
    window.RIVULET_UI = JSON.parse(root.dataset.ui || "{}");
  } catch {
    window.RIVULET_UI = {};
  }
})();
