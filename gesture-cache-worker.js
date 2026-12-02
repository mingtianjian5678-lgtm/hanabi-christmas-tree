const GESTURE_CACHE = "hanabi-gesture-assets-v1";

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  const isGestureAsset =
    (url.origin === self.location.origin && url.pathname.includes("/vendor/")) ||
    (url.hostname === "ghfast.top" &&
      url.pathname.includes("/vendor/compressed/"));
  if (!isGestureAsset) {
    return;
  }

  event.respondWith(
    (async () => {
      const cache = await caches.open(GESTURE_CACHE);
      const cached = await cache.match(event.request, { ignoreSearch: true });
      if (cached) return cached;
      const response = await fetch(event.request);
      if (response.ok) {
        await cache.put(event.request, response.clone());
      }
      return response;
    })(),
  );
});
