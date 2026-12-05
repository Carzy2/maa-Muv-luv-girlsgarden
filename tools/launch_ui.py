"""启动本地组装好的通用 UI (install/MFAAvalonia.exe) 并报告进程状态。

改完 assets/ 或 agent/ 之后要先重新打包再启动:
    cd tools && python install.py v0.1.0 win x86_64
    python ../tools/launch_ui.py
"""
import subprocess
import sys
import time

EXE = r"D:\11123\maa\maa-Muv-luv-girlsgarden\install\MFAAvalonia.exe"
CWD = r"D:\11123\maa\maa-Muv-luv-girlsgarden\install"


def tasklist(image: str) -> list[str]:
    raw = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {image}"],
                         capture_output=True).stdout.decode("gbk", errors="replace")
    return [l.strip() for l in raw.splitlines() if image.split(".")[0] in l]


if tasklist("MFAAvalonia.exe"):
    print("MFAAvalonia 已经在运行, 不再重复启动")
else:
    print("已启动, pid =", subprocess.Popen([EXE], cwd=CWD).pid)

time.sleep(10)
for name in ("MFAAvalonia.exe", "python.exe"):
    rows = tasklist(name)
    print(f"\n{name}: {len(rows)} 个")
    for r in rows[:5]:
        print("   ", r)

sys.exit(0)
