import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const swSource = fs.readFileSync(path.join(repo, "app", "static", "sw.js"), "utf8");
const offlineHtml = fs.readFileSync(path.join(repo, "app", "static", "offline.html"), "utf8");
const ORIGIN = "https://rivulet.test";
const VERSION = "abc123";

class FakeHeaders {
  constructor(values = {}) {
    this.map = new Map(Object.entries(values).map(([key, value]) => [key.toLowerCase(), String(value)]));
  }
  get(name) {
    return this.map.get(String(name).toLowerCase()) ?? null;
  }
  has(name) {
    return this.map.has(String(name).toLowerCase());
  }
}

class FakeResponse {
  constructor(body, { status = 200, headers = {}, type = "basic" } = {}) {
    this.body = body;
    this.status = status;
    this.ok = status >= 200 && status < 300;
    this.headers = new FakeHeaders(headers);
    this.type = type;
  }
  clone() {
    return new FakeResponse(this.body, {
      status: this.status,
      headers: Object.fromEntries(this.headers.map.entries()),
      type: this.type,
    });
  }
  async text() {
    return String(this.body);
  }
}

class FakeCache {
  constructor() {
    this.entries = new Map();
  }
  async put(key, response) {
    this.entries.set(String(key), response.clone());
  }
  async match(key) {
    const value = this.entries.get(String(key));
    return value ? value.clone() : undefined;
  }
  keys() {
    return [...this.entries.keys()];
  }
}

class FakeCacheStorage {
  constructor() {
    this.map = new Map();
  }
  async open(name) {
    if (!this.map.has(name)) {
      this.map.set(name, new FakeCache());
    }
    return this.map.get(name);
  }
  async keys() {
    return [...this.map.keys()];
  }
  async delete(name) {
    return this.map.delete(name);
  }
}

const cacheStorage = new FakeCacheStorage();
await cacheStorage.open("rivulet-static-old").then((cache) => cache.put(`${ORIGIN}/static/styles.css`, new FakeResponse("old")));

let networkOnline = true;
const fetchLog = [];
async function mockFetch(input, init = {}) {
  const rawUrl = typeof input === "string" ? input : input.url;
  const url = new URL(rawUrl, ORIGIN);
  fetchLog.push(url.pathname + url.search);
  if (!networkOnline) {
    throw new TypeError("Failed to fetch");
  }
  if (
    url.pathname === "/account" ||
    url.pathname === "/raw/secret" ||
    url.pathname.startsWith("/edit/") ||
    url.pathname.startsWith("/revisions/")
  ) {
    return new FakeResponse("<html><body>private account secret</body></html>", {
      headers: { "Content-Type": "text/html", "Cache-Control": "no-store" },
    });
  }
  if (url.pathname === "/static/offline.html") {
    return new FakeResponse(offlineHtml, { headers: { "Content-Type": "text/html; charset=utf-8" } });
  }
  if (url.pathname === "/static/no-store.txt") {
    return new FakeResponse("no store body", {
      headers: { "Content-Type": "text/plain", "Cache-Control": "no-store" },
    });
  }
  if (url.pathname.startsWith("/static/")) {
    return new FakeResponse(`asset:${url.pathname}${url.search}`, {
      headers: { "Content-Type": "application/octet-stream" },
    });
  }
  return new FakeResponse("ok", { headers: { "Content-Type": "text/html" } });
}

const listeners = new Map();
let skipWaitingCalled = false;
let claimCalled = false;
const selfObject = {
  location: new URL(`${ORIGIN}/sw.js?v=${VERSION}`),
  addEventListener(type, fn) {
    if (!listeners.has(type)) listeners.set(type, []);
    listeners.get(type).push(fn);
  },
  skipWaiting() {
    skipWaitingCalled = true;
  },
  clients: {
    claim() {
      claimCalled = true;
    },
  },
};

const sandbox = {
  self: selfObject,
  caches: cacheStorage,
  fetch: mockFetch,
  Response: FakeResponse,
  URL,
  Promise,
  console,
};
vm.runInNewContext(swSource, sandbox, { filename: "sw.js" });

function makeRequest(pathname, { method = "GET", mode = "cors", headers = {} } = {}) {
  return {
    url: `${ORIGIN}${pathname}`,
    method,
    mode,
    headers: new FakeHeaders(headers),
  };
}

async function dispatchLifecycle(type) {
  const waits = [];
  const event = { waitUntil(promise) { waits.push(promise); } };
  for (const fn of listeners.get(type) || []) fn(event);
  await Promise.all(waits);
}

async function dispatchFetch(request) {
  let responded = null;
  const waits = [];
  const event = {
    request,
    respondWith(promise) { responded = promise; },
    waitUntil(promise) { waits.push(promise); },
  };
  for (const fn of listeners.get("fetch") || []) fn(event);
  await Promise.all(waits);
  return { responded: Boolean(responded), response: responded ? await responded : null };
}

