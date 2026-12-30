// Rivulet Bin service worker: minimal, privacy-safe static shell.
//
// Policy (decision D-04):
// - Only same-origin GET requests under /static/ are cached (cache-first).
// - No HTML page, /account, /export, /edit, /revisions, /open, /raw, /preview,
//   auth or any other dynamic/sensitive response is ever put into a cache.
// - Offline navigations receive a static notice page instead of a cached page.
// - The cache name includes the content fingerprint passed as ?v=, so every
//   worker of a deployment shares the same version and old caches are removed
//   on activation.

const SW_URL = new URL(self.location.href);
const ASSET_VERSION = SW_URL.searchParams.get("v") || "dev";
const CACHE_PREFIX = "rivulet-static-";
const CACHE_NAME = `${CACHE_PREFIX}${ASSET_VERSION}`;
const OFFLINE_URL = "/static/offline.html";
const PRECACHE_URLS = [
  "/static/styles.css",
  "/static/app.js",
  "/static/theme-init.js",
  "/static/manifest.json",
  "/static/offline.html",
  "/static/brand-owl.svg",
  "/static/brand-owl-workbench.svg",
  "/static/icons/icon.svg",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/icon-maskable-512.png",
  "/static/vendor/inter/inter.css",
];

function staticCacheKey(url) {
  return new URL(url.pathname, self.location.origin).href;
}

function isCacheableStaticResponse(response) {
  if (!response || !response.ok || response.type !== "basic") {
    return false;
  }
  const cacheControl = (response.headers.get("Cache-Control") || "").toLowerCase();
  return !cacheControl.includes("no-store") && !cacheControl.includes("private");
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.all(
        PRECACHE_URLS.map((path) =>
          fetch(path, { cache: "reload" })
            .then((response) => {
              if (isCacheableStaticResponse(response)) {
                return cache.put(staticCacheKey(new URL(path, self.location.origin)), response);
              }
              return undefined;
            })
            .catch(() => undefined),
        ),
      ),
    ),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((names) =>
      Promise.all(
        names
          .filter((name) => name.startsWith(CACHE_PREFIX) && name !== CACHE_NAME)
          .map((name) => caches.delete(name)),
      ),
    ),
  );
  self.clients.claim();
});

async function handleStaticRequest(request, url) {
  const requestedVersion = url.searchParams.get("v");
  if (requestedVersion && requestedVersion !== ASSET_VERSION) {
    return fetch(request);
  }
  const cache = await caches.open(CACHE_NAME);
  const cacheKey = staticCacheKey(url);
  const cached = await cache.match(cacheKey);
  if (cached) {
    return cached;
  }
  const response = await fetch(request);
  if (isCacheableStaticResponse(response)) {
    await cache.put(cacheKey, response.clone());
  }
  return response;
}

async function handleNavigation(request) {
  try {
    return await fetch(request);
  } catch (error) {
    const cache = await caches.open(CACHE_NAME);
    const offline = await cache.match(staticCacheKey(new URL(OFFLINE_URL, self.location.origin)));
    if (offline) {
      return offline;
    }
    return new Response("Offline", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") {
    return;
  }
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }
  if (url.pathname === "/sw.js" || url.pathname === "/static/sw.js") {
    return;
  }

  if (url.pathname.startsWith("/static/")) {
    if (request.headers.has("range")) {
      return;
    }
    event.respondWith(handleStaticRequest(request, url));
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(handleNavigation(request));
    return;
  }

  // Everything else (pages, account, raw, edit, revisions, open, preview,
  // auth and API responses) is network-only and never written to a cache.
});
