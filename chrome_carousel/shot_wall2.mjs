import path from "node:path";
import { pathToFileURL } from "node:url";
import puppeteer from "puppeteer-core";
const [html, out] = process.argv.slice(2);
const b = await puppeteer.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true,
  args: ["--allow-file-access-from-files", "--force-color-profile=srgb"] });
const p = await b.newPage();
for (const [w, h] of [[1920, 1080], [1903, 928], [2560, 1440]]) {
  await p.setViewport({ width: w, height: h });
  await p.goto(pathToFileURL(html).href + "?help=0", { waitUntil: "load" });
  await p.evaluate(() => document.fonts.ready);
  const info = await p.evaluate(() => {
    const ws = [...document.querySelectorAll('.win')], W = document.getElementById('wall');
    const r0 = ws[0].getBoundingClientRect(), cols = getComputedStyle(document.getElementById('grid')).gridTemplateColumns.split(' ').length;
    const rl = ws[cols - 1].getBoundingClientRect();
    return { n: ws.length, cols, left: r0.left.toFixed(1), right: (innerWidth - rl.right).toFixed(1), scrollH: W.scrollHeight, viewH: W.clientHeight };
  });
  console.log(w, h, JSON.stringify(info));
  await p.screenshot({ path: path.join(out, `t_${w}.png`) });
  await p.evaluate(() => { document.getElementById('wall').scrollTop = 1500; });
  await p.screenshot({ path: path.join(out, `t_${w}_scrolled.png`) });
}
await b.close();
