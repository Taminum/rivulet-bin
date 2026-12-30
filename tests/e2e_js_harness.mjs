import assert from "node:assert/strict";
import { webcrypto } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const webCrypto = globalThis.crypto ?? webcrypto;
const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const appJsPath = path.join(repo, "app", "static", "app.js");
const source = fs.readFileSync(appJsPath, "utf8");
const marker = "// --- Zero-knowledge encrypted pastes";
const markerIndex = source.indexOf(marker);
assert.ok(markerIndex >= 0, "E2E block marker not found in app.js");
const block = source.slice(markerIndex);

const sleep = (ms = 40) => new Promise((resolve) => setTimeout(resolve, ms));

function hasAncestorClass(el, className) {
  let node = el.parent;
  while (node) {
    if (node.classes && node.classes.has(className)) return true;
    node = node.parent;
  }
  return false;
}

function matches(el, selector) {
  if (selector === ".inline-copy input[readonly]") {
    return el.tagName === "INPUT" && (el.readOnly || el.attrs.has("readonly")) && hasAncestorClass(el, "inline-copy");
  }
  if (selector === 'input[name="encrypted"]') return el.tagName === "INPUT" && el.name === "encrypted";
  if (selector === 'form[data-encrypted="true"]') return el.tagName === "FORM" && el.dataset.encrypted === "true";
  if (selector === "a[data-encrypted-link]") return el.tagName === "A" && el.attrs.has("data-encrypted-link");
  if (selector === "[data-copy]") return el.attrs.has("data-copy");
  if (selector === ".editor-source") return el.classes.has("editor-source");
  const attrMatch = selector.match(/^\[([a-zA-Z0-9-]+)\]$/);
  if (attrMatch) {
    const name = attrMatch[1];
    return el.attrs.has(name);
  }
  return false;
}

class Element {
  constructor(tag, { classes = [], attrs = {}, dataset = {}, text = "" } = {}) {
    this.tagName = tag.toUpperCase();
    this.classes = new Set(classes);
    this.attrs = new Map(Object.entries(attrs));
    this.dataset = { ...dataset };
    this.textContent = text;
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.readOnly = false;
    this.hidden = false;
    this.name = "";
    this.type = "";
    this.href = "";
    this.children = [];
    this.listeners = new Map();
    this.parent = null;
  }
  appendChild(child) {
    child.parent = this;
    this.children.push(child);
    return child;
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  dispatch(type, event) {
    const ev = event || makeEvent();
    for (const fn of this.listeners.get(type) || []) fn(ev);
    return ev;
  }
  getAttribute(name) {
    return this.attrs.has(name) ? this.attrs.get(name) : null;
  }
  setAttribute(name, value) {
    this.attrs.set(name, value);
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[key] = value;
    }
  }
  hasAttribute(name) {
    return this.attrs.has(name);
  }
  descendants() {
    const out = [];
    const walk = (node) => {
      for (const child of node.children) {
        out.push(child);
        walk(child);
      }
    };
    walk(this);
    return out;
  }
  querySelectorAll(selector) {
    return this.descendants().filter((el) => matches(el, selector));
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

function makeEvent() {
  return {
    defaultPrevented: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
  };
}

class FakeStorage {
  constructor(initial = {}) {
    this.map = new Map(Object.entries(initial));
    this.failWrites = false;
  }
  get length() {
    return this.map.size;
  }
  key(index) {
    return [...this.map.keys()][index] ?? null;
  }
  getItem(key) {
    return this.map.has(key) ? this.map.get(key) : null;
  }
  setItem(key, value) {
    if (this.failWrites) {
      throw new Error("QuotaExceededError");
    }
    this.map.set(key, String(value));
  }
  removeItem(key) {
    this.map.delete(key);
  }
  dump() {
    return Object.fromEntries(this.map.entries());
  }
}

function bufToBase64Url(buf) {
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i]);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function encryptFixture(plaintext) {
  const key = await webCrypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
  const keyB64Url = bufToBase64Url(await webCrypto.subtle.exportKey("raw", key));
  const iv = webCrypto.getRandomValues(new Uint8Array(12));
  const cipher = await webCrypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(plaintext));
  const packed = new Uint8Array(iv.length + cipher.byteLength);
  packed.set(iv, 0);
  packed.set(new Uint8Array(cipher), iv.length);
  let binary = "";
  for (let i = 0; i < packed.length; i += 1) binary += String.fromCharCode(packed[i]);
  return { keyB64Url, ciphertext: btoa(binary) };
}

