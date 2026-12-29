import assert from "node:assert/strict";
import { webcrypto } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const webCrypto = globalThis.crypto ?? webcrypto;
const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const source = fs.readFileSync(path.join(repo, "app", "static", "app.js"), "utf8");

const sleep = (ms = 30) => new Promise((resolve) => setTimeout(resolve, ms));

function createDeferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function parseSelector(selector) {
  const parts = [];
  for (const rawPart of selector.split(",")) {
    const part = rawPart.trim();
    if (!part) continue;
    const tokens = [];
    let rest = part;
    const tagMatch = rest.match(/^([a-zA-Z][\w-]*)/);
    if (tagMatch) {
      tokens.push({ kind: "tag", value: tagMatch[1].toUpperCase() });
      rest = rest.slice(tagMatch[0].length);
    }
    while (rest.length > 0) {
      if (rest.startsWith(".")) {
        const match = rest.match(/^\.([\w-]+)/);
        assert.ok(match, `Unsupported selector: ${selector}`);
        tokens.push({ kind: "class", value: match[1] });
        rest = rest.slice(match[0].length);
      } else if (rest.startsWith("#")) {
        const match = rest.match(/^#([\w-]+)/);
        assert.ok(match, `Unsupported selector: ${selector}`);
        tokens.push({ kind: "id", value: match[1] });
        rest = rest.slice(match[0].length);
      } else if (rest.startsWith("[")) {
        const match = rest.match(/^\[([\w-]+)(?:="([^"]*)")?\]/);
        assert.ok(match, `Unsupported selector: ${selector}`);
        tokens.push({ kind: "attr", name: match[1], value: match[2] });
        rest = rest.slice(match[0].length);
      } else {
        throw new Error(`Unsupported selector: ${selector} (at ${rest})`);
      }
    }
    parts.push(tokens);
  }
  return parts;
}

function matchesSelector(element, selector) {
  for (const tokens of parseSelector(selector)) {
    let ok = true;
    for (const token of tokens) {
      if (token.kind === "tag" && element.tagName !== token.value) ok = false;
      if (token.kind === "class" && !element.classes.has(token.value)) ok = false;
      if (token.kind === "id" && element.id !== token.value) ok = false;
      if (token.kind === "attr") {
        if (!element.attrs.has(token.name)) ok = false;
        else if (token.value !== undefined && String(element.attrs.get(token.name)) !== token.value) ok = false;
      }
      if (!ok) break;
    }
    if (ok) return true;
  }
  return false;
}

function makeClassList(element) {
  return {
    add(...names) {
      for (const name of names) element.classes.add(name);
    },
    remove(...names) {
      for (const name of names) element.classes.delete(name);
    },
    toggle(name, force) {
      const next = force === undefined ? !element.classes.has(name) : Boolean(force);
      if (next) element.classes.add(name);
      else element.classes.delete(name);
      return next;
    },
    contains(name) {
      return element.classes.has(name);
    },
  };
}

class FakeElement {
  constructor(tag, { classes = [], attrs = {}, text = "" } = {}) {
    this.tagName = tag.toUpperCase();
    this.classes = new Set(classes);
    this.attrs = new Map(Object.entries(attrs));
    this.dataset = {};
    for (const [key, value] of Object.entries(attrs)) {
      if (key.startsWith("data-")) {
        this.dataset[key.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = value;
      }
    }
    this.textContent = text;
    this.innerHTML = "";
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.readOnly = false;
    this.hidden = false;
    this.title = "";
    this.type = "";
    this.name = "";
    this.href = "";
    this.style = {};
    this.children = [];
    this.parent = null;
    this.listeners = new Map();
    this.selectionStart = 0;
    this.selectionEnd = 0;
    this.scrollTop = 0;
    this.clientHeight = 400;
    this.classList = makeClassList(this);
  }
  get id() {
    return this.attrs.get("id") || "";
  }
  set id(value) {
    this.attrs.set("id", value);
  }
  appendChild(child) {
    child.parent = this;
    this.children.push(child);
    return child;
  }
  append(...nodes) {
    for (const node of nodes) {
      if (typeof node === "string") this.textContent += node;
      else this.appendChild(node);
    }
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.textContent = "";
    for (const node of nodes) {
      if (typeof node === "string") this.textContent += node;
      else this.appendChild(node);
    }
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  removeEventListener(type, fn) {
    const list = this.listeners.get(type);
    if (!list) return;
    this.listeners.set(type, list.filter((item) => item !== fn));
  }
  getAttribute(name) {
    return this.attrs.has(name) ? this.attrs.get(name) : null;
  }
  setAttribute(name, value) {
    this.attrs.set(name, String(value));
    if (name.startsWith("data-")) {
      this.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(value);
    }
  }
  removeAttribute(name) {
    this.attrs.delete(name);
    if (name.startsWith("data-")) {
      delete this.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())];
    }
  }
  hasAttribute(name) {
    return this.attrs.has(name);
  }
  matches(selector) {
    return matchesSelector(this, selector);
  }
  closest(selector) {
    let node = this;
    while (node) {
      if (node.matches && node.matches(selector)) return node;
      node = node.parent;
    }
    return null;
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
    return this.descendants().filter((element) => element.matches(selector));
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  focus() {}
  select() {}
  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }
  setRangeText(replacement, start, end, mode = "end") {
    const value = this.value;
    this.value = value.slice(0, start) + replacement + value.slice(end);
    if (mode === "end") this.selectionStart = this.selectionEnd = start + replacement.length;
  }
  scrollIntoView() {}
  cloneNode() {
    const copy = new FakeElement(this.tagName.toLowerCase());
    copy.textContent = this.textContent;
    copy.innerHTML = this.innerHTML;
    return copy;
  }
  dispatch(type, event = null) {
    const ev = event || {
      type,
      target: this,
      defaultPrevented: false,
      preventDefault() {
        this.defaultPrevented = true;
      },
    };
    if (!ev.target) ev.target = this;
    let node = this;
    while (node) {
      for (const fn of node.listeners.get(type) || []) fn(ev);
      node = node.parent;
    }
    if (this._document) {
      for (const fn of this._document.listeners.get(type) || []) fn(ev);
    }
    return ev;
  }
}

class FakeHTMLElement extends FakeElement {}
class FakeHTMLInputElement extends FakeHTMLElement {}
class FakeHTMLTextAreaElement extends FakeHTMLElement {}
class FakeHTMLAnchorElement extends FakeHTMLElement {}
class FakeHTMLButtonElement extends FakeHTMLElement {}
class FakeHTMLFormElement extends FakeHTMLElement {
  submit() {
    this._nativeSubmitted = (this._nativeSubmitted || 0) + 1;
  }
  requestSubmit() {
    this.dispatch("submit", {
      type: "submit",
      target: this,
      defaultPrevented: false,
      preventDefault() {
        this.defaultPrevented = true;
      },
    });
  }
}

class FakeStorage {
  constructor() {
    this.map = new Map();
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
    this.map.set(key, String(value));
  }
  removeItem(key) {
    this.map.delete(key);
  }
  dump() {
    return Object.fromEntries(this.map.entries());
  }
}

function createFakeCodeMirror(state) {
  function createEditor(textarea, options) {
    const editor = {
      options: { ...options },
      value: textarea.value,
      selection: { anchor: { line: 0, ch: 0 }, head: { line: 0, ch: 0 } },
      listeners: new Map(),
      textarea,
      wrapper: new FakeHTMLElement("div"),
      getValue() {
        return this.value;
      },
      setValue(next) {
        this.value = next;
        this.emit("change", { origin: "setValue" });
      },
      on(type, fn) {
        if (!this.listeners.has(type)) this.listeners.set(type, []);
        this.listeners.get(type).push(fn);
      },
      emit(type, payload) {
        for (const fn of this.listeners.get(type) || []) fn(this, payload);
      },
      setOption(name, value) {
        this.options[name] = value;
      },
      getOption(name) {
        return this.options[name];
      },
      getWrapperElement() {
        return this.wrapper;
      },
      save() {
        textarea.value = this.value;
      },
      lineCount() {
        return this.value.split("\n").length;
      },
      getLine(line) {
        return this.value.split("\n")[line] ?? "";
      },
      getLineHandle(line) {
        return { line };
      },
      addLineClass() {},
      removeLineClass() {},
      focus() {},
      setSelection(from, to) {
        this.selection = { anchor: from, head: to };
      },
      setCursor(pos) {
        this.selection = { anchor: pos, head: pos };
      },
      getCursor() {
        return this.selection.head;
      },
      scrollIntoView() {},
      foldCode() {},
      somethingSelected() {
        return this.selection.anchor !== this.selection.head;
      },
      indentSelection() {},
      replaceSelection(text) {
        this.value += text;
      },
      getDoc() {
        return {
          undo() {},
          redo() {},
        };
      },
    };
    textarea.style.display = "none";
    textarea._rivuletEditor = editor;
    if (textarea.form) {
      textarea.form.addEventListener("submit", () => editor.save());
    }
    state.editors.push(editor);
    return editor;
  }
  return {
    fromTextArea: createEditor,
    defineMode() {},
    getMode() {
      return {};
    },
    overlayMode(mode) {
      return mode;
    },
    _rivuletModesRegistered: false,
  };
}

function buildSandbox({ withCodeMirror = true, fetchHandler = null, page = null } = {}) {
  const state = {
    fetchCalls: [],
    nativeSubmits: [],
    alerts: [],
    editors: [],
  };
  const localStorage = new FakeStorage();
  const sessionStorage = new FakeStorage();
  const root = new FakeHTMLElement("document");
  const documentListeners = new Map();
  const document = {
    listeners: documentListeners,
    documentElement: new FakeHTMLElement("html"),
    body: new FakeHTMLElement("body"),
    addEventListener(type, fn) {
      if (!documentListeners.has(type)) documentListeners.set(type, []);
      documentListeners.get(type).push(fn);
    },
    createElement(tag) {
      return makeElement(tag, {}, document);
    },
    querySelector(selector) {
      return root.querySelector(selector);
    },
    querySelectorAll(selector) {
      return root.querySelectorAll(selector);
    },
  };
  document.documentElement.dataset.themePreference = "dark";
  const history = {
    replaceState() {},
  };
  const location = { hash: "", pathname: "/", search: "", href: "http://localhost/" };
  const window = {
    document,
    location,
    history,
    localStorage,
    sessionStorage,
    crypto: webCrypto,
    setTimeout,
    clearTimeout,
    requestAnimationFrame(callback) {
      callback(0);
      return 1;
    },
    getComputedStyle() {
      return { lineHeight: "20px", paddingTop: "0px" };
    },
    matchMedia() {
      return { matches: false, addEventListener() {} };
    },
    alert(message) {
      state.alerts.push(message);
    },
    confirm() {
      return true;
    },
    addEventListener() {},
  };
  if (withCodeMirror) {
    window.CodeMirror = createFakeCodeMirror(state);
  }
  const fetch = async (url, options = {}) => {
    const call = {
      url,
      options,
      body: options.body,
      signal: options.signal,
    };
    state.fetchCalls.push(call);
    if (fetchHandler) {
      return fetchHandler(call);
    }
    return {
      ok: true,
      status: 200,
      async text() {
        return "";
      },
      async json() {
        return {};
      },
    };
  };
  const sandbox = {
    window,
    document,
    navigator: {},
    localStorage,
    sessionStorage,
    history,
    location,
    fetch,
    URLSearchParams,
    FormData,
    AbortController,
    setTimeout,
    clearTimeout,
    console,
    crypto: webCrypto,
    btoa,
    atob,
    TextEncoder,
    TextDecoder,
    requestAnimationFrame: window.requestAnimationFrame,
    getComputedStyle: window.getComputedStyle,
    alert: window.alert,
    confirm: window.confirm,
    HTMLFormElement: FakeHTMLFormElement,
    HTMLInputElement: FakeHTMLInputElement,
    HTMLTextAreaElement: FakeHTMLTextAreaElement,
    HTMLAnchorElement: FakeHTMLAnchorElement,
    HTMLButtonElement: FakeHTMLButtonElement,
    HTMLElement: FakeHTMLElement,
  };
  window.window = window;

  function makeElement(tag, options = {}, ownerDocument = document) {
    const lower = tag.toLowerCase();
    let element;
    if (lower === "form") element = new FakeHTMLFormElement(lower, options);
    else if (lower === "input") element = new FakeHTMLInputElement(lower, options);
    else if (lower === "textarea") element = new FakeHTMLTextAreaElement(lower, options);
    else if (lower === "a") element = new FakeHTMLAnchorElement(lower, options);
    else if (lower === "button") element = new FakeHTMLButtonElement(lower, options);
    else element = new FakeHTMLElement(lower, options);
    element._document = ownerDocument;
    return element;
  }

  function appendToRoot(element) {
    root.appendChild(element);
    return element;
  }

  function buildEditorPage(options = {}) {
    const {
      mode = "auto",
      syntax = "auto",
      syntaxManagement = "auto",
      content = "",
      formAction = "/publish",
      encrypted = false,
      withEncryptToggle = false,
      withPreview = true,
    } = options;
    const form = makeElement("form", {
      attrs: {
        id: "paste-form",
        action: formAction,
        method: "post",
        "data-paste-form": "",
      },
    });
    form.id = "paste-form";
    if (withPreview) form.setAttribute("data-markdown-form", "");
    if (encrypted) form.setAttribute("data-encrypted", "true");
    const csrf = makeElement("input", { attrs: { type: "hidden", name: "csrf_token", value: "csrf-token" } });
    csrf.name = "csrf_token";
    csrf.value = "csrf-token";
    form.appendChild(csrf);
    const wrapper = makeElement("label", { classes: ["editor-field"] });
    const textarea = makeElement("textarea", { classes: ["editor-source"] });
    textarea.name = "content";
    textarea.value = content;
    textarea.form = form;
    wrapper.appendChild(textarea);
    form.appendChild(wrapper);
    if (withPreview) {
      const previewPanel = makeElement("div", { attrs: { "data-editor-preview": "" } });
      previewPanel.hidden = true;
      const previewContent = makeElement("div", { attrs: { "data-preview-content": "" } });
      previewPanel.appendChild(previewContent);
      form.appendChild(previewPanel);
      form._previewPanel = previewPanel;
      form._previewContent = previewContent;
    }
    let encryptToggle = null;
    if (withEncryptToggle) {
      encryptToggle = makeElement("input", { attrs: { type: "checkbox", "data-encrypt-toggle": "" } });
      encryptToggle.checked = false;
      form.appendChild(encryptToggle);
      form._encryptToggle = encryptToggle;
    }
    const modeField = makeElement("select", { attrs: { form: "paste-form", name: "mode" } });
    modeField.value = mode;
    const syntaxField = makeElement("select", {
      attrs: { form: "paste-form", name: "syntax", "data-syntax-management": syntaxManagement },
    });
    syntaxField.value = syntax;
    syntaxField.dataset.syntaxManagement = syntaxManagement;
    const previewButton = withPreview
      ? makeElement("button", { attrs: { type: "button", "data-preview-toggle": "", hidden: "" } })
      : null;
    if (previewButton) previewButton.hidden = true;
    const elements = [form, modeField, syntaxField];
    if (previewButton) elements.push(previewButton);
    for (const element of elements) appendToRoot(element);
    return {
      form,
      textarea,
      wrapper,
      previewPanel: form._previewPanel,
      previewContent: form._previewContent,
      previewButton,
      modeField,
      syntaxField,
      encryptToggle,
      elements,
    };
  }

  const builtPage = page ? page({ makeElement, appendToRoot, root, document }) : buildEditorPage();
  vm.runInNewContext(source, sandbox, { filename: "app.js" });
  return { sandbox, window, document, root, state, storage: { localStorage, sessionStorage }, ...builtPage };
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

function responseWithText(text, ok = true) {
  return {
    ok,
    status: ok ? 200 : 500,
    async text() {
      return text;
    },
    async json() {
      return JSON.parse(text);
    },
  };
}

await run("preview reads live CodeMirror value and reacts to editor changes", async () => {
  const ctx2 = buildSandbox({
    fetchHandler: async (call) => {
      if (call.url === "/preview") {
        const params = new URLSearchParams(call.body);
        return responseWithText(`<p>${params.get("content")}</p>`);
      }
      return responseWithText("{}");
    },
    page: null,
  });
  assert.ok(ctx2.form);
  assert.equal(ctx2.previewButton.hidden, false);
  assert.equal(ctx2.previewButton.disabled, true);
  ctx2.modeField.value = "markdown";
  ctx2.syntaxField.value = "markdown";
  ctx2.syntaxField.dataset.syntaxManagement = "manual";
  ctx2.modeField.dispatch("change");
  ctx2.syntaxField.dispatch("change");
  assert.equal(ctx2.previewButton.disabled, false);
  const editor = ctx2.form._rivuletEditor;
  assert.ok(editor, "CodeMirror editor should be attached");
  editor.setValue("# Live title");
  assert.equal(ctx2.textarea.value, "");
  ctx2.previewButton.dispatch("click");
  assert.equal(ctx2.previewPanel.hidden, false);
  await sleep(60);
  const previewCall = ctx2.state.fetchCalls.find((call) => call.url === "/preview");
  assert.ok(previewCall, "preview fetch should be issued");
  assert.equal(new URLSearchParams(previewCall.body).get("content"), "# Live title");
  assert.equal(ctx2.previewContent.innerHTML, "<p># Live title</p>");

  // Reacts to a subsequent real editor change with debounce.
  const callsBefore = ctx2.state.fetchCalls.filter((call) => call.url === "/preview").length;
  editor.setValue("second value");
  editor.setValue("third value");
  await sleep(20);
  assert.equal(
    ctx2.state.fetchCalls.filter((call) => call.url === "/preview").length,
    callsBefore,
    "debounce should coalesce rapid edits",
  );
  await sleep(280);
  const previewCalls = ctx2.state.fetchCalls.filter((call) => call.url === "/preview");
  assert.equal(previewCalls.length, callsBefore + 1);
  assert.equal(new URLSearchParams(previewCalls.at(-1).body).get("content"), "third value");
});

await run("preview ignores stale responses and aborts previous request", async () => {
  const deferreds = [];
  const ctx = buildSandbox({
    fetchHandler: async (call) => {
      if (call.url === "/preview") {
        const deferred = createDeferred();
        deferreds.push(deferred);
        return deferred.promise;
      }
      return responseWithText("{}");
    },
    page: null,
  });
  ctx.modeField.value = "markdown";
  ctx.syntaxField.value = "markdown";
  ctx.syntaxField.dataset.syntaxManagement = "manual";
  ctx.modeField.dispatch("change");
  const editor = ctx.form._rivuletEditor;
  editor.setValue("first");
  ctx.previewButton.dispatch("click");
  await sleep(20);
  assert.equal(deferreds.length, 1);
  editor.setValue("second");
  await sleep(240);
  assert.equal(deferreds.length, 2);
  assert.equal(deferreds[0].signalAborted, undefined);
  const firstCall = ctx.state.fetchCalls.find((call) => call.url === "/preview");
  assert.equal(firstCall.signal.aborted, true, "previous request should be aborted");
  deferreds[1].resolve(responseWithText("<p>second</p>"));
  await sleep(20);
  assert.equal(ctx.previewContent.innerHTML, "<p>second</p>");
  deferreds[0].resolve(responseWithText("<p>first stale</p>"));
  await sleep(20);
  assert.equal(ctx.previewContent.innerHTML, "<p>second</p>");
});

await run("preview falls back to local text and never sends encrypted content", async () => {
  const ctx = buildSandbox({
    fetchHandler: async () => responseWithText("failed", false),
    page: null,
  });
  const page = ctx;
  page.modeField.value = "markdown";
  page.syntaxField.value = "markdown";
  page.syntaxField.dataset.syntaxManagement = "manual";
  page.modeField.dispatch("change");
  const editor = page.form._rivuletEditor;
  editor.setValue("# fallback");
  page.previewButton.dispatch("click");
  await sleep(60);
  assert.equal(page.previewContent.textContent, "# fallback");
  assert.equal(page.state.fetchCalls.filter((call) => call.url === "/preview").length, 1);
});

await run("encrypted publish context skips preview network and keeps text local", async () => {
  const ctx = buildSandbox({
    fetchHandler: async (call) => {
      throw new Error(`Unexpected fetch to ${call.url}`);
    },
    page: ({ makeElement, appendToRoot }) => {
      const form = makeElement("form", { attrs: { id: "paste-form", "data-paste-form": "", "data-markdown-form": "" } });
      form.id = "paste-form";
      const textarea = makeElement("textarea", { classes: ["editor-source"] });
      textarea.value = "plain";
      textarea.form = form;
      form.appendChild(textarea);
      const previewPanel = makeElement("div", { attrs: { "data-editor-preview": "" } });
      previewPanel.hidden = true;
      const previewContent = makeElement("div", { attrs: { "data-preview-content": "" } });
      previewPanel.appendChild(previewContent);
      form.appendChild(previewPanel);
      const encryptToggle = makeElement("input", { attrs: { type: "checkbox", "data-encrypt-toggle": "" } });
      encryptToggle.checked = true;
      form.appendChild(encryptToggle);
      const modeField = makeElement("select", { attrs: { form: "paste-form", name: "mode" } });
      modeField.value = "markdown";
      const syntaxField = makeElement("select", {
        attrs: { form: "paste-form", name: "syntax", "data-syntax-management": "manual" },
      });
      syntaxField.value = "markdown";
      const previewButton = makeElement("button", { attrs: { type: "button", "data-preview-toggle": "" } });
      for (const element of [form, modeField, syntaxField, previewButton]) appendToRoot(element);
      return { form, textarea, previewPanel, previewContent, previewButton, modeField, syntaxField, encryptToggle };
    },
  });
  const editor = ctx.form._rivuletEditor;
  editor.setValue("secret markdown");
  ctx.previewButton.dispatch("click");
  await sleep(40);
  assert.equal(ctx.state.fetchCalls.length, 0);
  assert.equal(ctx.previewContent.textContent, "secret markdown");
});

await run("mode/syntax/preview switching preserves editor value and selection", async () => {
  const ctx = buildSandbox({
    fetchHandler: async (call) => {
      if (call.url === "/detect-syntax") return responseWithText(JSON.stringify({ syntax: "python" }));
      if (call.url === "/preview") return responseWithText("<p>ok</p>");
      return responseWithText("{}");
    },
    page: null,
  });
  ctx.modeField.value = "markdown";
  ctx.syntaxField.value = "markdown";
  ctx.syntaxField.dataset.syntaxManagement = "manual";
  ctx.modeField.dispatch("change");
  const editor = ctx.form._rivuletEditor;
  editor.setValue("line one\nline two");
  const selection = { anchor: { line: 1, ch: 2 }, head: { line: 1, ch: 6 } };
  editor.setSelection(selection.anchor, selection.head);
  ctx.previewButton.dispatch("click");
  await sleep(40);
  ctx.previewButton.dispatch("click");
  ctx.modeField.value = "code";
  ctx.modeField.dispatch("change");
  ctx.syntaxField.value = "python";
  ctx.syntaxField.dispatch("change");
  assert.equal(editor.getValue(), "line one\nline two");
  assert.deepEqual(editor.selection, selection);
  assert.equal(ctx.previewPanel.hidden, true);
});

await run("save writes live CodeMirror text and auto-managed syntax resets to auto", async () => {
  const detectResponses = {
    "print('hi')": "python",
    "const x = 1;": "javascript",
  };
  const ctx = buildSandbox({
    fetchHandler: async (call) => {
      if (call.url === "/detect-syntax") {
        const content = new URLSearchParams(call.body).get("content");
        return responseWithText(JSON.stringify({ syntax: detectResponses[content] || "auto" }));
      }
      return responseWithText("{}");
    },
    page: ({ makeElement, appendToRoot }) => {
      const form = makeElement("form", { attrs: { id: "paste-form", "data-paste-form": "" } });
      form.id = "paste-form";
      const textarea = makeElement("textarea", { classes: ["editor-source"] });
      textarea.value = "print('hi')";
      textarea.form = form;
      form.appendChild(textarea);
      const modeField = makeElement("select", { attrs: { form: "paste-form", name: "mode" } });
      modeField.value = "auto";
      const syntaxField = makeElement("select", {
        attrs: { form: "paste-form", name: "syntax", "data-syntax-management": "auto" },
      });
      syntaxField.value = "auto";
      syntaxField.dataset.syntaxManagement = "auto";
      for (const element of [form, modeField, syntaxField]) appendToRoot(element);
      return { form, textarea, modeField, syntaxField };
    },
  });
  await sleep(30);
  const editor = ctx.form._rivuletEditor;
  assert.equal(ctx.syntaxField.value, "python");
  assert.equal(ctx.syntaxField.dataset.syntaxManagement, "auto");
  assert.equal(editor.options.mode, "python");
  editor.setValue("const x = 1;");
  await sleep(240);
  assert.equal(ctx.syntaxField.value, "javascript");
  const submitEvent = { type: "submit", target: ctx.form, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
  ctx.form.dispatch("submit", submitEvent);
  assert.equal(ctx.textarea.value, "const x = 1;");
  assert.equal(ctx.syntaxField.value, "auto");

  // Manual selection wins and is not reset on submit.
  ctx.syntaxField.value = "rust";
  ctx.syntaxField.dispatch("change");
  assert.equal(ctx.syntaxField.dataset.syntaxManagement, "manual");
  editor.setValue("fn main() {}");
  await sleep(240);
  assert.equal(ctx.syntaxField.value, "rust");
  ctx.form.dispatch("submit", submitEvent);
  assert.equal(ctx.syntaxField.value, "rust");
  assert.equal(ctx.textarea.value, "fn main() {}");
});

await run("auto-detect ignores stale responses and skips markdown/encrypted modes", async () => {
  const deferreds = [];
  const ctx = buildSandbox({
    fetchHandler: async (call) => {
      if (call.url === "/detect-syntax") {
        const deferred = createDeferred();
        deferreds.push({ deferred, content: new URLSearchParams(call.body).get("content") });
        return deferred.promise;
      }
      return responseWithText("{}");
    },
    page: ({ makeElement, appendToRoot }) => {
      const form = makeElement("form", { attrs: { id: "paste-form", "data-paste-form": "" } });
      form.id = "paste-form";
      const textarea = makeElement("textarea", { classes: ["editor-source"] });
      textarea.value = "";
      textarea.form = form;
      form.appendChild(textarea);
      const encryptToggle = makeElement("input", { attrs: { type: "checkbox", "data-encrypt-toggle": "" } });
      form.appendChild(encryptToggle);
      const modeField = makeElement("select", { attrs: { form: "paste-form", name: "mode" } });
      modeField.value = "auto";
      const syntaxField = makeElement("select", {
        attrs: { form: "paste-form", name: "syntax", "data-syntax-management": "auto" },
      });
      syntaxField.value = "auto";
      syntaxField.dataset.syntaxManagement = "auto";
      for (const element of [form, modeField, syntaxField]) appendToRoot(element);
      return { form, textarea, modeField, syntaxField, encryptToggle };
    },
  });
  const editor = ctx.form._rivuletEditor;
  editor.setValue("first content");
  await sleep(220);
  assert.equal(deferreds.length, 1);
  editor.setValue("second content");
  await sleep(220);
  assert.equal(deferreds.length, 2);
  deferreds[0].deferred.resolve(responseWithText(JSON.stringify({ syntax: "yaml" })));
  await sleep(20);
  assert.equal(ctx.syntaxField.value, "auto", "stale response must be ignored");
  deferreds[1].deferred.resolve(responseWithText(JSON.stringify({ syntax: "json" })));
  await sleep(20);
  assert.equal(ctx.syntaxField.value, "json");

  // Markdown mode skips detection and resets auto-managed syntax.
  const callsBefore = deferreds.length;
  ctx.modeField.value = "markdown";
  ctx.modeField.dispatch("change");
  assert.equal(ctx.syntaxField.value, "auto");
  editor.setValue("markdown body");
  await sleep(220);
  assert.equal(deferreds.length, callsBefore, "markdown mode should not call detect endpoint");

  // Encrypted publish context skips detection.
  ctx.modeField.value = "code";
  ctx.encryptToggle.checked = true;
  editor.setValue("secret content");
  await sleep(220);
  assert.equal(deferreds.length, callsBefore, "encrypted context should not send content to detect endpoint");
});

await run("plain textarea fallback works without CodeMirror", async () => {
  const ctx = buildSandbox({
    withCodeMirror: false,
    fetchHandler: async (call) => {
      if (call.url === "/detect-syntax") {
        const content = new URLSearchParams(call.body).get("content");
        return responseWithText(JSON.stringify({ syntax: content.includes("def ") ? "python" : "auto" }));
      }
      if (call.url === "/preview") {
        const content = new URLSearchParams(call.body).get("content");
        return responseWithText(`<p>${content.length}</p>`);
      }
      return responseWithText("{}");
    },
    page: null,
  });
  assert.equal(ctx.form._rivuletEditor, undefined);
  ctx.modeField.value = "markdown";
  ctx.syntaxField.value = "markdown";
  ctx.syntaxField.dataset.syntaxManagement = "manual";
  ctx.modeField.dispatch("change");
  ctx.textarea.value = "# fallback heading";
  ctx.textarea.dispatch("input");
  ctx.previewButton.dispatch("click");
  await sleep(60);
  const previewCall = ctx.state.fetchCalls.find((call) => call.url === "/preview");
  assert.ok(previewCall);
  assert.equal(new URLSearchParams(previewCall.body).get("content"), "# fallback heading");
  assert.equal(ctx.previewContent.innerHTML, "<p>18</p>");

  // Auto syntax for plain textarea.
  ctx.modeField.value = "auto";
  ctx.syntaxField.value = "auto";
  ctx.syntaxField.dataset.syntaxManagement = "auto";
  ctx.modeField.dispatch("change");
  ctx.textarea.value = "def hello():\n    pass";
  ctx.textarea.dispatch("input");
  await sleep(240);
  assert.equal(ctx.syntaxField.value, "python");
});

await run("task checkbox toggle posts index, mirrors note state and reverts on failure", async () => {
  let failNext = false;
  const ctx = buildSandbox({
    fetchHandler: async (call) => {
      if (call.url.startsWith("/toggle/")) {
        if (failNext) return responseWithText("error", false);
        return responseWithText(JSON.stringify({ checked: true }));
      }
      return responseWithText("{}");
    },
    page: ({ makeElement, appendToRoot }) => {
      const article = makeElement("article", {
        attrs: { "data-paste-slug": "slug-one", "data-csrf-token": "csrf-token", "data-edit-key": "edit-key" },
      });
      const checkbox = makeElement("input", {
        classes: ["task-checkbox"],
        attrs: { type: "checkbox", "data-task-index": "2" },
      });
      checkbox.dataset.taskIndex = "2";
      checkbox.checked = true;
      article.appendChild(checkbox);
      appendToRoot(article);
      return { article, checkbox };
    },
  });
  const { checkbox } = ctx;
  checkbox.dispatch("change");
  await sleep(20);
  const toggleCall = ctx.state.fetchCalls.find((call) => call.url === "/toggle/slug-one");
  assert.ok(toggleCall);
  assert.equal(toggleCall.options.method, "POST");
  assert.equal(toggleCall.body.get("task_index"), "2");
  assert.equal(toggleCall.body.get("csrf_token"), "csrf-token");
  assert.equal(toggleCall.body.get("key"), "edit-key");
  assert.equal(checkbox.checked, true);
  assert.equal(checkbox.disabled, false);

  failNext = true;
  checkbox.checked = false;
  checkbox.dispatch("change");
  await sleep(20);
  assert.equal(checkbox.checked, true, "failed toggle should revert the checkbox");
  assert.equal(checkbox.disabled, false);
  assert.equal(ctx.state.alerts.length, 1);
});

await run("publish encryption with CodeMirror encrypts the live editor value", async () => {
  const ctx = buildSandbox({
    fetchHandler: async () => responseWithText("{}"),
    page: ({ makeElement, appendToRoot }) => {
      const form = makeElement("form", { attrs: { id: "paste-form", "data-paste-form": "", action: "/publish" } });
      form.id = "paste-form";
      form.setAttribute("action", "/publish");
      const csrf = makeElement("input", { attrs: { type: "hidden", name: "csrf_token", value: "csrf-token" } });
      form.appendChild(csrf);
      const textarea = makeElement("textarea", { classes: ["editor-source"] });
      textarea.value = "stale textarea";
      textarea.form = form;
      form.appendChild(textarea);
      const encryptToggle = makeElement("input", { attrs: { type: "checkbox", "data-encrypt-toggle": "" } });
      encryptToggle.checked = true;
      form.appendChild(encryptToggle);
      const modeField = makeElement("select", { attrs: { form: "paste-form", name: "mode" } });
      const syntaxField = makeElement("select", {
        attrs: { form: "paste-form", name: "syntax", "data-syntax-management": "auto" },
      });
      for (const element of [form, modeField, syntaxField]) appendToRoot(element);
      return { form, textarea, modeField, syntaxField, encryptToggle };
    },
  });
  const editor = ctx.form._rivuletEditor;
  editor.setValue("secret from editor");
  const event = {
    type: "submit",
    target: ctx.form,
    defaultPrevented: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
  };
  ctx.form.dispatch("submit", event);
  assert.equal(event.defaultPrevented, true);
  await sleep(80);
  assert.equal(ctx.form._nativeSubmitted, 1);
  assert.notEqual(ctx.textarea.value, "secret from editor");
  assert.notEqual(ctx.textarea.value, "stale textarea");
  const stored = ctx.storage.sessionStorage.dump();
  const pendingKey = stored["rivulet-enc-key:pending"];
  assert.ok(pendingKey, "pending key should be stored");
  const binary = Buffer.from(ctx.textarea.value, "base64");
  const rawKey = Buffer.from(pendingKey.replace(/-/g, "+").replace(/_/g, "/"), "base64");
  const key = await webCrypto.subtle.importKey("raw", rawKey, "AES-GCM", false, ["decrypt"]);
  const plain = await webCrypto.subtle.decrypt(
    { name: "AES-GCM", iv: new Uint8Array(binary.subarray(0, 12)) },
    key,
    binary.subarray(12),
  );
  assert.equal(new TextDecoder().decode(plain), "secret from editor");
});

const failed = results.filter((item) => !item.ok);
console.log(`\n${results.length - failed.length}/${results.length} editor JS harness checks passed`);
if (failed.length > 0) process.exit(1);
