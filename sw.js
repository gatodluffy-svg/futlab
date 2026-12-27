const CACHE = 'futlab-analysis-20261227-v21';
const SHELL = [
  './',
  './manifest.webmanifest',
  './bets.js',
  './pitchapi.js',
  './freshness.js',
  './onzes.js',
  './data.json',
  './lineups.json',
  './validation.json',
  './pitchapi-app.json',
  './pitchapi-backtest.json',
  './pitchapi-baseline.json',
  './icon-180.png',
  './icon-192.png',
  './icon-512.png'
];
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});
self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});
// Network first keeps scores and statistics current; cache is the offline fallback.
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  event.respondWith(
    fetch(event.request).then(response => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE).then(cache => cache.put(event.request, copy));
      }
      return response;
    }).catch(() =>
      caches.match(event.request).then(hit =>
        hit || (event.request.mode === 'navigate' ? caches.match('./') : Response.error())
      )
    )
  );
});
