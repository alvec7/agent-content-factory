#!/usr/bin/env node
/* Рендер серии карточек по cards.json: PNG 1080×1080 и 1080×1920 + обзорные листы.
 *
 *   node render_cards.js cards.json --out v1 [--template ../templates/card.html] [--bbox objects/bbox.json]
 *        [--only 03,07] [--layouts square,story]
 *
 * Пути в cards.json (logo, object, fontsCss) — относительно папки cards.json.
 * Файлы: <out>/<id>_1x1.png, <out>/<id>_9x16.png, <out>/_обзор_1x1.jpg, <out>/_обзор_9x16.jpg
 */
const fs = require("fs");
const path = require("path");
const http = require("http");
const { chromium } = require("playwright");

const argv = process.argv.slice(2);
const opt = (k, d) => { const i = argv.indexOf("--" + k); return i >= 0 ? argv[i + 1] : d; };
const cardsFile = path.resolve(argv[0]);
const ROOT = path.dirname(cardsFile);
const OUT = path.resolve(opt("out", "out"));
const TPL = path.resolve(opt("template", path.join(__dirname, "..", "templates", "card.html")));
const data = JSON.parse(fs.readFileSync(cardsFile, "utf8"));
const bboxFile = opt("bbox");
const bboxes = bboxFile ? JSON.parse(fs.readFileSync(path.resolve(bboxFile), "utf8")) : {};
const only = opt("only") ? opt("only").split(",") : null;
const layouts = opt("layouts", "square,story").split(",");
const SIZE = { square: [1080, 1080, "1x1"], story: [1080, 1920, "9x16"] };

fs.mkdirSync(OUT, { recursive: true });
const tplHtml = fs.readFileSync(TPL, "utf8").replace("{{FONTS_CSS}}", data.style.fontsCss || "");

const MIME = { ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml",
  ".css": "text/css", ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf" };
const srv = http.createServer((req, res) => {
  const u = decodeURIComponent(req.url.split("?")[0]);
  if (u === "/__card.html") { res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }); return res.end(tplHtml); }
  const p = path.join(ROOT, u);
  if (!p.startsWith(ROOT) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "Content-Type": MIME[path.extname(p)] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
});

(async () => {
  await new Promise(r => srv.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${srv.address().port}`;
  const browser = await chromium.launch();
  const done = { square: [], story: [] };
  for (const L of layouts) {
    const [w, h, tag] = SIZE[L];
    const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    for (const c of data.cards) {
      if (only && !only.includes(c.id)) continue;
      const card = { ...c, bbox: c.bbox || bboxes[c.object] || null };
      await page.goto(`${base}/__card.html`);
      await page.evaluate(([S, C, L]) => { window.STYLE = S; window.CARD = C; window.LAYOUT = L; return layout(); },
        [data.style, card, L]);
      const file = path.join(OUT, `${c.id}_${tag}.png`);
      await (await page.$("#card")).screenshot({ path: file });
      done[L].push(file);
      // проверка: объект не наезжает на текст
      const overlap = await page.evaluate(() => {
        const a = document.getElementById("head").getBoundingClientRect(), b = document.getElementById("obj").getBoundingClientRect();
        return b.height > 0 && b.top < a.bottom;
      });
      console.log(`${c.id} ${tag}${overlap ? "  ! объект наезжает на текст" : ""}`);
    }
    await page.close();
  }
  // обзорные листы
  for (const L of layouts) {
    const files = done[L]; if (!files.length) continue;
    const [w, h, tag] = SIZE[L];
    const cols = Math.min(files.length, L === "square" ? 4 : 6), tw = 360, th = Math.round(tw * h / w);
    const rows = Math.ceil(files.length / cols);
    const page = await browser.newPage({ viewport: { width: cols * (tw + 16) + 16, height: rows * (th + 16) + 16 } });
    const imgs = files.map(f => `<img src="data:image/png;base64,${fs.readFileSync(f).toString("base64")}" style="width:${tw}px;height:${th}px;margin:8px;border-radius:6px">`).join("");
    await page.setContent(`<body style="margin:8px;background:#ddd;line-height:0">${imgs}</body>`);
    await page.screenshot({ path: path.join(OUT, `_обзор_${tag}.jpg`), type: "jpeg", quality: 88, fullPage: true });
    await page.close();
  }
  await browser.close();
  srv.close();
  console.log(`готово: ${OUT}`);
})();
