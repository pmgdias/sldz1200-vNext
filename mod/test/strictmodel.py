"""A second, stricter model of the SD controller, for test_controller.py. Everything on the card side advances only while the SD clock runs, the command line can be
occupied by the card, there are two block buffers, and a command written while the sequencer is busy is refused. There is no manual for the MN5772, so points on which
only the hardware can decide are parameters of StrictHost:

    tail          SD clocks for which the sequencer stays busy after the "answer received" flag
    ext           bits 10-8 of the command register choose the type of the answer (False: ignored)
    unknown       command numbers the controller does not know: "r1" sent, answer expected; "none" sent, no answer expected; "error" sent, reported as unanswered;
                  "reject" not sent, error flag; "wedge" the sequencer is stuck until it is reset
    crc_halts     a transmission error ends the transfer
    crc_lag       SD clocks between "block can be read" and its error flag
    flush         a new command empties the block buffers
    nbuf          number of block buffers
    clk_lock      writing the clock register has no effect while the sequencer is busy and for 8 clocks afterwards
    reg_lock      the same for stop, count, size and option while busy
    stp_keeps     blocks received before a stop can still be read
    reset_option  the reset also sets the option register
    cd_glitch     the card-present bit reads 0 during a reset
"""
import random

RSP, DATA_END = 1, 4
E_CRC, E_UNDER, NO_ANSWER, RX, BUSY, ILL = 2, 0x20, 0x40, 0x100, 0x4000, 0x8000


