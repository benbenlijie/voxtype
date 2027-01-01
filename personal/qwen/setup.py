"""Install the optional X11 profile. Models and the venv are managed separately."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
home = Path.home()
data = home / ".local/share/voxtype"
profile = data / "qwen17"
controls = data / "controls"
units = home / ".config/systemd/user"
backup = data / "qwen-profile-backup"
cfg = home / ".config/voxtype/config.toml"
services = ["qwen-voxtype", "voxtype", "voxtype-controls"]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(*args):
    subprocess.run(args, check=True)


def ctl(*args):
    run("systemctl", "--user", *args)


def snapshot():
    return {
        s: [
            subprocess.run(
                ["systemctl", "--user", "--quiet", q, s], check=False
            ).returncode
            == 0
            for q in ("is-enabled", "is-active")
        ]
        for s in services
    }


def restore():
    manifest = json.loads((backup / "manifest.json").read_text())
    files = manifest["files"]
    for name, expected in files.items():
        p = home / name
        if p.is_symlink() or not p.is_file() or digest(p) != expected:
            sys.exit(f"本机文件已变化，保留备份，停止还原 {p}")
    status = manifest["services"]
    if status:
        ctl("disable", "--now", *services)
    for name in files:
        p = home / name
        src = backup / name
        if src.exists():
            shutil.copy2(src, p)
        else:
            p.unlink()
    if status:
        ctl("daemon-reload")
        for s, (enabled, active) in status.items():
            if enabled:
                ctl("enable", s)
            if active:
                ctl("start", s)
    shutil.rmtree(backup)


def install(offline):
    if backup.exists():
        sys.exit("已有备份，请先还原或检查备份目录")
    if not offline:
        if not (home / ".local/bin/voxtype").is_file():
            sys.exit("请先安装 voxtype")
        for p in (
            profile / "model/config.json",
            profile / "venv/bin/python",
            data / "models/ggml-silero-vad.bin",
        ):
            if not p.is_file():
                sys.exit(f"缺少 {p}")
        run(
            profile / "venv/bin/python",
            "-c",
            "import qwen_asr, bitsandbytes, triton, fastapi, uvicorn, multipart",
        )
        run(
            "/usr/bin/python3",
            "-c",
            "import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk",
        )
    sources = {profile / f.name: f for f in (here / "asr").glob("*.py")}
    sources.update({controls / n: here / "controls" / n for n in ("panel.py", "paste")})
    sources.update(
        {
            home / ".local/bin" / n: here.parent / "bin" / n
            for n in ("voxtype-t2s", "voxtype-paste-x11")
        }
    )
    sources.update({units / f.name: f for f in here.glob("*.service")})
    sources[units / "voxtype.service"] = here.parent / "systemd/voxtype.service.in"
    targets = [
        *sources,
        cfg,
        *(controls / (n + ".wav") for n in ("start", "stop", "error")),
    ]
    for p in targets:
        if p.is_symlink() or (p.exists() and not p.is_file()):
            sys.exit(f"跳过特殊路径，停止安装 {p}")
    status = {} if offline else snapshot()
    backup.mkdir(mode=0o700, parents=True)
    for p in targets:
        if p.exists():
            dst = backup / p.relative_to(home)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
        p.parent.mkdir(parents=True, exist_ok=True)
    try:
        for dst, src in sources.items():
            shutil.copy2(src, dst)
        cfg.write_text(
            (here / "config.toml.in").read_text().replace("@HOME@", str(home))
        )
        subprocess.run(
            [sys.executable, here / "controls/sounds.py"], cwd=controls, check=True
        )
    except Exception:
        for p in targets:
            src = backup / p.relative_to(home)
            if src.exists():
                shutil.copy2(src, p)
            else:
                p.unlink(missing_ok=True)
        shutil.rmtree(backup)
        raise
    files = {str(p.relative_to(home)): digest(p) for p in targets}
    (backup / "manifest.json").write_text(
        json.dumps({"files": files, "services": status})
    )
    if status:
        try:
            ctl("daemon-reload")
            ctl("enable", *services)
            ctl("restart", "qwen-voxtype")
            run(
                "curl",
                "-fsS",
                "--retry",
                "30",
                "--retry-connrefused",
                "--retry-delay",
                "1",
                "--max-time",
                "2",
                "http://127.0.0.1:18763/health",
            )
            ctl("restart", "voxtype", "voxtype-controls")
            ctl("is-active", *services)
        except Exception:
            restore()
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "restore", "uninstall"])
    parser.add_argument(
        "--files-only", action="store_true", help="仅安装文件，适用于隔离测试"
    )
    args = parser.parse_args()
    if args.action == "install":
        install(args.files_only)
    else:
        restore()
