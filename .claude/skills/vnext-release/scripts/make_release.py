"""Build, test and assemble a release from the committed source.

    python make_release.py [--gcc PREFIX]

Makes releases/VERSION (VERSION from mod/build.py):
    DZ12MD.DAT, DZ12SC.DAT, update-card.img    the full version: this is what gets installed
    version.txt, INSTALL.txt, CHANGES.md       display lines and checksums, instructions, section of CHANGELOG.md
    bitrate-only/                              the same set with the smallest change
    original/                                  the same set with Panasonic's v2.3, for the way back
    SHA256SUMS                                 all files of the release
Stops if the source has uncommitted changes, the changelog has no section for the version, a test fails or the release exists.
The two builds it makes in mod/ are deleted once the release is complete. After a failure they stay, to find out why.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "vnext-build", "scripts"))
from make_build import MOD, ROOT, SET, check_set, find_gcc, read  # noqa: E402

BUILD = os.path.join(HERE, "..", "..", "vnext-build", "scripts", "make_build.py")
RELEASES = os.path.join(ROOT, "releases")
SOURCE = ("mod", "analysis/scripts", "analysis/symbols", "analysis/emulators")      # everything a build or a test depends on

INSTALL = """SL-DZ1200 modified firmware, version {version}
Source: commit {commit}

INSTALL
1. Take a card that the updater has accepted before and copy DZ12MD.DAT and DZ12SC.DAT to its root folder. Always replace both.
   For a new card of 128 MB to 2 GB, write update-card.img with a raw image writer instead. THIS ERASES THE SELECTED DRIVE.
2. If you copied the files, compare their checksums with SHA256SUMS. The updater does not check them, and a file that was cut
   short can destroy the boot loader. On Windows: certutil -hashfile E:\\DZ12MD.DAT SHA256
3. Switch the unit off and insert the card. Hold CUE PADS 1, 2, 3 and 4 and switch on.
4. Wait until all four cue pads AND all four sample pads are lit, about two minutes. Do not switch off before.
   If a pad keeps flashing, wait two minutes, then see docs/firmware-update.md, "What the pads mean".
5. Switch off, take the card out, switch on.
   Below DZ1200 the display shows: {display}

GO BACK TO THE ORIGINAL
Take any SDHC or SDXC card out of the unit and keep such cards out: the original firmware hangs with them.
Then do the same steps with the files in original/. Details: docs/rollback.md

bitrate-only/ is not needed for normal use. It only raises the limit to 320 kbps and does not play ordinary MP3 files from cards.
"""


def stop(text):
    sys.exit("make_release.py: " + text)


def git(*a):
    return subprocess.run(("git", "-C", ROOT) + a, check=True, capture_output=True, text=True).stdout.strip()


def changes(version):
    text = read(os.path.join(ROOT, "CHANGELOG.md")).decode("utf8").replace("\r\n", "\n")
    m = re.search(rf"^## {re.escape(version)}\b.*?(?=^## |\Z)", text, re.M | re.S)
    if not m or not m.group(0).partition("\n")[2].strip():
        stop(f"CHANGELOG.md has no section for {version}")
    return m.group(0).strip() + "\n"


def assemble(version, commit, full, bitrate=None):
    """copies finished builds to releases/VERSION; the folder appears only when it is complete"""
    target = os.path.join(RELEASES, version)
    if os.path.exists(target):
        stop(f"{target} exists already; a release is never changed. Raise VERSION in mod/build.py")
    notes = changes(version)
    new = target + ".new"
    if os.path.exists(new):
        shutil.rmtree(new)                                            # left by an interrupted run
    parts = {"": full, "original": os.path.join(full, "stock")}
    if bitrate:
        parts["bitrate-only"] = bitrate
    for part, source in parts.items():
        os.makedirs(os.path.join(new, part), exist_ok=True)
        for name in SET + ("version.txt",):
            if name in SET or os.path.exists(os.path.join(source, name)):
                shutil.copy2(os.path.join(source, name), os.path.join(new, part, name))
        check_set(os.path.join(new, part))
    path = os.path.join(full, "version.txt")
    display = " / ".join(read(path).decode().splitlines()[:2]) if os.path.exists(path) else "nothing (this version does not show its number)"
    for name, text in (("INSTALL.txt", INSTALL.format(version=version, commit=commit, display=display)), ("CHANGES.md", notes)):
        with open(os.path.join(new, name), "w", encoding="utf8") as f:
            f.write(text)
    files = sorted(os.path.relpath(os.path.join(d, n), new).replace(os.sep, "/") for d, _, names in os.walk(new) for n in names)
    with open(os.path.join(new, "SHA256SUMS"), "w", newline="\n") as f:
        f.writelines(f"{hashlib.sha256(read(os.path.join(new, n))).hexdigest()}  {n}\n" for n in files)
    os.rename(new, target)
    return target


def tidy(target, full, bitrate):
    """deletes the two builds that this run has made, but only if the release holds the same files"""
    for part, source in (("", full), ("original", os.path.join(full, "stock")), ("bitrate-only", bitrate)):
        for name in SET:
            if read(os.path.join(target, part, name)) != read(os.path.join(source, name)):
                stop(f"{os.path.join(target, part, name)} is not the same as in {source}. Do not use this release; the builds were kept")
    for folder in (full, bitrate):
        try:
            shutil.rmtree(folder)
        except OSError as e:
            print(f"the release is complete, but {folder} could not be deleted ({e}). It is no longer needed; delete it by hand")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gcc", default=find_gcc())
    a = ap.parse_args()
    version = re.search(r'^VERSION = "([^"]+)"', read(os.path.join(MOD, "build.py")).decode("utf8"), re.M).group(1)
    if os.path.exists(os.path.join(RELEASES, version)):
        stop(f"release {version} exists already; a release is never changed. Raise VERSION in mod/build.py")
    changes(version)
    dirty = git("status", "--porcelain", "--", *SOURCE)
    if dirty:
        stop("the source has uncommitted changes, so the release could not be traced to a commit:\n" + dirty)
    commit = git("rev-parse", "HEAD")

    built, running = {}, {}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for kind, options in (("bitrate", ["--only-bitrate"]), ("full", [])):
        name = f"{version}-release-{kind}-{stamp}"
        built[kind] = os.path.join(MOD, "out-" + name)
        running[kind] = subprocess.Popen([sys.executable, BUILD, "--name", name, "--gcc", a.gcc, "--test", *options])
    failed = [kind for kind, p in running.items() if p.wait()]
    if failed:
        stop(f"{', '.join(failed)}: build or tests failed; no release was made")
    if git("diff", "--name-only", commit, "HEAD", "--", *SOURCE) or git("status", "--porcelain", "--", *SOURCE):
        stop("the source changed while the release was being built; no release was made")
    target = assemble(version, commit, built["full"], built["bitrate"])
    tidy(target, built["full"], built["bitrate"])
    print("\nrelease: " + target)


if __name__ == "__main__":
    main()
