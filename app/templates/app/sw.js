// LeadBase RE app helper. Pages always come fresh from the server; only the offline page is kept, to show
// when there's no connection. Nothing you work on is stored here.
const CACHE = "leadbase-offline-v4";  // change the number whenever offline.html changes, so installed apps fetch the new one
const OFFLINE = "/offline/";

self.addEventListener("install", event => {
    event.waitUntil(
        caches.open(CACHE)
            .then(cache => cache.add(new Request(OFFLINE, { cache: "reload" })))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener("activate", event => {
    event.waitUntil(
        caches.keys()
            .then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))
            .then(() => self.clients.claim())
    );
});

self.addEventListener("fetch", event => {
    if (event.request.mode !== "navigate") return;  // only whole pages; everything else goes straight to the network
    event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});
