"""30-minute stability test. Reads the microphone the way Studio does, keeps
nothing, and prints one line per minute.

  .venv/Scripts/python.exe soak_test.py                 # Bluetooth microphone
  .venv/Scripts/python.exe soak_test.py --usb           # USB microphone
  .venv/Scripts/python.exe soak_test.py --meeting       # also into VB-CABLE
  .venv/Scripts/python.exe soak_test.py --minutes 5

Quit BabeaT Studio first: only one program can use the Bluetooth microphone.
Audio is dropped at once; the output holds only counters.
"""
import argparse
import logging
import sys
import threading
import time


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--minutes", type=float, default=30)
    p.add_argument("--usb", action="store_true")
    p.add_argument("--meeting", action="store_true")
    a = p.parse_args()
    logging.basicConfig(format="%(asctime)s %(message)s", level=logging.WARNING)
    logging.getLogger("studio.ble").setLevel(logging.INFO)
    from deps_win import WinDeps
    import wireless
    deps = WinDeps()
    source = wireless.SOURCE
    if a.usb:
        source = deps.default_source()
        if source == wireless.SOURCE or "EasyInput" not in source:
            sys.exit("没找到 EasyInput 的 USB 麦克风")
    options = dict(ns=1, agc=False, echo=False, delay=100, cable=deps.default_cable(), preroll=False)
    if a.meeting and not options["cable"]:
        sys.exit("没找到 VB-CABLE")
    stop, end = threading.Event(), time.monotonic() + a.minutes * 60
    threading.Timer(a.minutes * 60, stop.set).start()
    began = last = None
    seconds = longest = 0.0
    gaps, minute = 0, 0
    print(f"开始：{'USB' if a.usb else '蓝牙'}，{a.minutes:g} 分钟。Ctrl+C 提前结束。")
    ok = True
    try:
        for chunk in deps.capture(source, stop, options, lambda _v: None, meeting=a.meeting):
            now = time.monotonic()
            if began is None:
                print(f"{now - (end - a.minutes * 60):.1f} 秒后开始有声音")
                began = now
            elif now - last > 0.5:
                gaps += 1
                longest = max(longest, now - last)
            last = now
            seconds += len(chunk) / 16000
            if (now - began) // 60 > minute:
                minute = int((now - began) // 60)
                print(f"第 {minute} 分钟：收到 {seconds:.0f} 秒声音，停顿 {gaps} 次，最长 {longest:.1f} 秒", flush=True)
    except KeyboardInterrupt:
        stop.set()
    except Exception as exc:
        ok = False
        print("中断：", deps.message(exc, type(exc).__name__))
    finally:
        stop.set()
        deps.close()
    wall = (last - began) if began else 0
    lost = max(0.0, 1 - seconds / wall) * 100 if wall > 1 else 100
    print(f"结果：{'通过' if ok and lost < 1 else '没通过'}。运行 {wall / 60:.1f} 分钟，丢失 {lost:.2f}%，"
          f"停顿 {gaps} 次，最长 {longest:.1f} 秒")
    return 0 if ok and lost < 1 else 1


if __name__ == "__main__":
    sys.exit(main())
