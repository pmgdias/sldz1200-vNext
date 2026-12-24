"""Apply analysis/symbols/*.csv and types to an open Ghidra program."""
from __future__ import annotations

import symbols
from ghidra_build import FIXUPS


def apply(prog, key: str):
    from ghidra.app.cmd.function import ApplyFunctionSignatureCmd, CreateFunctionCmd
    from ghidra.app.util.cparser.C import CParserUtils
    from ghidra.program.model.data import ArrayDataType, ByteDataType, DWordDataType, WordDataType
    from ghidra.program.model.listing import CodeUnit
    from ghidra.program.model.symbol import SourceType
    from ghidra.util.task import TaskMonitor

    sp = prog.getAddressFactory().getDefaultAddressSpace()
    A = lambda v: sp.getAddress(v)
    fm, symtab, listing = prog.getFunctionManager(), prog.getSymbolTable(), prog.getListing()
    tx = prog.startTransaction("symbols")
    stats = {"func": 0, "data": 0, "reg": 0, "proto_bad": 0, "missing": 0}
    try:
        for r in symbols.load("registers") + symbols.load("external_" + key[:2]):
            a = A(r["addr"])
            _label(symtab, a, r["name"], SourceType.USER_DEFINED)
            w = {"8": ByteDataType.dataType, "32": DWordDataType.dataType}.get(r.get("width", ""), WordDataType.dataType)
            if listing.isUndefined(a, a.add(w.getLength() - 1)):
                listing.createData(a, w)
            stats["reg"] += 1
        for r in symbols.load(key):
            a = A(r["addr"])
            if r["kind"] == "func":
                f = fm.getFunctionAt(a)
                if f is None:
                    CreateFunctionCmd(a).applyTo(prog, TaskMonitor.DUMMY)
                    f = fm.getFunctionAt(a)
                if f is None:
                    stats["missing"] += 1
                    continue
                try:
                    f.setName(r["name"], SourceType.USER_DEFINED)
                except Exception:
                    f.setName(f"{r['name']}_{r['address']}", SourceType.USER_DEFINED)
                if r.get("comment"):
                    f.setComment(f"[{r.get('confidence', '')}] {r['comment']}")
                if r.get("prototype"):
                    try:
                        sig = CParserUtils.parseSignature(None, prog, r["prototype"], False)
                        ApplyFunctionSignatureCmd(a, sig, SourceType.USER_DEFINED).applyTo(prog)
                    except Exception:
                        stats["proto_bad"] += 1
                if r["name"] in FIXUPS:
                    f.setCallFixup("ti_" + r["name"].lower())
                stats["func"] += 1
            else:
                _label(symtab, a, r["name"], SourceType.USER_DEFINED)
                if r.get("comment"):
                    listing.setComment(a, CodeUnit.REPEATABLE_COMMENT, r["comment"])
                stats["data"] += 1
    finally:
        prog.endTransaction(tx, True)
    print(f"{key}: symbols applied {stats}")


def _label(symtab, a, name, src):
    for s in symtab.getSymbols(a):
        if s.getName() == name:
            s.setPrimary()
            return
    symtab.createLabel(a, name, src).setPrimary()
