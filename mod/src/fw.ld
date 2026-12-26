/* Addresses in the original MD application (DZ12MD.DAT v2.3) */
wai_sem                 = 0x00935240;
sig_sem                 = 0x009353c8;
dly_tsk                 = 0x00933e18;
main_get_ticks_2ms      = 0x0093306c;

sdp_host_reset          = 0x0092b0f4;
sdp_card_switch         = 0x0092b358;
sdp_ack_media_change   = 0x0092a994;
sdp_changed        = 0x00d8df99;
sdp_detect_state        = 0x00d8e3d8;
sda_get_status          = 0x00907508;
sda_request             = 0x00a3dc8a;
sda_request_remount     = 0x009074bc;
sda_state               = 0x00a3dc88;
sda_reader_running      = 0x00a3dc82;
sda_track_count         = 0x00a3dc94;
sda_total_seconds       = 0x00a3dc98;
sda_track_table         = 0x00a3de78;
sda_reader_stop         = 0x00906cf0;
sda_reader_start        = 0x00906e20;
sda_reset_all           = 0x0090607c;

cdmp3_prepare           = 0x0092f258;
cdmp3_stream            = 0x0092f34c;
cdmp3_dsp_begin         = 0x0092f130;
cdmp3_first_frame       = 0x00c53778;
cdmp3_last_frame        = 0x00c5377c;
dsp_out_wait_done       = 0x0092edb4;
mp3_sector_to_frame     = 0x0092f640;
dec_index_put           = 0x0092fa74;
dec_index_clear         = 0x0092f9a4;
cd_deselect             = 0x00924e78;
cdmp3_carry             = 0x00c53774;
cdmp3_track_word        = 0x00c5378c;
cdmp3_data_end         = 0x00c55f9c;
mp3_rate_index          = 0x00c57bfc;
mp3_lookback_frames     = 0x00132cb0;
cd_abort                = 0x00cfa826;
cd_open_track           = 0x00cfa842;
dsp_out_pending         = 0x00c571b0;
cdf_pos            = 0x00c57c28;

sdplay_req_active       = 0x00d82324;
sdplay_req_first        = 0x00d82328;
sdplay_req_count        = 0x00d8232c;
sdplay_req_track        = 0x00d8232e;
sdplay_cancel           = 0x00d82333;
sdplay_request          = 0x0092d6fc;
sdplay_send_silence     = 0x0092d3b4;

dsp_switch_mode         = 0x0092ef80;
dsp_get_sector_ring     = 0x00931d6c;
dsp_tx_ring_set_buffer  = 0x00931a68;
dsp_tx_ring_free_slots  = 0x00931adc;
dsp_tx_ring_slot        = 0x00931b4c;
dsp_tx_ring_put_header  = 0x00931a10;
dsp_tx_ring_commit      = 0x00931aa8;

link_send_packet        = 0x00931290;
usr_pnl_own_buf         = 0x00d27338;
usr_pnl_own_len         = 0x00d271e4;
media_cur_disc_track    = 0x00d8d368;
media_cur_sd_track      = 0x00d8d36c;
