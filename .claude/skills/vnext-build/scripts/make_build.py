"""Build the firmware into a new folder and check that the complete set came out: both .DAT files and update-card.img.

    python make_build.py [--name NAME] [--gcc PREFIX] [--only-bitrate] [--test]

Writes to mod/out-NAME (default: version and time). Never writes to a folder that exists, so earlier builds stay as they are.
--test runs mod/test/run_all.py on the new build, or only the update simulation for --only-bitrate.
"""
import argparse
import glob
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[".."] * 4))
MOD = os.path.join(ROOT, "mod")
FILES = ("DZ12MD.DAT", "DZ12SC.DAT")
SET = FILES + ("update-card.img",)


def stop(text):
    sys.exit("make_build.py: " + text)


def read(path):
    with open(path, "rb") as f:
        return f.read()


def find_gcc():
    """ARMGCC, else the search path, else the newest copy in the folder tools of the user's home folder"""
    if os.environ.get("ARMGCC") or shutil.which("arm-none-eabi-gcc"):
        return os.environ.get("ARMGCC") or "arm-none-eabi-"
    found = sorted(glob.glob(os.path.join(os.path.expanduser("~"), "tools", "arm-gnu-toolchain-*", "bin", "arm-none-eabi-gcc*")))
    return re.sub(r"gcc[^/\\]*$", "", found[-1]) if found else "arm-none-eabi-"


def check_set(folder):
    """the three files exist, and the image contains exactly these two .DAT files"""
    missing = [n for n in SET if not os.path.isfile(os.path.join(folder, n))]
    if missing:
        stop(f"incomplete build, do not install it: {', '.join(missing)} missing in {folder}")
    image = read(os.path.join(folder, "update-card.img"))
    for name in FILES:
        if read(os.path.join(folder, name)) not in image:
            stop(f"do not install this build: update-card.img in {folder} does not contain the same {name}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name")
    ap.add_argument("--gcc", default=find_gcc())
    ap.add_argument("--only-bitrate", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()

    version = re.search(r'^VERSION = "([^"]+)"', read(os.path.join(MOD, "build.py")).decode("utf8"), re.M).group(1)
    name = a.name or f"{version}{'-bitrate' if a.only_bitrate else ''}-{time.strftime('%Y%m%d-%H%M%S')}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        stop(f"{name!r} is not a usable name")
    out = os.path.join(MOD, "out-" + name)
    if os.path.exists(out):
        stop(f"{out} exists already; earlier builds are never overwritten. Choose another --name")

    # everything that is needed, before anything is written
    if not (shutil.which(a.gcc + "gcc") or shutil.which(a.gcc + "gcc.exe")):
        stop(f"{a.gcc}gcc not found: give the path up to arm-none-eabi- with --gcc or in ARMGCC")
    if a.test:
        missing = [m for m in ("unicorn", "numpy") if importlib.util.find_spec(m) is None]
        if missing or not shutil.which("ffmpeg"):
            stop(f"the tests need {', '.join(missing + ([] if shutil.which('ffmpeg') else ['ffmpeg']))} (Python used: {sys.executable})")

    command = [sys.executable, "build.py", "--gcc", a.gcc, "--out", out] + ["--only-bitrate"] * a.only_bitrate
    if subprocess.run(command, cwd=MOD).returncode:
        stop(f"the build failed; {out} may be incomplete, do not install it")
    check_set(out)
    check_set(os.path.join(out, "stock"))

    result = "not run"
    if a.test:
        md, sc, image = (os.path.join(out, n) for n in SET)
        if a.only_bitrate:
            command = [sys.executable, os.path.join(ROOT, "analysis", "scripts", "simulate_update.py"), "--card", image, "--card-mb", "128", "--md", md, "--sc", sc]
        else:
            command = [sys.executable, os.path.join(MOD, "test", "run_all.py")]
        result = "FAILED" if subprocess.run(command, env={**os.environ, "VN_IMAGE": md}).returncode else "passed"

    print(f"\ntests: {result}" + (" (update simulation only)" if a.only_bitrate and a.test else ""))
    print("display: " + " / ".join(read(os.path.join(out, "version.txt")).decode().splitlines()[:2]))
    for n in SET:
        path = os.path.join(out, n)
        print(f"{path}\n    {os.path.getsize(path)} bytes, SHA-256 {hashlib.sha256(read(path)).hexdigest()}")
    return 1 if result == "FAILED" else 0


if __name__ == "__main__":
    sys.exit(main())
