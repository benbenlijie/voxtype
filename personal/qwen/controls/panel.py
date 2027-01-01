import ctypes as C
import os
import socket
import struct
import subprocess
import time
from collections import deque
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

base = Path(__file__).resolve().parent
run = Path(os.environ["XDG_RUNTIME_DIR"]) / "voxtype"
vox = Path.home() / ".local/bin/voxtype"
now = time.monotonic
x = C.CDLL("libX11.so.6")
x.XOpenDisplay.restype = C.c_void_p
d = C.c_void_p(x.XOpenDisplay(None))
if not d:
    raise RuntimeError("No X11 display")
x.XDefaultRootWindow.restype = C.c_ulong
root = C.c_ulong(x.XDefaultRootWindow(d))
f8, esc = [x.XKeysymToKeycode(d, k) for k in (0xFFC5, 0xFF1B)]


class Event(C.Structure):
    _fields_ = [
        ("kind", C.c_int),
        ("serial", C.c_ulong),
        ("sent", C.c_int),
        ("display", C.c_void_p),
        ("window", C.c_ulong),
        ("root", C.c_ulong),
        ("sub", C.c_ulong),
        ("time", C.c_ulong),
        ("coords", C.c_int * 4),
        ("state", C.c_uint),
        ("code", C.c_uint),
        ("pad", C.c_long * 24),
    ]


@C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)
def error(display, event):
    print("X11 grab conflict", flush=True)
    return 0


x.XSetErrorHandler(error)
x.XkbSetDetectableAutoRepeat(d, 1, None)


def key(code, enable):
    for mod in (0, 2, 16, 18):
        if enable:
            x.XGrabKey(d, code, mod, root, 0, 1, 1)
        else:
            x.XUngrabKey(d, code, mod, root)
    x.XSync(d, 0)


key(f8, True)
x.XGrabButton(d, 9, 32768, root, 0, 12, 1, 1, 0, 0)
x.XSync(d, 0)
win = Gtk.Window(type=Gtk.WindowType.POPUP)
win.set_title("Voxtype • Dictation")
win.set_resizable(False)
win.set_default_size(288, 50)
win.set_accept_focus(False)
win.set_focus_on_map(False)
win.set_keep_above(True)
screen = win.get_screen()
if screen.get_rgba_visual():
    win.set_visual(screen.get_rgba_visual())
css = Gtk.CssProvider()
css.load_from_data(
    b"window {background-color: rgba(20,24,34,0.94);border-radius:24px;border:1px solid rgba(255,255,255,.18);} label {color:#f3f6ff;font: 15px Sans;}"
)
Gtk.StyleContext.add_provider_for_screen(screen, css, 600)
label = Gtk.Label()
label.set_size_request(288, 50)
win.add(label)
win.realize()
win.get_window().set_pass_through(True)


def show(markup):
    label.set_markup(markup)
    if not win.get_visible():
        display = Gdk.Display.get_default()
        _, px, py = display.get_default_seat().get_pointer().get_position()
        a = display.get_monitor_at_point(px, py).get_workarea()
        win.move(a.x + a.width // 2 - 145, a.y + a.height - 112)
        win.show_all()


def sound(name):
    subprocess.Popen(["/usr/bin/paplay", base / (name + ".wav")])


state = "idle"
held = cancel = False
pressed = set()
start = hide = deadline = retry = 0
sock = None
buf = b""
bars = deque([0] * 19, maxlen=19)


def level():
    global sock, buf, retry
    peak = -90
    if not sock and now() >= retry:
        try:
            sock = socket.socket(socket.AF_UNIX)
            sock.setblocking(False)
            sock.connect(str(run / "audio.sock"))
        except OSError:
            sock = None
            retry = now() + 1
    if sock:
        try:
            data = sock.recv(65536)
            if not data:
                raise ConnectionError()
            buf += data
            while len(buf) >= 16:
                peak = max(peak, struct.unpack_from("Ifff", buf)[3])
                buf = buf[16:]
        except BlockingIOError:
            pass
        except OSError:
            sock.close()
            sock = None
            buf = b""
    return min(7, max(0, int((peak + 59) / 6)))


def cmd(action):
    global deadline
    print("record", action, flush=True)
    try:
        subprocess.run(
            [vox, "record", action], check=True, timeout=1, stdout=subprocess.DEVNULL
        )
        deadline = now() + 1.5
    except subprocess.SubprocessError:
        sound("error")
        show("无法控制录音")
        deadline = now() + 1


def tick():
    global state, held, cancel, start, hide, deadline
    try:
        current = (run / "state").read_text().strip() or state
    except OSError:
        current = "idle"
    t = now()
    if current != state:
        old, state = state, current
        deadline = 0
        key(esc, state != "idle")
        if state == "idle":
            pressed.discard(esc)
        if state == "recording":
            cancel = False
            start = t
            bars.clear()
            bars.extend([0] * 19)
            sound("start")
        else:
            held = False
            if old == "recording":
                sound("stop")
            if state == "idle":
                hide = t + 1
                if cancel:
                    show("已取消")
                elif (run / "paste-ok").exists() and (
                    run / "paste-ok"
                ).stat().st_mtime >= started_wall[0]:
                    show('<span foreground="#65ebbc">✓</span>   已完成')
                else:
                    show("未检测到语音或未输出")
                    sound("error")
                cancel = False
    if state == "recording":
        started_wall[0] = time.time() - (t - start)
        bars.append(level())
        wave = "".join("▁▂▃▄▅▆▇█"[n] for n in bars)
        s = int(t - start)
        show(
            f'<span foreground="#ff6475">●</span>   <span font="Monospace 11" foreground="#8ce4da">{wave}</span>   <span font="Monospace 12">{s // 60:02}:{s % 60:02}</span>'
        )
    elif state == "transcribing":
        show(
            '<span foreground="#8ce4da">'
            + "◐◓◑◒"[int(t * 6) % 4]
            + "</span>   正在识别语音…"
        )
    elif t > hide and t > deadline:
        win.hide()
    if deadline and t > deadline:
        deadline = 0
        if state == "idle" and held:
            held = False
            sound("error")
            show("录音未启动")
            hide = t + 1.2
    e = Event()
    while x.XPending(d):
        x.XNextEvent(d, C.byref(e))
        if e.kind == 4 and e.code == 9 and state == "idle" and not held:
            held = True
            cmd("start")
        elif e.kind == 5 and e.code == 9 and held:
            held = False
            cmd("stop")
        elif e.kind == 3:
            pressed.discard(e.code)
        elif e.kind == 2 and e.code not in pressed:
            pressed.add(e.code)
            if e.code == f8 and not held and state in ("idle", "recording"):
                cmd("toggle")
            elif e.code == esc and state != "idle":
                cancel = True
                held = False
                cmd("cancel")
    return True


started_wall = [time.time()]
GLib.timeout_add(35, tick)
Gtk.main()
