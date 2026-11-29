#!/usr/bin/env python3
"""Ищет брак по краям кадров готового видео: тонкие линии (рамка окна, край таблицы, плашки,
прилипшие к краю) и тёмные полосы (чёрные строки генеративного футажа, letterbox).

Для каждого края сравнивает полосу шириной 1–4 px с соседней полосой глубже в кадре.
Резкий перепад по всей длине края = линия или полоса.

Пример:
  python3 check_edges.py film.mp4 --fps 2
  python3 check_edges.py film.mp4 --fps 2 --report edges.csv
"""
import argparse, subprocess, sys
import numpy as np


def frames(path, fps):
    w, h = map(int, subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0:s=x", path], text=True).strip().split("x"))
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-vf", f"fps={fps}", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
    n = w * h
    i = 0
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        yield i / fps, np.frombuffer(b, np.uint8).reshape(h, w).astype(np.float32)
        i += 1


def edge_score(img, side, depth):
    # выпрямляем: строки вдоль края, первая строка — у края
    a = {"top": img, "bottom": img[::-1], "left": img.T, "right": img.T[::-1]}[side]
    edge = a[:depth].mean(axis=0)
    inner = a[depth + 2:depth + 8].mean(axis=0)
    diff = np.abs(edge - inner)
    # доля длины края, где перепад заметный
    return float((diff > 18).mean()), float(diff.mean())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--fps", type=float, default=2)
    ap.add_argument("--coverage", type=float, default=0.5, help="доля длины края с перепадом, чтобы считать браком")
    ap.add_argument("--report")
    a = ap.parse_args()
    bad = []
    for t, img in frames(a.video, a.fps):
        for side in ("top", "bottom", "left", "right"):
            for depth in (1, 2, 4):
                cov, mean = edge_score(img, side, depth)
                if cov >= a.coverage:
                    bad.append((t, side, depth, cov, mean))
                    break
    if a.report:
        with open(a.report, "w") as f:
            f.write("time,side,depth_px,coverage,mean_diff\n")
            for r in bad:
                f.write("%.2f,%s,%d,%.2f,%.1f\n" % r)
    if not bad:
        print("края чистые")
        return
    print(f"подозрительных кадров/краёв: {len(bad)}")
    for r in bad[:40]:
        print("  %7.2f с  %-6s  %d px  покрытие %.0f%%  перепад %.0f" % (r[0], r[1], r[2], r[3] * 100, r[4]))
    sys.exit(2)


if __name__ == "__main__":
    main()
