"""TMS320C54x disassembler with an algebraic reading of every instruction.

Written from TI's public instruction set reference (SPRU172C).  decode() returns
the size in words, the mnemonic form, a C-like description and flow information.
`python c54x.py --selftest <oracle.tsv>` compares all 65,536 first words with a
listing produced by GNU binutils' tic54x disassembler (see docs).
"""
from __future__ import annotations

from dataclasses import dataclass, field

MMR = {0: "IMR", 1: "IFR", 6: "ST0", 7: "ST1", 8: "AL", 9: "AH", 0xA: "AG", 0xB: "BL", 0xC: "BH", 0xD: "BG",
       0xE: "T", 0xF: "TRN", 0x10: "AR0", 0x11: "AR1", 0x12: "AR2", 0x13: "AR3", 0x14: "AR4", 0x15: "AR5",
       0x16: "AR6", 0x17: "AR7", 0x18: "SP", 0x19: "BK", 0x1A: "BRC", 0x1B: "RSA", 0x1C: "REA", 0x1D: "PMST",
       0x1E: "XPC"}
# on-chip peripherals of the C54x core (data page 0, 0x20-0x5F), C5402/C5409 layout
PERIPH = {0x20: "DRR20", 0x21: "DRR10", 0x22: "DXR20", 0x23: "DXR10", 0x24: "TIM", 0x25: "PRD", 0x26: "TCR",
          0x28: "SWWSR", 0x29: "BSCR", 0x2B: "SWCR", 0x2C: "HPIC", 0x30: "DRR22", 0x31: "DRR12", 0x32: "DXR22",
          0x33: "DXR12", 0x34: "SPSA2", 0x35: "SPSD2", 0x38: "SPSA0", 0x39: "SPSD0", 0x3C: "GPIOCR", 0x3D: "GPIOSR",
          0x40: "DRR21", 0x41: "DRR11", 0x42: "DXR21", 0x43: "DXR11", 0x48: "SPSA1", 0x49: "SPSD1",
          0x54: "DMPREC", 0x55: "DMSA", 0x56: "DMSDI", 0x57: "DMSDN", 0x58: "CLKMD"}
ST0 = {12: "TC", 11: "C", 10: "OVA", 9: "OVB"}
ST1 = {15: "BRAF", 14: "CPL", 13: "XF", 12: "HM", 11: "INTM", 9: "OVM", 8: "SXM", 7: "C16", 6: "FRCT", 5: "CMPT"}

# mask, value, mnemonic form, algebraic form, flow
# operands: S Smem, L Lmem, X/Y dual operands, s src(bit 9), d dst(bit 8), a acc(bit 8), n the other acc,
#   lk/lks next word, pm program address, dm data address, pa port, m MMR, mx/my MMR pair, sh shift(5s), sf shift(4),
#   k8/k8u/k9/k5/k3, cc condition, c4 condition, bt bit, st status bit, cm compare, xp far address
T = []


def op(mask, val, mn, alg, flow=""):
    T.append((mask, val, mn, alg, flow))


for v, m, e in ((0x0000, "ADD", "{a} += {S}"), (0x0200, "ADDS", "{a} += (unsigned){S}"),
                (0x0600, "ADDC", "{a} += (unsigned){S} + C"), (0x0800, "SUB", "{a} -= {S}"),
                (0x0A00, "SUBS", "{a} -= (unsigned){S}"), (0x0E00, "SUBB", "{a} -= (unsigned){S} + !C"),
                (0x1000, "LD", "{a} = {S}"), (0x1200, "LDU", "{a} = (unsigned){S}"),
                (0x1600, "LDR", "{a} = rnd({S} << 16)"), (0x1800, "AND", "{a} &= {S}"), (0x1A00, "OR", "{a} |= {S}"),
                (0x1C00, "XOR", "{a} ^= {S}"), (0x1E00, "SUBC", "divide_step({a}, {S})"),
                (0x2000, "MPY", "{a} = T * {S}"), (0x2200, "MPYR", "{a} = rnd(T * {S})"),
                (0x2400, "MPYU", "{a} = (unsigned)T * (unsigned){S}"), (0x2600, "SQUR", "{a} = {S} * {S}, T = {S}"),
                (0x2800, "MAC", "{a} += T * {S}"), (0x2A00, "MACR", "{a} = rnd({a} + T * {S})"),
                (0x2C00, "MAS", "{a} -= T * {S}"), (0x2E00, "MASR", "{a} = rnd({a} - T * {S})"),
                (0x3800, "SQURA", "{a} += {S} * {S}, T = {S}"), (0x3A00, "SQURS", "{a} -= {S} * {S}, T = {S}")):
    op(0xFE00, v, m + " {S},{a}", e)
