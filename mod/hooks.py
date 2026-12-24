"""Every place where the original MD application (DZ12MD.DAT v2.3) is changed.

ENTRIES: the first instruction of a function is replaced by a jump to new code. If the original function is still needed, it stays
reachable as orig_<name>: a copy of the first instruction followed by a jump to the second one.
WORDS: single instructions or constants that get another value.

build.py refuses to work if the file does not contain the expected values at these places.
"""

ENTRIES = [
    # address   original first word  name                      new function                keep the original?
    (0x00935C4C, 0xE92D4000, "main_init_system",       "vn_boot",                  True),    # copies the new code to SDRAM at start-up
    (0x00930600, 0xE92D4030, "media_cmd_dispatch",     "vn_media_cmd_dispatch",    True),    # questions and requests from SC
    (0x00930488, 0xE92D4010, "media_cmd_title",        "vn_media_cmd_title",       True),    # track titles
    (0x00906E9C, 0xE92D43F0, "sda_mount_and_index",    "vn_sda_mount_and_index",   True),    # card inserted, removed or released
    (0x0092D544, 0xE92D4000, "sdplay_run_request",     "vn_sdplay_run_request",    True),    # audio requests for the card
    (0x009265E0, 0xE92D4070, "cdf_open",               "vn_cdf_open",              True),    # file functions of the MP3 player
    (0x00926308, 0xE92D40F0, "cdf_seek",               "vn_cdf_seek",              True),
    (0x009261E0, 0xE59FCA84, "cdf_tell",               "vn_cdf_tell",              False),
    (0x009263E4, 0xE92D47F0, "cdf_read",               "vn_cdf_read",              True),
    (0x0092636C, 0xE92D4070, "cdf_read_tail",          "vn_cdf_read_tail",         True),
    (0x00927758, 0xE92D4000, "mp3l_get_title",         "vn_mp3l_get_title",        True),
    (0x009276AC, 0xE92D4030, "mp3l_set_title",         "vn_mp3l_set_title",        True),
    (0x009240B0, 0xE59FCE28, "cd_abort_requested",     "vn_cd_abort_requested",    False),
    (0x0092A9C4, 0xE92D4070, "sdp_block_request",      "vn_sdp_block_request",     True),    # card driver of the unit's own files
    (0x0092B358, 0xE3A0C038, "sdp_card_switch",        "vn_card_switch",           False),   # contact that reports a card in the slot
]

WORDS = [
    # address   original    new         what
    (0x0092F7C4, 0xE28EEBBB, 0xE28EEA4E, "highest MP3 bit rate 320 instead of 192 kbps (disc and card)"),
]
