"""Model of the MN5772 SD controller (as far as the firmware uses it) and of SD cards. Time is counted in microseconds by the owner (unit.t)."""

ERR_NO_ANSWER, RX_READY, TX_READY = 0x40, 0x100, 0x200


class Card:
    """kind: "sd" version 1, "sd2" version 2 up to 2 GB, "sdhc" larger ones (also SDXC). disk = {sector: 512 bytes}"""

    strict = True                           # reading behind the end stops the test; False: the card answers with an error, like a real one
    writable = False                        # a write command stops the test; True: it is carried out

    def __init__(self, kind, sectors, disk, ready_after=20, one_bit=False, bad=(), ident=0x1B534D30303030301012345678014A):
        self.kind, self.sectors, self.disk, self.ready_after, self.one_bit, self.bad, self.ident = kind, sectors, disk, ready_after, one_bit, bad, ident
        self.reads = []
        self.writes = self.starts = 0
        self.written = []                       # sectors in the order in which they were written
        self.power_left = None                  # so many sectors can still be written, then the power fails
        self.locked = False                     # the switch on the card
        self.reset()

    def reset(self):
        self.state, self.rca, self.tries, self.app, self.wide, self.cmd8 = 0, 0, 0, False, False, False

    @property
    def csd(self):
        if self.kind == "sdhc":
            return 1 << 126 | 0x0E << 112 | 0x32 << 96 | 0x5B5 << 84 | 9 << 80 | (self.sectors // 1024 - 1) << 48
        block, mult = 9, 7
        while self.sectors >> (mult + 2 + block - 9) > 4096:
            block += 1
        return 0x32 << 96 | 0x5B5 << 84 | block << 80 | ((self.sectors >> (mult + 2 + block - 9)) - 1) << 62 | mult << 47

    def data(self, sector):
        return self.disk.get(sector, bytes(512))


class Host:
    """Registers at 0x05100000, 16 bit wide, at even offsets."""

    def __init__(self, unit, clock=13.5e6, explicit_types=True, cmd8_answer=True, hangs=""):
        self.unit, self.clock, self.explicit_types, self.cmd8_answer = unit, clock, explicit_types, cmd8_answer
        self.exchanges = False                                # 1: cards come and go at any time, also while they are read
        self.hangs, self.stuck = hangs, False                 # what CMD8 does to the controller until it is reset: "busy" or "silent", with
                                                              # "typed" (the answer type is given) or "any"
        self.card = None
        self.drop = 0                       # the card-present contact is open for so many reads,
        self.open_until = 0                 # or until this time
        self.r = {0x3C: 0, 0x38: 0, 0x48: 0, 0x50: 0}
        self.queue = []                     # (time, data) of blocks on their way
        self.buf = b""
        self.sink = None                    # [sector, blocks to come, data so far] of a write command
        self.end_time = None
        self.log = []

    # ---- registers
    def pins(self):
        if self.drop:
            self.drop -= 1
            return 0x480
        if self.unit.t < self.open_until:
            return 0x480
        return (0x420 if self.card.locked else 0x4A0) if self.card else 0                      # card present, DAT3 high, not write-protected

    def read(self, off):
        u = self.unit
        u.t += 0.15
        if off == 0x38:
            if self.end_time is not None and u.t >= self.end_time:
                self.r[0x38] |= 4
                self.end_time = None
            return self.r[0x38] & ~0x4A0 | self.pins()
        if off == 0x3C:
            if not self.buf and self.queue and self.queue[0][0] <= u.t:
                self.buf = self.queue.pop(0)[1]
                if self.buf is None:                          # transmission error
                    self.buf = b""
                    self.r[0x3C] |= 2
                else:
                    self.r[0x3C] |= RX_READY
            return self.r[0x3C]
        if off == 0x60:
            v = int.from_bytes(self.buf[:2], "little")
            self.buf = self.buf[2:]
            if not self.buf and not self.queue:
                self.end_time = u.t + 5
            return v
        return self.r.get(off, 0)

    def write(self, off, v):
        self.unit.t += 0.15
        if off in (0x38, 0x3C):                               # writing 0 clears a bit
            self.r[off] = self.r.get(off, 0) & (v | 0x4000)
        elif off == 0x1C0 and v == 0:
            self.queue, self.buf, self.end_time = [], b"", None
            self.r[0x3C] = self.r.get(0x3C, 0) & ~0x4000
            self.stuck = False
        elif off == 0x60 and self.sink:
            s = self.sink
            s[2] += (v & 0xFFFF).to_bytes(2, "little")
            if len(s[2]) == 512:
                if self.card.power_left != 0:
                    self.card.disk[s[0]] = s[2]
                    self.card.written.append(s[0])
                    if self.card.power_left:
                        self.card.power_left -= 1
                s[0], s[1], s[2] = s[0] + 1, s[1] - 1, b""
                if s[1]:
                    self.r[0x3C] |= TX_READY
                else:
                    self.sink, self.end_time = None, self.unit.t + 800
        elif off == 0:
            self.command(v)
        else:
            self.r[off] = v

    # ---- commands
    def answer(self, v, long=False):
        if long:
            for i in range(8):
                self.r[0x18 + 4 * i] = v >> (8 + 16 * i) & 0xFFFF
        else:
            self.r[0x18], self.r[0x1C] = v & 0xFFFF, v >> 16

    def bits_per_block(self):
        wide = not self.r[0x50] & 0x8000
        c = self.card
        if wide != c.wide or wide and c.one_bit or c.one_bit is None:         # None: not a single data line works
            return None                                       # controller and card disagree, or lines are missing: CRC errors
        return 1024 + 20 if wide else 4096 + 20

    def rate(self):
        assert self.r[0x48] & 0x100, "command with the SD clock switched off"
        d = self.r[0x48] & 0xFF
        return self.clock / (2 * d if d else 1)               # clock = SD clock at the fastest setting

    def command(self, v):
        c, u = self.card, self.unit
        n, app, typ = v & 0x3F, v >> 6 & 3, v >> 8
        if self.stuck:
            return
        if n == 8 and not app and self.hangs and (typ or "any" in self.hangs):
            self.stuck = True
            if "busy" in self.hangs:
                self.r[0x3C] = self.r.get(0x3C, 0) | 0x4000
            return
        arg = self.r.get(0x0C, 0) << 16 | self.r.get(0x08, 0)
        self.log.append((round(u.t / 1000, 1), ("CMD", "ACMD", "ENGINE", "?")[app] + str(n), arg, self.r.get(0x14) if n in (18, 25) else None))
        u.t += 100 / self.rate() * 1e6
        ok = c is not None
        if ok and app == 1:
            if not c.app:
                ok = False
        if ok and app == 0:
            c.app = False
        status = (c.state << 9 | 0x100 | (0x20 if c.app or n == 55 else 0)) if c else 0
        if not ok:
            pass
        elif (app, n) == (0, 0):
            c.reset()
            return
        elif (app, n) == (0, 8):
            c.cmd8 = c.kind != "sd"
            ok = c.cmd8 and self.cmd8_answer and (typ == 0 or self.explicit_types)
            self.answer(arg & 0xFFF)
        elif (app, n) == (0, 55):
            ok = arg >> 16 == c.rca
            c.app = ok
            self.answer(status)
        elif (app, n) == (1, 41):
            c.tries += 1
            assert c.kind != "sd" or not arg >> 30 & 1 or c.tries > 100, "high-capacity bit sent to a version 1 card"
            ready = c.tries > c.ready_after and (c.kind != "sdhc" or c.cmd8 and arg >> 30 & 1)
            self.answer(0xFF8000 | (0x80000000 | (0x40000000 if c.kind == "sdhc" else 0) if ready else 0))
            if ready:
                c.state = 1
            c.app = False
        elif (app, n) == (0, 2):
            ok = c.state == 1
            c.state = 2
            self.answer(c.ident, True)
        elif (app, n) == (0, 3):
            ok = c.state in (2, 3)
            c.starts += 1
            c.state, c.rca = 3, 0x4567 + 0x111 * c.starts     # a new address every time: nobody may use an old one
            self.answer(c.rca << 16 | 0x520)
        elif (app, n) == (0, 9):
            ok = c.state == 3 and arg >> 16 == c.rca
            self.answer(c.csd, True)
        elif (app, n) == (0, 10):
            ok = c.state == 3 and arg >> 16 == c.rca
            self.answer(c.ident, True)
        elif (app, n) == (0, 7):
            ok = arg >> 16 == c.rca
            c.state = 4 if ok else 3
            self.answer(status)
        elif (app, n) in ((0, 12), (0, 13), (0, 16)):
            self.answer(status)
            if n == 12:
                self.queue, self.buf = [], b""
        elif (app, n) == (1, 6):
            c.wide = arg == 2
            c.app = False
            self.answer(status)
        elif (app, n) == (0, 18):
            count = self.r.get(0x14, 0) if self.r.get(0x10, 0) & 0x100 else 1
            sector = arg if c.kind == "sdhc" else arg // 512
            inside = sector + count <= c.sectors
            if c.state != 4 and self.exchanges:               # the card has been exchanged a moment ago: a real one does not answer before it is started
                self.queue, self.buf = [], b""
                u.t += 640 / self.rate() * 1e6
                self.r[0x3C] |= ERR_NO_ANSWER
                return
            assert c.state == 4 and (c.kind == "sdhc" or arg % 512 == 0) and self.r.get(0x4C) == 512 and (inside or not c.strict), \
                f"read refused: sector {sector} count {count} state {c.state} size {self.r.get(0x4C)}"
            if not inside:                                    # OUT_OF_RANGE, no data
                self.answer(status | 0x80000000)
                self.r[0x38] |= 1
                self.queue, self.buf = [], b""
                return
            self.answer(status)
            c.reads.append((sector, count))
            bits = self.bits_per_block()
            t = u.t + 300                                     # access time
            self.queue, self.buf = [], b""
            for i in range(count):
                t += (bits or 1044) / self.rate() * 1e6
                broken = bits is None or c.bad and sector + i in c.bad
                self.queue.append((t, None if broken else c.data(sector + i)))
                if broken:
                    break
        elif n in (24, 25) or n in (32, 33, 38):
            c.writes += 1
            assert c.writable and n in (24, 25), "write or erase command sent to the card"
            count = self.r.get(0x14, 0) if self.r.get(0x10, 0) & 0x100 else 1
            sector = arg if c.kind == "sdhc" else arg // 512
            assert c.state == 4 and sector + count <= c.sectors and (c.kind == "sdhc" or arg % 512 == 0), f"write refused: sector {sector} count {count}"
            self.answer(status)
            if self.bits_per_block() is None:
                self.r[0x3C] |= 2
            else:
                self.sink = [sector, count, b""]
                self.r[0x3C] |= TX_READY
        elif (app, n) in ((1, 51), (1, 13)):                  # SCR and SD status: short data blocks
            c.app = False
            self.answer(status)
            self.queue, self.buf = [(u.t + 300, bytes.fromhex("0235800000000000") if n == 51 else bytes(64))], b""
        else:
            ok = False
        if ok:
            self.r[0x38] |= 1
        else:
            u.t += 640 / self.rate() * 1e6
            self.r[0x3C] |= ERR_NO_ANSWER
