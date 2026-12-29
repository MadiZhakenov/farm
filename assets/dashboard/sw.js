// Мгновенное открытие дашборда (21.12): страница берётся из памяти телефона сразу, свежая версия — следом в фоне.
// Внешняя ссылка идёт через Tailscale Funnel: только соединение там занимает 1–6 с — без этого страница ждала его каждый раз.
const C = "dash-v5";                                     // поменяли меню/страницы и надо показать сразу — увеличить номер (23.12)
const PAGES = ["/", "/decide", "/checks", "/events", "/tasks", "/projects", "/tests", "/done", "/launch", "/queue", "/trends", "/claude"];
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil((async () => {
  let old = false;
  for (const k of await caches.keys()) if (k !== C) { old = true; await caches.delete(k); }
  await self.clients.claim();
  // Вышел новый номер — страница, что сейчас на экране, пришла ещё из старой памяти: открываем её заново один раз (юзер 23.12:
  // «не вижу вкладку»). Скрытые вкладки не трогаем: там может быть недописанный комментарий.
  if (old) for (const w of await self.clients.matchAll({ type: "window" }))
    if (w.visibilityState === "visible" && PAGES.includes(new URL(w.url).pathname)) w.navigate(w.url).catch(() => {});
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
    // F5 / Ctrl+Shift+R — сначала новая страница с сервера; молчит 3 с или ошибка — прежняя из памяти (22.12)
    if (hit && page && (r.isReloadNavigation || r.cache === "reload" || r.cache === "no-cache")) {
      const spare = hit.clone();
      const good = net.then((res) => (res.ok || res.type === "opaqueredirect" ? res : hit)).catch(() => hit);
      e.waitUntil(good);
      return Promise.race([good, new Promise((ok) => setTimeout(() => ok(spare), 3000))]);
    }
    if (hit) { e.waitUntil(net.catch(() => {})); return hit; }
    return net;
  })());
});

// Уведомления (29.12): сервер шлёт их через webpush.py, даже когда сайт закрыт. Нажали — открывается нужная вкладка.
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data.json(); } catch (x) { d = { ti: "Дашборд", b: e.data ? e.data.text() : "" }; }
  e.waitUntil((async () => {
    await self.registration.showNotification(d.ti || "Дашборд", { body: d.b || "", tag: d.tag || undefined, renotify: !!d.tag,
      icon: "/icon-192.png", badge: "/icon-192.png", data: { u: d.u || "/events" } });
    if (typeof d.n === "number" && navigator.setAppBadge) await (d.n ? navigator.setAppBadge(d.n) : navigator.clearAppBadge()).catch(() => {});
  })());
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const u = new URL((e.notification.data || {}).u || "/events", self.location.origin).href;
  e.waitUntil((async () => {
    const cs = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const c = cs.find((x) => x.visibilityState === "visible") || cs[0];
    if (!c) return self.clients.openWindow(u);
    c.postMessage({ go: u });                              // страница сама перейдёт (nav.js): так работает и на iPhone
    return c.focus ? c.focus().catch(() => {}) : undefined;
  })());
});
self.addEventListener("pushsubscriptionchange", (e) => {   // браузер сменил адрес — подписываемся заново сами
  e.waitUntil((async () => {
    const old = e.oldSubscription, o = old && old.options;
    const s = e.newSubscription || (o && await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: o.applicationServerKey }));
    if (s) await fetch("/api/push/sub", { method: "POST", headers: { "Content-Type": "application/json", "X-Farm": "1" },
      body: JSON.stringify({ sub: s.toJSON(), name: "обновлённое устройство", old: old ? old.endpoint : "" }) });
  })());
});
