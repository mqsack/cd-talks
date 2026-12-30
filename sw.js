// Lets the player open with no signal. Saved talks live in the "talks" cache, which index.html fills and reads.
const SHELL = 'shell-v1';
self.addEventListener('install', e => e.waitUntil(caches.open(SHELL).then(c => c.addAll(['./', 'library.json', 'manifest.json', 'icon.png'])).then(() => skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(clients.claim()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.includes('/audio/')) return;
  e.respondWith((async () => {
    const cache = await caches.open(SHELL), key = u.origin + u.pathname;
    try {
      const r = await fetch(e.request, { cache: 'no-cache', signal: AbortSignal.timeout(6000) });
      if (r.ok) cache.put(key, r.clone());
      return r;
    } catch (err) { return (await cache.match(key)) || Response.error(); }
  })());
});
