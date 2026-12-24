"""Apply symbols to a built project and export everything as text (PyGhidra).

    python ghidra_export.py <image> <project_dir> <out_dir> [threads]

Writes, under <out_dir>:
    c/<addr>_<name>.c     decompiled function, preceded by a caller/callee header
    asm.lst               full annotated disassembly of the code
    functions.tsv         address, name, size, callers, callees, strings used
    globals.tsv           every referenced RAM / register address with its users
"""
from __future__ import annotations

import collections
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import fwimage
import ghidra_apply
import symbols
from ghidra_build import start


def export(key: str, projdir: str, out: str, threads: int):
    from ghidra.app.decompiler import DecompInterface, DecompileOptions
    from ghidra.base.project import GhidraProject
    from ghidra.util.task import TaskMonitor

    mon = TaskMonitor.DUMMY
    proj = GhidraProject.openProject(projdir, key, False)
    prog = proj.openProgram("/", key, False)
    ghidra_apply.apply(prog, key)
    proj.save(prog)

    fm = prog.getFunctionManager()
    listing = prog.getListing()
    refs = prog.getReferenceManager()
    symtab = prog.getSymbolTable()
    funcs = [f for f in fm.getFunctions(True)]
    os.makedirs(os.path.join(out, "c"), exist_ok=True)
    for old in os.listdir(os.path.join(out, "c")):
        os.remove(os.path.join(out, "c", old))

    # -- references -------------------------------------------------------
    callers = collections.defaultdict(set)
    callees = collections.defaultdict(set)
    datause = collections.defaultdict(lambda: [set(), set()])   # addr -> [readers, writers]
    strs = collections.defaultdict(list)
    ramlo = [(s.addr, s.addr + s.size) for s in fwimage.IMAGES[key].segments if s.file_off is None]
    ramlo += [(s.addr, s.addr + s.size) for s in fwimage.io_segments(key)]
    for f in funcs:
        me = f.getEntryPoint().getOffset()
        for i in listing.getInstructions(f.getBody(), True):
            for r in i.getReferencesFrom():
                t = r.getToAddress()
                if not t.isMemoryAddress():
                    continue
                to = t.getOffset()
                rt = r.getReferenceType()
                if rt.isCall() or (rt.isJump() and fm.getFunctionAt(t) is not None and to != me):
                    callees[me].add(to)
                    callers[to].add(me)
                elif rt.isData():
                    if any(lo <= to < hi for lo, hi in ramlo):
                        datause[to][1 if rt.isWrite() else 0].add(me)
                    d = listing.getDefinedDataAt(t)
                    if d is not None and d.hasStringValue():
                        strs[me].append(str(d.getValue()))

    def label(a):
        f = fm.getFunctionAt(prog.getAddressFactory().getDefaultAddressSpace().getAddress(a))
        return str(f.getName()) if f else f"{a:08x}"

    # -- decompile --------------------------------------------------------
    def worker(chunk):
        ifc = DecompInterface()
        o = DecompileOptions()
        o.grabFromProgram(prog)
        o.setMaxWidth(110)
        ifc.setOptions(o)
        ifc.toggleCCode(True)
        ifc.openProgram(prog)
        res = []
        for f in chunk:
            r = ifc.decompileFunction(f, 60, mon)
            c = r.getDecompiledFunction()
            res.append((f, str(c.getC()) if c else f"/* decompile failed: {r.getErrorMessage()} */\n"))
        ifc.dispose()
        return res

    chunks = [funcs[i::threads * 4] for i in range(threads * 4)]
    with ThreadPoolExecutor(threads) as ex:
        done = [x for part in ex.map(worker, [c for c in chunks if c]) for x in part]
    failed = 0
    for f, c in done:
        a = f.getEntryPoint().getOffset()
        nm = str(f.getName())
        failed += "decompile failed" in c
        head = [f"// {key} {a:08x} {nm}  size={f.getBody().getNumAddresses():#x}"]
        head.append("// called by: " + (", ".join(label(x) for x in sorted(callers[a])[:30]) or "(no direct callers)")
                    + (f" ... {len(callers[a])} total" if len(callers[a]) > 30 else ""))
        if callees[a]:
            head.append("// calls: " + ", ".join(label(x) for x in sorted(callees[a])))
        safe = re.sub(r"[^A-Za-z0-9_$.]", "_", nm)[:80]
        with open(os.path.join(out, "c", f"{a:08x}_{safe}.c"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(head) + "\n" + c.strip() + "\n")

    # -- tables -----------------------------------------------------------
    with open(os.path.join(out, "functions.tsv"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("address\tname\tsize\tn_callers\tcallers\tcallees\tstrings\n")
        for f in funcs:
            a = f.getEntryPoint().getOffset()
            fh.write("\t".join([
                f"{a:08x}", str(f.getName()), f"{f.getBody().getNumAddresses():#x}", str(len(callers[a])),
                " ".join(label(x) for x in sorted(callers[a])[:12]),
                " ".join(label(x) for x in sorted(callees[a])[:40]),
                " | ".join(s.replace("\n", "\\n").replace("\t", " ") for s in dict.fromkeys(strs[a]))]) + "\n")
    with open(os.path.join(out, "globals.tsv"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("address\tname\tn_read\tn_write\treaders\twriters\n")
        sp = prog.getAddressFactory().getDefaultAddressSpace()
        for a in sorted(datause):
            s = symtab.getPrimarySymbol(sp.getAddress(a))
            r, w = datause[a]
            fh.write(f"{a:08x}\t{s.getName() if s else ''}\t{len(r)}\t{len(w)}\t"
                     f"{' '.join(label(x) for x in sorted(r)[:20])}\t{' '.join(label(x) for x in sorted(w)[:20])}\n")
    with open(os.path.join(out, "asm.lst"), "w", encoding="utf-8", newline="\n") as fh:
        for f in funcs:
            fh.write(f"\n; ---- {f.getEntryPoint()} {f.getName()}\n")
            for i in listing.getInstructions(f.getBody(), True):
                cm = ""
                for r in i.getReferencesFrom():
                    t = r.getToAddress()
                    if t.isMemoryAddress() and not r.getReferenceType().isFlow():
                        s = symtab.getPrimarySymbol(t)
                        cm += f" {s.getName() if s else t}"
                        d = listing.getDefinedDataAt(t)
                        if d is not None and d.isPointer():
                            cm += f"={d.getValue()}"
                    elif t.isMemoryAddress() and r.getReferenceType().isCall():
                        cm += f" -> {label(t.getOffset())}"
                fh.write(f"{i.getAddress()}  {i}" + (f"    ;{cm}" if cm else "") + "\n")
    print(f"{key}: exported {len(done)} functions ({failed} failed), {len(datause)} globals")
    proj.close()


if __name__ == "__main__":
    start()
    export(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 6)