const results = [];
async function check(name, fn) {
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

await dispatchLifecycle("install");

await check("install precaches only /static/ assets into the versioned cache", async () => {
  assert.equal(skipWaitingCalled, true);
  const current = await cacheStorage.open(`rivulet-static-${VERSION}`);
  const keys = current.keys();
  assert.ok(keys.length > 0);
  for (const key of keys) {
    const url = new URL(key);
    assert.equal(url.origin, ORIGIN);
    assert.ok(url.pathname.startsWith("/static/"), key);
    assert.ok(!url.pathname.includes("account"));
    assert.ok(!url.pathname.includes("edit"));
  }
  assert.ok(keys.includes(`${ORIGIN}/static/offline.html`));
  assert.ok(keys.includes(`${ORIGIN}/static/icons/icon-192.png`));
  assert.ok(keys.includes(`${ORIGIN}/static/icons/icon-512.png`));
  assert.ok(keys.includes(`${ORIGIN}/static/icons/icon-maskable-512.png`));
  for (const fetched of fetchLog) {
    assert.ok(fetched.startsWith("/static/"), fetched);
  }
});

await check("static assets are cache-first for the worker version and bypass stale cache for another version", async () => {
  fetchLog.length = 0;
  const cached = await dispatchFetch(makeRequest(`/static/styles.css?v=${VERSION}`));
  assert.equal(cached.responded, true);
  assert.equal(cached.response.status, 200);
  assert.equal(await cached.response.text(), "asset:/static/styles.css");
  assert.equal(fetchLog.length, 0, "matching version should use the precached asset");

  const fresh = await dispatchFetch(makeRequest(`/static/extra.js?v=${VERSION}`));
  assert.equal(fresh.responded, true);
  assert.equal(await fresh.response.text(), `asset:/static/extra.js?v=${VERSION}`);
  const fetchCountAfterFresh = fetchLog.length;
  const freshAgain = await dispatchFetch(makeRequest(`/static/extra.js?v=${VERSION}`));
  assert.equal(await freshAgain.response.text(), `asset:/static/extra.js?v=${VERSION}`);
  assert.equal(fetchLog.length, fetchCountAfterFresh, "matching version should hit cache after first fetch");

  fetchLog.length = 0;
  const mismatch = await dispatchFetch(makeRequest("/static/styles.css?v=next"));
  assert.equal(mismatch.responded, true);
  assert.equal(await mismatch.response.text(), "asset:/static/styles.css?v=next");
  assert.equal(fetchLog.length, 1, "mismatched version must bypass the old cache");
  const mismatchAgain = await dispatchFetch(makeRequest("/static/styles.css?v=next"));
  assert.equal(await mismatchAgain.response.text(), "asset:/static/styles.css?v=next");
  assert.equal(fetchLog.length, 2, "mismatched version must not be cached in the old worker cache");

  const stillCached = await dispatchFetch(makeRequest(`/static/styles.css?v=${VERSION}`));
  assert.equal(await stillCached.response.text(), "asset:/static/styles.css");
  assert.equal(fetchLog.length, 2, "old cache must stay untouched by the new version");
});

await check("no-store static responses are not cached", async () => {
  fetchLog.length = 0;
  const first = await dispatchFetch(makeRequest("/static/no-store.txt"));
  assert.equal(first.responded, true);
  const current = await cacheStorage.open(`rivulet-static-${VERSION}`);
  assert.ok(!current.keys().includes(`${ORIGIN}/static/no-store.txt`));
  const second = await dispatchFetch(makeRequest("/static/no-store.txt"));
  assert.equal(second.responded, true);
  assert.equal(fetchLog.filter((item) => item === "/static/no-store.txt").length, 2);
});

await check("sensitive and dynamic routes are never intercepted or cached", async () => {
  const requests = [
    makeRequest("/account", { mode: "cors" }),
    makeRequest("/account/export?section=all", { mode: "cors" }),
    makeRequest("/raw/secret", { mode: "cors" }),
    makeRequest("/edit/secret?key=abc", { mode: "cors" }),
    makeRequest("/revisions/secret?key=abc", { mode: "cors" }),
    makeRequest("/open/secret", { mode: "cors" }),
    makeRequest("/preview", { method: "POST", mode: "cors" }),
    makeRequest("/account/delete/secret", { method: "POST", mode: "navigate" }),
    makeRequest("/sw.js", { mode: "same-origin" }),
    { url: "https://other.example/static/app.js", method: "GET", mode: "cors", headers: new FakeHeaders() },
  ];
  for (const request of requests) {
    const result = await dispatchFetch(request);
    assert.equal(result.responded, false, `${request.method} ${request.url} should stay network-only`);
  }
  for (const cacheName of await cacheStorage.keys()) {
    const cache = await cacheStorage.open(cacheName);
    for (const key of cache.keys()) {
      assert.ok(!key.includes("/account"));
      assert.ok(!key.includes("/raw/"));
      assert.ok(!key.includes("/edit/"));
      assert.ok(!key.includes("/revisions/"));
      assert.ok(!key.includes("/open/"));
      assert.ok(!key.includes("secret"));
    }
  }
});

await check("navigations are network-only online and fall back to the static offline notice", async () => {
  networkOnline = true;
  for (const pathname of ["/account", "/edit/secret?key=abc", "/revisions/secret?key=abc"]) {
    const online = await dispatchFetch(makeRequest(pathname, { mode: "navigate" }));
    assert.equal(online.responded, true);
    assert.ok((await online.response.text()).includes("private account secret"));
  }
  const current = await cacheStorage.open(`rivulet-static-${VERSION}`);
  assert.ok(!current.keys().some((key) => key.includes("/account") || key.includes("/edit") || key.includes("/revisions")));

  networkOnline = false;
  const offline = await dispatchFetch(makeRequest("/account", { mode: "navigate" }));
  assert.equal(offline.responded, true);
  const body = await offline.response.text();
  assert.ok(body.includes("You are offline"));
  assert.ok(!body.includes("private account secret"));
  networkOnline = true;
});

await check("activate removes old caches and claims clients", async () => {
  await dispatchLifecycle("activate");
  assert.equal(claimCalled, true);
  const names = await cacheStorage.keys();
  assert.ok(names.includes(`rivulet-static-${VERSION}`));
  assert.ok(!names.includes("rivulet-static-old"));
});

const failed = results.filter((item) => !item.ok);
if (failed.length) {
  process.exitCode = 1;
} else {
  console.log(`SW harness: ${results.length}/${results.length} checks passed`);
}
