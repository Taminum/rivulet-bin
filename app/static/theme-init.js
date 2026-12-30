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
  const themeColorMeta = document.querySelector('meta[name="theme-color"]');
  if (themeColorMeta) {
    themeColorMeta.setAttribute("content", resolved === "dark" ? "#10171b" : "#edf1f0");
  }
  try {
    window.RIVULET_UI = JSON.parse(root.dataset.ui || "{}");
  } catch {
    window.RIVULET_UI = {};
  }
})();