async function decryptFixture(ciphertextB64, keyB64Url) {
  const binary = atob(ciphertextB64.trim());
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  let b64 = keyB64Url.replace(/-/g, "+").replace(/_/g, "/");
  while (b64.length % 4) b64 += "=";
  const keyBinary = atob(b64);
  const rawKey = new Uint8Array(keyBinary.length);
  for (let i = 0; i < keyBinary.length; i += 1) rawKey[i] = keyBinary.charCodeAt(i);
  const key = await webCrypto.subtle.importKey("raw", rawKey, "AES-GCM", true, ["decrypt"]);
  const plain = await webCrypto.subtle.decrypt(
    { name: "AES-GCM", iv: bytes.slice(0, 12) },
    key,
    bytes.slice(12),
  );
  return new TextDecoder().decode(plain);
}

const results = [];
async function run(name, fn) {
  try {
    await fn();
    results.push({ name, ok: true });
    console.log(`PASS ${name}`);
  } catch (error) {
    results.push({ name, ok: false, error });
    console.error(`FAIL ${name}`);
    console.error(error);
  }
}

// Build a fresh DOM-like context per scenario and execute the real E2E block from app.js.
function loadWithBuilder(build) {
  const state = { nativeSubmits: [], alerts: [], replacedUrl: null };
  class HTMLFormElement extends Element {
    submit() {
      state.nativeSubmits.push(this);
    }
  }
  const storage = new FakeStorage();
  const window = {
    location: { hash: "", pathname: "/", search: "" },
    crypto: webCrypto,
    alert(message) {
      state.alerts.push(message);
    },
  };
  const history = {
    replaceState(_state, _title, url) {
      state.replacedUrl = url;
      const parsed = new URL(url, "http://localhost");
      window.location.pathname = parsed.pathname;
      window.location.search = parsed.search;
      window.location.hash = parsed.hash;
    },
  };
  const root = new Element("document");
  const built = build({ HTMLFormElement, Element, root, storage, window, history, state });
  for (const element of built.elements || []) root.appendChild(element);
  const forms = built.forms || [];
  const document = {
    querySelector(selector) {
      return root.querySelector(selector);
    },
    querySelectorAll(selector) {
      return root.querySelectorAll(selector);
    },
    createElement(tag) {
      return new Element(tag);
    },
  };
  const sandbox = {
    forms,
    document,
    window,
    history,
    sessionStorage: storage,
    HTMLFormElement,
    crypto: webCrypto,
    btoa,
    atob,
    TextEncoder,
    TextDecoder,
    console,
    setTimeout,
    clearTimeout,
  };
  vm.runInNewContext(block, sandbox, { filename: "app-e2e-block.js" });
  return { ...built, state, window, document, storage, root };
}

await run("publish encrypts plaintext, stores pending key, native submit keeps ciphertext", async () => {
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, storage }) => {
    storage.setItem("rivulet-enc-key", "legacy-global-key");
    const form = new HTMLFormElement("form");
    const toggle = new Element("input", { attrs: { "data-encrypt-toggle": "" } });
    toggle.checked = true;
    const textarea = new Element("textarea", { classes: ["editor-source"] });
    textarea.value = "secret plaintext body";
    form.appendChild(toggle);
    form.appendChild(textarea);
    return { forms: [form], elements: [form], form, toggle, textarea };
  });
  const event = makeEvent();
  ctx.form.dispatch("submit", event);
  assert.equal(event.defaultPrevented, true);
  assert.equal(ctx.state.nativeSubmits.length, 0);
  await sleep(60);
  assert.equal(ctx.state.nativeSubmits.length, 1);
  assert.notEqual(ctx.textarea.value, "secret plaintext body");
  assert.ok(ctx.textarea.value.length > 20);
  const hidden = ctx.form.querySelector('input[name="encrypted"]');
  assert.ok(hidden, "hidden encrypted field should be appended");
  assert.equal(hidden.value, "true");
  const stored = ctx.storage.dump();
  assert.equal(Object.keys(stored).length, 1);
  assert.ok(stored["rivulet-enc-key:pending"], "pending key should be stored");
  assert.equal(stored["rivulet-enc-key"], undefined);
  const pendingKey = stored["rivulet-enc-key:pending"];
  const plain = await decryptFixture(ctx.textarea.value, pendingKey);
  assert.equal(plain, "secret plaintext body");
});

