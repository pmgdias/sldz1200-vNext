"""Runs every test of the modified firmware, as many at a time as the PC has processors (about four minutes with 28), and prints one line per part.

    python run_all.py [jobs]        after python ../build.py; needs the packages unicorn and numpy, and ffmpeg in the search path
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import test_beat
import test_both
import test_browse
import test_card
import test_controller
import test_events
import test_exfat
import test_files
import test_halo
import test_measure
import test_names
import test_output
import test_pitch
import test_pitchlock
import test_play
import test_points
import test_repair
import test_settings
import test_storage
import test_version
import test_wav
import test_whole

OUT = os.path.dirname(os.path.abspath(test_card.IMAGE))
STOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "firmware")

JOBS = [("test_beat.py", p) for p in test_beat.PARTS] + [("test_whole.py", p) for p in test_whole.PARTS] + [("test_stress.py", str(seed)) for seed in range(1, 5)] + [("test_both.py", p) for p in test_both.PARTS] + [("test_disc.py", "")] + [("test_play.py", p) for p in test_play.PARTS] + [("test_repair.py", p) for p in test_repair.PARTS]       # long ones first
JOBS += [("test_controller.py", p) for p in test_controller.PARTS] + [("test_files.py", p) for p in test_files.PARTS] + [("test_damage.py", first) for first in ("0", "100", "200", "300", "1000", "1100", "1200", "1300")] + [("test_exfat.py", p) for p in test_exfat.PARTS]
JOBS += [("test_browse.py", p) for p in test_browse.PARTS] + [("test_names.py", p) for p in test_names.PARTS] + [("test_halo.py", p) for p in test_halo.PARTS] + [("test_settings.py", p) for p in test_settings.PARTS] + [("test_points.py", p) for p in test_points.PARTS]
JOBS += [("test_storage.py", p) for p in test_storage.PARTS]
JOBS += [("test_pitchlock.py", p) for p in test_pitchlock.PARTS] + [("test_pitch.py", p) for p in test_pitch.PARTS]
JOBS += [("test_wav.py", p) for p in test_wav.PARTS] + [("test_measure.py", p) for p in test_measure.PARTS]
JOBS += [("test_events.py", p) for p in test_events.PARTS] + [("test_card.py", p) for p in test_card.PARTS] + [("test_version.py", p) for p in test_version.PARTS] + [("test_output.py", p) for p in test_output.PARTS]
JOBS += [("../../analysis/scripts/simulate_update.py", "--card", os.path.join(OUT, folder, "update-card.img"), "--card-mb", "128", "--md", os.path.join(files, "DZ12MD.DAT"),
          "--sc", os.path.join(files, "DZ12SC.DAT")) for folder, files in (("", OUT), ("stock", STOCK))]      # both card images, with the updater's own card driver


def run(job):
    start = time.time()
    p = subprocess.run([sys.executable, *filter(None, job)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(f"{'FAIL' if p.returncode else 'ok  '} {' '.join(os.path.relpath(x) if os.path.isabs(x) else x for x in job)}  ({time.time() - start:.0f} s)", flush=True)
    return p


def main():
    start = time.time()
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else os.cpu_count() or 4) as pool:
        results = list(pool.map(run, JOBS))
    failed = [(job, p.stdout) for job, p in zip(JOBS, results) if p.returncode]
    for job, text in failed:
        print(f"\n--- {' '.join(job)}\n{text}")
    print(f"{len(JOBS) - len(failed)} of {len(JOBS)} passed, {time.time() - start:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
