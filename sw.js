// Lets the player open with no signal. Saved talks live in the "talks" cache, which index.html fills and reads.
const SHELL = 'shell-v7';
self.addEventListener('install', e => e.waitUntil(caches.open(SHELL).then(c => c.addAll(['./', 'library.json', 'manifest.json', 'icon.png', ...[0, 1, 2, 3, 4, 5].map(n => `art/soft-${n}.jpg`)])).then(() => skipWaiting())));
self.addEventListener('activate', e => e.waitUntil((async () => { for (const k of await caches.keys()) if (k.startsWith('shell-') && k !== SHELL) await caches.delete(k); await clients.claim(); })()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || /\.(mp3|bin)$/.test(u.pathname)) return;
  e.respondWith((async () => {
    const cache = await caches.open(SHELL), key = u.origin + u.pathname;
    if (u.pathname.includes('/art/')) { const hit = await cache.match(key); if (hit) return hit; } // pictures and fonts never change; bump SHELL if they do
    try {
      const r = await fetch(e.request, { cache: 'no-cache', signal: AbortSignal.timeout(6000) });
      if (r.ok) cache.put(key, r.clone());
      return r;
    } catch (err) { return (await cache.match(key)) || Response.error(); }
  })());
});
