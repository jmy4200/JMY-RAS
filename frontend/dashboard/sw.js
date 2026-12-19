const CACHE_NAME = "jmy-ras-dashboard-v8";
const APP_SHELL = [
  "/dashboard/",
  "/dashboard/index.html",
  "/dashboard/assets/style.css?v=0.9.0",
  "/dashboard/assets/app.js?v=0.9.0",
  "/dashboard/manifest.webmanifest",
  "/dashboard/assets/icon.svg"
];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(APP_SHELL)));
  self.skipWaiting();
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (
    event.request.method !== "GET" ||
    url.origin !== self.location.origin ||
    !url.pathname.startsWith("/dashboard/") ||
    event.request.headers.has("Authorization")
  ) return;

  event.respondWith(
    fetch(event.request).then(response => {
      const cacheControl = response.headers.get("Cache-Control") || "";
      if (response.ok && !/\\bno-store\\b/i.test(cacheControl) && response.type !== "opaque") {
        const copy = response.clone();
        caches.open(CACHE_NAME).then(cache => cache.put(event.request, copy));
      }
      return response;
    }).catch(() => caches.match(event.request).then(cached => cached || caches.match("/dashboard/")))
  );
});