op(0xFE00, 0x0400, "ADD {S},TS,{a}", "{a} += {S} << T")
op(0xFE00, 0x0C00, "SUB {S},TS,{a}", "{a} -= {S} << T")
op(0xFE00, 0x1400, "LD {S},TS,{a}", "{a} = {S} << T")
op(0xFE00, 0x4400, "LD {S},16,{a}", "{a} = {S} << 16")
op(0xFC00, 0x3C00, "ADD {S},16,{s},{d}", "{d} = {s} + ({S} << 16)")
op(0xFC00, 0x4000, "SUB {S},16,{s},{d}", "{d} = {s} - ({S} << 16)")
for v, m, e in ((0x3000, "LD {S},T", "T = {S}"), (0x3100, "MPYA {S}", "B = {S} * hi(A), T = {S}"),
                (0x3200, "LD {S},ASM", "ASM = {S}"), (0x3300, "MASA {S}", "B -= {S} * hi(A), T = {S}"),
                (0x3400, "BITT {S}", "TC = bit(15 - T) of {S}"), (0x3500, "MACA {S}", "B += {S} * hi(A), T = {S}"),
                (0x3600, "POLY {S}", "B = {S} << 16, A = rnd(hi(A) * T + B)"),
                (0x3700, "MACAR {S}", "B = rnd(B + {S} * hi(A)), T = {S}"), (0x4600, "LD {S},DP", "DP = {S}"),
                (0x4B00, "PSHD {S}", "push({S})"), (0x4C00, "LTD {S}", "T = {S}, next({S}) = {S}"),
                (0x4D00, "DELAY {S}", "next({S}) = {S}"), (0x6D00, "MAR {S}", "address update {S}"),
                (0x7E00, "READA {S}", "{S} = prog[A]"), (0x7F00, "WRITA {S}", "prog[A] = {S}"),
                (0x8B00, "POPD {S}", "{S} = pop()"), (0x8C00, "ST T,{S}", "{S} = T"), (0x8D00, "ST TRN,{S}", "{S} = TRN")):
    op(0xFF00, v, m, e)
op(0xFF00, 0x4700, "RPT {S}", "repeat next {S}+1 times", "rpt")
op(0xFE00, 0x4800, "LDM {m},{a}", "{a} = {m}")
op(0xFF00, 0x4A00, "PSHM {m}", "push({m})")
op(0xFE00, 0x4E00, "DST {a},{L}", "(long){L} = {a}")
op(0xFC00, 0x5000, "DADD {L},{s},{d}", "{d} = {s} + (long){L}")
for v, m, e in ((0x5400, "DSUB", "{a} -= (long){L}"), (0x5600, "DLD", "{a} = (long){L}"),
                (0x5800, "DRSUB", "{a} = (long){L} - {a}"), (0x5A00, "DADST", "{a} = dual({L} +- T)"),
                (0x5C00, "DSUBT", "{a} = dual({L} - T)"), (0x5E00, "DSADT", "{a} = dual({L} -+ T)")):
    op(0xFE00, v, m + " {L},{a}", e)
op(0xFF00, 0x6000, "CMPM {S},{lk}", "TC = ({S} == {lk})")
op(0xFF00, 0x6100, "BITF {S},{lk}", "TC = ({S} & {lk}) != 0")
op(0xFE00, 0x6200, "MPY {S},{lks},{a}", "{a} = {S} * {lks}, T = {S}")
op(0xFC00, 0x6400, "MAC {S},{lks},{s},{d}", "{d} = {s} + {S} * {lks}, T = {S}")
for v, m, e in ((0x6800, "ANDM", "&="), (0x6900, "ORM", "|="), (0x6A00, "XORM", "^="), (0x6B00, "ADDM", "+=")):
    op(0xFF00, v, m + " {lk},{S}", "{S} " + e + " {lk}")
