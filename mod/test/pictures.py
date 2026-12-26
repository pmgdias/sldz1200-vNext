"""Pictures of the display as the owner sees it: the complete SC program and the complete MD program of a build, with a modelled card.

    python pictures.py FOLDER [name ...]        needs the package pillow. VN_IMAGE = the MD file of the build, as for the tests

Writes a PNG file for every picture and all of them on one sheet, all.png. Takes some minutes. Names: messages (what is said about a card that cannot be played), playing, browser, menus, card
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis", "emulators"))
import sc_unit  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from fatimage import Volume  # noqa: E402
from mdsim import Unit  # noqa: E402
from sdmodel import Card  # noqa: E402
from test_both import RealMD  # noqa: E402
from test_card import IMAGE, mp3  # noqa: E402
from test_events import FastDecoder, _leave, busy  # noqa: E402

SONGS = {"Berlin 2019": ("Ben Klock - Subzero (Original Mix)", "Marcel Dettmann - Translation One"), "Classics": ("Robert Hood - Minus", "Surgeon - Force And Form Remakes Part One")}


class Both(sc_unit.Unit):
    """SC, connected to the real MD program"""
    cpi = 7.0

    def __init__(self, card):
        self.real = Unit(IMAGE, decoder=FastDecoder())
        self.real.replace(0x906EA0, lambda x, *a: _leave(x, 0xFFFFFFFF))       # the original's search for SD-Audio
        self.real.replace(0x9075B4, self.idle)                 # in the loop of task 2
        self.real.boot(card)
        super().__init__(os.path.join(os.path.dirname(os.path.abspath(IMAGE)), "DZ12SC.DAT"), RealMD(self.real), switches={"SELECT": 0})
        self.shots = []
        self.run(16000)

    @staticmethod
    def idle(u, *a):
        """saves computing time while MD has nothing to do, as in test_stress.py"""
        if not busy(u) and not u.r16(0xA3DC8A) and not u.r8(0xD271C4) and not u.r8(0xD271C5):
            u.t += 900

    def request(self, p):
        code = p[0]
        if code not in (8, 0x0A):
            return super().request(p)
        a, _, part = (int.from_bytes(p[1 + 4 * i:5 + 4 * i], "little") for i in range(3))
        self.reply(bytes([code]) + a.to_bytes(4, "little") + self.real.command(code, a, 0, part).ljust(32, b"\0")[:32])

    def shot(self, name):
        raw, angle = self.picture(), self.prop(0x0E)
        turn = (lambda x, y: raw[128 * (127 - x) + y], lambda x, y: raw[128 * y + x], lambda x, y: raw[128 * x + 127 - y], lambda x, y: raw[128 * (127 - y) + 127 - x])[angle]
        self.shots.append((name, bytes(turn(x, y) for y in range(128) for x in range(128))))

    def answer(self):
        """NO to the question about cue points, if it is there"""
        self.run(2500)
        if self.r32(0x18C4F3C) == 0x15:                        # property 3001: the screen that is open
            self.press("R_IN", after=1200)

    def hold(self, key, ms=2600):
        self.key(key)
        self.run(ms)
        self.key(key, 0)
        self.run(500)


def large(contents=True, broken=False, unreadable=False):
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    if contents:
        for i, (folder, names) in enumerate(SONGS.items()):
            f = v.folder(v.rootdir, folder)
            for n in names:
                v.file(f, n + ".mp3", mp3(4000, 320, seed=len(n)))
    data = v.finish()
    if broken:
        data[0] = data[8192] = bytes(512)
    return Card("sdhc", 62333952, data, bad={v.root} if unreadable else ())


def message(name):
    if name == "no file system, small card":
        data = Volume(16, 1900000, 64, card_sectors=1910000).finish()
        data[0] = bytes(512)
        card = Card("sd", 1910000, data)
    else:
        card = large(contents=name != "no songs", broken=name == "no file system, large card", unreadable=name == "read error")
        if name == "card does not start":
            card.ready_after = 10 ** 6
    u = Both(card)
    u.run(2500)
    u.shot(name)
    u.run(4000)
    u.shot(name + ", later")
    return u.shots


def playing():
    u = Both(large())
    u.run(2500)
    u.shot("question")
    u.answer()
    u.shot("ready")
    u.press("PLAY")
    u.run(6000)
    u.shot("playing")
    for pad in ("C1", "C3"):
        u.press("REC")
        u.press(pad, after=1500)
    u.press("LOOP_IN")
    u.run(2500)
    u.press("LOOP_OUT", after=1500)
    u.shot("cue pads and loop")
    u.press("REMAIN", after=900)
    u.shot("remaining time")
    u.press("R_OUT", after=2500)
    u.shot("next song")
    return u.shots


def browser():
    u = Both(large())
    u.answer()
    u.press("PLAY")
    u.run(2500)
    u.press("EXECUTE", after=1500)
    u.shot("song browser")
    u.press("L_OUT", after=1200)
    u.shot("folders")
    u.press("EXECUTE", after=1200)
    u.hold("EXECUTE")
    for i in range(3):
        u.run(2300)
        u.shot(f"measurement page {i + 1}")
    return u.shots


def menus():
    u = Both(large())
    u.answer()
    u.hold("ANGLE")
    u.shot("FUNCTION menu")
    for i in range(5):
        u.press("L_OUT", after=600)
        u.shot(f"FUNCTION menu, {i + 1} down")
    return u.shots


def card():
    u = Both(large())
    u.answer()
    for k, name in (("SAVE", "SD SAVE"), ("LOAD", "SD LOAD")):               # the files that SC sees here are those of sc_unit.py, not of the card
        u.press(k, after=2500)
        u.shot(name)
        u.run(6000)
    return u.shots


MESSAGES = "no songs", "no file system, large card", "no file system, small card", "card does not start", "read error"
PARTS = {"messages": [(message, m) for m in MESSAGES], "playing": [(playing,)], "browser": [(browser,)], "menus": [(menus,)], "card": [(card,)]}


def image(picture, scale):
    """lit dots are light; what lies outside of the round window is grey"""
    im = Image.frombytes("L", (128, 128), bytes(235 if v else 25 for v in picture)).resize((128 * scale, 128 * scale), 0)
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, im.size[0] - 1, im.size[1] - 1), fill=255)
    return Image.composite(im, Image.new("L", im.size, 110), mask)


def main():
    folder, names = sys.argv[1], sys.argv[2:] or list(PARTS)
    os.makedirs(folder, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        jobs = [pool.submit(*job) for n in names for job in PARTS[n]]
        shots = [s for j in jobs for s in j.result()]
    for name, p in shots:
        image(p, 4).save(os.path.join(folder, name.replace(",", "").replace(" ", "-") + ".png"))
    columns = 6
    sheet = Image.new("L", (columns * 270, (len(shots) + columns - 1) // columns * 290), 255)
    for i, (name, p) in enumerate(shots):
        x, y = i % columns * 270 + 7, i // columns * 290 + 5
        sheet.paste(image(p, 2), (x, y))
        ImageDraw.Draw(sheet).text((x + 4, y + 262), name, fill=0)
    sheet.save(os.path.join(folder, "all.png"))
    print(f"{len(shots)} pictures in {folder}")


if __name__ == "__main__":
    main()
