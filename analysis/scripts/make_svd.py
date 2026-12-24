"""Write a CMSIS-SVD description of the TMS320DSC25 peripherals from registers.csv.

    python make_svd.py <out.svd> [--compact]

--compact leaves out the registers, for tools that take the XML on the command
line (Windows limits that to 32 KB).  Usable with `rea inspect-firmware-mmio --svd-xml`, Ghidra's SVD importer, etc.
"""
import sys
from xml.sax.saxutils import escape

import symbols

GROUPS = [("TIMER0", 0x000), ("TIMER1", 0x080), ("TIMER2", 0x100), ("TIMER3", 0x180), ("SERIAL0", 0x200), ("SERIAL1", 0x280),
          ("UART0", 0x300), ("UART1", 0x380), ("WDT", 0x400), ("INTC", 0x500), ("GIO", 0x580), ("DSPC", 0x600), ("OSD", 0x680),
          ("VENC", 0x800), ("CLKC", 0x880), ("BUSC", 0x900), ("SDRAMC", 0x980), ("EMIF", 0xA00), ("MMCSD", 0xA80)]

regs = symbols.load("registers")
out = ['<?xml version="1.0" encoding="utf-8"?>',
       '<device schemaVersion="1.3" xmlns:xs="http://www.w3.org/2001/XMLSchema-instance">',
       "  <name>TMS320DSC25</name><version>0.1</version>",
       "  <description>TI TMS320DSC25 ARM-side peripherals, reconstructed (see docs)</description>",
       "  <addressUnitBits>8</addressUnitBits><width>32</width><size>16</size><peripherals>"]
for name, off in GROUPS:
    base = 0x30000 + off
    mine = [r for r in regs if r["name"].startswith(name + "_") and base <= r["addr"] < base + 0x80]
    out.append(f"    <peripheral><name>{name}</name><baseAddress>{base:#010x}</baseAddress>"
               f"<addressBlock><offset>0x0</offset><size>0x80</size><usage>registers</usage></addressBlock><registers>")
    for r in [] if "--compact" in sys.argv else mine:
        out.append(f"      <register><name>{r['name'][len(name) + 1:]}</name><description>{escape(r.get('comment') or r['name'])}</description>"
                   f"<addressOffset>{r['addr'] - base:#x}</addressOffset><size>16</size></register>")
    out.append("    </registers></peripheral>")
out.append("  </peripherals></device>")
open(sys.argv[1], "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")
print(sys.argv[1], sum(1 for x in out if "<register>" in x), "registers in", len(GROUPS), "peripherals")