op(0xFF00, 0x6C00, "BANZ {pm},{S}", "if ({S}: ARx != 0) goto {pm}", "cbr")
op(0xFF00, 0x6E00, "BANZD {pm},{S}", "if ({S}: ARx != 0) goto {pm}  [delayed]", "cbr d")
op(0xFF00, 0x7000, "MVKD {dm},{S}", "{S} = *({dm})")
op(0xFF00, 0x7100, "MVDK {S},{dm}", "*({dm}) = {S}")
op(0xFF00, 0x7200, "MVDM {dm},{m}", "{m} = *({dm})")
op(0xFF00, 0x7300, "MVMD {m},{dm}", "*({dm}) = {m}")
op(0xFF00, 0x7400, "PORTR {pa},{S}", "{S} = port[{pa}]")
op(0xFF00, 0x7500, "PORTW {S},{pa}", "port[{pa}] = {S}")
op(0xFF00, 0x7600, "ST {lk},{S}", "{S} = {lk}")
op(0xFF00, 0x7700, "STM {lk},{m}", "{m} = {lk}")
op(0xFE00, 0x7800, "MACP {S},{pm},{a}", "{a} += {S} * prog[{pm}], T = {S}")
op(0xFE00, 0x7A00, "MACD {S},{pm},{a}", "{a} += {S} * prog[{pm}], T = {S}, next({S}) = {S}")
op(0xFF00, 0x7C00, "MVPD {pm},{S}", "{S} = prog[{pm}]")
op(0xFF00, 0x7D00, "MVDP {S},{pm}", "prog[{pm}] = {S}")
op(0xFE00, 0x8000, "STL {a},{S}", "{S} = lo({a})")
op(0xFE00, 0x8200, "STH {a},{S}", "{S} = hi({a})")
op(0xFE00, 0x8400, "STL {a},ASM,{S}", "{S} = lo({a} << ASM)")
op(0xFE00, 0x8600, "STH {a},ASM,{S}", "{S} = hi({a} << ASM)")
op(0xFE00, 0x8800, "STLM {a},{m}", "{m} = lo({a})")
op(0xFF00, 0x8A00, "POPM {m}", "{m} = pop()")
op(0xFE00, 0x8E00, "CMPS {a},{S}", "viterbi_select({a}, {S})")
op(0xFE00, 0x9000, "ADD {X},{sf},{a}", "{a} += {X} << {sf}")
op(0xFE00, 0x9200, "SUB {X},{sf},{a}", "{a} -= {X} << {sf}")
op(0xFE00, 0x9400, "LD {X},{sf},{a}", "{a} = {X} << {sf}")
op(0xFF00, 0x9600, "BIT {X},{bt}", "TC = bit {btn} of {X}")
op(0xFE00, 0x9800, "STL {a},{sf},{X}", "{X} = lo({a} << {sf})")
op(0xFE00, 0x9A00, "STH {a},{sf},{X}", "{X} = hi({a} << {sf})")
op(0xFF00, 0x9C00, "STRCD {X},{c4}", "if ({c4}) {X} = T")
op(0xFF00, 0x9D00, "SRCCD {X},{c4}", "if ({c4}) {X} = BRC")
op(0xFE00, 0x9E00, "SACCD {a},{X},{c4}", "if ({c4}) {X} = hi({a} << (ASM-16))")
op(0xFE00, 0xA000, "ADD {X},{Y},{a}", "{a} = ({X} + {Y}) << 16")
op(0xFE00, 0xA200, "SUB {X},{Y},{a}", "{a} = ({X} - {Y}) << 16")
op(0xFE00, 0xA400, "MPY {X},{Y},{a}", "{a} = {X} * {Y}, T = {X}")
op(0xFE00, 0xA600, "MACSU {X},{Y},{a}", "{a} += (unsigned){X} * {Y}, T = {X}")
for v, m, e in ((0xA800, "MAC", "{n} += T * {Y}"), (0xAA00, "MACR", "{n} = rnd({n} + T * {Y})"),
                (0xAC00, "MAS", "{n} -= T * {Y}"), (0xAE00, "MASR", "{n} = rnd({n} - T * {Y})")):
    op(0xFE00, v, "LD {X},{a} || " + m + " {Y},{n}", "{a} = {X} << 16 || " + e)
for v, m, e in ((0xB000, "MAC", "{d} = {s} + {X} * {Y}"), (0xB400, "MACR", "{d} = rnd({s} + {X} * {Y})"),
                (0xB800, "MAS", "{d} = {s} - {X} * {Y}"), (0xBC00, "MASR", "{d} = rnd({s} - {X} * {Y})")):
    op(0xFC00, v, m + " {X},{Y},{s},{d}", e + ", T = {X}")
