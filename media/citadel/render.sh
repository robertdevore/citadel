#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
node film.mjs | ffmpeg -v error -y -f rawvideo -pixel_format rgba -video_size 1920x1080 -framerate 24 -i - \
 -i score.flac -map 0:v -map 1:a -af 'loudnorm=I=-16:LRA=9:TP=-1.6,aresample=48000,afade=t=out:st=26:d=1' \
 -vf 'scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p' \
 -colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:v libx264 -preset veryfast -crf 16 \
 -c:a aac -b:a 192k -movflags +faststart -metadata title="Citadel — Two records. Two readings." Citadel.mp4
ffmpeg -v error -xerror -i Citadel.mp4 -f null -
