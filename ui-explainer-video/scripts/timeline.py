#!/usr/bin/env python3
"""Таймлайн ролика из длительностей реплик озвучки.

Вход: папка с репликами `cNN_M.wav` (NN — глава, M — номер реплики в главе) и текст реплик
в том же порядке (файл: строки `NN_M|текст реплики`).
Выход:
  timeline.json и timeline.js (window.TIMELINE = …) — главы и реплики с началом/концом;
  vo_bus.wav — голос, разложенный по таймлайну (для сведения и субтитров).

Паузы: --lead перед первой репликой, --gap между репликами внутри главы,
--chapter-gap между главами (под заставку главы), --packshot в конце.

Пример:
  python3 timeline.py --vo vo/ --script lines.txt --out comp/ \
      --lead 1.0 --gap 0.35 --chapter-gap 1.3 --packshot 5
"""
import argparse, json, os, re, subprocess
import numpy as np

SR = 48000


def load(path):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR),
                                   "-f", "f32le", "-"])
    return np.frombuffer(raw, np.float32)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vo", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lead", type=float, default=1.0)
    ap.add_argument("--gap", type=float, default=0.35)
    ap.add_argument("--chapter-gap", type=float, default=1.3)
    ap.add_argument("--tail", type=float, default=0.8, help="пауза после последней реплики до пэкшота")
    ap.add_argument("--packshot", type=float, default=5.0)
    a = ap.parse_args()

    texts = {}
    for line in open(a.script, encoding="utf-8"):
        if "|" in line:
            k, v = line.rstrip("\n").split("|", 1)
            texts[k.strip()] = v.strip()

    files = []
    for f in os.listdir(a.vo):
        m = re.match(r"c(\d+)_(\d+)\.(wav|mp3|flac)$", f)
        if m:
            files.append((int(m.group(1)), int(m.group(2)), f))
    files.sort()
    if not files:
        raise SystemExit("нет файлов cNN_M.wav")

    t, prev_ch, lines, chapters, clips = a.lead, None, [], [], []
    for ch, n, f in files:
        if prev_ch is not None:
            t += a.chapter_gap if ch != prev_ch else a.gap
        x = load(os.path.join(a.vo, f))
        dur = len(x) / SR
        key = f"{ch:02d}_{n}"
        if ch != prev_ch:
            chapters.append({"id": f"{ch:02d}", "start": round(t - (a.chapter_gap * 0.8 if prev_ch is not None else a.lead), 3)})
        lines.append({"id": key, "chapter": f"{ch:02d}", "start": round(t, 3), "end": round(t + dur, 3),
                      "text": texts.get(key, "")})
        clips.append((t, x))
        t += dur
        prev_ch = ch
    chapters[0]["start"] = 0.0
    packshot = t + a.tail
    duration = packshot + a.packshot
    for i, c in enumerate(chapters):
        c["end"] = chapters[i + 1]["start"] if i + 1 < len(chapters) else round(packshot, 3)
    missing = [l["id"] for l in lines if not l["text"]]

    os.makedirs(a.out, exist_ok=True)
    tl = {"duration": round(duration, 3), "packshot": round(packshot, 3), "chapters": chapters, "lines": lines}
    with open(os.path.join(a.out, "timeline.json"), "w", encoding="utf-8") as f:
        json.dump(tl, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "timeline.js"), "w", encoding="utf-8") as f:
        f.write("window.TIMELINE = " + json.dumps(tl, ensure_ascii=False) + ";\n")

    bus = np.zeros(int(duration * SR) + 1, np.float32)
    for st, x in clips:
        i = int(round(st * SR))
        bus[i:i + len(x)] += x
    pcm = (np.clip(bus, -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    os.path.join(a.out, "vo_bus.wav")], input=pcm, check=True)

    print(f"реплик: {len(lines)}, глав: {len(chapters)}, пэкшот с {packshot:.2f} с, длительность {duration:.2f} с")
    for c in chapters:
        m, s = divmod(int(c["start"]), 60)
        print(f"  {m}:{s:02d}  глава {c['id']}  ({c['end'] - c['start']:.1f} с)")
    if missing:
        print("! нет текста для реплик:", ", ".join(missing))


if __name__ == "__main__":
    main()
