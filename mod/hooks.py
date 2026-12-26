"""Every place where the original programs (v2.3) are changed: ENTRIES and WORDS in DZ12MD.DAT, SC and SC_FULL in DZ12SC.DAT.

ENTRIES: the first instruction of a function is replaced by a jump to new code. If the original function is still needed, it stays
reachable as orig_<name>: a copy of the first instruction followed by a jump to the second one.
WORDS: single instructions or constants that get another value.
SC, SC_FULL: a name stands for a jump to that new function, a name after @ for a call of it, a name after = for its address (entry of a table). SC_FULL is left out by --only-bitrate.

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
    (0x0092F1C4, 0xE92D4070, "cdmp3_dsp_feed",         "vn_cdmp3_dsp_feed",        True),    # every MP3 frame for the decoder, from disc and card
    (0x009240B0, 0xE59FCE28, "cd_abort_requested",     "vn_cd_abort_requested",    False),
    (0x0092A9C4, 0xE92D4070, "sdp_block_request",      "vn_sdp_block_request",     True),    # card driver of the unit's own files
    (0x0092B358, 0xE3A0C038, "sdp_card_switch",        "vn_card_switch",           False),   # contact that reports a card in the slot
    (0x0091FE74, 0xE92D43F0, "usr_pnl_create",         "vn_usr_pnl_create",        True),    # no panel data for a card that only shows a message
    (0x00920E2C, 0xE92D4070, "usr_pnl_delete",         "vn_usr_pnl_delete",        True),
    (0x00920630, 0xE92D47F0, "usr_pnl_read",           "vn_usr_pnl_read",          True),    # the card's own panel file only if it belongs to the songs that are on it now
]

WORDS = [
    # address   original    new         what
    (0x0092F7C4, 0xE28EEBBB, 0xE28EEA4E, "highest MP3 bit rate 320 instead of 192 kbps (disc and card)"),
]

ALBUM_TITLE = (0x00924ED8, 0xE51F02C0)      # cd_get_album_title: always returned 32 zeros, now the name of this firmware (see build.py)

SC = [
    # address   original    new                 what
    (0x0093D5B8, 0xE59FF38C, "vn_show_version", "start-up screen: shows the name of the MD firmware below DZ1200, then lcd_update as before"),
    (0x0093D5C0, 0xE3A01012, 0xE3A01020,        "this screen stays for 3 seconds instead of 1.7"),
]

SC_FULL = [
    (0x0023C448, 0x00001E1C, "=vn_platter",       "interrupt of the panel processor (runs at 000036f8): pitch lock off while the platter is moved by hand, then platter_speed_update as before"),
    (0x00238500, 0x00924EF0, "=vn_main_screen",   "table of screens, 11: main screen, now with artist and title; EXECUTE opens the browser"),
    (0x00238510, 0x00944708, "=vn_browse_screen", "table of screens, 15: empty and never opened by the original, now the browser"),
    (0x00927AC0, 0x0093621C, "=vn_main_update",   "main screen: called instead of lcd_update"),
    (0x00927AF0, 0x00924EF0, "=vn_main_screen",   "main screen: drawn again after PLEASE WAIT"),
    (0x001107AC, 0x00030000, 0x00008000,          "size of the C heap: 32 KB instead of 192. The rest belongs to the new pitch lock"),
    (0x00943B90, 0x009062B8, "=vn_tick",          "timer, every 1 ms: jumps of the new pitch lock, after tick_rotate_tasks"),
    (0x00941E68, 0xEBFFFF9F, "@vn_dsp_load",      "loading a program into the DSP: the player gets 34 changed words, which do nothing until the new pitch lock is switched on"),
    (0x00941E94, 0xEBFFFF94, "@vn_dsp_load",      "the same for the other program, which stays as it is"),
    (0x00941EE8, 0xEBFFFF7F, "@vn_dsp_load",      "the same at the start"),
    (0x0023844C, 0x0090EB58, "=vn_keys",          "table of listeners: keys. TYPE - and + bend the pitch if no effect is on, then the original function"),
    (0x0023846C, 0x0090E728, "=vn_screen_events", "table of listeners: screens and timers. Every pass of the main loop: cue pads and loop follow the song, then as before"),
    (0x0023849C, 0x0091CF00, "=vn_panel_property", "table of listeners: EEPROM. Keeps the points of a song out of it"),
    (0x00238530, 0x0093E3A0, "=vn_function_screen", "table of screens, 1D: FUNCTION menu, now with a page for new settings"),
    (0x009115D4, 0xE59FF9B8, "vn_tempo",          "speed for the player: tempo with pitch bend instead of prop_get(8)"),
    (0x00911610, 0xE59FF97C, "vn_reset",          "the same: RESET, off while the pitch is bent, instead of prop_get(9)"),
    (0x00907BE0, 0x00905D78, "=vn_bpm",           "state of the player: beats per minute from the tag instead of play_get_bpm"),
    (0x00925128, 0xE3A0106C, 0xE3A0106A,          "CUE BANK= two rows higher, which makes room for the track number"),
    (0x00927060, 0xE3A0106B, 0xE3A01069,          "its number: cleared"),
    (0x009270A0, 0xE3A0106B, 0xE3A01069,          "its number: bank in use"),
    (0x009270C0, 0xE3A0106B, 0xE3A01069,          "its number: empty bank"),
    (0x009270D8, 0xE3A0106B, 0xE3A01069,          "bank of the disc: cleared"),
    (0x00927108, 0xE3A0106B, 0xE3A01069,          "bank of the disc: in use"),
    (0x00927120, 0xE3A0106B, 0xE3A01069,          "bank of the disc: empty"),
]
