"""净室验证：清空 Python 相关环境变量 + 换目录启动，确认 exe 零依赖可跑"""
import ctypes, os, shutil, subprocess, sys, tempfile, time
from ctypes import wintypes

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist", "PLAYSONGS.exe")
BOX = os.path.join(tempfile.gettempdir(), "ps_cleanroom")
os.makedirs(BOX, exist_ok=True)
for f in os.listdir(BOX):
    try:
        os.remove(os.path.join(BOX, f))
    except OSError:
        pass
EXE = os.path.join(BOX, "PLAYSONGS.exe")
shutil.copy2(SRC, EXE)
print("copied ->", EXE, os.path.getsize(EXE), "bytes")

env = {
    "SystemRoot": r"C:\Windows",
    "windir": r"C:\Windows",
    "TEMP": BOX,
    "TMP": BOX,
    "PATH": r"C:\Windows\system32;C:\Windows",
    "USERPROFILE": os.environ.get("USERPROFILE", r"C:\Users\MECHREVO"),
    "APPDATA": os.environ.get("APPDATA", ""),
    "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", ""),
}
for k in ("PYTHONPATH", "PYTHONHOME", "PYTHONIOENCODING", "VIRTUAL_ENV"):
    env.pop(k, None)

p = subprocess.Popen([EXE], env=env, cwd=BOX,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
time.sleep(9)

alive = p.poll() is None
u32 = ctypes.windll.user32
hwnd = u32.FindWindowW(None, "PLAYSONGS")
print("alive:", alive, "| hwnd:", hwnd)

if hwnd:
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    print("window rect:", r.left, r.top, r.right - r.left, "x", r.bottom - r.top)
    buf = ctypes.create_unicode_buffer(256)
    u32.GetWindowTextW(hwnd, buf, 256)
    print("title:", buf.value)

if alive:
    p.terminate()
    time.sleep(1.5)
    try:
        p.kill()
    except Exception:
        pass

out, err = p.communicate(timeout=10)
print("exit:", p.returncode)
print("stdout:", (out or b"")[:400].decode("utf-8", "replace"))
print("stderr:", (err or b"")[:600].decode("utf-8", "replace"))

ok = hwnd != 0
print("RESULT:", "PASS 零依赖启动成功" if ok else "FAIL 窗口没起来")
sys.exit(0 if ok else 1)
