#!/usr/bin/env python3
"""Рамка содержимого сгенерированных объектов.

Для каждого изображения находит прямоугольник, где есть объект: по альфа-каналу (если есть
прозрачность) или по отличию от цвета фона (берётся медиана по краям кадра). Тени и каустика
слабее порога в рамку не попадают — регулируйте --thr.

Пример:
  python3 bbox.py objects/*.png --out objects/bbox.json
  -> {"objects/01.png": {"w":1024,"h":1024,"x":180,"y":140,"bw":660,"bh":720}, ...}
"""
import argparse, json, sys
import numpy as np
from PIL import Image


def bbox(path, thr, pad):
    im = Image.open(path)
    a = np.asarray(im.convert("RGBA")).astype(np.int16)
    h, w = a.shape[:2]
    if (a[..., 3] < 250).mean() > 0.01:
        mask = a[..., 3] > 24
    else:
        rgb = a[..., :3]
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        bg = np.median(border, axis=0)
        mask = np.abs(rgb - bg).max(axis=2) > thr
    # убрать одиночные пиксели шума: строки/столбцы с малой долей объекта
    rows = np.where(mask.mean(axis=1) > 0.004)[0]
    cols = np.where(mask.mean(axis=0) > 0.004)[0]
    if not len(rows) or not len(cols):
        return {"w": w, "h": h, "x": 0, "y": 0, "bw": w, "bh": h, "empty": True}
    x0, x1 = max(0, cols[0] - pad), min(w, cols[-1] + 1 + pad)
    y0, y1 = max(0, rows[0] - pad), min(h, rows[-1] + 1 + pad)
    return {"w": w, "h": h, "x": int(x0), "y": int(y0), "bw": int(x1 - x0), "bh": int(y1 - y0)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--thr", type=int, default=22, help="порог отличия от фона (0–255)")
    ap.add_argument("--pad", type=int, default=8)
    a = ap.parse_args()
    res = {p: bbox(p, a.thr, a.pad) for p in a.images}
    json.dump(res, open(a.out, "w"), indent=1)
    for p, b in res.items():
        flag = "  ! объект не найден" if b.get("empty") else ""
        print(f"{p}: {b['bw']}×{b['bh']} @ {b['x']},{b['y']}{flag}")


if __name__ == "__main__":
    main()
