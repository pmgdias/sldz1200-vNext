"""Decompile the panel processor's RAM patch that the SC firmware uploads at start-up.

    python ui_patch.py <project_dir> <out_dir>        (needs Ghidra, like ghidra_build.py)

The panel processor (IC2, Renesas M30622, M16C/62) has its own mask/flash ROM,
which is not part of the update files.  But sc_app 00236050 holds 4,944 bytes of
M16C code that SC sends as a MIDI SysEx message when the panel reports a version
above 24.  It starts with 27 function pointers and, at 0x0D00, an interrupt vector
table of 64 entries.  Most entries point into the panel's ROM; seven functions and
one interrupt (Timer B0) are replaced by the code that follows.

Load address: 0x0C94, the only base at which the table's RAM pointers land on
function starts.
"""
from __future__ import annotations

import os
import shutil
import struct
import sys

import fwimage
import symbols
from ghidra_build import start

FLASH, SIZE, BASE = 0x00236050, 0x1350, 0x0C94


def blob() -> bytes:
    o = FLASH - fwimage.FLASH_BASE
    return fwimage.IMAGES["sc_app"].raw()[o:o + SIZE]


def table() -> list[int]:
    """The leading function pointers."""
    b, out = blob(), []
    for i in range(SIZE // 4):
        v, = struct.unpack_from("<I", b, 4 * i)
        if not (0x400 <= v < 0x2C00 or 0xE0000 <= v < 0x100000 or v == 0xFFFFFFFF):
            break
        out.append(v)
    return out


def main(projdir: str, out: str) -> None:
    start()
    from java.io import ByteArrayInputStream
    from ghidra.app.cmd.disassemble import DisassembleCommand
    from ghidra.app.cmd.function import CreateFunctionCmd
    from ghidra.app.decompiler import DecompInterface
    from ghidra.base.project import GhidraProject
    from ghidra.program.database import ProgramDB
    from ghidra.program.model.data import PointerDataType
    from ghidra.program.model.lang import LanguageID
    from ghidra.program.model.symbol import SourceType
    from ghidra.program.util import DefaultLanguageService
    from ghidra.util.task import TaskMonitor

    if os.path.isdir(projdir):
        shutil.rmtree(projdir)
    os.makedirs(projdir)
    os.makedirs(out, exist_ok=True)
    mon = TaskMonitor.DUMMY
    proj = GhidraProject.createProject(projdir, "ui_patch", False)
    lang = DefaultLanguageService.getLanguageService().getLanguage(LanguageID("M16C/60:LE:16:default"))
    prog = ProgramDB("ui_patch", lang, lang.getDefaultCompilerSpec(), proj)
    tx = prog.startTransaction("build")
    sp = prog.getAddressFactory().getDefaultAddressSpace()
    A = sp.getAddress
    mem, listing, fm = prog.getMemory(), prog.getListing(), prog.getFunctionManager()
    b, tab = blob(), table()
    mem.createUninitializedBlock("SFR", A(0), 0x400, False).setVolatile(True)
    mem.createUninitializedBlock("RAM_LOW", A(0x400), BASE - 0x400, False)
    mem.createInitializedBlock("PATCH", A(BASE), ByteArrayInputStream(b), len(b), mon, False).setExecute(True)
    mem.createUninitializedBlock("RAM_HIGH", A(BASE + len(b)), 0x2C00 - BASE - len(b), False)
    mem.createUninitializedBlock("ROM", A(0xE0000), 0x20000, False)
    ram = sorted({p for p in tab if BASE <= p < BASE + len(b)})
    code = BASE + 4 * len(tab)
    todo = list(ram)
    # functions follow each other: ENTER (7C F2) after EXITD (7D F2), RTS (F3) or REIT (FB)
    for o in range(4 * len(tab), len(b) - 1):
        if b[o:o + 2] == b"\x7c\xf2" and (o == 4 * len(tab) or b[o - 2:o] == b"\x7d\xf2" or b[o - 1] in (0xF3, 0xFB)):
            todo.append(BASE + o)
    for a in sorted(set(todo)):
        DisassembleCommand(A(a), None, True).applyTo(prog)
        CreateFunctionCmd(A(a)).applyTo(prog)
    names = {r["addr"]: r for r in symbols.load("ui_patch")}
    for a, r in names.items():
        f = fm.getFunctionAt(A(a))
        if f:
            f.setName(r["name"], SourceType.USER_DEFINED)
            f.setComment(r["comment"])
        else:
            prog.getSymbolTable().createLabel(A(a), r["name"], SourceType.USER_DEFINED)
    prog.endTransaction(tx, True)
    with open(os.path.join(out, "ui_patch.lst"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("; function pointer table\n")
        for i, v in enumerate(tab):
            fh.write(f"{BASE + 4 * i:05x}  [{i:3d}] {v:08x} {'<- replaced, in this patch' if v in ram else ''}\n")
        n = 0
        for i in listing.getInstructions(True):
            f = fm.getFunctionAt(i.getAddress())
            if f:
                fh.write(f"\n; ---- {i.getAddress()} {f.getName()}\n")
            fh.write(f"{i.getAddress()}  {i}\n")
            n += i.getLength()
    dec = DecompInterface()
    dec.openProgram(prog)
    with open(os.path.join(out, "ui_patch.c"), "w", encoding="utf-8", newline="\n") as fh:
        for f in fm.getFunctions(True):
            r = dec.decompileFunction(f, 60, mon)
            d = r.getDecompiledFunction()
            fh.write(f"// {f.getEntryPoint()} {f.getName()}\n{d.getC() if d else '/* failed */'}\n")
    proj.saveAs(prog, "/", "ui_patch", True)
    print(f"ui_patch: {len(tab)} table entries ({len(ram)} replaced), {fm.getFunctionCount()} functions, "
          f"{n} of {len(b) - 4 * len(tab)} code bytes disassembled")
    proj.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
