#!/usr/bin/env python3
"""Сведение голоса и музыки для ролика.

Цепочка:
  голос  -> highpass 70 Гц -> компрессор -> loudnorm (I=-17) -> aresample 48k -> задержка
  музыка -> обрезка/старт -> громкость под голосом (и отдельно на пэкшоте) -> sidechain-дакинг от голоса
  сумма  -> статическое усиление до целевого LUFS (второй проход по замеру) -> лимитер

Статическое усиление вместо loudnorm на сумме: динамический loudnorm «поднимает» затухающие хвосты
и паузы, финальный удар и хвост музыки звучат неестественно.

Пример:
  python3 mix.py --voice vo.wav --music track.mp3 --music-start 12.08 \
      --duration 165 --packshot 159.7 --target -16 --out mix.wav
"""
import argparse, json, re, subprocess, sys, tempfile, os


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        sys.stderr.write(p.stderr[-3000:])
        sys.exit(p.returncode)
    return p.stderr


def measure(path):
    err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af",
               "loudnorm=print_format=json", "-f", "null", "-"])
    j = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", err, re.S).group(0))
    return float(j["input_i"]), float(j["input_tp"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voice", required=True, help="голосовая дорожка целиком (wav/mp3)")
    ap.add_argument("--music", help="музыка (уже перемонтированная по тактам или исходный трек)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice-delay", type=float, default=0.0, help="сдвиг голоса от начала ролика, с")
    ap.add_argument("--music-start", type=float, default=0.0, help="с какой секунды трека начинать")
    ap.add_argument("--music-gain", type=float, default=0.24, help="громкость музыки под голосом (0.24 ≈ −12 дБ)")
    ap.add_argument("--packshot", type=float, help="время начала пэкшота, с (музыка громче)")
    ap.add_argument("--packshot-gain", type=float, default=0.45)
    ap.add_argument("--duration", type=float, help="длительность ролика, с")
    ap.add_argument("--fade-out", type=float, default=0.4, help="затухание в конце, с")
    ap.add_argument("--duck-ratio", type=float, default=4.0)
    ap.add_argument("--duck-release", type=float, default=600, help="мс")
    ap.add_argument("--target", type=float, default=-16.0, help="целевая интегральная громкость, LUFS")
    ap.add_argument("--tp", type=float, default=-1.5, help="потолок лимитера, dBTP")
    a = ap.parse_args()

    delay_ms = int(round(a.voice_delay * 1000))
    voice = (f"[0:a]aresample=48000,aformat=channel_layouts=stereo,highpass=f=70,"
             f"acompressor=threshold=-20dB:ratio=3:attack=5:release=150,"
             f"loudnorm=I=-17:TP=-2:LRA=7,aresample=48000,adelay={delay_ms}|{delay_ms}")
    inputs = ["-i", a.voice]
    if a.music:
        inputs += ["-ss", str(a.music_start), "-i", a.music]
        if a.packshot is not None:
            vol = f"volume='if(gte(t,{a.packshot}),{a.packshot_gain},{a.music_gain})':eval=frame"
        else:
            vol = f"volume={a.music_gain}"
        graph = (voice + ",asplit=2[v][sc];"
                 f"[1:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,{vol}[m];"
                 f"[m][sc]sidechaincompress=threshold=0.03:ratio={a.duck_ratio}:attack=20:release={a.duck_release}[md];"
                 "[v][md]amix=inputs=2:normalize=0:duration=longest[mix]")
    else:
        graph = voice + "[mix]"
    tail = []
    if a.duration:
        st = max(0.0, a.duration - a.fade_out)
        graph += f";[mix]atrim=0:{a.duration},afade=t=out:st={st}:d={a.fade_out}[mix2]"
        out_label = "[mix2]"
    else:
        out_label = "[mix]"

    with tempfile.TemporaryDirectory() as td:
        pre = os.path.join(td, "pre.wav")
        run(["ffmpeg", "-y", "-hide_banner", *inputs, "-filter_complex", graph, "-map", out_label,
             "-c:a", "pcm_s24le", "-ar", "48000", pre])
        i, tp = measure(pre)
        gain = a.target - i
        lim = 10 ** (a.tp / 20)
        run(["ffmpeg", "-y", "-hide_banner", "-i", pre, "-af",
             f"volume={gain:.2f}dB,alimiter=limit={lim:.4f}:level=disabled,aresample=48000",
             "-c:a", "pcm_s24le", a.out])
    fi, ftp = measure(a.out)
    print(json.dumps({"pre_lufs": i, "gain_db": round(gain, 2), "out_lufs": fi, "out_tp": ftp}, ensure_ascii=False))


if __name__ == "__main__":
    main()
