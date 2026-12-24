"""Find every ARM function in the four programs without relying on heuristics.

The TI compiler emits functions back to back, each followed by its literal
pool.  Cross-section calls are "MOV LR,PC / LDR PC,[PC,#pool]", so a recursive
walk that understands that idiom plus switch tables reaches almost all code.
Whatever is left is swept linearly and reported.

    python armscan.py [image ...]          print a coverage summary
    python armscan.py --json out.json      also dump the function lists
"""
from __future__ import annotations

import bisect
import json
import re
import struct
import sys

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs
from capstone.arm import (ARM_CC_AL, ARM_CC_INVALID, ARM_INS_B, ARM_INS_BL, ARM_INS_BX,
                          ARM_INS_LDM, ARM_INS_LDR, ARM_INS_MOV, ARM_INS_POP, ARM_OP_IMM,
                          ARM_OP_MEM, ARM_OP_REG, ARM_REG_LR, ARM_REG_PC)

import fwimage

ARMV4_OK = re.compile(
    r"^(adc|add|and|b|bic|bl|bx|cdp|cmn|cmp|eor|ldm|ldr|ldrb|ldrh|ldrsb|ldrsh|mcr|mla|mov|mrc|mrs|"
    r"msr|mul|mvn|orr|rsb|rsc|sbc|smlal|smull|stm|str|strb|strh|sub|svc|swp|swpb|teq|tst|umlal|"
    r"umull|push|pop|lsl|lsr|asr|ror|rrx|stmdb|stmda|stmib|ldmdb|ldmda|ldmib|nop)")


