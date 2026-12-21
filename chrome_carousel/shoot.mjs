// Снимки готовых HTML-слайдов в Chrome (несколько вкладок сразу).
//   node chrome_carousel/shoot.mjs <jobs.json> [вкладок=6]
// jobs.json: [{"html": "...abs path...", "out": "...jpg"}]. Если в странице есть window.__fit — вызывается перед снимком.
// Рядом с jobs.json пишет boxes.json: для каждого слайда рамка всего текста (x0, y0, x1, y1) — для проверки безопасных зон.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import puppeteer from "puppeteer-core";

const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const [jobsPath, nTabs = "6"] = process.argv.slice(2);
const jobs = JSON.parse(fs.readFileSync(jobsPath, "utf8"));
// каждая «вкладка» — свой Chrome с одной страницей: фоновые вкладки одного Chrome засыпают и снимок зависает
const ARGS = ["--allow-file-access-from-files", "--hide-scrollbars", "--force-color-profile=srgb", "--font-render-hinting=none",
  "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"];
const browsers = [];

const boxes = {};
let next = 0, done = 0;
async function worker() {
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ARGS, protocolTimeout: 60000 });
  browsers.push(browser);
  const page = (await browser.pages())[0] || await browser.newPage();
  await page.setViewport({ width: 1080, height: 1440, deviceScaleFactor: 1 });
  while (next < jobs.length) {
    const j = jobs[next++];
    await page.goto(pathToFileURL(j.html).href, { waitUntil: "load", timeout: 20000 });
    await page.evaluate(() => document.fonts.ready);
    const info = await page.evaluate(() => {
      if (window.__fit) window.__fit();
      // рамка всего видимого текста: по прямоугольникам текстовых узлов
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9, n;
      const r = document.createRange();
      while ((n = w.nextNode())) {
        if (!n.textContent.trim()) continue;
        const el = n.parentElement;
        if (el.closest("script,style,.notext")) continue;
        r.selectNodeContents(n);
        for (const q of r.getClientRects()) {
          if (q.width < 1) continue;
          x0 = Math.min(x0, q.left); y0 = Math.min(y0, q.top); x1 = Math.max(x1, q.right); y1 = Math.max(y1, q.bottom);
        }
      }
      for (const im of document.querySelectorAll("img.e")) {   // эмодзи тоже текст
        const q = im.getBoundingClientRect();
        x0 = Math.min(x0, q.left); y0 = Math.min(y0, q.top); x1 = Math.max(x1, q.right); y1 = Math.max(y1, q.bottom);
      }
      return { box: [x0, y0, x1, y1].map(Math.round), scale: window.__scale || 1 };
    });
    boxes[j.out] = info;
    await page.screenshot({ path: j.out, type: "jpeg", quality: 95 });
    done++;
    if (done % 20 === 0) console.log(`${done}/${jobs.length}`);
  }
  await page.close();
}
await Promise.all(Array.from({ length: Math.min(+nTabs, jobs.length) }, worker));
fs.writeFileSync(path.join(path.dirname(jobsPath), "boxes.json"), JSON.stringify(boxes, null, 1));
for (const b of browsers) await b.close();
console.log(`готово ${done}`);
