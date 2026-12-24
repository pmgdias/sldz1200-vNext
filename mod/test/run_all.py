"""Runs every test of the modified firmware, as many at a time as the PC has processors (two to three minutes with 28), and prints one line per part.

    python run_all.py        after python ../build.py; needs the packages unicorn and numpy, and ffmpeg in the search path
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import test_both
import test_card
import test_controller
import test_events
import test_files
import test_play

JOBS = [("test_stress.py", str(seed)) for seed in range(1, 5)] + [("test_both.py", p) for p in test_both.PARTS] + [("test_disc.py", "")] + [("test_play.py", p) for p in test_play.PARTS]       # long ones first
JOBS += [("test_controller.py", p) for p in test_controller.PARTS] + [("test_files.py", p) for p in test_files.PARTS] + [("test_damage.py", first) for first in ("0", "100", "200", "300")]
JOBS += [("test_events.py", p) for p in test_events.PARTS] + [("test_card.py", p) for p in test_card.PARTS]


def run(job):
    start = time.time()
    p = subprocess.run([sys.executable, *filter(None, job)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(f"{'FAIL' if p.returncode else 'ok  '} {' '.join(job)}  ({time.time() - start:.0f} s)", flush=True)
    return p


def main():
    start = time.time()
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        results = list(pool.map(run, JOBS))
    failed = [(job, p.stdout) for job, p in zip(JOBS, results) if p.returncode]
    for job, text in failed:
        print(f"\n--- {' '.join(job)}\n{text}")
    print(f"{len(JOBS) - len(failed)} of {len(JOBS)} passed, {time.time() - start:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
