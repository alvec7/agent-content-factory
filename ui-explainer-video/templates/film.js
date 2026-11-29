/* Композитор эксплейнера: вся сцена — функция времени seek(t).
 * Никаких CSS-transition/animation и таймеров: каждый кадр вычисляется заново из t,
 * поэтому рендер детерминирован и кадр можно открыть в любой момент (seek(42.5) в консоли).
 *
 * Контракт с render.js:
 *   window.seek(t) -> Promise   — выставить кадр на время t (секунды)
 *   window.FILM = {duration, fps}
 *
 * Данные: window.TIMELINE из timeline.js (scripts/timeline.py).
 */
(() => {
  const TL = window.TIMELINE || { duration: 10, packshot: 5, chapters: [{ id: "00", start: 0, end: 5 }], lines: [] };
  const W = 1920, H = 1080;
  const WIN = { x: 160, y: 90, w: 1600, h: 960 };       // окно в координатах кадра при масштабе 1
  const VIEW = { w: 1440, h: 810, bar: 44 };              // вьюпорт снятой страницы
  const EDGE_OVERFLOW = 8;                                // края окна уходят за кадр, чтобы не было линии по краю

  // ---------- утилиты ----------
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const lerp = (a, b, k) => a + (b - a) * k;
  const ease = k => (k = clamp(k, 0, 1), k * k * (3 - 2 * k));            // smoothstep
  const easeOut = k => (k = clamp(k, 0, 1), 1 - Math.pow(1 - k, 3));
  const prog = (t, t0, d) => clamp((t - t0) / d, 0, 1);
  const $ = id => document.getElementById(id);

  const LINE = Object.fromEntries(TL.lines.map(l => [l.id, l]));
  const CH = Object.fromEntries(TL.chapters.map(c => [c.id, c]));

  /** Время слова в реплике: cue('03_1', 'лимит') или cue('03_1', 0.4) — по доле знаков. */
  function cue(lineId, at = 0) {
    const l = LINE[lineId];
    if (!l) return 0;
    let frac = at;
    if (typeof at === "string") {
      const i = l.text.toLowerCase().indexOf(at.toLowerCase());
      frac = i < 0 ? 0 : i / Math.max(1, l.text.length);
    }
    return l.start + (l.end - l.start) * frac;
  }

  // ---------- камера ----------
  // Ключевой кадр: {at, dur, s, fx, fy} — к моменту at+dur камера приходит в масштаб s
  // с точкой окна (fx, fy) в центре кадра. Ограничение краёв считается ОДИН раз на ключевой кадр.
  function constrain(k) {
    const s = k.s;
    let tx = W / 2 - (WIN.x + k.fx) * s;
    let ty = H / 2 - (WIN.y + k.fy) * s;
    const left = WIN.x * s, right = (WIN.x + WIN.w) * s, top = WIN.y * s, bottom = (WIN.y + WIN.h) * s;
    if (right - left >= W) tx = clamp(tx, W + EDGE_OVERFLOW - right, -EDGE_OVERFLOW - left);
    if (bottom - top >= H) ty = clamp(ty, H + EDGE_OVERFLOW - bottom, -EDGE_OVERFLOW - top);
    return { ...k, tx, ty };
  }
  function camAt(keys, t) {
    let cur = keys[0];
    for (let i = 1; i < keys.length; i++) {
      const k = keys[i];
      if (t < k.at) break;
      const e = ease(prog(t, k.at, k.dur));
      cur = { s: lerp(cur.s, k.s, e), tx: lerp(cur.tx, k.tx, e), ty: lerp(cur.ty, k.ty, e), at: k.at, dur: k.dur };
      if (e < 1) return cur;
      cur = k;
    }
    return cur;
  }

  // ---------- сцены по главам ----------
  // Заполняется под проект. page — снятая страница (scripts/capture_page.js), url — адрес в адресной строке.
  const C = id => (CH[id] || { start: 0, end: TL.duration });
  const SCENES = {
    "00": { page: null, cam: [{ at: 0, dur: 0, s: 1, fx: 800, fy: 480 }],
            plates: [{ id: "p1", text: "заголовок ролика", x: 160, y: 460, from: 0.6, to: () => C("00").end - 0.3 }] },
    // "02": { page: "pages/projects.html", url: "example.com/projects",
    //         cam: [{at: C("02").start, dur: 0, s: 1, fx: 800, fy: 480},
    //               {at: cue("02_1", "создать"), dur: 1.2, s: 1.6, fx: 1350, fy: 140}],
    //         cursor: [{at: C("02").start, x: 900, y: 700}, {at: cue("02_1", "создать"), dur: 0.9, x: 1395, y: 205, click: true}],
    //         act: (t, doc) => { typeInto(doc, "#name", "Мой проект", cue("02_1", "имя"), 1.2, t); } },
  };
  for (const s of Object.values(SCENES)) s.cam = (s.cam || []).map(constrain);

  // ---------- действия в странице ----------
  function typeInto(doc, sel, text, t0, dur, t) {
    const el = doc && doc.querySelector(sel);
    if (!el) return;
    const n = Math.round(text.length * prog(t, t0, dur));
    el.value = text.slice(0, n);
    if ("textContent" in el && el.tagName !== "INPUT" && el.tagName !== "TEXTAREA") el.textContent = text.slice(0, n);
  }
  function cursorAt(path, t) {
    if (!path || !path.length) return null;
    let p = { x: path[0].x, y: path[0].y, down: false };
    for (let i = 1; i < path.length; i++) {
      const k = path[i];
      if (t < k.at) break;
      const e = easeOut(prog(t, k.at, k.dur || 0.8));
      p = { x: lerp(p.x, k.x, e), y: lerp(p.y, k.y, e), down: k.click && e === 1 && t < k.at + (k.dur || 0.8) + 0.15 };
    }
    return p;
  }

  // ---------- загрузка страниц в iframe ----------
  let currentPage = null;
  function loadPage(src) {
    const fr = $("screen");
    if (src === currentPage) return Promise.resolve();
    currentPage = src;
    return new Promise(res => {
      fr.onload = () => res();
      fr.src = src || "about:blank";
    });
  }

  function chapterAt(t) {
    let c = TL.chapters[0];
    for (const ch of TL.chapters) if (t >= ch.start) c = ch;
    return c;
  }

  // ---------- кадр ----------
  async function seek(t) {
    const ch = chapterAt(t);
    const sc = SCENES[ch.id] || {};
    await loadPage(sc.page || null);
    const fr = $("screen");
    fr.style.transform = `scale(${WIN.w / VIEW.w})`;
    $("url").textContent = sc.url || "example.com";

    // камера
    const cam = sc.cam && sc.cam.length ? camAt(sc.cam, t) : constrain({ s: 1, fx: 800, fy: 480 });
    $("cam").style.transform = `translate(${cam.tx}px, ${cam.ty}px) scale(${cam.s})`;

    // курсор (координаты окна -> кадр)
    const cp = cursorAt(sc.cursor, t);
    const cur = $("cursor");
    if (cp) {
      cur.style.display = "block";
      cur.style.transform = `translate(${cam.tx + (WIN.x + cp.x) * cam.s}px, ${cam.ty + (WIN.y + cp.y) * cam.s}px) scale(${cp.down ? 0.85 : 1})`;
    } else cur.style.display = "none";

    // действия внутри страницы
    if (sc.act) { try { sc.act(t, fr.contentDocument); } catch (e) { /* кросс-домен: страница не с того же сервера */ } }

    // плашки
    for (const el of document.querySelectorAll(".plate")) el.style.opacity = 0;
    for (const p of sc.plates || []) {
      const el = $(p.id), to = typeof p.to === "function" ? p.to() : p.to;
      const k = Math.min(easeOut(prog(t, p.from, 0.35)), 1 - ease(prog(t, to - 0.25, 0.25)));
      el.textContent = p.text;
      el.style.left = p.x + "px"; el.style.top = p.y + "px";
      el.style.opacity = k;
      el.style.transform = `translateY(${(1 - k) * 24}px)`;
    }

    // заставка главы: шторка 1 с на границе главы + метка в углу
    const b = TL.chapters.find(c => c.start > 0 && t >= c.start - 0.5 && t < c.start + 0.5);
    $("wipe").style.transform = b ? `translateX(${lerp(-100, 100, ease(prog(t, b.start - 0.5, 1.0)))}%)` : "translateX(-100%)";
    const tag = $("chapterTag");
    tag.textContent = ch.title || ch.id;
    tag.style.opacity = ch.start > 0 ? Math.min(easeOut(prog(t, ch.start + 0.3, 0.4)), 1 - ease(prog(t, ch.end - 0.4, 0.3))) : 0;

    // пэкшот
    $("packshot").style.opacity = easeOut(prog(t, TL.packshot, 0.5));
  }

  window.cue = cue;
  window.seek = seek;
  window.FILM = { duration: TL.duration, fps: 30 };
})();
