# Sources

Where the facts that do not come from the firmware itself were found. Links were checked in December 2026.

## About the turntable

| Source | Used for |
|---|---|
| [Service manual AD0404041C0](https://archive.org/download/manualzilla-id-6001086/6001086.pdf), 98 pages | chips and their functions, schematics (chip selects, GPIO), self-test mode, update procedure, version display |
| [Owner's manual RQT7114](https://archive.org/download/manualzilla-id-7256033/7256033.pdf) | user-visible features, formats, limits, power-on key combinations |
| [How to update Technics SL-DZ1200 firmware](http://www.devinz.org/how-to-update-technics-sl-dz1200-firmware.html) | distributes `SLDZ1200_Firmware_Update_2-3.zip`; its two files have the same SHA-256 as the files analysed here |
| [sldz1200.net forum, 512 MB card](https://web.archive.org/web/20060526224718/http://www.sldz1200.net:80/viewtopic.php?t=656) (archived) | "pads 1 and 2 light and pad 3 keeps flashing" with a card that is too large |
| [sldz1200.net forum, versions](https://web.archive.org/web/20060526231113/http://www.sldz1200.net:80/viewtopic.php?t=699) (archived), [virtualdj.com](https://virtualdj.com/forums/57209/Old_versions/Technics_SL-DZ1200.html) | versions seen in the wild: 0.1, 1.5, 1.7, 2.1, 2.3 |

The forum was already discussing v2.3 in April 2006, so the file date 2006-06-18 is probably a copy date.

## About the chips

| Source | Used for |
|---|---|
| [TI SPRA779, "MP3/AAC Player Implementation in RF3"](https://www.ti.com/lit/an/spra779/spra779.pdf) | the DSC25 decoder application that the DSP decoders are based on: command codes, thread structure, image-buffer driver |
| [TI DSC25 product bulletin](https://www.ti.com/pdfs/vf/vidimg/dsc25pb.pdf) | overview of the TMS320DSC25 |
| [TI SPRU574, TMS320DSC24 reference](https://www.ti.com/lit/ug/spru574/spru574.pdf) | the closest official register manual; names used where the DSC25 behaves the same |
| [mediOS source, DSC25 headers](https://github.com/jcrona/ArchOpen) (`medios/include/target/DSC25`) | register addresses of the DSC25 (Archos players use the same chip) |
| [Toshiba TC9271F/N/FS data sheet](https://ic-phoenix.com/datasheet/Toshiba/TC9271F-410172.pdf) | digital output chip: which bits of the audio data it reads |
| [Burr-Brown PCM1716 data sheet](https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/980/PCM1716.pdf) | audio converter: registers and data formats |
| [Rockbox `dm320.h`](https://raw.githubusercontent.com/Rockbox/rockbox/master/firmware/export/dm320.h) | register order of the MMC/SD controller in a later relative |
| TI [SPRU131G](https://www.ti.com/lit/ug/spru131g/spru131g.pdf) and [SPRU172C](https://www.ti.com/lit/ug/spru172c/spru172c.pdf) | TMS320C54x CPU, peripherals and instruction set |
| GNU binutils `tic54x` disassembler | independent check of our C54x disassembler |
| Linux `tmio_mmc` driver | register layout of the SD host controller family that the MN5772 matches |

There is no public TI register manual for the DSC25. Register names in [`registers.csv`](../analysis/symbols/registers.csv) come from the
sources above and were checked against how the firmware uses them; the comment column says where a name was only inferred.

## Software identified inside the firmware

| Component | Evidence |
|---|---|
| TOPPERS/JSP kernel (uITRON 4.0) | task, semaphore and event-flag tables, API behaviour, its log messages |
| FFS file system | string "FFS Ver 0.21 2-24-2000 Copyright(c) 1998-2000 Hiroyuki Ohnuki" |
| TI ARM C compiler runtime | start-up code, `IND$CALL`, division and floating-point helpers |
| TI DSP/BIOS and C54x compiler runtime | DSP configuration names `dsc25mp3.cdb`, `dsc25aac.cdb`, `lab10.cdb` |

## Not found

A TI DSC25 data sheet, the MN5772 data sheet, an official change log, firmware files other than v2.3, and any earlier published
analysis of this firmware.
