/* Service worker: guarda la pantalla de la app para que abra aunque falle la conexión.
   Los datos (/api) y las facturas (/factura) nunca se guardan: siempre van al servidor. */
const CACHE = 'klyp-alquileres-v27';
const SHELL = ['/app', '/styles.css', '/app.js', '/manifest.webmanifest', '/icons/icon-192.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/factura/') || url.pathname.startsWith('/admin')) return;
  // Primero la red (para tener siempre la última versión); si no hay conexión, la copia guardada.
  e.respondWith(
    fetch(e.request).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
      return res;
    }).catch(() => caches.match(e.request, { ignoreSearch: true }).then((hit) => hit || Response.error()))
  );
});

/* Avisos en el móvil: el servidor solo «despierta» al móvil; el texto se pide a /api/avisos/ultimo. */
self.addEventListener('push', (e) => {
  e.waitUntil(
    fetch('/api/avisos/ultimo', { credentials: 'include', cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : { title: 'Kobro', body: 'Tiene avisos nuevos.', url: '/app' }))
      .catch(() => ({ title: 'Kobro', body: 'Tiene avisos nuevos.', url: '/app' }))
      .then((d) => self.registration.showNotification(d.title || 'Kobro', {
        body: d.body || '', icon: '/icons/icon-192.png', badge: '/icons/icon-192.png', lang: 'es', tag: 'kobro-aviso', renotify: true,
        data: { url: d.url || '/app' }
      }))
  );
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || '/app';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((ws) => {
    for (const w of ws) { if (new URL(w.url).pathname.startsWith('/app') && 'focus' in w) { w.navigate(url); return w.focus(); } }
    return self.clients.openWindow(url);
  }));
});
