"""Runs the screens of the SC program (properties, main loop, drawing) in an ARM emulator and collects the pictures. Replaced: the kernel, the transfer to the
display, the panel, the EEPROM (empty), the player. Questions to MD go to a function of the caller."""
import csv
import os
import struct
import sys

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, Uc, UcError
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis", "scripts"))
import fwimage  # noqa: E402

STOP, STACK = 0x30000000, 0x17C0000
ARGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
SILENT = ("wai_sem sig_sem pol_sem unl_cpu loc_cpu dly_tsk act_tsk chg_pri ichg_pri wup_tsk slp_tsk uart0_send_msg uart0_tx_flush uilink_upload_patch_and_sync "
          "uilink_resync_switches eeprom_write play_req_motor play_req_reverse play_req_goto_track platter_set_mode play_req_replace_cue play_set_auto_cue "
          "play_req_loop_start play_req_loop_set play_query_seek_value play_req_store_cue play_req_select_medium play_req_loop_off play_req_suspend play_req_resume").split()
FONTS = 0x1D0A00                                               # font table, 20 bytes per font


class Screens:
    def __init__(self, path, ask, mode=0):
        """ask(code, first argument) -> 32 bytes, a number, or None for no answer. mode = keys held when switched on, 0 = none"""
        raw = self.raw = open(path, "rb").read()
        img = fwimage.IMAGES["sc_app"]
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        for a, n in ((0, 0x10000), (0x30000, 0x30000), (0x100000, 0x200000), (0x900000, 0x1000000), (0x6900000, 0x1000), (STOP, 0x1000)):
            uc.mem_map(a, n)
        uc.mem_write(0x100000, raw.ljust(0x200000, b"\xFF"))
        for s in img.segments:
            if s.name in ("IRAM_CODE", "SDRAM_CODE"):
                uc.mem_write(s.addr, raw[s.file_off:s.file_off + s.size])
        for a, b in fwimage.cinit_records(img):
            uc.mem_write(a, bytes(b))
        with open(os.path.join(HERE, "..", "..", "analysis", "symbols", "sc_app.csv"), encoding="utf8") as f:
            self.at = {r["name"]: int(r["address"], 16) for r in csv.DictReader(f)}
        self.part = 0                                          # third argument of the question that is being answered
        self.t, self.pictures, self.questions, self.ask, self.lowest = 0, [], [], ask, STACK
        self.stubs = {self.at[n]: lambda *r: 0 for n in SILENT}
        self.stubs.update({self.at["main_get_ticks"]: lambda *r: self.t, self.at["main_get_power_on_mode"]: lambda *r: mode, self.at["cue_bank_is_full"]: lambda *r: 1,
                           self.at["lcd_update"]: self.update, self.at["link_command"]: self.link, self.at["eeprom_read"]: self.eeprom})
        uc.mem_write(self.at["eeprom_type"], bytes(2))
        uc.mem_write(self.at["lcd_fb_locked"], b"\1\0")
        uc.mem_write(self.at["lcd_draw_buffer"], struct.pack("<I", 0x18B6810))
        for a in self.stubs:
            uc.hook_add(UC_HOOK_CODE, self.replaced, begin=a, end=a)
        w, = struct.unpack("<I", uc.mem_read(0x941EE8, 4))      # the unit loads the DSP before the first screen. The new firmware copies its fast code to internal RAM there
        if w != 0xEBFFFF7F:
            d = w & 0xFFFFFF
            self.call(0x941EE8 + 8 + 4 * (d - (d >> 23 << 24)), self.at["dsp_fx_sections"])
        for name in ("panel_init", "prop_init", "pad_init"):
            self.call(self.at[name])
        self.call(0x91ED00)                                    # message 3000 to every screen, then the start-up screen

    def replaced(self, uc, a, n, _):
        self.lowest = min(self.lowest, uc.reg_read(UC_ARM_REG_SP))
        r = self.stubs[a](*[uc.reg_read(x) for x in ARGS])
        uc.reg_write(UC_ARM_REG_R0, (r or 0) & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def update(self, *r):
        self.pictures.append((2 * self.t, bytes(self.uc.mem_read(0x18B6810, 0x4000))))

    def eeprom(self, to, address, n, _):
        self.uc.mem_write(to, b"\xFF" * n)
        return n

    def link(self, request, *r):
        code, a, b, self.part, _ = struct.unpack("<5I", self.uc.mem_read(request, 20))
        self.questions.append((2 * self.t, code & 0xFF, a))
        answer = self.ask(code & 0xFF, a)
        if answer is None:
            self.t += 250                                      # half a second without an answer
            return -1
        if isinstance(answer, bytes):
            self.uc.mem_write(b, answer)
        else:
            self.uc.mem_write(request + 16, struct.pack("<I", answer))
        return 0

    def call(self, f, *args):
        uc = self.uc
        for r, v in zip(ARGS, list(args) + [0] * 4):
            uc.reg_write(r, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_CPSR, 0x1F)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, STOP)
        try:
            uc.emu_start(f, STOP, count=3000000)
        except UcError as e:
            raise RuntimeError(f"{e} at {uc.reg_read(UC_ARM_REG_PC):08x}, lr {uc.reg_read(UC_ARM_REG_LR):08x}") from None
        assert uc.reg_read(UC_ARM_REG_PC) == STOP and uc.reg_read(UC_ARM_REG_SP) == STACK, f"{f:08x} does not come back properly"
        return uc.reg_read(UC_ARM_REG_R0)

    def run(self, ms):
        """main loop: timers and slow jobs every 96 ms, properties every 6 ms"""
        end = self.t + ms // 2
        while self.t < end:
            self.t += 1
            if self.t % 48 == 12:
                self.call(0x91EA5C)
                self.call(0x90E560)
            if self.t % 3 == 0:
                self.call(0x91EA38)
                self.call(self.at["prop_dispatch"])
                self.call(0x91E6D4)

    def read(self, picture, y, font):
        """the text centred at the row y and nothing else in these rows: the string, "" if they are dark, None if something else is there"""
        width, height, _, strips, dots = struct.unpack("<4HI", self.uc.mem_read(FONTS + 20 * font, 12))
        assert strips == 1
        glyphs = bytes(self.uc.mem_read(dots, 95 * height))
        known = {glyphs[height * i:height * (i + 1)]: chr(32 + i) for i in range(95)}
        rows = [picture[(y + r) * 128:(y + r + 1) * 128] for r in range(height)]
        if not any(map(any, rows)):
            return ""
        for n in range(1, 128 // width + 1):
            x0 = 64 - n * width // 2
            cells = [known.get(bytes(sum(0x80 >> k for k in range(width) if row[x0 + i * width + k]) for row in rows)) for i in range(n)]
            if None not in cells and not any(any(row[:x0]) or any(row[x0 + n * width:]) for row in rows):
                return "".join(cells).strip()
        return None


def reach(picture, first_row):
    """how far the lit dots from this row on are from the middle of the display, which is round"""
    return max((((x - 63.5) ** 2 + (y - 63.5) ** 2) ** 0.5 for y in range(first_row, 128) for x in range(128) if picture[128 * y + x]), default=0)


def save(picture, path, scale=4):
    """as the owner sees it: lit dots are light"""
    from PIL import Image
    Image.frombytes("L", (128, 128), bytes(255 if x else 30 for x in picture)).resize((128 * scale, 128 * scale), 0).save(path)
