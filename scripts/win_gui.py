# -*- coding: utf-8 -*-
"""Small Win32 GUI driver proven during the Proteus 8.8 lab.

WARNING: uses real system mouse/keyboard (SendInput), not a sandboxed input.
Only run while you own/are permitted to operate the desktop; prefer less
disruptive tool support first. Coordinates are screen pixels in the current
DPI-aware desktop. Take a fresh screenshot before coordinate actions.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import tempfile
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()
PDS = os.environ.get(
    "PROTEUS_PDS_EXE",
    r"C:\Program Files (x86)\Labcenter Electronics\Proteus 8 Professional\BIN\PDS.EXE",
)
SHOTS = os.environ.get("DSH_SHOT_DIR", os.path.join(tempfile.gettempdir(), "proteus_skill_shots"))
os.makedirs(SHOTS, exist_ok=True)
SELF_MARK = "deepseekruntime"       # do not select the harness desktop window
SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9
VK = {"enter": 0x0D, "esc": 0x1B, "tab": 0x09, "ctrl": 0x11, "shift": 0x10,
      "alt": 0x12, "del": 0x2E, "back": 0x08, "f1": 0x70, "f2": 0x71,
      "f5": 0x74, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A,
      "f12": 0x7B, "home": 0x24, "end": 0x23, "left": 0x25, "up": 0x26,
      "right": 0x27, "down": 0x28, "pagedown": 0x22, "pageup": 0x21,
      "space": 0x20}


def windows(visible_only=True):
    res = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, lparam):
        if visible_only and not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        r = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        res.append({"hwnd": int(hwnd), "pid": pid.value, "title": buf.value,
                    "class": cls.value, "rect": [r.left, r.top, r.right, r.bottom]})
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return res


def find(sub, visible_only=True):
    for w in windows(visible_only):
        t = w["title"].lower()
        if SELF_MARK in t or "chrome_widgetwin" in w["class"].lower():
            continue
        if sub.lower() in t:
            return w
    return None


def rect_of(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return [r.left, r.top, r.right, r.bottom]


def focus(hwnd, maximize_it=False, settle=None):
    user32.ShowWindow(hwnd, SW_MAXIMIZE if maximize_it else SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    if settle is None:
        settle = 0.6 if maximize_it else 0.4
    time.sleep(settle)
    return rect_of(hwnd)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _UNION)]


def _screen():
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def _mouse(flags, x, y):
    w, h = _screen()
    mi = MOUSEINPUT(int(x * 65535 / (w - 1)), int(y * 65535 / (h - 1)), 0, flags, 0, None)
    inp = INPUT(0, _UNION(mi=mi))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


def move(x, y, pause=0.15):
    _mouse(0x8000 | 0x0001, x, y)
    time.sleep(pause)


_LAST = [0, 0]


def click(x, y, pause=0.5, double=False, right=False, move_pause=0.15,
          press_pause=0.06, repeat_pause=0.07, clear_pause=0.04):
    # Clear any potentially stuck button state at the previous point first.
    up_flag = 0x0010 if right else 0x0004
    _mouse(0x8000 | up_flag, _LAST[0], _LAST[1])
    time.sleep(clear_pause)
    _LAST[0], _LAST[1] = x, y
    move(x, y, move_pause)
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    for i in range(2 if double else 1):
        _mouse(0x8000 | down, x, y)
        time.sleep(press_pause)
        _mouse(0x8000 | up, x, y)
        if i == 0 and double:
            time.sleep(repeat_pause)
    time.sleep(pause)


def drag(x1, y1, x2, y2, pause=0.5):
    move(x1, y1)
    _mouse(0x8000 | 0x0002, x1, y1)
    time.sleep(0.15)
    steps = max(4, int(abs(x2 - x1) / 12) + int(abs(y2 - y1) / 12))
    for i in range(1, steps + 1):
        _mouse(0x8000 | 0x0001, int(x1 + (x2 - x1) * i / steps),
               int(y1 + (y2 - y1) * i / steps))
        time.sleep(0.03)
    _mouse(0x8000 | 0x0004, x2, y2)
    time.sleep(pause)


def _key(flags, vk=0, scan=0):
    ki = KEYBDINPUT(vk, scan, flags, 0, None)
    inp = INPUT(1, _UNION(ki=ki))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


def _vk(name):
    return VK.get(name.lower(), ord(name.upper()) if len(name) == 1 else None)


def key(name, pause=0.4, press_pause=0.05):
    vk = _vk(name)
    if vk is None:
        raise ValueError("unknown key: " + name)
    _key(0, vk)
    time.sleep(press_pause)
    _key(2, vk)
    time.sleep(pause)


def combo(*names, pause=0.5, key_pause=0.05):
    vks = [_vk(n) for n in names]
    if any(v is None for v in vks):
        raise ValueError("unknown key in combo: " + repr(names))
    for vk in vks:
        _key(0, vk)
        time.sleep(key_pause)
    for vk in reversed(vks):
        _key(2, vk)
        time.sleep(key_pause)
    time.sleep(pause)


def type_text(s, pause=0.3):
    for ch in s:
        code = ord(ch)
        _key(0x0004, 0, code)
        time.sleep(0.02)
        _key(0x0004 | 0x0002, 0, code)
        time.sleep(0.02)
    time.sleep(pause)


def shot(name, bbox=None):
    from PIL import ImageGrab
    p = name if os.path.isabs(name) else os.path.join(SHOTS, name)
    w, h = _screen()
    img = ImageGrab.grab(bbox=bbox or (0, 0, w, h))
    img.save(p)
    return {"path": p, "size": [img.width, img.height]}


def launch(args=None, wait=40):
    already = find("Proteus 8")
    if already:
        return {"status": "already-running", "window": already}
    proc = subprocess.Popen([PDS] + (args or []), cwd=os.path.dirname(PDS))
    # Return the PID immediately: title-only discovery can bind to a pre-existing
    # Proteus window, and waiting for a later screenshot is slower than polling HWND.
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(0.5)
        w = find("Proteus 8")
        if w and w["pid"] == proc.pid:
            return {"status": "launched", "pid": proc.pid, "window": w,
                    "seconds": round(time.time() - t0, 1)}
    return {"status": "timeout", "pid": proc.pid, "windows": windows()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("wins")
    sub.add_parser("launch")
    ps = sub.add_parser("shot"); ps.add_argument("name"); ps.add_argument("--bbox")
    pc = sub.add_parser("click"); pc.add_argument("x", type=int); pc.add_argument("y", type=int); pc.add_argument("--double", action="store_true"); pc.add_argument("--right", action="store_true")
    pm = sub.add_parser("move"); pm.add_argument("x", type=int); pm.add_argument("y", type=int)
    pd = sub.add_parser("drag"); pd.add_argument("x1", type=int); pd.add_argument("y1", type=int); pd.add_argument("x2", type=int); pd.add_argument("y2", type=int)
    pk = sub.add_parser("key"); pk.add_argument("key")
    pco = sub.add_parser("combo"); pco.add_argument("keys", nargs="+")
    pt = sub.add_parser("type"); pt.add_argument("text")
    pf = sub.add_parser("focus"); pf.add_argument("title"); pf.add_argument("--max", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "wins":
        return windows()
    if args.cmd == "launch":
        return launch()
    if args.cmd == "shot":
        box = tuple(int(v) for v in args.bbox.split(",")) if args.bbox else None
        return shot(args.name, box)
    if args.cmd == "click":
        click(args.x, args.y, double=args.double, right=args.right); return "ok"
    if args.cmd == "move":
        move(args.x, args.y); return "ok"
    if args.cmd == "drag":
        drag(args.x1, args.y1, args.x2, args.y2); return "ok"
    if args.cmd == "key":
        key(args.key); return "ok"
    if args.cmd == "combo":
        combo(*args.keys); return "ok"
    if args.cmd == "type":
        type_text(args.text); return "ok"
    if args.cmd == "focus":
        w = find(args.title)
        if not w:
            raise SystemExit("visible window not found: " + args.title)
        return {"window": w, "rect_after": focus(w["hwnd"], args.max)}


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, default=str))