for v, m, e in ((0xC000, "ADD {X},{d}", "{d} = {n} + ({X} << 16)"), (0xC400, "SUB {X},{d}", "{d} = ({X} << 16) - {n}"),
                (0xC800, "LD {X},{d}", "{d} = {X} << 16"), (0xCC00, "MPY {X},{d}", "{d} = T * {X}"),
                (0xD000, "MAC {X},{d}", "{d} += T * {X}"), (0xD400, "MACR {X},{d}", "{d} = rnd({d} + T * {X})"),
                (0xD800, "MAS {X},{d}", "{d} -= T * {X}"), (0xDC00, "MASR {X},{d}", "{d} = rnd({d} - T * {X})")):
    op(0xFC00, v, "ST {s},{Y} || " + m, "{Y} = hi({s} << ASM) || " + e)
op(0xFD00, 0xE400, "ST {s},{Y} || LD {X},T", "{Y} = hi({s} << ASM) || T = {X}")
op(0xFF00, 0xE000, "FIRS {X},{Y},{pm}", "B += hi(A) * prog[{pm}], A = ({X} + {Y}) << 16")
op(0xFF00, 0xE100, "LMS {X},{Y}", "A = rnd(A + ({X} << 16)), B += {X} * {Y}")
op(0xFF00, 0xE200, "SQDST {X},{Y}", "B += hi(A) * hi(A), A = ({X} - {Y}) << 16")
op(0xFF00, 0xE300, "ABDST {X},{Y}", "B += abs(hi(A)), A = ({X} - {Y}) << 16")
op(0xFF00, 0xE500, "MVDD {X},{Y}", "{Y} = {X}")
op(0xFF00, 0xE700, "MVMM {mx},{my}", "{my} = {mx}")
op(0xFE00, 0xE800, "LD {k8u},{a}", "{a} = {k8u}")
op(0xFE00, 0xEA00, "LD {k9},DP", "DP = {k9}")
op(0xFF00, 0xEC00, "RPT {k8u}", "repeat next {k8u}+1 times", "rpt")
op(0xFFE0, 0xED00, "LD {k5},ASM", "ASM = {k5}")
op(0xFF00, 0xEE00, "FRAME {k8}", "SP += {k8}")
for v, m, e in ((0xF000, "ADD", "{s} + "), (0xF010, "SUB", "{s} - "), (0xF030, "AND", "{s} & "), (0xF040, "OR", "{s} | "),
                (0xF050, "XOR", "{s} ^ ")):
    op(0xFCF0, v, m + " {lk},{sf},{s},{d}", "{d} = " + e + "({lk} << {sf})")
op(0xFEF0, 0xF020, "LD {lk},{sf},{a}", "{a} = {lk} << {sf}")
for v, m, e in ((0xF060, "ADD", "+"), (0xF061, "SUB", "-"), (0xF063, "AND", "&"), (0xF064, "OR", "|"), (0xF065, "XOR", "^")):
    op(0xFCFF, v, m + " {lk},16,{s},{d}", "{d} = {s} " + e + " ({lk} << 16)")
op(0xFEFF, 0xF062, "LD {lk},16,{a}", "{a} = {lk} << 16")
op(0xFEFF, 0xF066, "MPY {lks},{a}", "{a} = T * {lks}")
op(0xFCFF, 0xF067, "MAC {lks},{s},{d}", "{d} = {s} + T * {lks}")
op(0xFFFF, 0xF070, "RPT {lk}", "repeat next {lk}+1 times", "rpt")
op(0xFEFF, 0xF071, "RPTZ {a},{lk}", "{a} = 0, repeat next {lk}+1 times", "rpt")
op(0xFFFF, 0xF072, "RPTB {pm}", "repeat block through {pm} BRC+1 times", "rptb")
op(0xFFFF, 0xF272, "RPTBD {pm}", "repeat block through {pm} BRC+1 times  [delayed]", "rptb d")
op(0xFFFF, 0xF073, "B {pm}", "goto {pm}", "jmp")
op(0xFFFF, 0xF273, "BD {pm}", "goto {pm}  [delayed]", "jmp d")
op(0xFFFF, 0xF074, "CALL {pm}", "{pm}()", "call")
op(0xFFFF, 0xF274, "CALLD {pm}", "{pm}()  [delayed]", "call d")
for v, m, e in ((0xF080, "AND", "&="), (0xF0A0, "OR", "|="), (0xF0C0, "XOR", "^=")):
    op(0xFCE0, v, m + " {s},{sh},{d}", "{d} " + e + " {s} << {sh}")
