"""DIGITAL OUT for the card: open for ordinary files, closed for SD-Audio, for messages and with an older MD program. The disc is left to the original.

    python test_output.py [part ...]
"""
import sys

from test_browse import NAMES, Browser, titles
from test_card import expect

FILES = [("Set 1", 0, len(NAMES))]                             # folders, as MD tells them for a card that it plays itself


class Out(Browser):
    def __init__(self, groups, answer=None, **k):
        self.gate, self.questions6, self.other = [1], 0, answer        # the start-up leaves the gate open or closed: nobody knows
        super().__init__(NAMES, groups=groups, **k)

    def run(self, ms):
        self.stubs.setdefault(self.at["gpio_set_digital_out"], self.switch)
        if not getattr(self, "watching", 0):
            from unicorn import UC_HOOK_CODE
            self.watching = 1
            a = self.at["gpio_set_digital_out"]
            self.uc.hook_add(UC_HOOK_CODE, self.replaced, begin=a, end=a)
        super().run(ms)

    def switch(self, on, *_):
        if self.gate[-1] != on:
            self.gate.append(on)

    def answer(self, code, a):
        if code == 0x0A and self.part & 0xFF == 6:
            self.questions6 += 1
            if self.other is not None:
                return self.other
        return super().answer(code, a)

    def select(self, sd):
        """PLAY SELECT, as the original does it at 00910bcc: first the gate, then the property"""
        self.switch(not sd)
        self.set(0x12, sd)
        self.run(100)


def files():
    u = Out(FILES)
    ok = expect("ordinary files: open", (u.gate[-1], u.questions6), (1, 1))
    u.run(5000)
    ok &= expect("  asked only once", u.questions6, 1)
    u.set(0x400B, 0)
    u.run(200)
    ok &= expect("card removed: closed", u.gate[-1], 0)
    u.set(3, 0x5678)
    u.set(0x400B, 1)
    u.run(200)
    ok &= expect("another card with files: asked again, and open", (u.gate[-1], u.questions6), (1, 2))
    u.set(3, 0x9999)
    u.run(200)
    return ok & expect("another card without a pause in between: asked again", (u.gate[-1], u.questions6), (1, 3))


def closed():
    ok = True
    for what, answer in (("SD-Audio, or a card with a message: MD answers with nothing", bytes(32)), ("an older MD program answers with the title", b"Four in the Morning".ljust(32, b"\0"))):
        u = Out((), answer)
        u.run(2000)
        ok &= expect(what, (u.gate[-1], u.questions6), (0, 1))
        u.set(3, 0x5678)
        u.groups, u.other = FILES, None
        u.run(200)
        ok &= expect("  then a card with files", u.gate[-1], 1)
        u.set(3, 0x9999)
        u.other = answer
        u.run(200)
        ok &= expect("  and back", u.gate[-1], 0)
    return ok


def select():
    """PLAY SELECT: disc open, card with files open, SD-Audio closed"""
    ok = True
    for what, groups, want in (("files", FILES, 1), ("SD-Audio", (), 0)):
        u = Out(groups, None if groups else bytes(32))
        got = []
        for sd in (0, 1, 0, 1):
            u.select(sd)
            u.set(2, sd)                                       # the medium that belongs to it is ready
            u.set(0x400B, 1)
            u.run(300)
            got.append((u.get(0x12), u.gate[-1]))
        ok &= expect(f"{what}: disc, card, disc, card", got, [(0, 1), (1, want)] * 2)
    return ok


def md():
    """what the complete MD program answers"""
    u = titles(NAMES[:3])

    def ask():
        u.sent.clear()
        u.uc.mem_write(u.MSG, b"\x0A" + (0x1000000).to_bytes(4, "little") + bytes(4) + (6).to_bytes(4, "little"))
        u.call(0x930488, u.MSG, 13)
        return u.sent[-1][5:7]
    ok = expect("a card with files", ask(), b"F\1")
    u.host.card = None
    u.run(ms=1500)
    return ok & expect("no card", ask(), b"\0\0")


PARTS = {"files": files, "closed": closed, "select": select, "md": md}

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
