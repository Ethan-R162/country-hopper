"""
How long does a plan take on a slow server? (Windows only.)

Render's free plan gives the website about 0.1 of a CPU core; the $7 Starter plan 0.5.
This script runs plan_trips() for a few typical requests inside a Windows "job object"
that caps this process to one core at the given share (hard cap), and times each one.

    python slow_cpu_check.py              # 0.1 core (Render free) and 0.5 core (Starter)
    python slow_cpu_check.py --cores 0.5  # one setting only
    python slow_cpu_check.py --db site.db # the website's data file (default)

A cap can't be lifted inside a process, so each setting runs in a fresh child process.
Like the website, it uses SOLVER_WORKERS=1 (one solver thread) unless you set it.
"""

import argparse
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

REQUESTS = [  # (label, keyword arguments for plan_trips)
    ("round trips only, €1500", dict(budget=1500, countries_per_trip=1, max_nights=4)),
    ("up to 3 countries, €1500", dict(budget=1500)),
    ("up to 3 countries, €3000", dict(budget=3000)),
    ("weekends only, €1500", dict(budget=1500, depart_days={3, 4, 5}, return_days={6, 0})),
]


def cap_this_process(cores):
    """Limit this process to `cores` of one CPU core (e.g. 0.1), Windows job object, hard cap."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    job = k32.CreateJobObjectW(None, None)

    class CpuRate(ctypes.Structure):  # JOBOBJECT_CPU_RATE_CONTROL_INFORMATION
        _fields_ = [("ControlFlags", wintypes.DWORD), ("CpuRate", wintypes.DWORD)]

    # CpuRate is in 1/100 of a percent of ALL processors' time, so scale by the core count.
    rate = max(1, int(10000 * cores / os.cpu_count()))
    info = CpuRate(0x1 | 0x4, rate)  # ENABLE | HARD_CAP
    if not k32.SetInformationJobObject(job, 15, ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
    if not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
    # One core only, like a small container.
    k32.SetProcessAffinityMask(k32.GetCurrentProcess(), 1)


def run_child(cores, db, home_key="CPH"):
    cap_this_process(cores)
    import sqlite3
    from datetime import date
    from maximizer import MONTHS, SITE_PLAN_SECONDS, last_day_of, plan_trips
    from site_chart import curve_budgets
    from homes import get_home
    from visited import TYPICAL_VISITED
    home = get_home(home_key)
    visited = TYPICAL_VISITED if home_key == "CPH" else set(home.countries)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    print(f"--- {cores} core ({db}, {home.name})", flush=True)
    for label, kwargs in REQUESTS:
        t = time.perf_counter()
        r = plan_trips(conn, visited, start=date.today(), origins=home.airports, end=last_day_of(MONTHS[-1]),
                       time_limit=SITE_PLAN_SECONDS,  # the website's deadline
                       curve_budgets=curve_budgets(kwargs["budget"]), **kwargs)
        n = sum(len(trip["countries"]) for trip in r["plan"])
        print(f"{label:<28} {time.perf_counter() - t:5.1f}s  {n} countries, €{r['spent']:.0f}, "
              f"{'optimal' if r['optimal'] else 'best found'}, {r['candidates']} candidates",
              flush=True)


def main():
    p = argparse.ArgumentParser(description="Time plan_trips() on a capped CPU.")
    p.add_argument("--cores", type=float, nargs="*", default=[0.1, 0.5])
    p.add_argument("--db", default="site.db")
    p.add_argument("--home", default="CPH", help="home key from homes.py (default CPH)")
    p.add_argument("--child", type=float, help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.child is not None:
        run_child(args.child, args.db, args.home)
        return
    env = {**os.environ, "SOLVER_WORKERS": os.environ.get("SOLVER_WORKERS", "1")}  # as on the website
    for cores in args.cores:
        subprocess.run([sys.executable, __file__, "--child", str(cores), "--db", args.db,
                        "--home", args.home], check=False,
                       env=env)


if __name__ == "__main__":
    main()
