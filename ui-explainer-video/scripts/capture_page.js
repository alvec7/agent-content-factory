#!/usr/bin/env node
/* Снимает страницу продукта как статичную вёрстку (DOM + CSS) для композитора.
 * Скрипты удаляются, стили встраиваются, картинки и шрифты скачиваются рядом.
 * Состояние страницы — то, что видно после загрузки (и после --wait / --click).
 *
 *   node capture_page.js --url https://app.example.com/keys --out comp/pages/keys.html \
 *        [--storage auth.json] [--width 1440 --height 810] [--wait 1500] [--click "#open-modal"]
 *
 * Авторизация: пользователь сам входит в аккаунт стенда, сессия сохраняется в auth.json
 * (node capture_page.js --login https://app.example.com --storage auth.json — откроется окно браузера).
 * Если запустить браузер с окном нельзя — снимайте страницу в браузере пользователя скриптом
 * в консоли: document.documentElement.outerHTML + содержимое document.styleSheets.
 *
 * После снятия: замените реальные данные показательными, проверьте, что ничего личного не осталось.
 */
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const args = Object.fromEntries(process.argv.slice(2).reduce((acc, a, i, arr) => {
  if (a.startsWith("--")) acc.push([a.slice(2), arr[i + 1] && !arr[i + 1].startsWith("--") ? arr[i + 1] : true]);
  return acc;
}, []));

(async () => {
  if (args.login) {
    const b = await chromium.launch({ headless: false });
    const ctx = await b.newContext();
    const p = await ctx.newPage();
    await p.goto(args.login);
    console.log("Войдите в аккаунт в открывшемся окне, затем закройте окно.");
    await p.waitForEvent("close", { timeout: 0 });
    await ctx.storageState({ path: args.storage || "auth.json" });
    await b.close();
    return;
  }
  const out = path.resolve(args.out || "page.html");
  const assetsDir = path.join(path.dirname(out), "assets");
  fs.mkdirSync(assetsDir, { recursive: true });

  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    viewport: { width: Number(args.width || 1440), height: Number(args.height || 810) },
    storageState: args.storage && fs.existsSync(args.storage) ? args.storage : undefined,
  });
  const page = await ctx.newPage();
  await page.goto(args.url, { waitUntil: "networkidle" });
  if (args.click) await page.click(args.click);
  await page.waitForTimeout(Number(args.wait || 800));

  const { html, css, urls } = await page.evaluate(() => {
    const abs = u => { try { return new URL(u, location.href).href; } catch { return u; } };
    let css = "";
    for (const sh of document.styleSheets) {
      try {
        const base = sh.href || location.href;
        for (const r of sh.cssRules) css += r.cssText.replace(/url\((['"]?)([^'")]+)\1\)/g,
          (m, q, u) => u.startsWith("data:") ? m : `url("${new URL(u, base).href}")`) + "\n";
      } catch (e) { /* чужой домен без CORS — подключите файл вручную */ }
    }
    const doc = document.documentElement.cloneNode(true);
    doc.querySelectorAll("script, link[rel=stylesheet], link[rel=preload], link[rel=modulepreload], style, noscript").forEach(n => n.remove());
    // значения полей ввода — в атрибуты, иначе потеряются
    const live = document.querySelectorAll("input, textarea, select");
    doc.querySelectorAll("input, textarea, select").forEach((n, i) => {
      const src = live[i];
      if (!src) return;
      if (n.tagName === "TEXTAREA") n.textContent = src.value;
      else if (src.type === "checkbox" || src.type === "radio") { if (src.checked) n.setAttribute("checked", ""); }
      else n.setAttribute("value", src.value);
    });
    const urls = new Set();
    doc.querySelectorAll("img[src]").forEach(n => { n.src = abs(n.getAttribute("src")); urls.add(n.src); n.removeAttribute("srcset"); });
    (css.match(/url\("([^"]+)"\)/g) || []).forEach(m => urls.add(m.slice(5, -2)));
    return { html: "<!DOCTYPE html>\n" + doc.outerHTML, css, urls: [...urls].filter(u => u.startsWith("http")) };
  });

  let outHtml = html, outCss = css, n = 0;
  for (const u of urls) {
    try {
      const r = await ctx.request.get(u);
      if (!r.ok()) continue;
      const ext = (path.extname(new URL(u).pathname) || ".bin").slice(0, 6);
      const name = `a${String(n++).padStart(3, "0")}${ext}`;
      fs.writeFileSync(path.join(assetsDir, name), await r.body());
      outHtml = outHtml.split(u).join(`assets/${name}`);
      outCss = outCss.split(u).join(`assets/${name}`);
    } catch (e) { console.error("не скачано:", u); }
  }
  outHtml = outHtml.replace(/<meta charset=[^>]*>/i, "").replace(/<head[^>]*>/i, m => m + '\n<meta charset="utf-8">');
  outHtml = outHtml.replace("</head>", `<style>\n${outCss}</style>\n</head>`);
  fs.writeFileSync(out, outHtml);
  console.log(`страница: ${out}, файлов: ${n}`);
  await browser.close();
})();