class StrictCard:
    def __init__(self, kind, sectors, disk, init_us=30000, ncr=8, access_us=300, one_bit=False, bad=(), fixed_rca=None, seed=1):
        self.kind, self.sectors, self.disk, self.init_us, self.ncr, self.access_us, self.one_bit, self.bad = kind, sectors, disk, init_us, ncr, access_us, one_bit, dict.fromkeys(bad, 10**9) if not isinstance(bad, dict) else bad
        self.rnd, self.fixed_rca = random.Random(seed), fixed_rca
        self.reads, self.writes = [], 0
        self.reset()
        self.deaf_until = -1

    def reset(self):
        self.state, self.rca, self.app, self.wide, self.cmd8, self.first41, self.illegal = 0, 0, False, False, False, None, False
        self.blocklen = 512

    @property
    def csd(self):
        if self.kind == "sdhc":
            return 1 << 126 | 0x0E << 112 | 0x32 << 96 | 0x5B5 << 84 | 9 << 80 | (self.sectors // 1024 - 1) << 48
        block, mult = 9, 7
        while self.sectors >> (mult + 2 + block - 9) > 4096:
            block += 1
        return 0x32 << 96 | 0x5B5 << 84 | block << 80 | ((self.sectors >> (mult + 2 + block - 9)) - 1) << 62 | mult << 47

    def data(self, s): return self.disk.get(s, bytes(512))


class StrictHost:
    def __init__(self, unit, clock=13.5e6, tail=0, ext=True, unknown="r1", crc_halts=True, crc_lag=0, flush=True, nbuf=2, clk_lock=False, reg_lock=False, stp_keeps=False, reset_option=True, cd_glitch=False):
        self.u, self.clock, self.tail, self.ext, self.unknown = unit, clock, tail, ext, unknown
        self.crc_halts, self.crc_lag, self.flush, self.nbuf, self.clk_lock, self.reg_lock, self.stp_keeps, self.reset_option, self.cd_glitch = crc_halts, crc_lag, flush, nbuf, clk_lock, reg_lock, stp_keeps, reset_option, cd_glitch
        self.card = None
        self.r = {0x38: 0, 0x3C: 0, 0x40: 0x31D, 0x44: 0x837F, 0x48: 0x20, 0x50: 0x80EE, 0x10: 0, 0x14: 0, 0x4C: 512, 0x1C0: 7}
        self.clk = 0.0                                     # SD clocks so far
        self.last = unit.t
        self.log, self.note = [], []
        self.level = self.edge = False
        self.seq_reset()

    def seq_reset(self):
        self.events = []                                   # (clock, order, function)
        self.order = 0
        self.busy = False
        self.idle_at = -1e9                                # clock at which the last sequence ended
        self.full, self.offered, self.pos = [], None, 0
        self.rx = None                                     # running multi-block read of the controller
        self.sending = None                                # what the card is sending
        self.end_wait = False

    # ---- time
    def rate(self):
        d = self.r[0x48] & 0xFF
        return self.clock / (2 * d if d else 1) / 1e6      # clocks per microsecond

    def at(self, c, f):
        self.order += 1
        self.events.append((c, self.order, f))
        self.events.sort(key=lambda e: e[:2])

    def advance(self):
        t = self.u.t
        if self.r[0x48] & 0x100 and self.r[0x1C0] & 1 and not self.stalled():
            left = (t - self.last) * self.rate()
            while True:
                if self.events and self.events[0][0] <= self.clk + left:
                    c, _, f = self.events.pop(0)
                    left -= max(c - self.clk, 0)
                    self.clk = max(c, self.clk)
                    f()
                    self.track()
                    if self.stalled():
                        left = 0
                        break
                else:
                    break
            if not self.stalled():
                self.clk += left
        self.last = t

    def stalled(self):                                     # no free buffer: the controller stops the clock
        return self.rx is not None and self.rx.get("stall", False)

    # ---- registers
    def pins(self): return 0x4A0 if self.card else 0

    def track(self):
        now = self.irq()
        if now and not self.level:
            self.edge = True
        self.level = now

    def irq(self):
        return bool(self.r[0x38] & ~self.r[0x40] & 0x31D or self.info2() & ~self.r[0x44] & 0x837F)

    def info2(self): return self.r[0x3C] | (BUSY if self.busy else 0)

    def read(self, off):
        if off == 0x60 and self.offered is not None and self.pos + 2 < len(self.offered):       # short cut: nothing can change here
            self.u.t += 0.15
            v = self.offered[self.pos] | self.offered[self.pos + 1] << 8
            self.pos += 2
            return v
        v = self.read_(off)
        self.track()
        return v

    def write(self, off, v):
        self.write_(off, v)
        self.track()

    def read_(self, off):
        self.u.t += 0.15
        self.advance()
        if off == 0x38:
            if self.cd_glitch and not self.r[0x1C0] & 1:
                return 0
            return self.r[0x38] | self.pins()
        if off == 0x3C:
            return self.info2()
        if off == 0x60:
            if self.offered is None:
                self.r[0x3C] |= E_UNDER
                self.note.append(("read from an empty buffer", self.u.t))
                return 0xFFFF
            v = int.from_bytes(self.offered[self.pos:self.pos + 2], "little")
            self.pos += 2
            if self.pos >= len(self.offered):
                self.offered = None
                self.offer()
                self.maybe_end()
                if self.rx and self.rx.get("stall"):
                    self.rx["stall"] = False
                    self.next_block()
            return v
        return self.r.get(off, 0)

    def offer(self):
        if self.offered is None and self.full:
            self.offered, self.pos = self.full.pop(0), 0
            self.r[0x3C] |= RX

    def write_(self, off, v):
        self.u.t += 0.15
        self.advance()
        if off == 0x38:
            self.r[0x38] &= v | ~0x31D
        elif off == 0x3C:
            self.r[0x3C] &= v
        elif off == 0x1C0:
            if not v & 1:
                self.seq_reset()
                self.r.update({0x38: 0, 0x3C: 0, 0x40: 0x31D, 0x44: 0x837F, 0x10: 0})
                self.r[0x48] &= 0xFF
                if self.reset_option:
                    self.r[0x50] = 0x80EE
            self.r[off] = v
        elif off == 0x48:
            if self.clk_lock and (self.busy or self.clk < self.idle_at + 8):
                self.note.append((f"write {v:x} to the clock register ignored", self.u.t))
                return
            self.r[off] = v
        elif off in (0x10, 0x14, 0x4C, 0x50) and self.reg_lock and self.busy and not (off == 0x10 and v & 1):
            self.note.append((f"write {v:x} to register {off:x} ignored while busy", self.u.t))
        elif off == 0:
            self.command(v)
        elif off == 0x60:
            t = self.tx
            t["buf"] += v.to_bytes(2, "little")
            if len(t["buf"]) == 512:
                if self.card is t["card"]:
                    t["card"].disk[t["sector"] + t["i"]] = bytes(t["buf"])
                    t["card"].writes += 1
                t["buf"] = bytearray()
                t["i"] += 1
                if t["i"] < t["n"]:
                    self.r[0x3C] |= 0x200
                else:
                    def end():
                        t["card"].state = 4
                        self.r[0x38] |= DATA_END
                        self.finish()
                    self.at(self.clk + 2000, end)
        else:
            self.r[off] = v
            if off == 0x10 and v & 1 and self.rx:
                self.stop()

    # ---- sequencer
    def finish(self):
        def f():
            self.busy, self.idle_at = False, self.clk
        if self.tail:
            self.at(self.clk + self.tail, f)
        else:
            f()

    def answer(self, v, long=False):
        if long:
            for i in range(8):
                self.r[0x18 + 4 * i] = v >> (8 + 16 * i) & 0xFFFF
        else:
            self.r[0x18], self.r[0x1C] = v & 0xFFFF, v >> 16

    def command(self, v):
        n, app, typ = v & 0x3F, v >> 6 & 3, v >> 8 & 7 if self.ext else 0
        arg = self.r.get(0x0C, 0) << 16 | self.r.get(0x08, 0)
        self.log.append((round(self.u.t / 1000, 2), ("CMD", "ACMD", "ENGINE", "?")[app] + str(n) + (f"/{typ}" if typ else ""), arg, self.r.get(0x14) if n in (18, 25) else None))
        if self.busy:
            self.r[0x3C] |= ILL
            self.note.append((f"command {v:x} refused: sequencer busy", self.u.t))
            return
        known = app == 1 and n in (6, 13, 18, 22, 23, 25, 26, 38, 41, 42, 43, 44, 45, 46, 47, 48, 49, 51) or app == 0 and n in (0, 1, 2, 3, 7, 9, 10, 11, 12, 13, 16, 17, 18, 20, 24, 25, 26, 27, 28, 29, 30, 32, 33, 34, 35, 36, 37, 38, 40, 42, 55)
        how = {0: "none" if (app, n) == (0, 0) else "resp" if known else {"r1": "resp"}.get(self.unknown, self.unknown), 3: "none"}.get(typ, "resp")
        if how == "reject":
            self.r[0x3C] |= ILL
            return
        self.busy = True
        if self.flush:
            self.full, self.offered = [], None
        self.sending = None if (app, n) == (0, 12) else self.sending
        start, end = self.clk + 2, self.clk + 50
        if how == "wedge":
            return
        self.at(end, lambda: self.sent(n, app, arg, start, end, how))

    def sent(self, n, app, arg, start, end, how):
        c = self.card
        ans = None
        if c:
            if start < c.deaf_until:                       # the card is still sending an answer nobody waits for, or is out of step
                self.note.append((f"card did not hear {'A' if app else ''}CMD{n}", self.u.t))
                if end > c.deaf_until:
                    c.deaf_until += 50
            else:
                ans = self.card_command(c, n, app, arg)
        if ans is not None:
            long = ans[1]
            done = end + c.ncr + (136 if long else 48)
            c.deaf_until = done
        if how == "none":
            self.r[0x38] |= RSP
            self.finish()
        elif ans is None or how == "error":
            def none():
                self.r[0x3C] |= NO_ANSWER
                self.finish()
            self.at(end + 640, none)
        else:
            def got():
                self.answer(ans[0], ans[1])
                self.r[0x38] |= RSP
                if ans[2] is None:
                    self.finish()
                elif ans[2] == "write":
                    self.r[0x3C] |= 0x200
                else:
                    self.start_read(*ans[2])
            self.at(done, got)

    def start_read(self, blocks, size, single):
        """blocks: function(i) -> data or None (transmission error)"""
        self.rx = dict(i=0, n=1 if single else self.r[0x14] if self.r[0x10] & 0x100 else None, blocks=blocks, size=size, single=single)
        self.at(self.clk + self.card.access_us * self.rate(), self.next_block)

    def next_block(self):
        rx = self.rx
        if rx is None or self.card is None:
            return
        if (self.offered is not None) + len(self.full) >= self.nbuf:
            rx["stall"] = True
            return
        wide = not self.r[0x50] & 0x8000
        c = self.card
        bits = rx["size"] * 8 // (4 if wide else 1) + 2 + 16
        bad = wide != c.wide or wide and c.one_bit
        me = rx

        def done():
            if self.rx is not me or self.card is not c:
                return
            d = rx["blocks"](rx["i"])
            rx["i"] += 1
            err = bad or d is None
            if err and self.crc_halts:
                self.r[0x3C] |= E_CRC
                self.rx = None
                self.finish()
                return
            self.full.append((d or bytes([0xEE]) * rx["size"]))
            self.offer()
            if err:
                def flag():
                    self.r[0x3C] |= E_CRC
                if self.crc_lag:
                    self.at(self.clk + self.crc_lag, flag)
                else:
                    flag()
            if rx["n"] is not None and rx["i"] >= rx["n"]:
                if rx["single"]:
                    c.state = 4
                    self.end_wait = True
                    self.rx = None
                    self.maybe_end()
                else:
                    self.rx = dict(rx, waiting=True)
                    self.at(self.clk + 48 + c.ncr + 48, self.stopped)
            else:
                self.next_block()
        self.at(self.clk + bits, done)

    def stop(self):
        """STP: the controller sends CMD12 itself"""
        if self.rx.get("waiting"):
            return
        self.rx = dict(self.rx, waiting=True, stall=False)
        if not self.stp_keeps:
            self.full, self.offered = [], None
        self.at(self.clk + 98 + (self.card.ncr if self.card else 640), self.stopped)

    def stopped(self):
        if self.card:
            self.card.state = 4
        self.rx = None
        self.end_wait = True
        self.maybe_end()

    def maybe_end(self):
        if self.end_wait and self.offered is None and not self.full:
            self.end_wait = False
            self.r[0x38] |= DATA_END
            self.finish()

    # ---- card
    def card_command(self, c, n, app, arg):
        """returns None (no answer) or (answer, long, data or None)"""
        isapp = c.app and app == 1 or c.app and False
        status = c.state << 9 | 0x100 | (0x20 if n == 55 else 0) | (0x400000 if c.illegal else 0)
        was_app, c.app = c.app, False
        if app == 1 and not was_app:
            c.illegal = True
            return None
        key = (app, n)
        ok = lambda v=status, long=False, data=None: (setattr(c, "illegal", False), (v, long, data))[1]
        mine = arg >> 16 == c.rca
        if key == (0, 0):
            if c.state == 5:                               # the card is sending: data line 3 may be low, which means "SPI mode" when CMD0 comes
                self.note.append(("CMD0 while the card is sending data", self.u.t))
            c.reset()
            return None
        if c.state == 5 and key not in ((0, 12), (0, 13)):
            c.illegal = True
            return None
        if key == (0, 8):
            if c.kind == "sd" or c.kind == "mmc" or c.state != 0:
                c.illegal = True
                return None
            c.cmd8 = True
            return ok(arg & 0xFFF)
        if key == (0, 55):
            if c.kind == "mmc" or not mine:
                return None
            c.app = True
            return ok()
        if key == (1, 41):
            if c.state != 0:
                return None
            if c.first41 is None:
                c.first41 = self.u.t
                c.hcs = arg >> 30 & 1
            ready = self.u.t - c.first41 >= c.init_us and (c.kind != "sdhc" or c.cmd8 and c.hcs)
            if ready:
                c.state = 1
            return ok(0xFF8000 | (0x80000000 | (0x40000000 if c.kind == "sdhc" else 0) if ready else 0))
        if key == (0, 2) and c.state == 1:
            c.state = 2
            return ok(0x1B534D30303030301012345678014A, True)
        if key == (0, 3) and c.state in (2, 3):
            c.state, c.rca = 3, c.fixed_rca or c.rnd.randrange(1, 0xFFFF)
            return ok(c.rca << 16 | 0x520)
        if key in ((0, 9), (0, 10)) and c.state == 3 and mine:
            return ok(c.csd if n == 9 else 0x1B534D30303030301012345678014A, True)
        if key == (0, 7):
            if mine and c.state in (3, 4):
                c.state = 4
                return ok()
            c.state = 3 if c.state == 4 else c.state
            return None
        if key == (0, 13):
            return ok() if mine and c.state >= 3 else None
        if key == (0, 12):
            if c.state != 5:
                c.illegal = True
                return None
            c.state = 4
            return ok()
        if c.state != 4:
            c.illegal = True
            return None
        if key == (0, 16):
            c.blocklen = arg
            return ok()
        if key == (1, 6):
            c.wide = arg == 2
            return ok()
        if key in ((1, 51), (1, 13)):
            size = 8 if n == 51 else 64
            assert self.r[0x4C] == size, "block size of the controller does not fit"
            d = bytes([0x01, 0x25, 0, 0, 0, 0, 0, 0]) if n == 51 else bytes([0x80 if c.wide else 0]) + bytes(63)
            c.state = 5
            return ok(data=(lambda i: d, size, True))
        if key == (0, 18):
            sector = arg if c.kind == "sdhc" else arg // 512
            assert c.kind == "sdhc" or arg % 512 == 0 and c.blocklen == 512
            assert self.r[0x4C] == 512
            c.reads.append((sector, self.r[0x14] if self.r[0x10] & 0x100 else None))
            c.state = 5

            def block(i):
                s = sector + i
                if s in c.bad and c.bad[s] > 0:
                    c.bad[s] -= 1
                    return None
                return c.data(s)
            return ok(data=(block, 512, False))
        if key == (0, 25):
            c.state = 6
            sector = arg if c.kind == "sdhc" else arg // 512
            self.tx = dict(sector=sector, n=self.r[0x14], i=0, buf=bytearray(), card=c)
            return ok(data="write")
        if n in (24, 32, 33, 38):
            raise AssertionError("other write command")
        c.illegal = True
        return None
