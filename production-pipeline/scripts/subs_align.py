#!/usr/bin/env python3
"""Субтитры по готовому тексту и паузам голосовой дорожки.

Распознавание речи (Whisper и т. п.) часто даёт таймкоды только по крупным сегментам и ошибается
в названиях — для субтитров это не годится. Здесь текст берётся утверждённый (слово в слово),
а время — из пауз в голосе:

1. ffmpeg silencedetect находит паузы, остальное — речь.
2. Каждой границе между титрами ставится ожидаемое время по доле слогов
   (время считается только по речи, без пауз).
3. Динамическое программирование сопоставляет границы с паузами: граница на знаке препинания
   тянется к паузе, граница посреди фразы может остаться без паузы (тогда время — по слогам).
4. Титр держится HOLD секунд после фразы; если до следующего меньше GAP_MERGE — идут встык
   с зазором в 2 кадра.

Формат --cues: титры разделены пустой строкой, строки внутри титра — как они будут на экране
(до 2 строк, ≤ 42 знаков для 16:9; ≤ 20 для 9:16). Скрипт проверяет длину строк.

Пример:
  python3 subs_align.py --voice vo_bus.wav --cues cues.txt --out subs/film.ru --fps 30
  -> subs/film.ru.srt и subs/film.ru.vtt
"""
import argparse, re, subprocess, sys

VOWELS = set("аеёиоуыэюяaeiouyАЕЁИОУЫЭЮЯAEIOUY")


def syllables(s):
    n = sum(ch in VOWELS for ch in s)
    if n == 0:  # числа, аббревиатуры
        n = max(1, len(re.sub(r"\W", "", s)) // 2)
    return n


def detect_silences(path, db, dur):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af",
                        f"silencedetect=noise={db}dB:d={dur}", "-f", "null", "-"],
                       stderr=subprocess.PIPE, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", p.stderr)]
    total = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                           "-of", "csv=p=0", path], text=True).strip())
    if len(ends) < len(starts):
        ends.append(total)
    return list(zip(starts, ends)), total


def speech_segments(sil, total):
    segs, t = [], 0.0
    for s, e in sil:
        if s - t > 0.05:
            segs.append((t, s))
        t = e
    if total - t > 0.05:
        segs.append((t, total))
    return segs


def speech_to_real(x, segs):
    """x — секунды «чистой речи» -> реальное время."""
    acc = 0.0
    for s, e in segs:
        if x <= acc + (e - s):
            return s + (x - acc)
        acc += e - s
    return segs[-1][1]


def fmt(t, sep):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voice", required=True, help="голосовая дорожка ролика (только голос, в таймлайне ролика)")
    ap.add_argument("--cues", required=True)
    ap.add_argument("--out", required=True, help="префикс выходных файлов без расширения")
    ap.add_argument("--fps", type=float, default=30)
    ap.add_argument("--noise", type=float, default=-42, help="порог тишины, дБ")
    ap.add_argument("--min-pause", type=float, default=0.18, help="минимальная пауза, с")
    ap.add_argument("--hold", type=float, default=0.6, help="сколько держать титр после фразы, с")
    ap.add_argument("--gap-merge", type=float, default=0.8)
    ap.add_argument("--max-line", type=int, default=42)
    ap.add_argument("--end", type=float, help="не показывать титры после этого времени (пэкшот)")
    a = ap.parse_args()

    blocks = [b.strip() for b in re.split(r"\n\s*\n", open(a.cues, encoding="utf-8").read()) if b.strip()]
    for b in blocks:
        for line in b.splitlines():
            if len(line) > a.max_line:
                print(f"! строка длиннее {a.max_line}: {line}", file=sys.stderr)
        if len(b.splitlines()) > 2:
            print(f"! больше двух строк: {b!r}", file=sys.stderr)

    sil, total = detect_silences(a.voice, a.noise, a.min_pause)
    segs = speech_segments(sil, total)
    speech_total = sum(e - s for s, e in segs)
    # паузы между речью (без ведущей и хвостовой тишины)
    pauses = [(segs[i][1], segs[i + 1][0]) for i in range(len(segs) - 1)]

    syl = [syllables(b) for b in blocks]
    S = sum(syl)
    cum, bounds = 0, []
    for k in range(len(blocks) - 1):
        cum += syl[k]
        exp = speech_to_real(speech_total * cum / S, segs)
        punct = bool(re.search(r"[.,!?;:…—–)»\"]$", blocks[k].strip()))
        bounds.append((exp, punct))

    # DP: границы (по порядку) -> паузы (по порядку) или «без паузы»
    nb, npz = len(bounds), len(pauses)
    INF = float("inf")
    NOPAUSE_PUNCT, NOPAUSE_PLAIN, PAUSE_PLAIN = 2.0, 0.15, 0.6
    dp = [[INF] * (npz + 1) for _ in range(nb + 1)]
    bk = [[None] * (npz + 1) for _ in range(nb + 1)]
    for j in range(npz + 1):
        dp[0][j] = 0.0
    for i in range(1, nb + 1):
        exp, punct = bounds[i - 1]
        for j in range(npz + 1):
            # вариант 1: граница без паузы
            c = dp[i - 1][j] + (NOPAUSE_PUNCT if punct else NOPAUSE_PLAIN)
            if c < dp[i][j]:
                dp[i][j], bk[i][j] = c, (i - 1, j, None)
            # вариант 2: граница на паузе j-1 (паузы не переиспользуются)
            if j >= 1:
                for jj in range(j):
                    if dp[i - 1][jj] == INF:
                        continue
                    ps, pe = pauses[j - 1]
                    c = dp[i - 1][jj] + abs(exp - ps) + (0 if punct else PAUSE_PLAIN) + 0.05 * (pe - ps < 0.3)
                    if c < dp[i][j]:
                        dp[i][j], bk[i][j] = c, (i - 1, jj, j - 1)
    j = min(range(npz + 1), key=lambda x: dp[nb][x])
    assign, i = [None] * nb, nb
    while i > 0:
        pi, pj, p = bk[i][j]
        assign[i - 1] = p
        i, j = pi, pj

    frame = 1.0 / a.fps
    starts, speech_ends = [segs[0][0]], []
    for k, (exp, _) in enumerate(bounds):
        p = assign[k]
        if p is None:
            speech_ends.append(exp)
            starts.append(exp)
        else:
            speech_ends.append(pauses[p][0])
            starts.append(pauses[p][1])
    speech_ends.append(segs[-1][1])

    cues = []
    for k, b in enumerate(blocks):
        st, en = starts[k], speech_ends[k] + a.hold
        if k + 1 < len(blocks):
            nxt = starts[k + 1]
            if nxt - speech_ends[k] < a.gap_merge or en > nxt - 2 * frame:
                en = nxt - 2 * frame
        if a.end is not None:
            en = min(en, a.end)
        en = max(en, st + 0.5)
        cues.append((st, en, b))

    with open(a.out + ".srt", "w", encoding="utf-8") as f:
        for n, (st, en, b) in enumerate(cues, 1):
            f.write(f"{n}\n{fmt(st, ',')} --> {fmt(en, ',')}\n{b}\n\n")
    with open(a.out + ".vtt", "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for st, en, b in cues:
            f.write(f"{fmt(st, '.')} --> {fmt(en, '.')}\n{b}\n\n")
    matched = sum(x is not None for x in assign)
    print(f"титров: {len(cues)}, пауз: {len(pauses)}, границ на паузах: {matched}/{nb}")


if __name__ == "__main__":
    main()
