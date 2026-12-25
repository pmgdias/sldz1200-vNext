# Changelog

Versions of the modified SL-DZ1200 firmware. The number is `VERSION` in `mod/build.py`; from 1.1 on the unit shows it when it is switched on. What has been confirmed on a real turntable is listed in [docs/modifying.md](docs/modifying.md#what-is-known-from-the-real-unit).

## 1.1

Only simulated so far. The first version that also changes SC's file: both `.DAT` files have to be replaced.

- Shows the version and a build code below DZ1200 at start-up.
- The display says why a card cannot be played, instead of NO SD AUDIO TRACK.
- Songs of 320 kbps that begin with digital silence no longer start garbled.
- Protects the panel file of a card that only shows a message.
- Hands small cards with read errors to the original driver.

## 1.0

Runs on a real turntable since 24 December 2026.

- MP3 up to 320 kbps from disc and card.
- Ordinary MP3 files from the SD card.
- SDHC and SDXC cards, formatted as FAT32.
- Known problem: some songs of 320 kbps that begin with digital silence start garbled. Corrected in 1.1.
