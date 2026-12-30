// Lets the player open with no signal. Saved talks live in the "talks" cache, which index.html fills and reads.
const SHELL = 'shell-v5';
self.addEventListener('install', e => e.waitUntil(caches.open(SHELL).then(c => c.addAll(['./', 'library.json', 'manifest.json', 'icon.png', 'art/hero.jpg', 'art/garland.svg', 'art/mandala.svg', 'art/title.woff2', 'art/text.woff2', 'art/bold.woff2', ...[0, 6, 2, 5, 12, 8, 9, 13, 7].map(n => `art/${n}.jpg`)])).then(() => skipWaiting())));
self.addEventListener('activate', e => e.waitUntil((async () => { for (const k of await caches.keys()) if (k.startsWith('shell-') && k !== SHELL) await caches.delete(k); await clients.claim(); })()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.endsWith('.mp3')) return;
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
