"""Hidden runner for the daily fetch, used by Windows Task Scheduler.

Run it with pythonw.exe (no window). It:
- skips the run if today's run already finished (the task also starts at logon, to catch up
  on a run that was missed or interrupted),
- keeps the PC awake while it runs (a PC woken by the task would otherwise go back to sleep
  after about 2 minutes),
- runs daily_fetch.bat without a window and retries it if a step fails (the fetch scripts
  skip calls made recently, so a retry only redoes what's missing),
- writes its own lines to fetch.log, and the date of the last finished run to daily_done.txt.

By hand: python daily_task.py          (runs unless today's run is done)
         python daily_task.py --force  (runs anyway)
"""
import argparse
import ctypes
import datetime
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG = HERE / "fetch.log"
DONE_FILE = HERE / "daily_done.txt"
ATTEMPTS = 3
WAIT_MINUTES = 15

# SetThreadExecutionState flags: keep the system awake until we reset it
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def log(message):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"[daily_task {stamp}] {message}\n")


def done_today(done_file, today):
    """True if done_file says the run for `today` (a date) already finished."""
    try:
        return done_file.read_text(encoding="utf-8").strip() == today.isoformat()
    except FileNotFoundError:
        return False


def run_with_retries(run_once, attempts=ATTEMPTS, wait_seconds=WAIT_MINUTES * 60,
                     sleep=time.sleep, report=log):
    """Call run_once() until it returns exit code 0, at most `attempts` times.
    Returns the last exit code."""
    code = None
    for attempt in range(1, attempts + 1):
        code = run_once()
        if code == 0:
            return 0
        if attempt < attempts:
            report(f"attempt {attempt} failed (exit code {code}), retrying in "
                   f"{wait_seconds // 60} min")
            sleep(wait_seconds)
    report(f"giving up after {attempts} attempts (exit code {code})")
    return code


def run_batch():
    """Run daily_fetch.bat with no window; return its exit code."""
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    result = subprocess.run(["cmd", "/c", str(HERE / "daily_fetch.bat")], cwd=HERE,
                            creationflags=no_window)
    return result.returncode


def keep_awake(on):
    if sys.platform != "win32":
        return
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(flags)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="run even if today's run is done")
    args = parser.parse_args()

    today = datetime.date.today()
    if not args.force and done_today(DONE_FILE, today):
        return 0  # nothing to do; stay quiet so logon starts don't fill the log

    log("starting")
    keep_awake(True)
    try:
        code = run_with_retries(run_batch)
    finally:
        keep_awake(False)
    if code == 0:
        DONE_FILE.write_text(today.isoformat(), encoding="utf-8")
        log("finished OK")
    return code


if __name__ == "__main__":
    sys.exit(main())
