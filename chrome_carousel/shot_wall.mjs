// Снимки phone_wall.html для проверки: node chrome_carousel/shot_wall.mjs <html> <outdir>
import path from "node:path";
import { pathToFileURL } from "node:url";
import puppeteer from "puppeteer-core";
const [html, out] = process.argv.slice(2);
const b = await puppeteer.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true,
  args: ["--allow-file-access-from-files", "--hide-scrollbars", "--force-color-profile=srgb"] });
const p = await b.newPage();
for (const [w, h, dpr, q, name, clip] of [
  [1920, 1080, 1, "?help=0", "fhd", null],
  [2560, 1080, 1, "?help=0&rows=3", "uw", null],
  [1920, 1080, 3, "?help=0", "zoom", { x: 700, y: 26, width: 300, height: 300 }],
]) {
  await p.setViewport({ width: w, height: h, deviceScaleFactor: dpr });
  await p.goto(pathToFileURL(html).href + q, { waitUntil: "load" });
  await p.evaluate(() => document.fonts.ready);
  await new Promise(r => setTimeout(r, 300));
  await p.screenshot({ path: path.join(out, name + ".png"), ...(clip ? { clip } : {}) });
}
await b.close();
