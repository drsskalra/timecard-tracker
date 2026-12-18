/* Time Card Tracker service worker - offline app shell.
 * OneDrive / Microsoft sign-in traffic is never cached or intercepted. */
const CACHE_NAME = 'timecard-tracker-v2';
const APP_SHELL = ['./', './index.html', './manifest.json', './icon-192.svg', './icon-256.svg', './icon-512.svg'];
const CDN_LIBS = [
  'https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js',
  'https://alcdn.msauth.net/browser/2.38.1/js/msal-browser.min.js'
];
const BYPASS_HOSTS = ['graph.microsoft.com', 'login.microsoftonline.com', 'login.live.com', 'login.windows.net'];

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    // add individually so one missing file does not abort the whole install
    await Promise.all(APP_SHELL.concat(CDN_LIBS).map(u => cache.add(u).catch(err => console.warn('SW: not cached', u, err))));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(n => n !== CACHE_NAME).map(n => caches.delete(n)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (BYPASS_HOSTS.includes(url.hostname)) return;          // auth + Graph: straight to network
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return;

  const isLib = CDN_LIBS.includes(req.url);
  if (isLib) {                                              // libraries are versioned: cache first
    event.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => {
      if (res.ok) { const c = res.clone(); caches.open(CACHE_NAME).then(ca => ca.put(req, c)); }
      return res;
    })));
    return;
  }
  if (url.origin !== self.location.origin) return;

  // same-origin: network first (always fresh when online), cache fallback when offline
  event.respondWith((async () => {
    try {
      const res = await fetch(req);
      if (res && res.status === 200) { const c = res.clone(); caches.open(CACHE_NAME).then(ca => ca.put(req, c)); }
      return res;
    } catch (err) {
      const hit = await caches.match(req, { ignoreSearch: true });
      if (hit) return hit;
      if (req.mode === 'navigate') {
        const shell = await caches.match('./index.html') || await caches.match('./');
        if (shell) return shell;
      }
      return new Response('Offline - content not available', { status: 503, headers: { 'Content-Type': 'text/plain' } });
    }
  })());
});

self.addEventListener('message', (event) => { if (event.data === 'skipWaiting') self.skipWaiting(); });

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const list = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    if (list.length) return list[0].focus();
    return self.clients.openWindow((event.notification.data && event.notification.data.url) || './');
  })());
});