op(0xFCE0, 0xF0E0, "SFTL {s},{sh},{d}", "{d} = (unsigned){s} << {sh}")
for v, m, e in ((0xF400, "ADD", "{d} += {s} << {sh}"), (0xF420, "SUB", "{d} -= {s} << {sh}"),
                (0xF440, "LD", "{d} = {s} << {sh}"), (0xF460, "SFTA", "{d} = {s} << {sh}")):
    op(0xFCE0, v, m + " {s},{sh},{d}", e)
for v, m, e in ((0xF480, "ADD {s},ASM,{d}", "{d} += {s} << ASM"), (0xF481, "SUB {s},ASM,{d}", "{d} -= {s} << ASM"),
                (0xF482, "LD {s},ASM,{d}", "{d} = {s} << ASM"), (0xF484, "NEG {s},{d}", "{d} = -{s}"),
                (0xF485, "ABS {s},{d}", "{d} = abs({s})"), (0xF488, "MACA T,{s},{d}", "{d} = {s} + T * hi(A)"),
                (0xF489, "MACAR T,{s},{d}", "{d} = rnd({s} + T * hi(A))"), (0xF48A, "MASA T,{s},{d}", "{d} = {s} - T * hi(A)"),
                (0xF48B, "MASAR T,{s},{d}", "{d} = rnd({s} - T * hi(A))"), (0xF48F, "NORM {s},{d}", "{d} = {s} << T"),
                (0xF493, "CMPL {s},{d}", "{d} = ~{s}"), (0xF49F, "RND {s},{d}", "{d} = {s} + 0x8000")):
    op(0xFCFF, v, m, e)
for v, m, e in ((0xF483, "SAT {a}", "saturate({a})"), (0xF486, "MAX {a}", "{a} = max(A, B)"),
                (0xF487, "MIN {a}", "{a} = min(A, B)"), (0xF48C, "MPYA {a}", "{a} = T * hi(A)"),
                (0xF48D, "SQUR A,{a}", "{a} = hi(A) * hi(A)"), (0xF48E, "EXP {a}", "T = exponent({a})"),
                (0xF490, "ROR {a}", "rotate_right({a}, C)"), (0xF491, "ROL {a}", "rotate_left({a}, C)"),
                (0xF492, "ROLTC {a}", "rotate_left({a}, TC)"), (0xF494, "SFTC {a}", "if (two sign bits) {a} <<= 1")):
    op(0xFEFF, v, m, e)
op(0xFFFF, 0xF495, "NOP", "")
op(0xFFF8, 0xF4A0, "LD {k3},ARP", "ARP = {k3}")
op(0xFCF8, 0xF4A8, "CMPR {cm},{arx}", "TC = ({arx} {cm} AR0)")
op(0xFDF0, 0xF4B0, "RSBX {st}", "{st} = 0")
op(0xFDF0, 0xF5B0, "SSBX {st}", "{st} = 1")
op(0xFFE0, 0xF4C0, "TRAP {k5u}", "software interrupt {k5u}", "trap")
op(0xFFE0, 0xF7C0, "INTR {k5u}", "software interrupt {k5u}, INTM = 1", "trap")
op(0xFFFF, 0xF4E1, "IDLE 1", "idle(1)")
op(0xFFFF, 0xF6E1, "IDLE 2", "idle(2)")
op(0xFFFF, 0xF5E1, "IDLE 3", "idle(3)")
for base, d, t in ((0xF400, "", ""), (0xF600, "D", "  [delayed]")):
    f = " d" if d else ""
    op(0xFEFF, base | 0xE2, "BACC" + d + " {a}", "goto *{a}" + t, "ijmp" + f)
    op(0xFEFF, base | 0xE3, "CALA" + d + " {a}", "(*{a})()" + t, "icall" + f)
    op(0xFFFF, base | 0xE4, "FRET" + d, "far return" + t, "ret" + f)
    op(0xFFFF, base | 0xE5, "FRETE" + d, "far return, enable interrupts" + t, "ret" + f)
    op(0xFEFF, base | 0xE6, "FBACC" + d + " {a}", "far goto *{a}" + t, "ijmp" + f)
    op(0xFEFF, base | 0xE7, "FCALA" + d + " {a}", "far (*{a})()" + t, "icall" + f)
    op(0xFFFF, base | 0xEB, "RETE" + d, "return, enable interrupts" + t, "ret" + f)
    op(0xFFFF, base | 0x9B, "RETF" + d, "fast return, enable interrupts" + t, "ret" + f)
