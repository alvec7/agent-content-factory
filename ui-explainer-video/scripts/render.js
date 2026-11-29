#!/usr/bin/env node
/* Покадровый рендер композитора (film.html с window.seek(t)) через Playwright.
 *
 * Папка композитора раздаётся локальным HTTP-сервером — так iframe со снятыми страницами
 * того же происхождения, и film.js может управлять их DOM (ввод текста, наведение).
 *
 *   node render.js --dir comp --mode stills --times 0,12.5,40      # стоп-кадры для доски/сториборда
 *   node render.js --dir comp --mode frames --out frames --from 0 --to 2400   # кадры [from, to)
 *   node render.js --dir comp --mode video --out draft_r1.mp4 --audio mix.wav # кадры + сборка mp4
 *
 * Параллельный рендер: запустите 2–3 процесса с разными --from/--to и одной --out-папкой,
 * затем соберите mp4 из общей последовательности кадров.
 */
const http = require("http");
const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");
const { chromium } = require("playwright");

const args = Object.fromEntries(process.argv.slice(2).reduce((acc, a, i, arr) => {
  if (a.startsWith("--")) acc.push([a.slice(2), arr[i + 1] && !arr[i + 1].startsWith("--") ? arr[i + 1] : true]);
  return acc;
}, []));
const DIR = path.resolve(args.dir || ".");
const PAGE = args.page || "film.html";
const MODE = args.mode || "stills";
const FPS = Number(args.fps || 30);
const FMT = args.format || "jpg";            // jpg для драфтов, png для мастера
const W = Number(args.width || 1920), H = Number(args.height || 1080);

const MIME = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png",
  ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".woff": "font/woff",
  ".ttf": "font/ttf", ".json": "application/json", ".webp": "image/webp", ".mp4": "video/mp4" };

function serve() {
  const srv = http.createServer((req, res) => {
    const p = path.join(DIR, decodeURIComponent(req.url.split("?")[0]));
    if (!p.startsWith(DIR) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "Content-Type": MIME[path.extname(p)] || "application/octet-stream" });
    fs.createReadStream(p).pipe(res);
  });
  return new Promise(r => srv.listen(0, "127.0.0.1", () => r(srv)));
}

(async () => {
  const srv = await serve();
  const url = `http://127.0.0.1:${srv.address().port}/${PAGE}`;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  page.on("pageerror", e => console.error("pageerror:", e.message));
  await page.goto(url);
  await page.waitForFunction(() => typeof window.seek === "function");
  await page.evaluate(() => document.fonts.ready);
  const duration = await page.evaluate(() => window.FILM.duration);
  const stage = await page.$("#stage");

  async function shot(t, file) {
    await page.evaluate(t => window.seek(t), t);
    await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
    await stage.screenshot({ path: file, type: FMT === "png" ? "png" : "jpeg", quality: FMT === "png" ? undefined : 95 });
  }

  if (MODE === "stills") {
    const out = args.out || "stills"; fs.mkdirSync(out, { recursive: true });
    const times = String(args.times || "0").split(",").map(Number);
    for (const t of times) await shot(t, path.join(out, `still_${t.toFixed(2)}.${FMT}`));
    console.log(`стоп-кадров: ${times.length} -> ${out}`);
  } else {
    const total = Math.round(duration * FPS);
    const from = Number(args.from || 0), to = Math.min(Number(args.to || total), total);
    const frames = MODE === "video" ? (args.frames || "frames_tmp") : (args.out || "frames");
    fs.mkdirSync(frames, { recursive: true });
    const t0 = Date.now();
    for (let i = from; i < to; i++) {
      await shot(i / FPS, path.join(frames, `f${String(i).padStart(6, "0")}.${FMT}`));
      if ((i - from) % 150 === 0) console.log(`кадр ${i}/${to}  ${((i - from + 1) / ((Date.now() - t0) / 1000)).toFixed(1)} к/с`);
    }
    if (MODE === "video") {
      const outFile = args.out || "draft.mp4";
      const cmd = ["-y", "-framerate", String(FPS), "-start_number", String(from), "-i", path.join(frames, `f%06d.${FMT}`)];
      if (args.audio) cmd.push("-i", args.audio);
      cmd.push("-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709");
      if (args.audio) cmd.push("-c:a", "aac", "-b:a", "192k", "-shortest");
      cmd.push("-movflags", "+faststart", outFile);
      const r = spawnSync("ffmpeg", cmd, { stdio: "inherit" });
      if (r.status !== 0) process.exitCode = 1; else console.log(`готово: ${outFile}`);
    }
  }
  await browser.close();
  srv.close();
})();
