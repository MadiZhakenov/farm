// Меню вкладок дашборда (юзер 21.12: «на самом верху справа кнопка ☰ — откроет список вкладок, а то много места занимает»).
// Подключается сразу после </header> на каждой странице: прячет ряд вкладок в выпадающий список под кнопкой ☰.
(() => {
  const nav = document.querySelector("header nav");
  const head = nav && nav.closest("header");
  if (!nav || !head || head.querySelector(".hb")) return;
  const css = document.createElement("style");
  css.textContent = `
header{position:relative;align-items:center!important}
header h1{display:block!important;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
header>#meta{order:3;flex-basis:100%}
.hb{position:relative;margin-left:auto;flex:none}
.hb>button{width:42px;height:38px;display:flex;align-items:center;justify-content:center;background:#161b22;border:1px solid #30363d;
  border-radius:8px;cursor:pointer;padding:0;color:#c9d1d9;-webkit-tap-highlight-color:transparent}
.hb>button:hover,.hb.open>button{border-color:#58a6ff}
.hb>button svg{display:block}
body .hb nav{display:none;position:fixed;right:10px;top:60px;z-index:1000;max-height:calc(100vh - 70px);overflow-y:auto;flex-direction:column;flex-wrap:nowrap;gap:2px;
  width:auto;min-width:210px;margin:0;padding:6px;background:#161b22;border:1px solid #30363d;border-radius:10px;
  box-shadow:0 12px 32px rgba(0,0,0,.55)}
body .hb.open nav{display:flex}
body .hb nav a{display:flex;flex:none;flex-direction:row;align-items:center;justify-content:flex-start;gap:12px;width:auto;min-width:0;
  padding:11px 12px;border:0;border-radius:7px;background:none;color:#c9d1d9;font-size:15px;letter-spacing:0;text-decoration:none}
body .hb nav a[hidden]{display:none}
body .hb nav a:hover{background:#21262d}
body .hb nav a.on{background:#1f6feb;color:#fff}
body .hb nav a i{font-style:normal;font-size:18px;line-height:1;width:22px;text-align:center}
body .hb nav a span{white-space:nowrap;overflow:visible;max-width:none}`;
  document.head.append(css);
  const hb = document.createElement("div");
  hb.className = "hb";
  const b = document.createElement("button");
  b.type = "button";
  b.title = "вкладки";
  b.setAttribute("aria-label", "вкладки");
  b.innerHTML = '<svg width="20" height="16" viewBox="0 0 20 16" fill="currentColor"><rect y="0" width="20" height="2.2" rx="1.1"/>' +
    '<rect y="6.9" width="20" height="2.2" rx="1.1"/><rect y="13.8" width="20" height="2.2" rx="1.1"/></svg>';
  hb.append(b, nav);
  const h1 = head.querySelector("h1");
  if (h1) h1.after(hb); else head.prepend(hb);
  // Меню — position:fixed у кнопки: страницы с overflow-x:hidden на body обрезали выпадающий список по высоте страницы
  // (юзер 21.12: «на компе приходится ждать секунду, чтоб вкладки показались» — пока не загрузится список).
  const place = () => {
    const r = b.getBoundingClientRect();
    nav.style.top = Math.round(r.bottom + 6) + "px";
    nav.style.right = Math.max(6, Math.round(document.documentElement.clientWidth - r.right)) + "px";
    nav.style.maxHeight = Math.max(160, innerHeight - r.bottom - 16) + "px";
  };
  const set = (o) => { if (o) place(); hb.classList.toggle("open", o); b.setAttribute("aria-expanded", o ? "true" : "false"); };
  addEventListener("resize", () => hb.classList.contains("open") && place());
  addEventListener("scroll", () => hb.classList.contains("open") && place(), { capture: true, passive: true });
  b.onclick = (e) => { e.stopPropagation(); set(!hb.classList.contains("open")); };
  nav.addEventListener("click", () => setTimeout(() => set(false), 0));
  document.addEventListener("click", (e) => { if (!hb.contains(e.target)) set(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") set(false); });
  addEventListener("pageshow", () => set(false));

  // Сколько решений ждёт юзера (29.12): число на кнопке ☰ и у вкладки «Решения», видно с любой страницы.
  const link = nav.querySelector('a[href="/decide"]');
  if (link) {
    const mk = (css) => { const x = document.createElement("em"); x.hidden = true; x.style.cssText =
      "font:600 12px/18px system-ui,sans-serif;min-width:18px;height:18px;box-sizing:border-box;padding:0 5px;border-radius:9px;background:#da3633;color:#fff;text-align:center;" + css; return x; };
    const n1 = mk("margin-left:auto"), n2 = mk("position:absolute;right:-6px;top:-6px;pointer-events:none");
    link.append(n1);
    hb.append(n2);
    const show = async () => {
      if (document.hidden) return;
      try {
        const n = (await (await fetch("/api/decide/count", { cache: "no-cache" })).json()).n || 0;
        for (const x of [n1, n2]) { x.textContent = n; x.hidden = !n; }
        if (navigator.setAppBadge && matchMedia("(display-mode: standalone)").matches)      // число на иконке телефона
          (n ? navigator.setAppBadge(n) : navigator.clearAppBadge()).catch(() => {});
      } catch (e) {}
    };
    show();
    setInterval(show, 30000);
    addEventListener("dash", (e) => { if (e.detail === "/api/decide/count") show(); });
  }
})();

// Толчки «данные изменились» (21.12): передний процесс дашборда шлёт /api/events — страница берёт свежее сразу,
// не дожидаясь своего опроса. Обрыв (сон телефона, перезапуск) — переподключение само.
(() => {
  if (!window.EventSource || window.__dashES) return;
  let wait = 1000;
  const open = () => {
    const es = new EventSource("/api/events");
    window.__dashES = es;
    es.onopen = () => { wait = 1000; };
    es.onmessage = (e) => window.dispatchEvent(new CustomEvent("dash", { detail: e.data }));
    es.onerror = () => { es.close(); setTimeout(open, wait); wait = Math.min(wait * 2, 30000); };
  };
  open();
})();

// Мгновенное открытие (21.12): первый запрос каждых данных на странице отвечает последним сохранённым на этом устройстве,
// настоящий ответ приходит следом — отличается, страница перерисуется сама (событие «dash», как от толчка сервера).
(() => {
  if (window.__dashFetch) return;
  const orig = window.fetch.bind(window);
  const seen = new Set();
  const SKIP = /^\/api\/(events|dash_perf)/;
  // Страницу обновили (F5, Ctrl+Shift+R, «обновить» в браузере) — юзер 22.12: «при обновлении страницы обновлять данные».
  // Сразу показываем, что есть, и тут же берём каждые данные страницы заново, мимо памяти сервера (fresh=1: ClickUp, NAS,
  // документ ТЗ). Обычное открытие и автообновление — как раньше, по своему времени.
  const nt = performance.getEntriesByType && performance.getEntriesByType("navigation")[0];
  const reloaded = !!nt && nt.type === "reload";
  let left = 0, bar = null;
  const busy = (d) => {
    left += d;
    if (!bar && left > 0) {
      bar = document.createElement("div");
      bar.id = "dashbar";
      bar.style.cssText = "position:fixed;left:0;top:env(safe-area-inset-top,0px);height:3px;width:35%;background:#58a6ff;z-index:2000;border-radius:2px;pointer-events:none";
      document.body.append(bar);
      if (bar.animate) bar.animate([{ transform: "translateX(-100%)" }, { transform: "translateX(300%)" }], { duration: 1100, iterations: Infinity });
    }
    if (bar && left <= 0) { bar.remove(); bar = null; }
  };
  window.__dashFetch = true;
  window.fetch = (input, init) => {
    const method = ((init && init.method) || "GET").toUpperCase();
    let url;
    try { url = new URL(typeof input === "string" ? input : input.url, location.href); } catch (e) { return orig(input, init); }
    const key = url.pathname + url.search;
    if (method !== "GET" || url.origin !== location.origin || !url.pathname.startsWith("/api/") || SKIP.test(url.pathname)
        || url.searchParams.get("fresh") === "1") return orig(input, init);
    const store = (res) => {
      if (res.ok) res.clone().text().then((t) => {
        const old = localStorage.getItem("dc:" + key);
        if (t.length < 1500000 && t !== old) { try { localStorage.setItem("dc:" + key, t); } catch (e) {} }
      }).catch(() => {});
      return res;
    };
    const net = orig(input, init).then(store);
    if (seen.has(key)) return net;
    seen.add(key);
    const cached = localStorage.getItem("dc:" + key);
    if (reloaded && performance.now() < 15000) {
      busy(1);
      const ac = new AbortController(), to = setTimeout(() => ac.abort(), 45000);
      net.catch(() => {}).then(() => orig(key + (url.search ? "&" : "?") + "fresh=1", { cache: "no-store", signal: ac.signal }))
        .then((res) => { store(res); if (res.ok) window.dispatchEvent(new CustomEvent("dash", { detail: key })); })
        .catch(() => {}).then(() => { clearTimeout(to); busy(-1); });
    }
    if (cached == null) return net;
    net.then((res) => res.ok && res.clone().text().then((t) => {
      if (t !== cached) window.dispatchEvent(new CustomEvent("dash", { detail: key }));
    })).catch(() => {});
    return Promise.resolve(new Response(cached, { status: 200, headers: { "Content-Type": "application/json; charset=utf-8" } }));
  };
  // Нажали на уведомление, а сайт уже открыт — переходим на нужную вкладку (sw.js)
  if ("serviceWorker" in navigator) navigator.serviceWorker.addEventListener("message", (e) => {
    const go = e.data && e.data.go;
    if (!go) return;
    const u = new URL(go, location.href);
    if (u.origin !== location.origin || u.href === location.href) return;
    const same = u.pathname + u.search === location.pathname + location.search;
    location.href = u.href;
    if (same) location.reload();
  });
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost"
      || location.hostname === "127.0.0.1")) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
