// Мгновенное открытие дашборда (21.12): страница берётся из памяти телефона сразу, свежая версия — следом в фоне.
// Внешняя ссылка идёт через Tailscale Funnel: только соединение там занимает 1–6 с — без этого страница ждала его каждый раз.
const C = "dash-v1";
const PAGES = ["/", "/tasks", "/projects", "/tests", "/done", "/launch", "/queue", "/claude"];
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== C) await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener("fetch", (e) => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin) return;
  const page = r.mode === "navigate" && PAGES.includes(u.pathname);
  const asset = u.pathname === "/nav.js";
  if (!page && !asset) return;
  const key = page ? u.pathname : u.pathname + u.search;
  e.respondWith((async () => {
    const cache = await caches.open(C);
    const hit = await cache.match(key);
    const net = fetch(r).then((res) => {
      if (res.ok && !res.redirected && res.type === "basic") cache.put(key, res.clone());
      return res;
    });
    if (hit) { e.waitUntil(net.catch(() => {})); return hit; }
    return net;
  })());
});
