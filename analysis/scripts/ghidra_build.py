"""Create an analysed Ghidra project for one firmware program (PyGhidra).

    python ghidra_build.py <image> <project_dir>

Needs GHIDRA_INSTALL_DIR and JAVA_HOME.  The project is rebuilt from the
firmware file every time; names, types and comments come from
analysis/symbols/<image>.csv (see symbols.py), so nothing is lost by deleting
the project.
"""
from __future__ import annotations

import os
import shutil
import sys

import armscan
import fwimage

HERE = os.path.dirname(os.path.abspath(__file__))


def start():
    import pyghidra
    launcher = pyghidra.HeadlessPyGhidraLauncher(install_dir=os.environ["GHIDRA_INSTALL_DIR"])
    launcher.add_vmargs("-Xmx3g")
    launcher.start()


# TI runtime helpers expressed as the operation they perform, so the decompiler
# prints "a / b" instead of a call.  ghidra_apply.py attaches them by name.
# Doubles travel high word first: (r0,r1) op (r2,r3) -> (r0,r1).
_D2 = "local a:8 = (zext(r0) << 32) | zext(r1); local b:8 = (zext(r2) << 32) | zext(r3); "
_DR = " r0 = c(4); r1 = c:4;"
FIXUPS = {
    "IND_CALL": "call [r4];",
    "I_DIV": "local n:4 = r0; local d:4 = r1; r0 = n s% d; r1 = n s/ d;",
    "U_DIV": "local n:4 = r0; local d:4 = r1; r0 = n % d; r1 = n / d;",
    "FD_ADD": _D2 + "local c:8 = a f+ b;" + _DR,
    "FD_SUB": _D2 + "local c:8 = a f- b;" + _DR,
    "FD_MUL": _D2 + "local c:8 = a f* b;" + _DR,
    "FD_DIV": _D2 + "local c:8 = a f/ b;" + _DR,
    "FD_ITOD": "local c:8 = int2float(r0);" + _DR,
    "FD_DTOI": "local a:8 = (zext(r0) << 32) | zext(r1); r0 = trunc(a);",
}


