"""Turn the DSP programs into readable pseudo-code.

    python dsplift.py <out_dir> [program ...]

One output line per operation, but in execution order and with stable names:
  * delay slots are moved in front of the branch, call or return they belong to
    (a condition is captured in `t` first, as the hardware does);
  * *SP(n) becomes s<n> (slot n of the function's frame) or arg<n> (stack
    argument n; the first argument arrives in A), whatever was pushed since;
  * RPT prints as "repeat (n):", RPTB blocks as "repeat (BRC+1) { ... }";
  * XC prints as an if around the one or two words it guards.
"""
from __future__ import annotations

import os
import re
import sys

import c54x
import dspscan


class Lift:
    def __init__(self, p: dspscan.Program):
        self.p = p

    def dname(self, a):
        return self.p.dname(a) or (f"g_{a:04x}" if a >= 0x60 else None)

    def redecode(self, a, depth, frame):
        """Decode at a with stack operands renamed for the current SP depth."""
        p = self.p
        cpl, dp = p.mode.get(a, (True, None))

        def sp(k):
            off = k - depth          # relative to SP at entry: 0 = return address
            if off > 0:
                return f"arg{off}"
            if off == 0:
                return "ret_addr"
            return f"s{off + frame}" if off + frame >= 0 else f"push{-(off + frame)}"
        return c54x.decode([p.mem.get(a + k, 0) for k in range(3)], a, cpl, self.dname, self.p.pname, dp, sp)

    @staticmethod
    def spdelta(i):
        if i.mn in ("PSHM", "PSHD"):
            return 1
        if i.mn in ("POPM", "POPD"):
            return -1
        if i.mn == "FRAME":
            return -i.imm
        return 0

    def function(self, f):
        p, end = self.p, self.p.end[f]
        # frame size: pushes and FRAME before the first branch
        depth = frame = 0
        a = f
        while a < end:
            i = p.insn.get(a)
            if i is None or i.flow:
                break
            depth += self.spdelta(i)
            frame = max(frame, depth)
            if i.mn == "FRAME" and i.imm < 0:
                break
            a += i.size
        lines, ind, depth, blocks = [], 1, 0, []
        why = ", ".join(sorted(p.funcs[f]))
        head = [f"// {p.fname(f)}  [{p.name} {f:04x}-{end:04x}]" + (f"  frame {frame}" if frame else "")]
        if f in p.sym and p.sym[f].get("comment"):
            head.append("// " + p.sym[f]["comment"])
        cl = sorted(p.callers.get(f, ()))
        head.append("// called by: " + (", ".join(p.fname(x) for x in cl) if cl else f"({why})"))
        if p.callees.get(f):
            head.append("// calls: " + ", ".join(p.fname(x) for x in sorted(p.callees[f])))
        dstate = {}
        body = []

        def out(addr, txt):
            body.append((addr, "    " * ind + txt))

        def expr(i):
            e = i.expr.replace("#", "")
            e = e.replace("  [delayed]", "")
            if i.mn == "MAR":
                m = re.search(r"\*(\+?)(AR\d)(.*)$", e)
                if m:
                    step = {"+": " += 1", "-": " -= 1", "+0": " += AR0", "-0": " -= AR0"}.get(m.group(3))
                    if m.group(1):
                        q = re.match(r"\((-?\w+)\)(%?)", m.group(3))
                        return f"{m.group(2)} += {q.group(1) if q else 1}{' (circular)' if q and q.group(2) else ''}"
                    return m.group(2) + (step or f"  {m.group(3)} (address update)")
            if i.mn == "FRAME":
                return ""
            if i.mn in ("CALL", "CALLD", "FCALL", "FCALLD"):
                return "A = " + e.replace("()", "(A)")
            if i.mn == "RPT" or i.mn == "RPTZ":
                e = re.sub(r"repeat next (\d+)\+1 times", lambda m: f"repeat ({int(m.group(1)) + 1}):", e)
                return re.sub(r"repeat next (0x[0-9a-f]+)\+1 times", lambda m: f"repeat ({int(m.group(1), 16) + 1}):", e)
            return e

        def branch(i):
            t = i.target
            lab = (f"L_{t:04x}" if t not in p.funcs else p.fname(t)) if t is not None else None
            if i.mn.startswith("BANZ"):
                m = re.search(r"if \((.*?): ARx != 0\)", i.expr)
                return f"goto {lab}", f"{m.group(1)} != 0"
            m = re.match(r"if \((.*?)\) (.*)", i.expr.replace("  [delayed]", ""))
            if i.flow == "cbr":
                return f"goto {lab}", m.group(1)
            if i.flow == "ccall":
                return f"A = {p.fname(t) if t in p.funcs else hex(t)}(A)", m.group(1)
            if i.flow == "cret":
                return "return A", m.group(1)
            if i.flow == "jmp":
                return f"goto {lab}" if t not in p.funcs or t == f else f"return {lab}(A)   // tail jump", None
            if i.flow == "ret":
                return "return A" + ("" if i.mn in ("RET", "RETD") else f"   // {i.mn}"), None
            return expr(i), None

        a = f
        while a < end:
            if p.jumps.get(a):
                body.append((a, f"L_{a:04x}:"))
                if a in dstate:
                    depth = dstate[a]
            raw = p.insn.get(a)
            if raw is None:
                out(a, f".word 0x{p.mem.get(a, 0):04x}")
                a += 1
                continue
            i = self.redecode(a, depth, frame) or raw
            if i.target is not None and i.flow in ("cbr", "jmp"):
                dstate.setdefault(i.target, depth)
            nxt = a + i.size
            if i.flow == "rptb":
                start = nxt
                if i.delayed:
                    k = nxt
                    while k < nxt + 2 and p.insn.get(k):
                        j = self.redecode(k, depth, frame)
                        if j.mn != "NOP":
                            out(k, expr(j))
                        depth += self.spdelta(j)
                        k += j.size
                    start = k
                out(a, "repeat (BRC+1) {")
                blocks.append(i.target + 1)
                ind += 1
                a = start
                continue
            if i.delayed and i.flow in ("jmp", "cbr", "call", "ccall", "ret", "cret", "ijmp", "icall"):
                act, cnd = branch(i)
                if cnd:
                    out(a, f"t = ({cnd})")
                k = nxt
                while k < nxt + 2 and p.insn.get(k):
                    j = self.redecode(k, depth, frame)
                    if j.mn == "XC":
                        out(k, expr(j))
                    elif j.mn != "NOP" and expr(j):
                        out(k, expr(j))
                    depth += self.spdelta(j)
                    k += j.size
                out(a, f"if (t) {act}" if cnd else act)
                a = k
            elif i.flow in ("jmp", "cbr", "ccall", "ret", "cret"):
                act, cnd = branch(i)
                out(a, f"if ({cnd}) {act}" if cnd else act)
                a = nxt
            elif i.flow == "xc":
                n = (i.words[0] >> 9 & 1) + 1
                k, parts = nxt, []
                while k < nxt + n and p.insn.get(k):
                    j = self.redecode(k, depth, frame)
                    if j.mn != "NOP":
                        parts.append(expr(j) or f"SP -= {-self.spdelta(j)}")
                    k += j.size
                c = re.match(r"if \((.*?)\)", i.expr).group(1)
                out(a, f"if ({c}) {{ {'; '.join(parts)} }}")
                a = k
            elif i.flow == "rpt":
                j = self.redecode(nxt, depth, frame)
                e = expr(i)
                e = e if e.endswith(":") else e + ":"
                out(a, f"{e} {expr(j) if j else ''}")
                depth += self.spdelta(j) if j else 0
                a = nxt + (j.size if j else 1)
            else:
                if i.mn != "NOP":
                    e = expr(i)
                    if i.mn in ("PSHM", "POPM", "PSHD", "POPD"):
                        e = f"{'push' if i.mn[1] == 'S' else 'pop'} {i.text.split(' ', 1)[1]}"
                    if e:
                        out(a, e)
                depth += self.spdelta(i)
                a = nxt
            while blocks and a >= blocks[-1]:
                blocks.pop()
                ind = max(1, ind - 1)
                out(a, "}")
        lines = head + [f"{p.fname(f)}(A) {{"]
        prev = None
        for addr, t in body:
            if re.match(r"\s*}", t) or t.startswith("L_"):
                lines.append(f"      {t}")
            else:
                lines.append(f"{addr:04x}  {t}")
        lines.append("}")
        return "\n".join(lines)


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for nm in sys.argv[2:] or dspscan.PROGRAMS:
        p = dspscan.Program(nm)
        L = Lift(p)
        txt = [f"// {nm}: {p.ident}"] + [L.function(f) for f in p.order if not 0x7F80 <= f < 0x8000]
        path = os.path.join(out, nm + ".pc.c")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n\n".join(txt) + "\n")
        print(path, os.path.getsize(path))


if __name__ == "__main__":
    main()