op(0xFFFF, 0xF4F0, "ESTOP", "emulation stop")
op(0xFFFF, 0xF7E0, "RESET", "software reset", "stop")
for base, d, t in ((0xF800, "", ""), (0xFA00, "D", "  [delayed]")):
    f = " d" if d else ""
    op(0xFF80, base, "BC" + d + " {pm},{cc}", "if ({cc}) goto {pm}" + t, "cbr" + f)
    op(0xFF80, base | 0x80, "FB" + d + " {xp}", "far goto {xp}" + t, "jmp" + f)
    op(0xFF80, base | 0x100, "CC" + d + " {pm},{cc}", "if ({cc}) {pm}()" + t, "ccall" + f)
    op(0xFF80, base | 0x180, "FCALL" + d + " {xp}", "far {xp}()" + t, "call" + f)
op(0xFFFF, 0xFC00, "RET", "return", "ret")
op(0xFFFF, 0xFE00, "RETD", "return  [delayed]", "ret d")
op(0xFF00, 0xFC00, "RC {cc}", "if ({cc}) return", "cret")
op(0xFF00, 0xFE00, "RCD {cc}", "if ({cc}) return  [delayed]", "cret d")
op(0xFD00, 0xFD00, "XC {xn},{cc}", "if ({cc}) execute next {xn} word(s)", "xc")

# two-word shift family: 0x6Fxx names the operand, the second word the operation
op(0xFF00, 0x6F00, "", "")
T6F = [(0xFCE0, 0x0C00, "ADD {S},{sh},{s},{d}", "{d} = {s} + ({S} << {sh})"),
       (0xFCE0, 0x0C20, "SUB {S},{sh},{s},{d}", "{d} = {s} - ({S} << {sh})"),
       (0xFEE0, 0x0C40, "LD {S},{sh},{a}", "{a} = {S} << {sh}"),
       (0xFEE0, 0x0C60, "STH {a},{sh},{S}", "{S} = hi({a} << {sh})"),
       (0xFEE0, 0x0C80, "STL {a},{sh},{S}", "{S} = lo({a} << {sh})")]

# most specific pattern first; index by first word
_ORDER = sorted(T, key=lambda r: -bin(r[0]).count("1"))
_CACHE: dict[int, tuple] = {}


def lookup(w):
    if w not in _CACHE:
        _CACHE[w] = next((r for r in _ORDER if w & r[0] == r[1]), None)
    return _CACHE[w]


def cond(v):
    """8-bit condition field -> text, or None when the combination is not valid."""
    if v == 0:
        return "UNC"
    p = []
    if v & 0x40:
        acc = "B" if v & 8 else "A"
        name = {5: "EQ", 4: "NEQ", 3: "LT", 7: "LEQ", 6: "GT", 2: "GEQ"}.get(v & 7)
        if name:
            p.append(acc + name)
        elif v & 7:
            return None
        ov = v >> 4 & 3
        if ov == 1:
            return None
        if ov:
            p.append(acc + ("OV" if ov == 3 else "NOV"))
        elif not name:
            return None
    else:
        for sh, yes, no in ((4, "TC", "NTC"), (2, "C", "NC"), (0, "BIO", "NBIO")):
            f = v >> sh & 3
            if f == 1:
                return None
            if f:
                p.append(yes if f == 3 else no)
    return ",".join(p) if p else None


CC4 = {0: "UNC", 5: "AEQ", 4: "ANEQ", 6: "AGT", 3: "ALT", 7: "ALEQ", 2: "AGEQ", 13: "BEQ", 12: "BNEQ", 14: "BGT",
       11: "BLT", 15: "BLEQ", 10: "BGEQ"}


@dataclass
class Insn:
    addr: int
    size: int
    text: str            # mnemonic form
    expr: str            # algebraic form
    flow: str = ""       # call/jmp/cbr/ret/... kind
    delayed: bool = False
    target: int | None = None     # branch/call/RPTB address
    data: list = field(default_factory=list)   # absolute data addresses named by the instruction
    imm: int | None = None
    words: tuple = ()

    @property
    def mn(self):
        return self.text.split(" ")[0]