class Scan:
    def __init__(self, img: fwimage.Image):
        self.img = img
        self.mem = fwimage.memory(img)
        self.code_segs = [s for s in img.segments if s.file_off is not None]
        self.md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        self.md.detail = True
        self.insn: dict[int, object] = {}
        self.data: set[int] = set()        # literal-pool / jump-table words
        self.funcs: dict[int, set[str]] = {}
        self.calls: list[tuple[int, int]] = []
        self.switches: dict[int, list[int]] = {}
        self.indirect: list[int] = []
        # bytes that are certainly not ARM code: DSP image, bitmaps, padding
        self.noncode: list[tuple[int, int]] = []
        self.veneers: set[int] = set()     # every word of a Thumb interworking stub
        self.stubs: dict[int, int] = {}    # stub address -> ARM function it forwards to
        self.find_stubs()

    # -- memory helpers ---------------------------------------------------
    def seg(self, a):
        for s in self.code_segs:
            if s.addr <= a < s.addr + s.size:
                return s
        return None

    def word(self, a):
        s = self.seg(a)
        if s is None or a + 4 > s.addr + s.size:
            return None
        return struct.unpack_from("<I", self.mem[s.addr], a - s.addr)[0]

    def in_code(self, a):
        return a & 3 == 0 and self.seg(a) is not None and a not in self.veneers

    def dis1(self, a):
        w = self.word(a)
        if w is None:
            return None
        for i in self.md.disasm(struct.pack("<I", w), a):
            return i
        return None

    # -- recursive walk ---------------------------------------------------
    def add_func(self, a, why):
        if not self.in_code(a):
            return False
        new = a not in self.funcs
        self.funcs.setdefault(a, set()).add(why)
        if new:
            self.work.append(a)
        return new

    def pool(self, i):
        """Address and value of an LDR Rd,[PC,#imm]."""
        op = i.operands[1]
        if op.type == ARM_OP_MEM and op.mem.base == ARM_REG_PC and op.mem.index == 0:
            t = i.address + 8 + op.mem.disp
            return t, self.word(t)
        return None, None

    def walk(self, seeds):
        self.work = []
        for a, why in seeds:
            self.add_func(a, why)
        while self.work:
            blocks = [self.work.pop()]
            while blocks:
                a = blocks.pop()
                while a not in self.insn and self.in_code(a) and a not in self.data:
                    i = self.dis1(a)
                    if i is None or not ARMV4_OK.match(i.mnemonic):
                        break
                    self.insn[a] = i
                    nxt = a + 4
                    cond = i.cc not in (ARM_CC_AL, ARM_CC_INVALID)
                    stop = False
                    if i.id == ARM_INS_BL and i.operands[0].type == ARM_OP_IMM:
                        t = i.operands[0].imm & 0xFFFFFFFF
                        self.calls.append((a, t))
                        self.add_func(t, "call")
                    elif i.id == ARM_INS_B:
                        t = i.operands[0].imm & 0xFFFFFFFF
                        blocks.append(t)
                        stop = not cond
                    elif i.id == ARM_INS_BX:
                        prev = self.insn.get(a - 4)
                        is_call = prev is not None and prev.mnemonic == "mov" and prev.op_str == "lr, pc"
                        if is_call:
                            self.indirect.append(a)
                        stop = not cond and not is_call
                    elif i.id == ARM_INS_LDR and i.operands[0].reg == ARM_REG_PC:
                        stop = self.ldr_pc(i, blocks) and not cond
                    elif i.id == ARM_INS_LDR:
                        t, v = self.pool(i)
                        if t is not None:
                            self.data.add(t)
                    elif i.id in (ARM_INS_LDM, ARM_INS_POP) or i.mnemonic.startswith("ldm"):
                        if any(o.type == ARM_OP_REG and o.reg == ARM_REG_PC for o in i.operands):
                            stop = not cond
                    elif i.operands and i.operands[0].type == ARM_OP_REG and i.operands[0].reg == ARM_REG_PC:
                        if i.id == ARM_INS_MOV or i.mnemonic.startswith(("mov", "add", "sub")):
                            prev = self.insn.get(a - 4)
                            is_call = prev is not None and prev.mnemonic == "mov" and prev.op_str == "lr, pc"
                            if is_call:
                                self.indirect.append(a)
                            stop = not cond and not is_call
                    if stop:
                        break
                    a = nxt

    def ldr_pc(self, i, blocks):
        """LDR PC,...: returns True when control does not come back."""
        a = i.address
        prev = self.insn.get(a - 4)
        is_call = prev is not None and prev.mnemonic == "mov" and prev.op_str == "lr, pc"
        t, v = self.pool(i)
        if t is not None:
            self.data.add(t)
            if v is not None and self.in_code(v):
                self.calls.append((a, v))
                self.add_func(v, "call" if is_call else "tailjump")
            return not is_call
        op = i.operands[1]
        if op.type == ARM_OP_MEM and op.mem.index != 0:
            # switch: LDRcc PC,[Rtab, Ridx, LSL #2]; find the table and its size
            tab, n = self.switch_table(i)
            if tab is not None:
                tgts = []
                for k in range(n):
                    w = self.word(tab + 4 * k)
                    if w is None or not self.in_code(w):
                        break
                    tgts.append(w)
                    self.data.add(tab + 4 * k)
                    blocks.append(w)
                self.switches[a] = tgts
                return True
        if is_call:
            self.indirect.append(a)
            return False
        self.indirect.append(a)
        return True

    def switch_table(self, i):
        op = i.operands[1].mem
        n = None
        base = None
        if op.base == ARM_REG_PC:
            base = i.address + 8
        idx = op.index
        a = i.address - 4
        for _ in range(12):
            p = self.insn.get(a)
            if p is None:
                break
            if n is None and p.mnemonic.startswith("cmp") and p.operands[1].type == ARM_OP_IMM:
                n = p.operands[1].imm + 1
            if base is None and p.operands and p.operands[0].type == ARM_OP_REG and p.operands[0].reg == op.base:
                if p.id == ARM_INS_LDR:
                    t, v = self.pool(p)
                    if v is not None:
                        base = v
                elif p.mnemonic in ("add", "adr", "sub") and len(p.operands) == 3 \
                        and p.operands[1].type == ARM_OP_REG and p.operands[1].reg == ARM_REG_PC:
                    base = p.address + 8 + (p.operands[2].imm if p.mnemonic != "sub" else -p.operands[2].imm)
            if n is not None and base is not None:
                break
            a -= 4
        if base is None:
            return None, 0
        return base, n if n is not None else 64

    # -- gap handling -----------------------------------------------------
    def code_ranges(self):
        """Address ranges expected to hold ARM code."""
        out = []
        for s in self.code_segs:
            if s.name in ("IRAM_CODE", "SDRAM_CODE"):
                out.append((s.addr, s.addr + (s.size & ~3)))
        if self.img.key.endswith("boot"):
            out.append((0x00100000, self.img.cinit))
        return out

    def known(self, a):
        return a in self.insn or a in self.data or a in self.veneers

    def gaps(self):
        out = []
        for lo, hi in self.code_ranges():
            a = lo
            while a < hi:
                if self.known(a):
                    a += 4
                    continue
                b = a
                while b < hi and not self.known(b):
                    b += 4
                out.append((a, b))
                a = b
        return out

    THUMB_VENEER = 0x46C04778          # "BX PC / NOP": Thumb-state entry of an ARM function

    def find_stubs(self):
        """TI emits one Thumb-callable stub per exported ARM function.

        BX PC/NOP, then one of:
            STMDB SP!,{LR} / BL f / LDMIA SP!,{LR} / BX LR
            STR LR,[SP,#n] / BL f / LDR LR,[SP,#n] / BX LR     (stack arguments)
            B f
        There is no Thumb code in these images, so the stubs are never used.
        """
        for lo, hi in self.code_ranges():
            for a in range(lo, hi - 4, 4):
                if self.word(a) != self.THUMB_VENEER:
                    continue
                i = self.dis1(a + 4)
                if i is None:
                    continue
                if i.id == ARM_INS_B and i.cc in (ARM_CC_AL, ARM_CC_INVALID):
                    self.stubs[a] = i.operands[0].imm & 0xFFFFFFFF
                    size = 8
                else:
                    j = self.dis1(a + 8)
                    if j is None or j.id != ARM_INS_BL:
                        continue
                    self.stubs[a] = j.operands[0].imm & 0xFFFFFFFF
                    size = 20
                self.veneers.update(range(a, a + size, 4))

    def norm(self, v):
        """Map a stored code pointer to the ARM entry it reaches, or None.

        TI's dual-state interworking puts BX PC/NOP in front of a function;
        pointers may name that veneer, with or without the Thumb bit.
        """
        for cand in ((v & ~1), v) if v & 1 else (v,):
            if cand & 3 == 0 and any(lo <= cand < hi for lo, hi in self.code_ranges()):
                if cand in self.stubs:
                    return self.stubs[cand]
                if not v & 1:
                    return cand
        return None

    def pointers(self):
        """Every aligned word that points at an instruction-looking address."""
        refs = {}
        for s in self.code_segs:
            blob = self.mem[s.addr]
            start = (-s.addr) & 3
            for o in range(start, len(blob) - 3, 4):
                v = self.norm(struct.unpack_from("<I", blob, o)[0])
                if v is not None:
                    refs.setdefault(v, []).append(s.addr + o)
        for dst, b in fwimage.cinit_records(self.img):
            for o in range(0, len(b) - 3, 4):
                v = self.norm(struct.unpack_from("<I", b, o)[0])
                if v is not None:
                    refs.setdefault(v, []).append(dst + o)
        return refs

    PROLOGUE = re.compile(r"^(push|stmdb)")

    def looks_like_start(self, a):
        """A function start: valid ARMv4 code after a terminator or pool word."""
        i = self.dis1(a)
        if i is None or not ARMV4_OK.match(i.mnemonic):
            return False
        run = 0
        for k in range(12):
            j = self.dis1(a + 4 * k)
            if j is None or not ARMV4_OK.match(j.mnemonic):
                return False
            run += 1
            if j.mnemonic == "bx" or (j.mnemonic in ("pop", "ldm") and "pc" in j.op_str) \
                    or (j.mnemonic == "b") or (j.mnemonic == "ldr" and j.op_str.startswith("pc")):
                return True
        return run == 12


