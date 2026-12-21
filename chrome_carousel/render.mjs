// «Новый способ» для матрицы гипотез 27: те же карусели 2147 Gains, но без Python/PIL.
// Слайд = HTML/CSS-страница, её рисует Chrome (Blink + Skia, шрифты и сглаживание Chrome),
// картинку сохраняет сам Chrome (его JPEG). Раскладка — CSS (flex), подгонка текста — в странице.
//
//   node chrome_carousel/render.mjs <plan.json> <outdir>
// plan.json пишет output/_work/hyp27/make_old.py (какие кадры Flow на каких слайдах — как у «Старого»).
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import puppeteer from "puppeteer-core";

const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/(\w:)/, "$1")), "..");
const FONT = pathToFileURL(path.join(ROOT, "fonts", "TikTokSans-SemiBold.ttf")).href;
const EMOJI = (cp) => pathToFileURL(path.join(ROOT, "assets", "emoji_apple_64", `${cp}.png`)).href;
const W = 1080, H = 1440;

const [planPath, outDir] = process.argv.slice(2);
const plan = JSON.parse(fs.readFileSync(planPath, "utf8"));
fs.mkdirSync(outDir, { recursive: true });

// свой генератор случайных чисел (mulberry32): у каждой карусели свои сдвиги, повторяемо
function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const ri = (r, lo, hi) => lo + Math.floor(r() * (hi - lo + 1));

// эмодзи — картинки Apple (как на iPhone), остальной текст — шрифтом
function withEmoji(s) {
  return [...s].map((ch) => {
    const cp = ch.codePointAt(0);
    return cp > 0x2000 && cp !== 0x2019 ? `<img class="e" src="${EMOJI(cp.toString(16))}">` : ch.replace(/&/g, "&amp;").replace(/</g, "&lt;");
  }).join("");
}

const CSS = `
@font-face { font-family: TT; src: url("${FONT}"); }
html, body { margin: 0; width: ${W}px; height: ${H}px; overflow: hidden; background: #000; }
.bg { position: absolute; inset: 0; width: ${W}px; height: ${H}px; object-fit: cover; }
.col { position: absolute; left: 180px; width: 720px; display: flex; flex-direction: column; align-items: center; }
.t { font-family: TT; color: #fff; text-align: center; white-space: nowrap; line-height: 1.18;
     -webkit-text-stroke: var(--st) #000; paint-order: stroke fill; filter: drop-shadow(0 2px 2px rgba(0,0,0,.25)); }
.e { height: 1em; width: auto; vertical-align: -0.12em; margin-left: .08em; -webkit-text-stroke: 0; }
.ico { border-radius: 22.5%; box-shadow: 0 8px 14px rgba(0,0,0,.35); display: block; object-fit: cover; }
.pill { font-family: TT; background: rgba(255,255,255,.98); color: #0f0f0f; border-radius: 22px; padding: 16px 30px;
        white-space: nowrap; line-height: 1.12; }
.plate { background: rgba(10,12,14,.69); border-radius: 22px; padding: 16px 26px 18px; }
`;

function slideHtml(k, frame, r) {
  const bg = `<img class="bg" src="${pathToFileURL(frame).href}">`;
  if (k === 1) {
    const top = 360 + ri(r, -60, 100), dx = ri(r, -8, 8);
    const lines = plan.cover.map((l) => `<div>${withEmoji(l)}</div>`).join("");
    return `${bg}<div class="col" style="top:${top}px;transform:translateX(${dx}px)">
      <div class="t fit" style="font-size:78px;--st:${2 * Math.round(78 * 0.07)}px">${lines}</div></div>`;
  }
  const [name, lines, ic] = plan.apps[String(k)];
  const icon = path.isAbsolute(ic) ? ic : path.join(plan.icons_dir, ic);
  const wide = ic.includes("forexfactory");
  const icoCss = wide ? "width:402px;height:auto;border-radius:10px" : "width:230px;height:230px";
  const top = 300 + ri(r, -90, 120), dx = ri(r, -6, 6);
  const cap = lines.map((l) => `<div>${withEmoji(l)}</div>`).join("");
  return `${bg}<div class="col" style="top:${top}px;transform:translateX(${dx}px)">
    <img class="ico" style="${icoCss}" src="${pathToFileURL(icon).href}">
    <div class="pill" style="font-size:58px;margin-top:${60 + ri(r, -6, 8)}px">${withEmoji(name)}</div>
    <div class="plate" style="margin-top:${26 + ri(r, -4, 8)}px">
      <div class="t fit" style="font-size:50px;--st:${2 * Math.round(50 * 0.07)}px">${cap}</div></div></div>`;
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true,
  args: ["--allow-file-access-from-files", "--hide-scrollbars", "--force-color-profile=srgb"] });
const page = await browser.newPage();
await page.setViewport({ width: W, height: H, deviceScaleFactor: 1 });
const boxes = [];
for (const c of plan.carousels) {
  const r = rng(plan.seed * 1000 + c.n);
  for (let k = 1; k <= 6; k++) {
    const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style></head><body>${slideHtml(k, c.frames[k - 1], r)}</body></html>`;
    const tmp = path.join(outDir, "_slide.html");
    fs.writeFileSync(tmp, html);
    await page.goto(pathToFileURL(tmp).href, { waitUntil: "load" });
    await page.evaluate(() => document.fonts.ready);
    // подгонка: текст шире безопасной рамки (720) — мельче; блок ниже 78 % высоты — выше
    const box = await page.evaluate(() => {
      for (const el of document.querySelectorAll(".fit")) {
        let px = parseFloat(el.style.fontSize);
        while (el.getBoundingClientRect().width > 700 && px > 30) { px -= 2; el.style.fontSize = px + "px"; }
      }
      const col = document.querySelector(".col");
      const b = col.getBoundingClientRect();
      if (b.bottom > 1123) col.style.top = (parseFloat(col.style.top) - (b.bottom - 1123)) + "px";
      const rs = [...document.querySelectorAll(".t, .pill, .ico")].map((e) => e.getBoundingClientRect());
      return [Math.min(...rs.map((x) => x.left)), Math.min(...rs.map((x) => x.top)),
              Math.max(...rs.map((x) => x.right)), Math.max(...rs.map((x) => x.bottom))].map(Math.round);
    });
    boxes.push({ n: c.n, k, box });
    await page.screenshot({ path: path.join(outDir, `new_${String(c.n).padStart(2, "0")}_${k}.jpg`), type: "jpeg", quality: 94 });
  }
  console.log("карусель", c.n);
}
fs.rmSync(path.join(outDir, "_slide.html"), { force: true });
fs.writeFileSync(path.join(outDir, "boxes.json"), JSON.stringify(boxes));
await browser.close();