def build(key: str, projdir: str):
    from java.io import ByteArrayInputStream
    from ghidra.app.plugin.core.analysis import AutoAnalysisManager
    from ghidra.base.project import GhidraProject
    from ghidra.program.database import ProgramDB
    from ghidra.program.model.address import AddressSet
    from ghidra.program.model.data import ArrayDataType, ByteDataType, DWordDataType, PointerDataType
    from ghidra.program.model.lang import CompilerSpecID, LanguageID
    from ghidra.program.model.listing import CodeUnit
    from ghidra.program.model.symbol import SourceType
    from ghidra.program.util import DefaultLanguageService
    from ghidra.util.task import TaskMonitor
    from ghidra.app.cmd.disassemble import ArmDisassembleCommand
    from ghidra.app.cmd.function import CreateFunctionCmd



    img = fwimage.IMAGES[key]
    scan = armscan.run(key)
    mon = TaskMonitor.DUMMY
    if os.path.isdir(projdir):
        shutil.rmtree(projdir)
    os.makedirs(projdir)
    proj = GhidraProject.createProject(projdir, key, False)
    lang = DefaultLanguageService.getLanguageService().getLanguage(LanguageID("ARM:LE:32:v4t"))
    cspec = lang.getCompilerSpecByID(CompilerSpecID("default"))
    prog = ProgramDB(key, lang, cspec, proj)   # the project is the consumer and releases it
    tx = prog.startTransaction("build")
    af = prog.getAddressFactory().getDefaultAddressSpace()
    A = lambda v: af.getAddress(v & 0xFFFFFFFF)
    mem = prog.getMemory()
    listing = prog.getListing()
    symtab = prog.getSymbolTable()
    try:
        prog.setExecutablePath(img.file)
        # initialised data worth seeing (strings, tables); scalars become comments
        big = [(d, b) for d, b in fwimage.cinit_records(img) if len(b) >= 8]
        small = [(d, b) for d, b in fwimage.cinit_records(img) if len(b) < 8]
        for s in list(img.segments) + list(fwimage.io_segments(key)):
            if s.file_off is not None:
                data = img.seg_bytes(s)
                pad = (-len(data)) & 3
                b = mem.createInitializedBlock(s.name, A(s.addr), ByteArrayInputStream(data + b"\0" * pad),
                                               len(data) + pad, mon, False)
                _perm(b, s)
                continue
            # split uninitialised blocks around large .cinit records
            lo, hi = s.addr, s.addr + s.size
            for d, blob in sorted(big):
                if lo <= d < hi:
                    if d > lo:
                        _perm(mem.createUninitializedBlock(f"{s.name}_{lo:x}", A(lo), d - lo, False), s)
                    _perm(mem.createInitializedBlock(f"CINIT_{d:x}", A(d), ByteArrayInputStream(blob),
                                                     len(blob), mon, False), s)
                    lo = d + len(blob)
            if hi > lo:
                nm = s.name if lo == s.addr else f"{s.name}_{lo:x}"
                _perm(mem.createUninitializedBlock(nm, A(lo), hi - lo, False), s)
        # _c_int00 does "ADD R0,R0,#1 / MOV PC,R0".  The core ignores the low bits,
        # but Ghidra takes them as a switch to Thumb.  Neutralise in the database only.
        if key.endswith("app"):
            for a in (0x0011002C, 0x00110048):
                assert (mem.getInt(A(a)) & 0xFFFFFFFF) == 0xE2800001, hex(a)
                mem.setInt(A(a), java_int(0xE2800000))
                listing.setComment(A(a), CodeUnit.EOL_COMMENT,
                                   "analysis patch: real instruction is ADD R0,R0,#1; MOV PC ignores bit 0")
        for d, blob in small:
            v = int.from_bytes(blob, "little")
            listing.setComment(A(d), CodeUnit.EOL_COMMENT, f"init {v:#x} ({len(blob)} byte{'s' * (len(blob) > 1)})")

        # The TI indirect-call helper takes its target in r4.
        from ghidra.program.database import SpecExtension
        for nm, body in FIXUPS.items():
            SpecExtension(prog).addReplaceCompilerSpecExtension(
                f'<callfixup name="ti_{nm.lower()}"><target name="{nm}"/><pcode><body><![CDATA[ {body} ]]></body></pcode></callfixup>', mon)

        # dead Thumb interworking stubs -> plain bytes, so they never look like code
        for a, t in scan.stubs.items():
            n = 8 if (scan.dis1(a + 4).mnemonic == "b") else 20
            listing.createData(A(a), ArrayDataType(ByteDataType.dataType, n, 1))
            listing.setComment(A(a), CodeUnit.EOL_COMMENT, f"unused Thumb-callable stub for {t:08x}")

        # exact instruction set from the scanner
        code = AddressSet()
        for a in scan.insn:
            code.add(A(a), A(a + 3))
        ArmDisassembleCommand(code, code, False).applyTo(prog, mon)
        for a in scan.data:
            if listing.isUndefined(A(a), A(a + 3)):
                try:
                    listing.createData(A(a), DWordDataType.dataType)
                except Exception:
                    pass
        for a in sorted(scan.funcs):
            CreateFunctionCmd(A(a)).applyTo(prog, mon)
        symtab.addExternalEntryPoint(A(img.entry))
        symtab.createLabel(A(img.entry), "_c_int00", SourceType.USER_DEFINED)

        opts = prog.getOptions("Analyzers")
        for off in ("ARM Aggressive Instruction Finder", "Aggressive Instruction Finder", "Embedded Media",
                    "Create Address Tables", "Function Start Search", "Function Start Search After Code",
                    "Function Start Search After Data", "Decompiler Parameter ID", "Demangler GNU",
                    "Non-Returning Functions - Discovered"):
            opts.setBoolean(off, False)
        mgr = AutoAnalysisManager.getAnalysisManager(prog)
        mgr.initializeOptions()
        mgr.reAnalyzeAll(None)
        mgr.startAnalysis(mon)
    finally:
        prog.endTransaction(tx, True)
    fm = prog.getFunctionManager()
    print(f"{key}: {fm.getFunctionCount()} functions, {listing.getNumInstructions()} instructions")
    proj.saveAs(prog, "/", key, True)
    proj.close()


def java_int(v: int) -> int:
    return v - (1 << 32) if v & 0x80000000 else v


def _perm(block, seg):
    block.setRead(True)
    block.setWrite(seg.perm in ("rw", "io"))
    block.setExecute(seg.perm == "rx")
    block.setVolatile(seg.perm == "io")
    block.setComment(seg.note)


if __name__ == "__main__":
    start()
    build(sys.argv[1], sys.argv[2])
