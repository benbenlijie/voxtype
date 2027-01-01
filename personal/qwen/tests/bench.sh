#!/usr/bin/env bash
# 只统计请求耗时，不保存音频或转写文本。
set -euo pipefail
url=http://127.0.0.1:18763
test -f "${1:?需要 16 kHz PCM16 单声道 WAV}"
curl -fsS "$url/health"
printf '\n'
for i in 0 1 2 3 4 5; do
  curl --max-time 90 -fsS -o /dev/null -w "$i %{time_total}\n" -F "file=@$1" "$url/v1/audio/transcriptions"
done
curl -fsS "$url/health"
printf '\n'