def decode(w, pc, cpl=True, sym=None, psym=None, dp=None, spfmt=None):
    """Decode the instruction in word list w (at least 3 words) at address pc.

    cpl selects stack- or page-relative direct addressing; dp is the data page when known.
    """
    r = lookup(w[0])
    if r is None:
        return None
    _, _, mn, alg, flow = r
    w0 = w[0]
    n = 1
    f = {}
    data = []
    imm = target = None
    sym = sym or (lambda a: None)
    psym = psym or (lambda a: None)
    used = mn + alg
    is_6f = False

    def dname(a):
        if a in MMR:
            return MMR[a]
        return sym(a) or PERIPH.get(a) or f"0x{a:04x}"

    if w0 & 0xFF00 == 0x6F00:
        is_6f = True
    if "{S}" in used or "{L}" in used or is_6f:
        lo = w0 & 0xFF
        if not lo & 0x80:
            if cpl:
                t = spfmt(lo) if spfmt else f"*SP({lo})"
            elif dp is None:
                t = f"@{lo}"
            else:
                t = f"@({dname(dp << 7 | lo)})"
                data.append(dp << 7 | lo)
        else:
            m, ar = lo >> 3 & 15, f"AR{lo & 7}"
            if m < 12:
                t = ("*{0}", "*{0}-", "*{0}+", "*+{0}", "*{0}-0B", "*{0}-0", "*{0}+0", "*{0}+0B", "*{0}-%",
                     "*{0}-0%", "*{0}+%", "*{0}+0%")[m].format(ar)
            else:
                e = w[n]
                n += 1
                off = e - 0x10000 if e & 0x8000 else e
                if m == 15:
                    t = f"*({dname(e)})"
                    data.append(e)
                else:
                    t = ("*{0}({1})", "*+{0}({1})", "*+{0}({1})%")[m - 12].format(ar, off)
        f["S"] = f["L"] = t
    if is_6f:
        e = w[n]
        n += 1
        r2 = next((x for x in T6F if e & x[0] == x[1]), None)
        if r2 is None:
            return None
        mn, alg = r2[2], r2[3]
        used = mn + alg
        f.update(s="AB"[e >> 9 & 1], d="AB"[e >> 8 & 1], a="AB"[e >> 8 & 1], sh=str((e & 31) - 32 if e & 16 else e & 31))
    else:
        f.update(s="AB"[w0 >> 9 & 1], d="AB"[w0 >> 8 & 1], a="AB"[w0 >> 8 & 1], n="BA"[w0 >> 8 & 1],
                 sh=str((w0 & 31) - 32 if w0 & 16 else w0 & 31), sf=str(w0 & 15))
    if "{X}" in used:
        f["X"] = ("*AR%d", "*AR%d-", "*AR%d+", "*AR%d+0%%")[w0 >> 6 & 3] % (2 + (w0 >> 4 & 3))
        f["Y"] = ("*AR%d", "*AR%d-", "*AR%d+", "*AR%d+0%%")[w0 >> 2 & 3] % (2 + (w0 & 3))
    if "{m}" in used:
        lo = w0 & 0xFF
        if lo & 0x80:
            m, ar = lo >> 3 & 15, f"AR{lo & 7}"
            if m > 11:
                return None
            f["m"] = ("*{0}", "*{0}-", "*{0}+", "*+{0}", "*{0}-0B", "*{0}-0", "*{0}+0", "*{0}+0B", "*{0}-%",
                      "*{0}-0%", "*{0}+%", "*{0}+0%")[m].format(ar)
        else:
            f["m"] = MMR.get(lo) or sym(lo) or PERIPH.get(lo) or f"mmr_{lo:02x}"
            if lo not in MMR:
                data.append(lo)
    if "{mx}" in used:
        a, b = (w0 >> 4 & 15) + 16, (w0 & 15) + 16
        if a > 24 or b > 24:
            return None
        f["mx"], f["my"] = MMR[a], MMR[b]
    for key in ("lks", "lk", "pm", "dm", "pa"):
        if "{" + key + "}" in used:
            e = w[n]
            n += 1
            imm = e
            if key == "lk":
                ptr = mn.startswith("STM") and "AR" in f.get("m", "")     # loads a pointer
                nm = sym(e) if e >= 0x60 else PERIPH.get(e) if ptr and e >= 0x20 else None
                if nm and nm.startswith("g_") and not ptr:
                    nm = None          # auto-generated names only where the value is an address
                f[key] = f"#{nm}" if nm else (f"#{e}" if e < 10 else f"#0x{e:x}")
            elif key == "lks":
                f[key] = f"#{e - 0x10000 if e & 0x8000 else e}"
            elif key == "pm":
                target = e
                f[key] = psym(e) or f"0x{e:04x}"
            elif key == "dm":
                data.append(e)
                f[key] = dname(e)
            else:
                f[key] = f"PA{e:04x}"
    if "{xp}" in used:
        target = (w0 & 0x7F) << 16 | w[n]
        n += 1
        f["xp"] = psym(target) or f"0x{target:06x}"
    if "{cc}" in used:
        c = cond(w0 & 0xFF)
        if c is None:
            return None
        f["cc"] = c
    if "{c4}" in used:
        if w0 & 15 not in CC4:
            return None
        f["c4"] = CC4[w0 & 15]
    if "{st}" in used:
        reg = w0 >> 9 & 1
        f["st"] = (ST1 if reg else ST0).get(w0 & 15) or f"ST{reg}.{w0 & 15}"
    k8 = w0 & 0xFF
    f.update(k8=f"#{k8 - 256 if k8 & 128 else k8}", k8u=f"#{k8}", k9=f"#{w0 & 0x1FF}", k3=f"#{w0 & 7}",
             k5=f"#{(w0 & 31) - 32 if w0 & 16 else w0 & 31}", k5u=f"#{w0 & 31}", bt=str(w0 & 15), btn=str(15 - (w0 & 15)),
             cm=("EQ", "LT", "GT", "NEQ")[w0 >> 8 & 3], arx=f"AR{w0 & 7}", xn=str((w0 >> 9 & 1) + 1))
    if "{k8}" in used:
        imm = k8 - 256 if k8 & 128 else k8
    elif "{k8u}" in used:
        imm = k8
    text = mn.format_map(f)
    if text.endswith((",A,A", ",B,B")):
        text = text[:-2]
    fl = flow.split()
    return Insn(pc, n, text, alg.format_map(f), fl[0] if fl else "", "d" in fl[1:], target, data, imm, tuple(w[:n]))