def run(key):
    img = fwimage.IMAGES[key]
    s = Scan(img)
    seeds = [(img.entry, "entry")]
    if key.endswith("app"):
        # _c_int00 calls these through "add r0,r0,#1 / mov pc,r0"
        d = img.raw()
        for lit in (0x10058, 0x1005C):
            seeds.append((struct.unpack_from("<I", d, lit)[0], "entry"))
    else:
        for v in range(4, 0x80, 4):
            seeds.append((v, "vector"))
    s.walk(seeds)
    # function pointers held in data
    while True:
        before = len(s.funcs)
        for v, where in s.pointers().items():
            if v in s.funcs or v in s.insn or v in s.data:
                continue
            if s.looks_like_start(v):
                s.walk([(v, "pointer")])
        # code after a gap: prologue-shaped starts
        for lo, hi in s.gaps():
            a = lo
            while a < hi:
                i = s.dis1(a)
                if i is not None and a not in s.insn and a not in s.data and (
                        (i.mnemonic in ("push", "stmdb") and "lr" in i.op_str) or
                        (a == lo and s.looks_like_start(a) and s.word(a) not in (0, 0xFFFFFFFF, 0xA0000000)
                         and (s.word(a) >> 28) == 0xE)):
                    if s.looks_like_start(a):
                        s.walk([(a, "sweep")])
                a += 4
        if len(s.funcs) == before:
            break
    return s


def summary(s: Scan):
    tot = sum(hi - lo for lo, hi in s.code_ranges())
    gaps = s.gaps()
    miss = sum(b - a for a, b in gaps)
    print(f"{s.img.key}: {len(s.funcs)} functions, {len(s.insn)} insns, {len(s.data)} pool/table words, "
          f"{len(s.calls)} direct calls, {len(s.indirect)} indirect, {len(s.switches)} switches, "
          f"{len(s.stubs)} dead thumb stubs; "
          f"code range {tot:#x} bytes, unexplained {miss:#x} ({100 * miss / tot:.1f}%) in {len(gaps)} gaps")
    why = {}
    for w in s.funcs.values():
        k = "call" if "call" in w else sorted(w)[0]
        why[k] = why.get(k, 0) + 1
    print("   found by:", why)
    big = sorted(gaps, key=lambda g: g[0] - g[1])[:12]
    print("   largest gaps:", ", ".join(f"{a:x}-{b:x}" for a, b in big))


def main():
    args = sys.argv[1:]
    out = None
    if "--json" in args:
        k = args.index("--json")
        out = args[k + 1]
        del args[k:k + 2]
    res = {}
    for key in args or fwimage.IMAGES:
        s = run(key)
        summary(s)
        res[key] = {
            "functions": {f"{a:08x}": sorted(w) for a, w in sorted(s.funcs.items())},
            "switches": {f"{a:08x}": [f"{t:08x}" for t in ts] for a, ts in sorted(s.switches.items())},
            "stubs": {f"{a:08x}": f"{t:08x}" for a, t in sorted(s.stubs.items())},
            "gaps": [[f"{a:08x}", f"{b:08x}"] for a, b in s.gaps()],
        }
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main()
