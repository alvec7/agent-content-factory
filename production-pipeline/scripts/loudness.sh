#!/usr/bin/env bash
# Отчёт по готовому файлу: кодеки, размер кадра, fps, цветовая разметка, громкость и true peak.
# Пример: bash loudness.sh film.mp4
set -euo pipefail
f="$1"
echo "== потоки"
ffprobe -v error -show_entries stream=index,codec_type,codec_name,profile,width,height,r_frame_rate,pix_fmt,color_space,color_primaries,color_transfer,sample_rate,channels,bit_rate:stream_disposition=default:stream_tags=language \
  -of compact "$f"
echo "== длительность"
ffprobe -v error -show_entries format=duration,size,bit_rate -of compact "$f"
if ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 "$f" | grep -q .; then
  echo "== громкость (EBU R128)"
  ffmpeg -hide_banner -nostats -i "$f" -map 0:a:0 -af ebur128=peak=true -f null - 2>&1 \
    | sed -n '/Summary:/,$p' | grep -E "I:|LRA:|Peak:" || true
fi