await run("success page verifies pending key against ciphertext and binds it to slug", async () => {
  const fixture = await encryptFixture("success page body");
  const ctx = loadWithBuilder(({ Element, storage, window }) => {
    storage.setItem("rivulet-enc-key:pending", fixture.keyB64Url);
    storage.setItem("rivulet-enc-key:paste:old-slug", "stale-key-value");
    window.location.pathname = "/success/new-slug";
    const section = new Element("section", {
      attrs: { "data-success-encrypted": "" },
      dataset: { successSlug: "new-slug" },
    });
    const payload = new Element("pre", { attrs: { "data-encrypted-payload": "" }, text: fixture.ciphertext });
    const copyWrap = new Element("div", { classes: ["inline-copy"] });
    const input = new Element("input", { attrs: { readonly: "" } });
    input.value = "http://localhost/new-slug";
    copyWrap.appendChild(input);
    const copyButton = new Element("button", { attrs: { "data-copy": "http://localhost/raw/new-slug" } });
    const link = new Element("a", { attrs: { "data-encrypted-link": "" } });
    link.href = "http://localhost/new-slug";
    section.appendChild(payload);
    section.appendChild(copyWrap);
    section.appendChild(copyButton);
    section.appendChild(link);
    return { elements: [section], section, input, copyButton, link };
  });
  await sleep(80);
  const fragment = `#key=${fixture.keyB64Url}`;
  assert.ok(ctx.input.value.endsWith(fragment), ctx.input.value);
  assert.ok(ctx.copyButton.getAttribute("data-copy").endsWith(fragment));
  assert.ok(ctx.link.href.endsWith(fragment));
  assert.ok(ctx.window.location.hash.includes(`key=${fixture.keyB64Url}`));
  assert.ok(ctx.state.replacedUrl.includes(fragment));
  const stored = ctx.storage.dump();
  assert.equal(stored["rivulet-enc-key:pending"], undefined);
  assert.equal(stored["rivulet-enc-key:paste:old-slug"], undefined);
  assert.equal(stored["rivulet-enc-key:paste:new-slug"], fixture.keyB64Url);
});

await run("success page rejects a pending key that does not decrypt this paste", async () => {
  const fixtureA = await encryptFixture("paste A");
  const fixtureB = await encryptFixture("paste B");
  const ctx = loadWithBuilder(({ Element, storage, window }) => {
    storage.setItem("rivulet-enc-key:pending", fixtureA.keyB64Url);
    window.location.pathname = "/success/paste-b";
    const section = new Element("section", {
      attrs: { "data-success-encrypted": "" },
      dataset: { successSlug: "paste-b" },
    });
    const payload = new Element("pre", { attrs: { "data-encrypted-payload": "" }, text: fixtureB.ciphertext });
    const copyWrap = new Element("div", { classes: ["inline-copy"] });
    const input = new Element("input", { attrs: { readonly: "" } });
    input.value = "http://localhost/paste-b";
    copyWrap.appendChild(input);
    const link = new Element("a", { attrs: { "data-encrypted-link": "" } });
    link.href = "http://localhost/paste-b";
    section.appendChild(payload);
    section.appendChild(copyWrap);
    section.appendChild(link);
    return { elements: [section], section, input, link };
  });
  await sleep(80);
  assert.equal(ctx.input.value, "http://localhost/paste-b");
  assert.equal(ctx.link.href, "http://localhost/paste-b");
  assert.equal(ctx.state.replacedUrl, null);
  assert.equal(ctx.window.location.hash, "");
  const stored = ctx.storage.dump();
  assert.equal(stored["rivulet-enc-key:pending"], undefined, "stale pending key should be cleared");
  assert.equal(Object.keys(stored).length, 0);
});

