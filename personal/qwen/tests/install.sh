#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
HOME="$(mktemp -d)"
export HOME
trap 'rm -rf -- "$HOME"' EXIT
mkdir -p "$HOME/.config/voxtype"
cfg="$HOME/.config/voxtype/config.toml"
echo '# previous' > "$cfg"
python3 setup.py install --files-only
test -x "$HOME/.local/share/voxtype/controls/paste"
test -s "$HOME/.local/share/voxtype/controls/start.wav"
python3 - "$cfg" <<'PY'
import sys, tomllib
with open(sys.argv[1], 'rb') as f:
    c = tomllib.load(f)
assert c['whisper']['remote_endpoint']=='http://127.0.0.1:18763'
assert not c['hotkey']['enabled'] and c['vad']['backend']=='whisper'
terms = c['text']['replacements']
for spelling, expected in {
    'Git Hub': 'GitHub', 'VoxTyp': 'Voxtype', 'Vox Type': 'Voxtype',
    'Qwen 3': 'Qwen3', 'Json': 'JSON', '句号': '。',
}.items():
    assert terms[spelling] == expected, spelling
assert not c.get('vocabulary', {}).get('terms')
assert not c['text'].get('lard_disfluency', False)
assert '@HOME@' not in str(c)
PY
cp "$cfg" "$HOME/saved"
echo '# edited' >> "$cfg"
if python3 setup.py restore; then exit 1; fi
if cmp -s "$cfg" "$HOME/saved"; then exit 1; fi
cp "$HOME/saved" "$cfg"
python3 setup.py restore
grep -qx '# previous' "$cfg"
test ! -e "$HOME/.local/share/voxtype/controls/paste"
python3 setup.py install --files-only
python3 setup.py uninstall
test ! -e "$HOME/.config/systemd/user/qwen-voxtype.service"
echo PASS
