#!/usr/bin/env bash
# 只在虚拟 X 服务器中注入按键，模拟 Voxtype，不启动麦克风。
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
export LD_LIBRARY_PATH="$HOME/.local/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
if test -x "$HOME/.local/bin/xdotool.real"; then ln -s "$HOME/.local/bin/xdotool.real" "$tmp/xdotool"; export PATH="$tmp:$PATH"; fi
export HOME="$tmp" XDG_RUNTIME_DIR="$tmp"
mkdir -p "$tmp/.local/bin" "$tmp/voxtype"
cat > "$tmp/.local/bin/voxtype" <<'MOCK'
#!/bin/sh
echo "$2" >> "$HOME/events"
case "$2" in
start) echo recording ;;
toggle) if grep -q recording "$HOME/voxtype/state"; then echo idle; else echo recording; fi ;;
*) echo idle ;;
esac > "$HOME/next"
mv "$HOME/next" "$HOME/voxtype/state"
MOCK
chmod +x "$tmp/.local/bin/voxtype"
echo idle > "$tmp/voxtype/state"
sed '/subprocess.Popen(.*paplay/c\    pass' controls/panel.py > "$tmp/panel.py"
xvfb-run -a bash -eu <<'INNER'
/usr/bin/python3 -B "$HOME/panel.py" &
pid=$!
trap 'kill "$pid"' EXIT
sleep 1
xdotool mousedown 9 sleep .25 mouseup 9 sleep .25 key F8 sleep .25 key F8 sleep .25 mousedown 9 sleep .25 key Escape sleep .25 mouseup 9 sleep .25
diff -u <(printf '%s\n' start stop toggle toggle start cancel) "$HOME/events"
INNER