await run("edit page without key keeps Save disabled and blocks submit", async () => {
  const fixture = await encryptFixture("locked body");
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, root, storage }) => {
    const form = new HTMLFormElement("form", {
      attrs: { action: "/edit/locked-slug" },
      dataset: { encrypted: "true", pasteSlug: "locked-slug" },
    });
    const textarea = new Element("textarea", { classes: ["editor-source"], attrs: { readonly: "" } });
    textarea.readOnly = true;
    textarea.value = fixture.ciphertext;
    const hidden = new Element("input");
    hidden.type = "hidden";
    hidden.name = "encrypted";
    hidden.value = "true";
    form.appendChild(textarea);
    form.appendChild(hidden);
    const status = new Element("p", {
      attrs: { "data-encrypted-edit-status": "" },
      dataset: {
        decryptingText: "Decrypting...",
        missingKeyText: "Missing key text",
        badKeyText: "Bad key text",
        pendingText: "Pending text",
        encryptFailedText: "Encrypt failed text",
      },
    });
    status.hidden = true;
    const save = new Element("button", { attrs: { "data-encrypted-save": "" } });
    save.disabled = true;
    root.appendChild(status);
    root.appendChild(save);
    void storage;
    return { forms: [form], elements: [form, status, save], form, textarea, status, save };
  });
  await sleep(40);
  assert.equal(ctx.save.disabled, true);
  assert.equal(ctx.textarea.readOnly, true);
  assert.equal(ctx.status.textContent, "Missing key text");
  assert.equal(ctx.state.alerts.length, 1);
  const event = makeEvent();
  ctx.form.dispatch("submit", event);
  assert.equal(event.defaultPrevented, true);
  await sleep(40);
  assert.equal(ctx.state.nativeSubmits.length, 0);
  assert.equal(ctx.textarea.value, fixture.ciphertext);
  assert.equal(Object.keys(ctx.storage.dump()).length, 0);
});

await run("edit page with wrong key never re-encrypts ciphertext or submits", async () => {
  const fixture = await encryptFixture("right body");
  const other = await encryptFixture("other body");
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, root, window }) => {
    window.location.hash = `#key=${other.keyB64Url}`;
    const form = new HTMLFormElement("form", {
      attrs: { action: "/edit/wrong-slug" },
      dataset: { encrypted: "true", pasteSlug: "wrong-slug" },
    });
    const textarea = new Element("textarea", { classes: ["editor-source"], attrs: { readonly: "" } });
    textarea.readOnly = true;
    textarea.value = fixture.ciphertext;
    const hidden = new Element("input");
    hidden.name = "encrypted";
    hidden.value = "true";
    form.appendChild(textarea);
    form.appendChild(hidden);
    const status = new Element("p", {
      attrs: { "data-encrypted-edit-status": "" },
      dataset: {
        decryptingText: "Decrypting...",
        missingKeyText: "Missing key text",
        badKeyText: "Bad key text",
        pendingText: "Pending text",
        encryptFailedText: "Encrypt failed text",
      },
    });
    const save = new Element("button", { attrs: { "data-encrypted-save": "" } });
    save.disabled = true;
    root.appendChild(status);
    root.appendChild(save);
    return { forms: [form], elements: [form, status, save], form, textarea, status, save };
  });
  await sleep(60);
  assert.equal(ctx.save.disabled, true);
  assert.equal(ctx.textarea.readOnly, true);
  assert.equal(ctx.textarea.value, fixture.ciphertext);
  assert.equal(ctx.status.textContent, "Bad key text");
  const event = makeEvent();
  ctx.form.dispatch("submit", event);
  assert.equal(event.defaultPrevented, true);
  await sleep(50);
  assert.equal(ctx.state.nativeSubmits.length, 0);
  assert.equal(ctx.textarea.value, fixture.ciphertext);
  assert.equal(Object.keys(ctx.storage.dump()).length, 0);
  assert.equal(ctx.state.alerts.length >= 2, true);
});

