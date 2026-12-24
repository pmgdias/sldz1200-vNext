"""Disassemble the six TMS320C54x programs embedded in the firmware.

    python dspscan.py                     summary of every program
    python dspscan.py --out <dir>         write annotated listings and tables

Code layout is simple: the TI C54x compiler places functions back to back with
no data in between, so each code section is decoded from its first word and the
result is cross-checked against call targets, branch targets and pointers.
"""
from __future__ import annotations

import os
import struct
import sys
from collections import defaultdict

import c54x
import fwimage
import symbols

# name -> (image, flash address of the section table)
PROGRAMS = {
    "md_dsp_mp3": ("md_app", 0x0011A3D4),
    "md_dsp_mp3b": ("md_app", 0x00124230),
    "md_dsp_aac": ("md_app", 0x0012CE94),
    "md_dsp_alt": ("md_app", 0x00132B5C),
    "sc_dsp_fx": ("sc_app", 0x0021396C),
    "sc_dsp_mp3": ("sc_app", 0x0020C274),
}


class Program:
    def __init__(self, name):
        self.name = name
        key, table = PROGRAMS[name]
        d = fwimage.IMAGES[key].raw()
        o = table - fwimage.FLASH_BASE
        self.sections = []     # (dsp address, words, flash source, loaded?)
        while True:
            dst, n, src = struct.unpack_from("<III", d, o)
            o += 12
            if src == 0:
                break
            w = list(struct.unpack_from(f"<{n}H", d, src - fwimage.FLASH_BASE))
            self.sections.append((dst, w, src, 0x7F < dst < 0x8000))
        ident = next((w for a, w, _, ld in self.sections if not ld and a == 0), [])
        self.ident = "".join(chr(x) if 32 <= x < 127 else "|" for x in ident).strip("|")
        self.mem = {}
        for a, w, _, ld in self.sections:
            if ld:
                for i, x in enumerate(w):
                    self.mem[a + i] = x
        self.sym = {r["addr"]: r for r in symbols.load(name)}
        self.vectors = next(a for a, w, _, ld in self.sections if a == 0x7F80)
        self._find_code()
        self._cinit()
        self._functions()
        self._modes()

    # -- code sections ----------------------------------------------------
    def _plausible(self, a, w):
        """Share of words covered by valid, commonly used instructions."""
        i = ok = tot = 0
        while i < len(w):
            ins = c54x.decode(w[i:i + 3] + [0, 0], a + i)
            if ins is None:
                tot += 1
                i += 1
                continue
            ok += ins.size
            tot += ins.size
            i += ins.size
        return ok / max(tot, 1)

    def _find_code(self):
        self.insn = {}
        self.code = []
        for a, w, src, ld in self.sections:
            if not ld or len(w) < 16:
                continue
            nret = sum(1 for x in w if x in (0xFC00, 0xFE00, 0xF4EB, 0xF6EB, 0xF4E4, 0xF6E4, 0xF495))
            entry = a == 0x7F80 or w[:2] == [0xF6BE, 0xEEFF]
            if entry or (nret >= max(3, len(w) // 400) and self._plausible(a, w) > 0.985
                         and any(x in (0xF074, 0xF274) for x in w)) or w[0] == 0x4918:
                self.code.append((a, a + len(w)))
        for lo, hi in self.code:
            a = lo
            while a < hi:
                ins = c54x.decode([self.mem.get(a + k, 0) for k in range(3)], a, True, self.dname, self.pname)
                if ins is None:
                    a += 1
                    continue
                self.insn[a] = ins
                a += ins.size

    def is_code(self, a):
        return any(lo <= a < hi for lo, hi in self.code)

    def dname(self, a):
        r = self.sym.get(a)
        return r["name"] if r else None

    def pname(self, a):
        r = self.sym.get(a)
        return r["name"] if r else (f"f_{a:04x}" if a in getattr(self, "funcs", {}) else None)

    # -- initialised data -------------------------------------------------
    def _cinit(self):
        self.cinit = []
        self.cinit_at = None
        for a, w, src, ld in self.sections:
            if not ld or self.is_code(a) or len(w) < 8:
                continue
            i, recs = 0, []
            while i < len(w):
                n = w[i]
                if n == 0:
                    break
                if n > 0x400 or i + 2 + n > len(w) or not 0x60 <= w[i + 1] < 0x8000:
                    recs = []
                    break
                recs.append((w[i + 1], w[i + 2:i + 2 + n]))
                i += 2 + n
            if len(recs) > max(4, len(self.cinit)) and i >= len(w) - 4:
                self.cinit, self.cinit_at = recs, a
        for a, v in self.cinit:
            for k, x in enumerate(v):
                self.mem.setdefault(a + k, x)

    # -- functions --------------------------------------------------------
    def _functions(self):
        self.funcs = defaultdict(set)
        self.calls = defaultdict(set)
        self.jumps = defaultdict(set)
        self.dref = defaultdict(set)
        for v in range(0x7F80, 0x8000, 4):
            for k in range(4):
                i = self.insn.get(v + k)
                if i and i.target is not None and i.flow in ("jmp", "call") and self.is_code(i.target):
                    self.funcs[i.target].add(f"vector {(v - 0x7F80) // 4}")
        for a, i in self.insn.items():
            if i.target is not None:
                if i.flow in ("call", "ccall") and i.target in self.insn:
                    self.funcs[i.target].add("call")
                    self.calls[i.target].add(a)
                elif i.flow in ("jmp", "cbr"):
                    self.jumps[i.target].add(a)
            for d in i.data:
                self.dref[d].add(a)
        for d, vals in self.cinit:
            for k, x in enumerate(vals):
                if x in self.insn and self._after_end(x) and x > 0x100:
                    self.funcs[x].add(f"pointer @{d + k:04x}")
        for a, i in self.insn.items():
            if i.mn in ("ST", "STM", "LD") and i.imm in self.insn and self._after_end(i.imm) and i.imm > 0x100:
                self.funcs[i.imm].add(f"pointer in code @{a:04x}")
        for lo, hi in self.code:
            if lo != 0x7F80:
                self.funcs[lo].add("section start")
        # code after an unconditional end that nothing branches to
        for a in sorted(self.insn):
            if a not in self.funcs and self._after_end(a) and not self.jumps.get(a) and self.mem.get(a) != 0xF495 \
                    and not 0x7F80 <= a < 0x8000:
                self.funcs[a].add("after return")
        self.order = sorted(self.funcs)
        ends = self.order[1:] + [0x10000]
        self.end = {}
        for f, e in zip(self.order, ends):
            hi = next(h for l, h in self.code if l <= f < h)
            self.end[f] = min(e, hi)
        self.callees = defaultdict(set)
        self.callers = defaultdict(set)
        for t, srcs in self.calls.items():
            for s in srcs:
                f = self.func_of(s)
                if f is not None:
                    self.callees[f].add(t)
                    self.callers[t].add(f)

    # -- addressing mode --------------------------------------------------
    def _modes(self):
        """Work out CPL and DP at every instruction.

        TI C code runs with CPL=1 (direct operands are stack-relative); DSP/BIOS
        assembly runs with CPL=0 and a page set by LD #k,DP.  States follow the
        code and calls from the reset vector; functions reached only through
        pointers start from what their own first instructions imply.
        """
        state = {}
        entry = {}

        def flow(f, st):
            work = [(f, st)]
            while work:
                a, (cpl, dp) = work.pop()
                pend = None
                slots = 0
                while a in self.insn:
                    if a in state:
                        break
                    state[a] = (cpl, dp)
                    i = self.insn[a]
                    if i.text == "SSBX CPL":
                        cpl = True
                    elif i.text == "RSBX CPL":
                        cpl = False
                    elif i.mn == "LD" and i.text.endswith(",DP"):
                        dp = i.words[0] & 0x1FF if i.words[0] >> 9 == 0x75 else None
                    if i.flow in ("jmp", "cbr") and i.target in self.insn:
                        work.append((i.target, (cpl, dp)))
                    if i.flow in ("call", "ccall") and i.target in self.insn and i.target not in entry:
                        entry[i.target] = (cpl, None if cpl else dp)
                        todo.append(i.target)
                    if pend is None and i.flow in ("jmp", "ret", "ijmp"):
                        if not i.delayed:
                            break
                        pend, slots = i, 2
                    elif pend is not None:
                        slots -= i.size
                        if slots <= 0:
                            break
                    a += i.size

        def guess(f):
            a = f
            while a < self.end[f]:
                i = self.insn.get(a)
                if i is None:
                    a += 1
                    continue
                if i.mn == "FRAME" or i.text == "SSBX CPL" or (i.mn == "PSHM" and i.text[5:] in ("AR1", "AR6", "AR7")):
                    return True, None
                if (i.mn == "LD" and i.text.endswith(",DP")) or i.text == "RSBX CPL":
                    return False, None
                a += i.size
            return True, None

        todo = []
        start = [f for f in self.order if "vector 0" in self.funcs[f]]
        for f in start:
            entry[f] = (False, None)
        todo += start
        rest = list(self.order)
        while todo or rest:
            if todo:
                f = todo.pop()
            else:
                f = rest.pop(0)
                if f in state:
                    continue
                entry.setdefault(f, guess(f))
            if f not in state:
                flow(f, entry[f])
        self.mode = state
        for d in list(self.dref):
            self.dref[d].clear()
        for a in list(self.insn):
            cpl, dp = state.get(a, (True, None))
            i = self.insn[a] = c54x.decode([self.mem.get(a + k, 0) for k in range(3)], a, cpl, self.dname, self.pname, dp)
            for d in i.data:
                self.dref[d].add(a)

    def func_of(self, a):
        import bisect
        k = bisect.bisect_right(self.order, a) - 1
        return self.order[k] if k >= 0 and a < self.end[self.order[k]] else None

    def _after_end(self, a):
        """True when the instruction before a unconditionally leaves the function."""
        def prev(x):
            for s in (1, 2, 3):
                p = self.insn.get(x - s)
                if p and p.size == s:
                    return p
            return None
        p = prev(a)
        if p is None:
            return True
        if p.flow in ("ret", "jmp", "ijmp") and not p.delayed:
            return True
        q, used = p, 0
        while q is not None and used < 3:
            if q.delayed and q.flow in ("ret", "jmp", "ijmp") and used == 2:
                return True
            used += q.size
            q = prev(q.addr)
        return False

    def fname(self, a):
        r = self.sym.get(a)
        return r["name"] if r else f"f_{a:04x}"

    # -- output -----------------------------------------------------------
    def listing(self):
        out = [f"; {self.name}: {self.ident}",
               "; address  words           instruction                          meaning",
               "; *SP(n) = stack-relative (CPL=1); @(addr) = data page known; @n = page unknown (CPL=0).",
               "; '|' marks instructions in the delay slots of the branch/call/return above them.", ""]
        loops = {}
        for a, i in self.insn.items():
            if i.flow == "rptb":
                loops[i.target] = a
        for f in self.order:
            why = ", ".join(sorted(self.funcs[f]))
            out.append("")
            out.append(f"; ======== {self.fname(f)}  @{f:04x}-{self.end[f]:04x}  ({why})")
            if f in self.sym and self.sym[f].get("comment"):
                out.append(f";   {self.sym[f]['comment']}")
            if self.callers.get(f):
                out.append(";   called by " + ", ".join(self.fname(x) for x in sorted(self.callers[f])))
            if self.callees.get(f):
                out.append(";   calls " + ", ".join(self.fname(x) for x in sorted(self.callees[f])))
            a, slot = f, 0
            while a < self.end[f]:
                i = self.insn.get(a)
                if i is None:
                    out.append(f"{a:04x}  {self.mem.get(a, 0):04x}            .word")
                    a += 1
                    continue
                if self.jumps.get(a):
                    out.append(f"L_{a:04x}:")
                mark = "|" if slot > 0 else " "
                w = " ".join(f"{x:04x}" for x in i.words)
                end = f"   <- end of block repeat started at {loops[a + i.size - 1]:04x}" if a + i.size - 1 in loops else ""
                txt = i.text.replace("0x", "L_", 1) if i.flow in ("jmp", "cbr") and i.target in self.insn \
                    and i.target not in self.funcs else i.text
                out.append(f"{a:04x}  {w:15s}{mark} {txt:36s} ; {i.expr}{end}")
                slot = 2 if i.delayed else max(0, slot - i.size)
                a += i.size
        return "\n".join(out) + "\n"

    def data_dump(self):
        out = [f"; {self.name}: data sections and .cinit values", ""]
        for a, w, src, ld in self.sections:
            tag = "" if ld else "  (not loaded)"
            if self.is_code(a) and ld:
                out.append(f"; section {a:04x}-{a + len(w):04x} CODE   from flash {src:08x}")
                continue
            out.append(f"\n; section {a:04x}-{a + len(w):04x} data ({len(w)} words) from flash {src:08x}{tag}")
            if a == self.cinit_at:
                out.append(";   .cinit table, decoded below")
                continue
            for k in range(0, len(w), 16):
                row = w[k:k + 16]
                if k and row == w[k - 16:k] and len(row) == 16:
                    if out[-1] != "      *":
                        out.append("      *")
                    continue
                out.append(f"{a + k:04x}  " + " ".join(f"{x:04x}" for x in row))
        out.append(f"\n; .cinit at {self.cinit_at and hex(self.cinit_at)}: {len(self.cinit)} records  address: values")
        for a, v in self.cinit:
            nm = self.dname(a)
            for k in range(0, len(v), 16):
                out.append(f"{a + k:04x}  " + " ".join(f"{x:04x}" for x in v[k:k + 16]) + (f"   ; {nm}" if nm and not k else ""))
        out.append("\n; data addresses used as *(addr) operands: address (value at start) <- functions")
        for d in sorted(d for d in self.dref if self.dref[d]):
            if d < 0x60:
                nm = c54x.MMR.get(d) or c54x.PERIPH.get(d) or f"mmr_{d:02x}"
            else:
                nm = self.dname(d) or ""
            fs = sorted({self.func_of(x) for x in self.dref[d]} - {None})
            v = f"={self.mem[d]:04x}" if d in self.mem else ""
            out.append(f"{d:04x} {nm}{v} <- " + " ".join(self.fname(x) for x in fs))
        return "\n".join(out) + "\n"

    def summary(self):
        nc = sum(h - l for l, h in self.code)
        ni = sum(i.size for i in self.insn.values())
        print(f"{self.name}: {self.ident}")
        print("    code " + ", ".join(f"{l:04x}-{h:04x}" for l, h in self.code) +
              f"; {nc} words, {ni} decoded ({100 * ni / nc:.1f}%), {len(self.insn)} instructions, {len(self.funcs)} functions, "
              f".cinit @{self.cinit_at and hex(self.cinit_at)} {len(self.cinit)} records")


if __name__ == "__main__":
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    for nm in PROGRAMS:
        p = Program(nm)
        p.summary()
        if out:
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, nm + ".asm"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(p.listing())
            with open(os.path.join(out, nm + ".data.txt"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(p.data_dump())
