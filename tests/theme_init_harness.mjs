import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const source = fs.readFileSync(path.join(repo, "app", "static", "theme-init.js"), "utf8");

function run({ storedTheme = null, storedPalette = null, defaultTheme = "dark", defaultPalette = "classic", prefersDark = true } = {}) {
  const root = {
    dataset: {
      defaultTheme,
      defaultPalette,
      ui: JSON.stringify({ themeLabels: { dark: "Dark" } }),
    },
    classList: {
      added: [],
      add(name) {
        this.added.push(name);
      },
    },
  };
  const meta = {
    attrs: {},
    setAttribute(name, value) {
      this.attrs[name] = value;
    },
  };
  const icon = {
    attrs: {},
    setAttribute(name, value) {
      this.attrs[name] = value;
    },
  };
  const storage = new Map();
  if (storedTheme !== null) storage.set("colorTheme", storedTheme);
  if (storedPalette !== null) storage.set("colorPalette", storedPalette);
  const window = {
    matchMedia() {
      return { matches: prefersDark };
    },
  };
  const document = {
    documentElement: root,
    querySelector(selector) {
      if (selector === 'meta[name="theme-color"]') return meta;
      if (selector === 'link[rel="icon"]') return icon;
      return null;
    },
  };
  const sandbox = {
    window,
    document,
    localStorage: {
      getItem(key) {
        return storage.has(key) ? storage.get(key) : null;
      },
    },
  };
  vm.runInNewContext(source, sandbox, { filename: "theme-init.js" });
  return { root, meta, icon, ui: window.RIVULET_UI };
}

const results = [];
function check(name, fn) {
  try {
    fn();
    results.push({ name, ok: true });
    console.log(`PASS ${name}`);
  } catch (error) {
    results.push({ name, ok: false });
    console.error(`FAIL ${name}`);
    console.error(error);
  }
}

check("default is Classic dark with original logo and theme-color", () => {
  const { root, meta, icon, ui } = run();
  assert.equal(root.dataset.theme, "dark");
  assert.equal(root.dataset.themePreference, "dark");
  assert.equal(root.dataset.palette, "classic");
  assert.equal(meta.attrs.content, "#08090a");
  assert.equal(icon.attrs.href, "/static/brand-owl.svg");
  assert.deepEqual(root.classList.added, ["js"]);
  assert.equal(ui.themeLabels.dark, "Dark");
});

check("default Classic light resolves auto and light theme-color", () => {
  const light = run({ defaultTheme: "light", prefersDark: false });
  assert.equal(light.root.dataset.theme, "light");
  assert.equal(light.root.dataset.palette, "classic");
  assert.equal(light.meta.attrs.content, "#f4f4f5");
  const auto = run({ storedTheme: "auto", prefersDark: false });
  assert.equal(auto.root.dataset.theme, "light");
  assert.equal(auto.root.dataset.themePreference, "auto");
  assert.equal(auto.meta.attrs.content, "#f4f4f5");
});

check("stored Workbench palette applies before paint in dark and light", () => {
  const dark = run({ storedPalette: "workbench" });
  assert.equal(dark.root.dataset.palette, "workbench");
  assert.equal(dark.meta.attrs.content, "#10171b");
  assert.equal(dark.icon.attrs.href, "/static/brand-owl-workbench.svg");
  const light = run({ storedPalette: "workbench", storedTheme: "light" });
  assert.equal(light.root.dataset.palette, "workbench");
  assert.equal(light.root.dataset.theme, "light");
  assert.equal(light.meta.attrs.content, "#edf1f0");
});

check("invalid stored palette falls back to Classic", () => {
  const result = run({ storedPalette: "neon" });
  assert.equal(result.root.dataset.palette, "classic");
  assert.equal(result.meta.attrs.content, "#08090a");
  assert.equal(result.icon.attrs.href, "/static/brand-owl.svg");
});

const failed = results.filter((item) => !item.ok);
if (failed.length) {
  process.exitCode = 1;
} else {
  console.log(`Theme init harness: ${results.length}/${results.length} checks passed`);
}