def _selftest_ext(path):
    """Same for every second word of the 0x6Fxx family (oracle mode "ext")."""
    ok = none = 0
    bad = []
    for ln in open(path, encoding="ascii", errors="replace"):
        a, e, sz, txt = ln.rstrip("\n").split("\t")
        w0, e, sz = int(a, 16), int(e, 16), int(sz) // 2
        lng = w0 & 0x80 and (w0 >> 3 & 15) >= 12
        i = decode([w0, 0x1234, e] if lng else [w0, e, 0x5678], 0x1000, cpl=False)
        valid = "???" not in txt
        if i is None and not valid:
            none += 1
            continue
        if i is not None and valid:
            f = txt.lower().replace(" ", "")
            f = f.replace("dp+0x05", "@5").replace("*(1234)", "*(0x1234)")
            m = i.text.lower().replace(" ", "").replace(",0,", ",")
            if (m == f or m + m[-2:] == f or m == f + f[-2:]) and i.size == sz:
                ok += 1
                continue
        bad.append((a, f"{e:04x}", i.text if i else None, i.size if i else 0, txt, sz))
    print(f"0x6Fxx family: {ok} agree, {none} invalid in both, {len(bad)} differ")
    for b in bad[:12]:
        print("   ", b)


def _selftest(path):
    """Compare sizes and mnemonics with the binutils listing for every first word."""
    bad = {}
    nb = both = 0
    for ln in open(path, encoding="ascii", errors="replace"):
        a, sz, txt = ln.rstrip("\n").split("\t")
        w0, sz = int(a, 16), int(sz) // 2
        mn = txt.split()[0].upper() if txt.strip() else ""
        # second word chosen so that 0x6Fxx decodes: the oracle was given 0x1234, 0x5678
        i = decode([w0, 0x1234, 0x5678], 0x1000)
        valid = mn not in ("", ".WORD") and "ILLEGAL" not in txt.upper() and "???" not in txt
        if i is None and not valid:
            nb += 1
            continue
        if i is None or not valid or i.mn != mn or i.size != sz:
            bad.setdefault((i.mn if i else None, i.size if i else 0, mn, sz), []).append(w0)
        else:
            both += 1
    print(f"{both} first words agree, {nb} invalid in both, {sum(map(len, bad.values()))} differ")
    for k, v in sorted(bad.items(), key=lambda kv: -len(kv[1]))[:40]:
        print("   mine", k[:2], "oracle", k[2:], len(v), " ".join(f"{x:04x}" for x in v[:6]))


if __name__ == "__main__":
    import sys
    if sys.argv[1] == "--selftest":
        _selftest(sys.argv[2])
        if len(sys.argv) > 3:
            _selftest_ext(sys.argv[3])