await run("edit page does not reuse a key stored for another slug", async () => {
  const fixture = await encryptFixture("scoped body");
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, root, storage }) => {
    storage.setItem("rivulet-enc-key:paste:other-slug", fixture.keyB64Url);
    const form = new HTMLFormElement("form", {
      attrs: { action: "/edit/scoped-slug" },
      dataset: { encrypted: "true", pasteSlug: "scoped-slug" },
    });
    const textarea = new Element("textarea", { classes: ["editor-source"], attrs: { readonly: "" } });
    textarea.readOnly = true;
    textarea.value = fixture.ciphertext;
    form.appendChild(textarea);
    const status = new Element("p", {
      attrs: { "data-encrypted-edit-status": "" },
      dataset: {
        decryptingText: "Decrypting...",
        missingKeyText: "Missing key text",
        badKeyText: "Bad key text",
        pendingText: "Pending text",
        encryptFailedText: "Encrypt failed text",
      },
    });
    const save = new Element("button", { attrs: { "data-encrypted-save": "" } });
    save.disabled = true;
    root.appendChild(status);
    root.appendChild(save);
    return { forms: [form], elements: [form, status, save], form, textarea, status, save };
  });
  await sleep(50);
  assert.equal(ctx.save.disabled, true);
  assert.equal(ctx.status.textContent, "Missing key text");
  assert.equal(ctx.textarea.value, fixture.ciphertext);
});

await run("edit page blocks Save until decryption finishes, then re-encrypts on save", async () => {
  const fixture = await encryptFixture("edit me");
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, root, window, storage }) => {
    window.location.hash = `#key=${fixture.keyB64Url}`;
    const form = new HTMLFormElement("form", {
      attrs: { action: "/edit/edit-slug" },
      dataset: { encrypted: "true", pasteSlug: "edit-slug" },
    });
    const textarea = new Element("textarea", { classes: ["editor-source"], attrs: { readonly: "" } });
    textarea.readOnly = true;
    textarea.value = fixture.ciphertext;
    const hidden = new Element("input");
    hidden.name = "encrypted";
    hidden.value = "true";
    form.appendChild(textarea);
    form.appendChild(hidden);
    const status = new Element("p", {
      attrs: { "data-encrypted-edit-status": "" },
      dataset: {
        decryptingText: "Decrypting...",
        missingKeyText: "Missing key text",
        badKeyText: "Bad key text",
        pendingText: "Pending text",
        encryptFailedText: "Encrypt failed text",
      },
    });
    const save = new Element("button", { attrs: { "data-encrypted-save": "" } });
    save.disabled = true;
    root.appendChild(status);
    root.appendChild(save);
    void storage;
    return { forms: [form], elements: [form, status, save], form, textarea, status, save };
  });
  const earlyEvent = makeEvent();
  ctx.form.dispatch("submit", earlyEvent);
  assert.equal(earlyEvent.defaultPrevented, true);
  assert.equal(ctx.state.nativeSubmits.length, 0);
  assert.equal(ctx.status.textContent, "Pending text");
  await sleep(60);
  assert.equal(ctx.save.disabled, false);
  assert.equal(ctx.textarea.readOnly, false);
  assert.equal(ctx.textarea.value, "edit me");
  assert.equal(ctx.status.hidden, true);

  ctx.textarea.value = "edited plaintext";
  const saveEvent = makeEvent();
  ctx.form.dispatch("submit", saveEvent);
  assert.equal(saveEvent.defaultPrevented, true);
  assert.equal(ctx.state.nativeSubmits.length, 0);
  await sleep(80);
  assert.equal(ctx.state.nativeSubmits.length, 1);
  assert.notEqual(ctx.textarea.value, "edited plaintext");
  assert.notEqual(ctx.textarea.value, fixture.ciphertext);
  const decrypted = await decryptFixture(ctx.textarea.value, fixture.keyB64Url);
  assert.equal(decrypted, "edited plaintext");
  const stored = ctx.storage.dump();
  assert.equal(stored["rivulet-enc-key:pending"], fixture.keyB64Url);
  assert.equal(stored["rivulet-enc-key:paste:edit-slug"], fixture.keyB64Url);
  assert.ok(ctx.form.getAttribute("action").includes(`#key=${fixture.keyB64Url}`));
});

