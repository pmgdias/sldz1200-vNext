"""Small TMS320C54x interpreter for the DSP programs in the firmware.

Instruction-accurate (not cycle-accurate).  Each instruction is turned into a
Python function on first use.  Calls to on-chip ROM (>= 0xF000) go to Python
hooks.  Semantics follow SPRU172C.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import c54x  # noqa: E402
import dspscan  # noqa: E402

M40 = (1 << 40) - 1


def s40(x):
    x &= M40
    return x - (1 << 40) if x >> 39 else x


def s16(x):
    return x - 65536 if x & 0x8000 else x


class Halt(Exception):
    pass


class CPU:
    def __init__(self, prog):
        self.p = dspscan.Program(prog)
        self.D = [0] * 65536
        for a, w, src, ld in self.p.sections:
            if ld:
                self.D[a:a + len(w)] = w
        self.A = self.B = 0
        self.TC = self.C = self.OVA = self.OVB = 0
        self.DP = self.ARP = 0
        self.BRAF = self.CPL = self.HM = self.OVM = self.C16 = self.FRCT = self.CMPT = 0
        self.XF = self.INTM = self.SXM = 1
        self.ASM = 0
        self.PMST = 0x7FA8
        self.IFR = 0
        self.hooks = {}
        self.portw = {}
        self.portr = {}
        self.ops = {}
        self.count = 0
        self.trace = None
        self.watch = {}
        self.prof = None
        self.tick = None

    # -- registers -------------------------------------------------------
    def getst1(self):
        return (self.BRAF << 15 | self.CPL << 14 | self.XF << 13 | self.HM << 12 | self.INTM << 11 | self.OVM << 9 |
                self.SXM << 8 | self.C16 << 7 | self.FRCT << 6 | self.CMPT << 5 | self.ASM & 31)

    def setst1(self, v):
        self.BRAF, self.CPL, self.XF, self.HM = v >> 15 & 1, v >> 14 & 1, v >> 13 & 1, v >> 12 & 1
        self.INTM, self.OVM, self.SXM = v >> 11 & 1, v >> 9 & 1, v >> 8 & 1
        self.C16, self.FRCT, self.CMPT = v >> 7 & 1, v >> 6 & 1, v >> 5 & 1
        a = v & 31
        self.ASM = a - 32 if a & 16 else a

    def rd(self, a):
        if a >= 0x60:
            return self.D[a]
        if a >= 0x20:
            return self.rdper(a)
        if a == 8:
            return self.A & 0xFFFF
        if a == 9:
            return self.A >> 16 & 0xFFFF
        if a == 10:
            return self.A >> 32 & 0xFF
        if a == 11:
            return self.B & 0xFFFF
        if a == 12:
            return self.B >> 16 & 0xFFFF
        if a == 13:
            return self.B >> 32 & 0xFF
        if a == 6:
            return self.ARP << 13 | self.TC << 12 | self.C << 11 | self.OVA << 10 | self.OVB << 9 | self.DP
        if a == 7:
            return self.getst1()
        if a == 0x1D:
            return self.PMST
        if a == 1:
            return self.IFR
        return self.D[a]

    def wr(self, a, v):
        v &= 0xFFFF
        if a >= 0x60:
            self.D[a] = v
            if a in self.watch:
                self.watch[a](self, a, v)
            return
        if a >= 0x20:
            return self.wrper(a, v)
        if a == 8:
            self.A = s40(self.A & ~0xFFFF | v)
        elif a == 9:
            self.A = s40(self.A & ~0xFFFF0000 | v << 16)
        elif a == 10:
            self.A = s40(self.A & 0xFFFFFFFF | (v & 0xFF) << 32)
        elif a == 11:
            self.B = s40(self.B & ~0xFFFF | v)
        elif a == 12:
            self.B = s40(self.B & ~0xFFFF0000 | v << 16)
        elif a == 13:
            self.B = s40(self.B & 0xFFFFFFFF | (v & 0xFF) << 32)
        elif a == 6:
            self.ARP, self.TC, self.C, self.OVA, self.OVB, self.DP = v >> 13, v >> 12 & 1, v >> 11 & 1, v >> 10 & 1, v >> 9 & 1, v & 0x1FF
        elif a == 7:
            self.setst1(v)
        elif a == 0x1D:
            self.PMST = v
        elif a == 1:
            self.IFR &= ~v
        else:
            self.D[a] = v

    def rdper(self, a):
        return self.D[a]

    def wrper(self, a, v):
        self.D[a] = v

    # -- arithmetic ------------------------------------------------------
    def fin(self, x, acc):
        """Finish an ALU/MAC result: 32-bit overflow flag and OVM saturation."""
        if x > 0x7FFFFFFF or x < -0x80000000:
            if acc:
                self.OVB = 1
            else:
                self.OVA = 1
            if self.OVM:
                return 0x7FFFFFFF if x > 0 else -0x80000000
            return s40(x)
        return x

    def sh(self, x, n):
        """40-bit shift; right shifts and sign extension follow SXM."""
        if n >= 0:
            x = (x << n) & M40
            if self.SXM:
                return x - (1 << 40) if x >> 39 else x
            return s40(x)
        if self.SXM:
            return x >> -n
        return s40((x & M40) >> -n)

    def shl(self, v, n):
        """Shift of a memory operand already sign- or zero-extended."""
        return s40(v << n) if n >= 0 else v >> -n

    def store(self, x):
        """Apply PMST.SST saturation to a shifted value about to be stored."""
        if self.PMST & 1:
            if self.SXM:
                return 0x7FFFFFFF if x > 0x7FFFFFFF else -0x80000000 if x < -0x80000000 else x
            x &= M40
            return 0xFFFFFFFF if x > 0xFFFFFFFF else x
        return x

    def circ(self, a, step):
        bk = self.D[0x19]
        if bk == 0:
            return a + step & 0xFFFF
        n = bk.bit_length()
        base = a >> n << n
        i = a - base + step
        if i >= bk:
            i -= bk
        elif i < 0:
            i += bk
        return base + i & 0xFFFF

    def lrd(self, a):
        """32-bit read; sign extension follows SXM."""
        v = self.rd(a) << 16 | self.rd(a ^ 1)
        return v - (1 << 32) if v >> 31 and self.SXM else v

    def lwr(self, a, x):
        x = self.store(x)
        self.wr(a, x >> 16)
        self.wr(a ^ 1, x)

    def push(self, v):
        self.D[0x18] = sp = self.D[0x18] - 1 & 0xFFFF
        self.D[sp] = v & 0xFFFF

    def pop(self):
        sp = self.D[0x18]
        self.D[0x18] = sp + 1 & 0xFFFF
        return self.D[sp]

    # -- code generation --------------------------------------------------
    CC = {"AEQ": "s.A==0", "ANEQ": "s.A!=0", "ALT": "s.A<0", "ALEQ": "s.A<=0", "AGT": "s.A>0", "AGEQ": "s.A>=0",
          "BEQ": "s.B==0", "BNEQ": "s.B!=0", "BLT": "s.B<0", "BLEQ": "s.B<=0", "BGT": "s.B>0", "BGEQ": "s.B>=0",
          "TC": "s.TC", "NTC": "not s.TC", "C": "s.C", "NC": "not s.C", "UNC": "True",
          "AOV": "s.OVA", "ANOV": "not s.OVA", "BOV": "s.OVB", "BNOV": "not s.OVB"}

    def smem(self, w0, ext, long=False):
        """Return (lines before, address variable, lines after, words used)."""
        lo = w0 & 0xFF
        if not lo & 0x80:
            return [f"a=(D[0x18]+{lo})&0xFFFF if s.CPL else s.DP<<7|{lo}"], "a", [], 0
        m, r = lo >> 3 & 15, 0x10 + (lo & 7)
        st = 2 if long else 1
        if m == 0:
            return [f"a=D[{r}]"], "a", [], 0
        if m in (1, 2):
            return [f"a=D[{r}]", f"D[{r}]=(a{'-' if m == 1 else '+'}{st})&0xFFFF"], "a", [], 0
        if m == 3:
            return [f"a=D[{r}]=(D[{r}]+{st})&0xFFFF"], "a", [], 0
        if m in (5, 6):
            return [f"a=D[{r}]", f"D[{r}]=(a{'-' if m == 5 else '+'}D[16])&0xFFFF"], "a", [], 0
        if m in (8, 10):
            return [f"a=D[{r}]", f"D[{r}]=s.circ(a,{-st if m == 8 else st})"], "a", [], 0
        if m in (9, 11):
            return [f"a=D[{r}]", f"D[{r}]=s.circ(a,{'-' if m == 9 else ''}s16(D[16]))"], "a", [], 0
        off = ext - 0x10000 if ext & 0x8000 else ext
        if m == 12:
            return [f"a=(D[{r}]+{off})&0xFFFF"], "a", [], 1
        if m == 13:
            return [f"a=D[{r}]=(D[{r}]+{off})&0xFFFF"], "a", [], 1
        if m == 14:
            return [f"a=D[{r}]=s.circ(D[{r}],{off})"], "a", [], 1
        if m == 15:
            return [f"a={ext}"], "a", [], 1
        raise NotImplementedError(f"mode {m}")

    @staticmethod
    def dual(code, v):
        """Dual operand: AR2-AR5 with modes *AR, *AR-, *AR+, *AR+0%."""
        m, r = code >> 2 & 3, 0x12 + (code & 3)
        L = [f"{v}=D[{r}]"]
        if m == 1:
            L.append(f"D[{r}]=({v}-1)&0xFFFF")
        elif m == 2:
            L.append(f"D[{r}]=({v}+1)&0xFFFF")
        elif m == 3:
            L.append(f"D[{r}]=s.circ({v},s16(D[16]))")
        return L

    def gen(self, pc):
        D = self.D
        w = [D[pc], D[pc + 1 & 0xFFFF], D[pc + 2 & 0xFFFF]]
        i = c54x.decode(w, pc)
        if i is None:
            raise Halt(f"illegal instruction {w[0]:04x} at {pc:04x}")
        w0 = w[0]
        r = c54x.lookup(w0)
        form = r[2]
        n = 1
        L = []
        addr = None
        is6f = w0 & 0xFF00 == 0x6F00
        if is6f or "{S}" in form or "{L}" in form:
            L2, addr, post, used = self.smem(w0, w[1], "{L}" in form)
            L += L2
            n += used
        d = "AB"[w0 >> 8 & 1]
        sr = "AB"[w0 >> 9 & 1]
        di = w0 >> 8 & 1
        shn = (w0 & 31) - 32 if w0 & 16 else w0 & 31
        sf = w0 & 15
        if is6f:
            e = w[n]
            n += 1
            r2 = next(x for x in c54x.T6F if e & x[0] == x[1])
            form = "6F:" + r2[2]
            d, sr, di = "AB"[e >> 8 & 1], "AB"[e >> 9 & 1], e >> 8 & 1
            shn = (e & 31) - 32 if e & 16 else e & 31
        X = Y = None
        if "{X}" in form:
            L += self.dual(w0 >> 4 & 15, "x")
        if "{Y}" in form:
            L += self.dual(w0 & 15, "y")
        lk = None
        if any("{" + k + "}" in form for k in ("lk", "lks", "pm", "dm", "pa")):
            lk = w[n]
            n += 1
        slk = lk - 0x10000 if lk is not None and lk & 0x8000 else lk
        rs = "(s16(rd(a)) if s.SXM else rd(a))"          # Smem read honouring SXM
        ws = "wr(a,{})"
        nxt = pc + n & 0xFFFF
        J = None      # expression for next pc
        F = form
        A = L.append
        oth = "BA"[di]

        def acc(expr):
            A(f"s.{d}=s.fin({expr},{di})")
        if F == "NOP":
            pass
        elif F == "LD {S},{a}":
            A(f"s.{d}={rs}")
        elif F == "LDU {S},{a}":
            A(f"s.{d}=rd(a)")
        elif F == "LD {S},TS,{a}":
            A("t=D[14]&63; t=t-64 if t&32 else t")
            A(f"s.{d}=s.shl({rs},t)")
        elif F == "LD {S},16,{a}":
            A(f"s.{d}=s40({rs}<<16)")
        elif F == "6F:LD {S},{sh},{a}":
            A(f"s.{d}=s.shl({rs},{shn})")
        elif F == "LD {X},{sf},{a}":
            A(f"s.{d}=s40((s16(rd(x)) if s.SXM else rd(x))<<{sf})")
        elif F == "LD {k8u},{a}":
            A(f"s.{d}={w0 & 0xFF}")
        elif F == "LD {lk},{sf},{a}":
            A(f"s.{d}=s40(({slk} if s.SXM else {lk})<<{sf})")
        elif F == "LD {lk},16,{a}":
            A(f"s.{d}=s40(({slk} if s.SXM else {lk})<<16)")
        elif F in ("LD {s},{sh},{d}",):
            A(f"s.{d}=s.fin(s.sh(s.{sr},{shn}),{di})" if shn > 0 else f"s.{d}=s.sh(s.{sr},{shn})")
        elif F == "SFTA {s},{sh},{d}":
            if shn < 0:
                A(f"s.C=(s.{sr}>>{-shn - 1})&1")
                A(f"s.{d}=s.sh(s.{sr},{shn})")
            else:
                A(f"v=s.{sr}")
                A(f"s.C=(v>>{39 - shn})&1")
                A(f"s.{d}=s.fin(s40(v<<{shn}),{di})")
        elif F == "LD {s},ASM,{d}":
            A(f"s.{d}=s.sh(s.{sr},s.ASM)")
        elif F == "SFTL {s},{sh},{d}":
            A(f"v=s.{sr}&0xFFFFFFFF")
            if shn < 0:
                A(f"s.C=(v>>{-shn - 1})&1")
                A(f"s.{d}=v>>{-shn}")
            elif shn == 0:
                A("s.C=0")
                A(f"s.{d}=v")
            else:
                A(f"s.C=(v>>{32 - shn})&1")
                A(f"s.{d}=(v<<{shn})&0xFFFFFFFF")
        elif F == "LD {S},T":
            A("D[14]=rd(a)")
        elif F == "LD {S},ASM":
            A("t=rd(a)&31; s.ASM=t-32 if t&16 else t")
        elif F == "LD {k5},ASM":
            A(f"s.ASM={shn}")
        elif F == "LD {S},DP":
            A("s.DP=rd(a)&0x1FF")
        elif F == "LD {k9},DP":
            A(f"s.DP={w0 & 0x1FF}")
        elif F == "LD {k3},ARP":
            A(f"s.ARP={w0 & 7}")
        elif F == "LDM {m},{a}":
            A(f"s.{d}=rd({self.mmr(w0)})")
        elif F == "STM {lk},{m}":
            A(f"wr({self.mmr(w0)},{lk})")
        elif F == "ST {lk},{S}":
            A(f"wr(a,{lk})")
        elif F == "ST T,{S}":
            A("wr(a,D[14])")
        elif F == "STL {a},{S}":
            A(f"wr(a,s.store(s.{d}))" )
        elif F == "STH {a},{S}":
            A(f"wr(a,s.store(s.{d})>>16)")
        elif F == "STL {a},ASM,{S}":
            A(f"wr(a,s.store(s.sh(s.{d},s.ASM)))")
        elif F == "STH {a},ASM,{S}":
            A(f"wr(a,s.store(s.sh(s.{d},s.ASM))>>16)")
        elif F == "6F:STL {a},{sh},{S}":
            A(f"wr(a,s.store(s.sh(s.{d},{shn})))")
        elif F == "6F:STH {a},{sh},{S}":
            A(f"wr(a,s.store(s.sh(s.{d},{shn}))>>16)")
        elif F == "STL {a},{sf},{X}":
            A(f"wr(x,s.store(s.sh(s.{d},{sf})))")
        elif F == "STH {a},{sf},{X}":
            A(f"wr(x,s.store(s.sh(s.{d},{sf}))>>16)")
        elif F == "STLM {a},{m}":
            A(f"wr({self.mmr(w0)},s.store(s.{d}))")
        elif F == "DST {a},{L}":
            A(f"s.lwr(a,s.{d})")
        elif F == "DLD {L},{a}":
            A(f"s.{d}=s.lrd(a)")
        elif F == "DADD {L},{s},{d}":
            acc(f"s.{sr}+s.lrd(a)")
        elif F == "DSUB {L},{a}":
            acc(f"s.{d}-s.lrd(a)")
        elif F == "DRSUB {L},{a}":
            acc(f"s.lrd(a)-s.{d}")
        elif F == "PSHM {m}":
            A(f"s.push(rd({self.mmr(w0)}))")
        elif F == "POPM {m}":
            m = self.mmr(w0)
            if m == 0x18:
                A("D[0x18]=D[D[0x18]]")
            else:
                A(f"wr({m},s.pop())")
        elif F == "PSHD {S}":
            A("s.push(rd(a))")
        elif F == "POPD {S}":
            A("wr(a,s.pop())")
        elif F == "FRAME {k8}":
            k = w0 & 0xFF
            A(f"D[0x18]=(D[0x18]+{k - 256 if k & 128 else k})&0xFFFF")
        elif F == "MVDK {S},{dm}":
            A(f"wr({lk},rd(a))")
        elif F == "MVKD {dm},{S}":
            A(f"wr(a,rd({lk}))")
        elif F == "MVDM {dm},{m}":
            A(f"wr({self.mmr(w0)},rd({lk}))")
        elif F == "MVMD {m},{dm}":
            A(f"wr({lk},rd({self.mmr(w0)}))")
        elif F == "MVMM {mx},{my}":
            A(f"D[{(w0 & 15) + 16}]=D[{(w0 >> 4 & 15) + 16}]")
        elif F == "MVDD {X},{Y}":
            A("wr(y,rd(x))")
        elif F == "MAR {S}":
            pass
        elif F in ("ADD {lk},{sf},{s},{d}", "SUB {lk},{sf},{s},{d}"):
            acc(f"s.{sr}{'+' if F[0] == 'A' else '-'}(({slk} if s.SXM else {lk})<<{sf})")
        elif F in ("ADD {lk},16,{s},{d}", "SUB {lk},16,{s},{d}"):
            acc(f"s.{sr}{'+' if F[0] == 'A' else '-'}(({slk} if s.SXM else {lk})<<16)")
        elif F in ("AND {lk},{sf},{s},{d}", "OR {lk},{sf},{s},{d}", "XOR {lk},{sf},{s},{d}"):
            o = {"A": "&", "O": "|", "X": "^"}[F[0]]
            A(f"s.{d}=s40((s.{sr}&M40){o}{lk << sf})")
        elif F in ("AND {lk},16,{s},{d}", "OR {lk},16,{s},{d}", "XOR {lk},16,{s},{d}"):
            o = {"A": "&", "O": "|", "X": "^"}[F[0]]
            A(f"s.{d}=s40((s.{sr}&M40){o}{lk << 16})")
        elif F in ("AND {s},{sh},{d}", "OR {s},{sh},{d}", "XOR {s},{sh},{d}"):
            o = {"A": "&", "O": "|", "X": "^"}[F[0]]
            v = f"((s.{sr}&M40)<<{shn}&M40)" if shn >= 0 else f"((s.{sr}&M40)>>{-shn})"
            A(f"s.{d}=s40((s.{d}&M40){o}{v})")
        elif F in ("AND {S},{a}", "OR {S},{a}", "XOR {S},{a}"):
            o = {"A": "&", "O": "|", "X": "^"}[F[0]]
            A(f"s.{d}=s40((s.{d}&M40){o}rd(a))")
        elif F == "ADD {s},{sh},{d}":
            acc(f"s.{d}+s.sh(s.{sr},{shn})")
        elif F == "SUB {s},{sh},{d}":
            acc(f"s.{d}-s.sh(s.{sr},{shn})")
        elif F == "ADD {S},{a}":
            acc(f"s.{d}+{rs}")
        elif F == "SUB {S},{a}":
            acc(f"s.{d}-{rs}")
        elif F == "ADDS {S},{a}":
            acc(f"s.{d}+rd(a)")
        elif F == "SUBS {S},{a}":
            acc(f"s.{d}-rd(a)")
        elif F == "ADD {S},16,{s},{d}":
            acc(f"s.{sr}+({rs}<<16)")
        elif F == "SUB {S},16,{s},{d}":
            acc(f"s.{sr}-({rs}<<16)")
        elif F == "6F:ADD {S},{sh},{s},{d}":
            acc(f"s.{sr}+s.shl({rs},{shn})")
        elif F == "6F:SUB {S},{sh},{s},{d}":
            acc(f"s.{sr}-s.shl({rs},{shn})")
        elif F == "ADD {X},{sf},{a}":
            acc(f"s.{d}+((s16(rd(x)) if s.SXM else rd(x))<<{sf})")
        elif F == "SUB {X},{sf},{a}":
            acc(f"s.{d}-((s16(rd(x)) if s.SXM else rd(x))<<{sf})")
        elif F == "SUBC {S},{a}":
            A(f"v=s.{d}-({rs}<<15)")
            A(f"s.{d}=s40((v<<1)+1) if v>=0 else s40(s.{d}<<1)")
        elif F == "NEG {s},{d}":
            acc(f"-s.{sr}")
        elif F == "ABS {s},{d}":
            acc(f"abs(s.{sr})")
        elif F == "CMPL {s},{d}":
            A(f"s.{d}=s40(~s.{sr})")
        elif F == "MAX {a}":
            A("s.C=0 if s.A>s.B else 1")
            A(f"s.{d}=s.A if s.A>s.B else s.B")
        elif F == "SAT {a}":
            A(f"v=s.{d}")
            A("if v>0x7FFFFFFF: v=0x7FFFFFFF; s.OV%s=1" % d)
            A("if v<-0x80000000: v=-0x80000000; s.OV%s=1" % d)
            A(f"s.{d}=v")
        elif F == "EXP {a}":
            A(f"v=s.{d}")
            A("v=~v if v<0 else v")
            A(f"D[14]=0 if s.{d}==0 else (39-v.bit_length()-8)&0xFFFF")
        elif F == "NORM {s},{d}":
            A("t=D[14]&63; t=t-64 if t&32 else t")
            acc(f"s.sh(s.{sr},t)")
        elif F == "MPY {S},{a}":
            acc("(s16(D[14])*s16(rd(a)))<<s.FRCT")
        elif F == "MPYU {S},{a}":
            A(f"s.{d}=s40((D[14]*rd(a))<<s.FRCT)")
        elif F == "MAC {S},{a}":
            acc(f"s.{d}+((s16(D[14])*s16(rd(a)))<<s.FRCT)")
        elif F == "MAS {S},{a}":
            acc(f"s.{d}-((s16(D[14])*s16(rd(a)))<<s.FRCT)")
        elif F == "MPY {S},{lks},{a}":
            A("v=D[14]=rd(a)")
            acc(f"(s16(v)*{slk})<<s.FRCT")
        elif F == "MAC {S},{lks},{s},{d}":
            A("v=D[14]=rd(a)")
            acc(f"s.{sr}+((s16(v)*{slk})<<s.FRCT)")
        elif F == "MPY {lks},{a}":
            acc(f"(s16(D[14])*{slk})<<s.FRCT")
        elif F == "MPY {X},{Y},{a}":
            A("v=rd(x); u=rd(y); D[14]=v")
            acc("(s16(v)*s16(u))<<s.FRCT")
        elif F == "MACSU {X},{Y},{a}":
            A("v=rd(x); u=rd(y); D[14]=v")
            acc(f"s.{d}+((v*s16(u))<<s.FRCT)")
        elif F == "MAC {X},{Y},{s},{d}":
            A("v=rd(x); u=rd(y); D[14]=v")
            acc(f"s.{sr}+((s16(v)*s16(u))<<s.FRCT)")
        elif F == "MAS {X},{Y},{s},{d}":
            A("v=rd(x); u=rd(y); D[14]=v")
            acc(f"s.{sr}-((s16(v)*s16(u))<<s.FRCT)")
        elif F == "MASR {X},{Y},{s},{d}":
            A("v=rd(x); u=rd(y); D[14]=v")
            acc(f"s.{sr}-((s16(v)*s16(u))<<s.FRCT)+0x8000")
            A(f"s.{d}&=~0xFFFF")
        elif F == "DELAY {S}":
            A("wr(a+1&0xFFFF,rd(a))")
        elif F == "SQURA {S},{a}":
            A("v=D[14]=rd(a)")
            acc(f"s.{d}+((s16(v)*s16(v))<<s.FRCT)")
        elif F == "POLY {S}":
            A("v=rd(a)")
            A("t=((s16(s.A>>16&0xFFFF)*s16(D[14]))<<s.FRCT)+s.B+0x8000")
            A("s.A=s.fin(t&~0xFFFF,0)")
            A("s.B=s40((s16(v) if s.SXM else v)<<16)")
        elif F.startswith("ST {s},{Y} || ") or F.startswith("LD {X},{a} || "):
            # two operations at a time: both use the values from before
            part, store = F.split("|| ")[1].split()[0], F.startswith("ST")
            A("v=s16(D[x]) if s.SXM else D[x]")
            A("p=(s16(D[14])*s16(D[%s]))<<s.FRCT" % ("x" if store else "y"))
            if store:
                A(f"t=s.store(s.sh(s.{sr},s.ASM))>>16&0xFFFF")
            to, k = (d, di) if store else (oth, 1 - di)
            if F.endswith("{X},T"):
                A("D[14]=v&0xFFFF")
            elif part == "LD":
                A(f"s.{d}=v<<16")
            elif part == "ADD":
                A(f"s.{d}=s.fin(s.{oth}+(v<<16),{di})")
            elif part == "SUB":
                A(f"s.{d}=s.fin((v<<16)-s.{oth},{di})")
            elif part == "MPY":
                A(f"s.{d}=s.fin(p,{di})")
            else:                                                # MAC, MACR, MAS, MASR
                x = f"s.{to}{'+' if part[:3] == 'MAC' else '-'}p"
                A(f"s.{to}=s.fin({x},{k})" if part[-1] != "R" else f"s.{to}=s.fin({x}+0x8000,{k})&~0xFFFF")
            A("D[y]=t" if store else f"s.{d}=v<<16")
        elif F == "MPYA {a}":
            acc("(s16(D[14])*s16(s.A>>16&0xFFFF))<<s.FRCT")
        elif F == "MPYA {S}":
            A("v=D[14]=rd(a)")
            A("s.B=s.fin((s16(v)*s16(s.A>>16&0xFFFF))<<s.FRCT,1)")
        elif F == "MACA {S}":
            A("v=D[14]=rd(a)")
            A("s.B=s.fin(s.B+((s16(v)*s16(s.A>>16&0xFFFF))<<s.FRCT),1)")
        elif F in ("ANDM {lk},{S}", "ORM {lk},{S}", "XORM {lk},{S}"):
            o = {"A": "&", "O": "|", "X": "^"}[F[0]]
            A(f"wr(a,rd(a){o}{lk})")
        elif F == "ADDM {lk},{S}":
            A(f"wr(a,rd(a)+{lk})")
        elif F == "CMPM {S},{lk}":
            A(f"s.TC=1 if rd(a)=={lk} else 0")
        elif F == "BITF {S},{lk}":
            A(f"s.TC=1 if rd(a)&{lk} else 0")
        elif F == "BIT {X},{bt}":
            A(f"s.TC=rd(x)>>{15 - sf}&1")
        elif F == "CMPR {cm},{arx}":
            o = ("==", "<", ">", "!=")[w0 >> 8 & 3]
            A(f"s.TC=1 if D[{0x10 + (w0 & 7)}]{o}D[16] else 0")
        elif F in ("SSBX {st}", "RSBX {st}"):
            reg, bit, v = w0 >> 9 & 1, w0 & 15, 1 if F[0] == "S" else 0
            if reg:
                nm = c54x.ST1.get(bit)
                if nm is None:
                    raise NotImplementedError("ST1 bit")
                A(f"s.{nm}={v}")
            else:
                nm = c54x.ST0.get(bit)
                A(f"s.{nm}={v}" if nm else "raise NotImplementedError('ST0 bit')")
        elif F == "STRCD {X},{c4}":
            A(f"if {self.CC[c54x.CC4[w0 & 15]]}: wr(x,D[14])")
        elif F == "PORTR {pa},{S}":
            A(f"wr(a,s.inport({lk}))")
        elif F == "PORTW {S},{pa}":
            A(f"s.outport({lk},rd(a))")
        elif F == "READA {S}":
            A("wr(a,D[s.A&0xFFFF])")
        elif F == "WRITA {S}":
            A("D[s.A&0xFFFF]=rd(a)")
        # -- control flow --------------------------------------------------
        elif F in ("B {pm}", "BD {pm}"):
            J = str(lk)
        elif F in ("BC {pm},{cc}", "BCD {pm},{cc}"):
            J = f"{lk} if {self.cond(w0)} else {{next}}"
        elif F in ("BANZ {pm},{S}", "BANZD {pm},{S}"):
            J = f"{lk} if a else {{next}}"
        elif F in ("CALL {pm}", "CALLD {pm}"):
            J = "CALL " + str(lk)
        elif F == "CALA {a}":
            J = f"CALL s.{d}&0xFFFF"
        elif F == "BACC {a}":
            J = f"s.{d}&0xFFFF"
        elif F in ("RET", "RETD"):
            J = "RET"
        elif F == "RETE":
            A("s.INTM=0")
            J = "RET"
        elif F == "RC {cc}":
            J = f"s.pop() if {self.cond(w0)} else {{next}}"
        elif F == "XC {xn},{cc}":
            k = (w0 >> 9 & 1) + 1
            J = f"{{next}} if {self.cond(w0)} else {pc + 1 + k}"
        elif F in ("RPT {k8u}", "RPT {lk}", "RPT {S}"):
            c = str(w0 & 0xFF) if F == "RPT {k8u}" else str(lk) if F == "RPT {lk}" else "rd(a)"
            A(f"return s.rpt({nxt},{c}+1)")
        elif F in ("RPTB {pm}", "RPTBD {pm}"):
            pass
        else:
            raise NotImplementedError(f"{F} at {pc:04x}")

        flow = r[4].split()
        delayed = "d" in flow[1:]
        body = L
        if F.startswith("RPTB"):
            st = nxt + (2 if delayed else 0)
            body.append(f"s.BRAF=1; D[0x1B]={st}; D[0x1C]={lk}")
            self.ends.add(lk + 1 & 0xFFFF)
        if J is None:
            if not F.startswith("RPT ") and F != "RPT":
                body.append(f"return {nxt}")
        else:
            aft = nxt + (2 if delayed else 0) & 0xFFFF
            if delayed:
                # evaluate the target first, then run the two delay words
                if J == "RET":
                    body.append("j=s.pop()")
                elif J.startswith("CALL "):
                    body.append(f"j={J[5:]}; s.push({aft})")
                else:
                    body.append("j=" + J.format(next=aft))
                body.append(f"s.slots({nxt})")
                body.append("return j")
            elif J == "RET":
                body.append("return s.pop()")
            elif J.startswith("CALL "):
                body.append(f"j={J[5:]}; s.push({aft}); return j")
            else:
                body.append("return " + J.format(next=aft))
        src = "def op(s,D,rd,wr):\n    " + "\n    ".join(body or ["pass"])
        g = {"s16": s16, "s40": s40, "M40": M40}
        try:
            exec(src, g)
        except SyntaxError:
            print(src)
            raise
        return g["op"], n, i

    ends = set()

    def cond(self, w0):
        c = c54x.cond(w0 & 0xFF)
        return " and ".join("(" + self.CC[x] + ")" for x in c.split(","))

    @staticmethod
    def mmr(w0):
        lo = w0 & 0xFF
        if lo & 0x80:
            raise NotImplementedError("indirect MMR")
        return lo

    def op(self, pc):
        o = self.ops.get(pc)
        if o is None:
            o = self.ops[pc] = self.gen(pc)
        return o

    def slots(self, pc):
        end = pc + 2
        while pc < end:
            f, n, i = self.op(pc)
            nx = f(self, self.D, self.rd, self.wr)
            self.count += 1
            if i.mn == "XC":
                pc = nx
                continue
            if nx != pc + n:
                raise Halt(f"flow in delay slot at {pc:04x}")
            pc += n

    def rpt(self, pc, k):
        f, n, i = self.op(pc)
        self.count += k
        if i.mn in ("READA", "WRITA"):
            a0 = self.A
            for j in range(k):
                self.A = a0 + j
                f(self, self.D, self.rd, self.wr)
            self.A = a0
        else:
            D, rd, wr = self.D, self.rd, self.wr
            for j in range(k):
                f(self, D, rd, wr)
        return pc + n

    def inport(self, p):
        return self.portr.get(p, 0) if not callable(self.portr.get(p)) else self.portr[p]()

    def outport(self, p, v):
        h = self.portw.get(p)
        if h:
            h(v)

    def irq(self, bit, vec):
        self.IFR |= 1 << bit

    def run(self, pc, stop=None, limit=50_000_000):
        D, rd, wr = self.D, self.rd, self.wr
        ops = self.ops
        c0 = self.count
        while True:
            if pc == stop:
                return pc
            if self.IFR and not self.INTM:
                m = self.IFR & D[0]
                if m:
                    b = (m & -m).bit_length() - 1
                    self.IFR &= ~(1 << b)
                    self.push(pc)
                    self.INTM = 1
                    pc = 0x7F80 + 4 * (16 + b)
            if pc >= 0xF000:
                h = self.hooks.get(pc)
                if h is None:
                    raise Halt(f"call to ROM {pc:04x} from {self.D[self.D[0x18]]:04x}")
                h(self)
                pc = self.pop()
                continue
            o = ops.get(pc) or self.op(pc)
            if self.prof is not None:
                self.prof[pc] = self.prof.get(pc, 0) + 1
            if self.trace:
                self.trace(self, pc, o[2])
            pc = o[0](self, D, rd, wr)
            self.count += 1
            if self.tick and not self.count & 0xFF:
                self.tick(self)
            if self.BRAF and pc in self.ends and pc == (D[0x1C] + 1 & 0xFFFF):
                brc = D[0x1A]
                if brc:
                    D[0x1A] = brc - 1
                    pc = D[0x1B]
                else:
                    self.BRAF = 0
            if self.count - c0 > limit:
                raise Halt(f"instruction limit at {pc:04x}")

    def call(self, f, a=0, *args, cpl=1, limit=50_000_000):
        """Call a compiled function: first argument in A, the rest on the stack."""
        D = self.D
        sp0 = D[0x18]
        D[0x18] = sp = sp0 - len(args) - 2 & 0xFFFE
        for k, v in enumerate(args):
            D[sp + k] = v & 0xFFFF
        self.A = s40(a)
        self.CPL = cpl
        self.push(0xEEEE)
        self.run(f, stop=0xEEEE, limit=limit)
        D[0x18] = sp0
        return self.A

    def cinit(self):
        for a, v in self.p.cinit:
            self.D[a:a + len(v)] = v
