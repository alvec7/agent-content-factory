#!/usr/bin/env python3
"""Выключает «по умолчанию» дорожки субтитров в MP4/MOV (правка на месте).

ffmpeg при муксе всегда помечает первую дорожку субтитров включённой (флаг enabled в tkhd),
даже с -disposition:s 0 — и плееры показывают субтитры сразу. Скрипт снимает флаг enabled
(бит 0x1 в flags атома tkhd) у дорожек с обработчиком text / sbtl / subt / clcp.
Видео и звук не трогает, файл не перепаковывает.

Пример:
  ffmpeg -i film.mp4 -i film.ru.srt -map 0 -map 1 -c copy -c:s mov_text \
         -metadata:s:s:0 language=rus film_subs.mp4
  python3 subs_off.py film_subs.mp4
"""
import struct, sys

CONTAINERS = {b"moov", b"trak", b"mdia", b"edts", b"minf", b"stbl", b"udta"}
SUB_HANDLERS = {b"text", b"sbtl", b"subt", b"clcp"}


def boxes(buf, start, end):
    i = start
    while i + 8 <= end:
        size, typ = struct.unpack(">I4s", buf[i:i + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", buf[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - i
        yield typ, i, hdr, size
        i += size


def find(buf, start, end, typ):
    for t, off, hdr, size in boxes(buf, start, end):
        if t == typ:
            return off, hdr, size
    return None


def main(path):
    with open(path, "r+b") as f:
        data = bytearray(f.read())
        moov = find(data, 0, len(data), b"moov")
        if not moov:
            sys.exit("нет атома moov")
        mo, mh, ms = moov
        changed = 0
        for t, off, hdr, size in boxes(data, mo + mh, mo + ms):
            if t != b"trak":
                continue
            tk = find(data, off + hdr, off + size, b"tkhd")
            md = find(data, off + hdr, off + size, b"mdia")
            if not tk or not md:
                continue
            hd = find(data, md[0] + md[1], md[0] + md[2], b"hdlr")
            handler = bytes(data[hd[0] + hd[1] + 8: hd[0] + hd[1] + 12]) if hd else b""
            if handler not in SUB_HANDLERS:
                continue
            flags_pos = tk[0] + tk[1] + 1  # version(1) + flags(3)
            flags = int.from_bytes(data[flags_pos:flags_pos + 3], "big")
            if flags & 1:
                new = flags & ~1
                data[flags_pos:flags_pos + 3] = new.to_bytes(3, "big")
                f.seek(flags_pos)
                f.write(data[flags_pos:flags_pos + 3])
                changed += 1
            print(f"дорожка {handler.decode()}: flags {flags:#x} -> {flags & ~1:#x}")
        print(f"выключено дорожек: {changed}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) == 2 else 1)
    main(sys.argv[1])