await run("edit page falls back to slug-scoped key when hash is missing after reload", async () => {
  const fixture = await encryptFixture("reload body");
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, root, storage }) => {
    storage.setItem("rivulet-enc-key:paste:reload-slug", fixture.keyB64Url);
    const form = new HTMLFormElement("form", {
      attrs: { action: "/edit/reload-slug" },
      dataset: { encrypted: "true", pasteSlug: "reload-slug" },
    });
    const textarea = new Element("textarea", { classes: ["editor-source"], attrs: { readonly: "" } });
    textarea.readOnly = true;
    textarea.value = fixture.ciphertext;
    form.appendChild(textarea);
    const status = new Element("p", {
      attrs: { "data-encrypted-edit-status": "" },
      dataset: {
        decryptingText: "Decrypting...",
        missingKeyText: "Missing key text",
        badKeyText: "Bad key text",
        pendingText: "Pending text",
        encryptFailedText: "Encrypt failed text",
      },
    });
    const save = new Element("button", { attrs: { "data-encrypted-save": "" } });
    save.disabled = true;
    root.appendChild(status);
    root.appendChild(save);
    return { forms: [form], elements: [form, status, save], form, textarea, status, save };
  });
  await sleep(60);
  assert.equal(ctx.save.disabled, false);
  assert.equal(ctx.textarea.value, "reload body");
});

await run("publish aborts without submitting when the generated key cannot be stored", async () => {
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, storage }) => {
    storage.failWrites = true;
    const form = new HTMLFormElement("form");
    const toggle = new Element("input", { attrs: { "data-encrypt-toggle": "" } });
    toggle.checked = true;
    const textarea = new Element("textarea", { classes: ["editor-source"] });
    textarea.value = "secret body";
    form.appendChild(toggle);
    form.appendChild(textarea);
    return { forms: [form], elements: [form], form, toggle, textarea };
  });
  const event = makeEvent();
  ctx.form.dispatch("submit", event);
  assert.equal(event.defaultPrevented, true);
  await sleep(80);
  assert.equal(ctx.state.nativeSubmits.length, 0);
  assert.equal(ctx.textarea.value, "secret body");
  assert.equal(ctx.form.querySelector('input[name="encrypted"]'), null);
  assert.equal(ctx.state.alerts.length, 1);
  assert.equal(Object.keys(ctx.storage.dump()).length, 0);

  ctx.storage.failWrites = false;
  const retry = makeEvent();
  ctx.form.dispatch("submit", retry);
  assert.equal(retry.defaultPrevented, true);
  await sleep(80);
  assert.equal(ctx.state.nativeSubmits.length, 1);
  assert.notEqual(ctx.textarea.value, "secret body");
  assert.ok(ctx.storage.dump()["rivulet-enc-key:pending"]);
});

await run("publishing a plaintext paste clears any stale pending key", async () => {
  const ctx = loadWithBuilder(({ HTMLFormElement, Element, storage }) => {
    storage.setItem("rivulet-enc-key:pending", "stale-key");
    const form = new HTMLFormElement("form");
    const toggle = new Element("input", { attrs: { "data-encrypt-toggle": "" } });
    toggle.checked = false;
    const textarea = new Element("textarea", { classes: ["editor-source"] });
    textarea.value = "plain body";
    form.appendChild(toggle);
    form.appendChild(textarea);
    return { forms: [form], elements: [form], form, toggle, textarea };
  });
  const event = makeEvent();
  ctx.form.dispatch("submit", event);
  assert.equal(event.defaultPrevented, false);
  assert.equal(ctx.state.nativeSubmits.length, 0);
  assert.equal(ctx.storage.dump()["rivulet-enc-key:pending"], undefined);
});

const failed = results.filter((item) => !item.ok);
console.log(`\n${results.length - failed.length}/${results.length} JS E2E harness checks passed`);
if (failed.length > 0) process.exit(1);
