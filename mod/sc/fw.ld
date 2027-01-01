/* Addresses in the original SC application (DZ12SC.DAT v2.3) */
lcd_draw_text           = 0x0000292c;
lcd_update              = 0x0093621c;
media_command           = 0x0090999c;

lcd_clear               = 0x009363cc;
lcd_fill_rect           = 0x000027cc;
lcd_draw_buffer         = 0x018a2fc0;
lcd_base_layer          = 0x018b6810;
lcd_overlay_layer       = 0x018b5810;
lcd_bmp_file            = 0x018a2fd0;
media_get_track_title   = 0x0090a070;
media_get_track_count   = 0x0090a114;
play_req_goto_track     = 0x009064cc;
play_get_bpm            = 0x00905d78;
play_ahead              = 0x000002a8;
play_behind             = 0x000002ac;
play_track_id           = 0x0000030c;
play_ring_tags          = 0x00f8624c;
prop_get                = 0x00919da4;
prop_set                = 0x00919e8c;
ui_claim_lcd_keys       = 0x0090ce94;
ui_key_repeat           = 0x0091edb0;
ui_main_screen          = 0x00924ef0;
ui_main_wait_shown      = 0x018cc98c;
ui_main_message         = 0x018cc98f;
ui_main_state           = 0x018cc995;

ui_main_blank           = 0x018cc99d;
ui_main_ready           = 0x018cc9b2;
main_get_ticks          = 0x0093c50c;
media_selected          = 0x012eaaa0;
gpio_set_digital_out    = 0x0093c70c;

platter_speed_update    = 0x00001e1c;
platter_follow          = 0x012ea980;
platter_nominal_speed   = 0x012ea990;
platter_speed           = 0x012ea994;
platter_lock_count      = 0x012ea9d0;
play_speed_max          = 0x012ea998;
play_speed_min          = 0x012ea99c;
dsp_program             = 0x018ccb24;
dsp_mb_pitch_lock       = 0x00040158;
dsp_mb_speed            = 0x0004015a;
dsp_mb_deck_gain        = 0x0004015c;
dsp_mb_deck_gain_now    = 0x0004016e;
prop_values             = 0x018c514c;

tick_rotate_tasks       = 0x009062b8;
boost_main_until        = 0x012ea978;
boost_play_until        = 0x012ea97c;
dsp_load_sections       = 0x00941cec;
dsp_fx_sections         = 0x0021396c;
play_ring_audio         = 0x00f8a89c;

ctl_keys                = 0x0090eb58;
ctl_screen_events       = 0x0090e728;
panel_on_property       = 0x0091cf00;
panel_find_current      = 0x0091daf8;
panel_apply             = 0x0091c448;
panel_dirty             = 0x018c4ed8;
cfg_block               = 0x018c4ec8;
cfg_dirty               = 0x018c4ec5;
ui_function_screen      = 0x0093e3a0;
ui_function_draw_softkeys = 0x0093e120;
ui_function_row         = 0x018ccb36;
ui_draw_title_bar       = 0x0093ca28;
lcd_draw_text_box       = 0x0093650c;
