// Deliberately does no caching: the app is useless offline (every lookup hits
// TikTok), and a stale cache is worse than none. It exists so the browser will
// offer "Install" / "Add to Home Screen".
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', () => {});
