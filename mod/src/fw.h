/* What the new code uses of the original MD application (DZ12MD.DAT v2.3).
   Addresses are in fw.ld; build.py checks them against analysis/symbols/md_app.csv. */
#ifndef FW_H
#define FW_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef volatile unsigned short vu16;

/* ---- kernel (TOPPERS/JSP). Never call these from an interrupt. */
int wai_sem(int id);
int sig_sem(int id);
int dly_tsk(int ms);
u32 main_get_ticks_2ms(void);                       /* counts 2 ms steps */

/* ---- SD card */
void sdp_host_reset(void);                          /* resets the MN5772 and sets its registers to defaults; takes about 12 ms */
int sdp_card_switch(void);                          /* 1 = a card is in the slot; replaced by vn_card_switch */
int sda_get_status(void);                           /* answer to command 00 for SD: 0 ready, 1 busy, 2 no card, 3 loading */
void sdp_ack_media_change(int which);              /* 1 = flag of the polled driver */
extern u8 sdp_changed;                         /* 1 = new card that the polled driver has not started yet */
extern volatile u32 sdp_detect_state;               /* bit 31 card in, bit 30 card out; bits 3-0 count samples that say otherwise */
void sda_request_remount(void);                         /* loads the card, if it is selected and sda_state is not 4 or 5 */
extern u16 sda_state;                                   /* 0 idle, 1 no card, 2 nothing on it, 4 loaded, 5 with a track */
extern u16 sda_request;                             /* 1 mount, 2 unmount, 3 load track; cleared by sda_manager_poll when done */
extern u32 sda_track_count, sda_total_seconds;      /* of an SD-Audio card */
extern u16 sda_track_table[999];
extern volatile u8 sda_reader_running;
void sda_reader_stop(void);                         /* ends task 4, the read-ahead for SD-Audio, if it runs */
void sda_reader_start(void);
int sda_reset_all(void);                            /* forgets everything about the SD-Audio card */

/* ---- MP3 player of the disc side; all of it runs in task 2 */
u32 cdmp3_prepare(u32 album, u32 track);            /* loads the MP3 program into the DSP and opens the track through cdf_open */
int cdmp3_stream(u32 first, u32 count);             /* decodes sectors (1/75 s) into the ring towards SC */
u32 cdmp3_dsp_begin(void);                          /* resets the decoder; 0 = good */
u32 dsp_out_wait_done(void);                        /* waits for the frame that is with the decoder, up to 500 ms; 0 = good */
extern u32 cdmp3_first_frame, cdmp3_last_frame;     /* the sound of other frames is thrown away */
u32 mp3_sector_to_frame(u32 sector, u32 *offset);
void dec_index_put(u32 frame, u32 offset);          /* tells the player where a frame starts in the file */
void dec_index_clear(void);
extern u8 cdmp3_carry;                              /* 1 = the last frame had an odd length: the decoder already has the first byte of the next one */
void cd_deselect(void);                             /* stops everything the disc side is doing */
extern u32 cdmp3_track_word;                        /* bit 24 SD, bits 23-12 album, bits 11-0 track */
extern u32 cdmp3_data_end;                         /* 0 = the open track cannot be played */
extern u8 mp3_rate_index;                           /* 0 = 44.1, 1 = 48, 2 = 32 kHz */
extern const u16 mp3_lookback_frames[4];
extern u16 cd_open_track;                           /* track that the disc player believes to be open */
extern volatile u16 dsp_out_pending;                /* 1 = a frame is with the decoder */
extern u8 cd_abort;                                 /* 1 = stop the running disc request */

/* ---- requests for audio from SD: written by task 1, served by task 2 */
extern volatile u8 sdplay_req_active, sdplay_cancel;
extern u32 sdplay_req_first;
extern u16 sdplay_req_count, sdplay_req_track;
void sdplay_request(u32 track, u32 first, u32 count);
void sdplay_send_silence(u32 track, u32 first, u32 count);

/* ---- ring of audio blocks towards SC, DSP mode 0 */
u32 dsp_switch_mode(int mode, int force);           /* loads the DSP program: 0 = CD audio and silence, 1 = MP3 */
u8 *dsp_get_sector_ring(void);
void dsp_tx_ring_set_buffer(void *buffer);
int dsp_tx_ring_free_slots(void);
u16 *dsp_tx_ring_slot(void);                        /* where the next block of 2352 bytes goes */
void dsp_tx_ring_put_header(const void *header);    /* two words: track, number of the block */
void dsp_tx_ring_commit(void);

/* ---- link to SC */
void link_send_packet(const void *p, int n);
extern u32 media_cur_disc_track, media_cur_sd_track;

/* ---- original versions of the functions that are replaced; build.py makes these entry points */
u32 orig_media_cmd_dispatch(const u8 *msg);
u32 orig_media_cmd_title(const u8 *msg);
int orig_sda_mount_and_index(void);
void orig_sdplay_run_request(void);
u32 orig_cdf_open(u32 album, u32 track);
u32 orig_cdf_seek(u32 pos);
u32 orig_cdf_read(void *buf, u32 n);
char *orig_cdf_read_tail(u32 album, u32 track);
char *orig_mp3l_get_title(u32 album, u32 track);
int orig_mp3l_set_title(u32 album, u32 track, const char *text, int n);
u32 orig_sdp_block_request(const u16 *req);
int orig_usr_pnl_create(int medium, u32 id, u32 size);      /* panel data of a medium (0 disc, 1 card): new file on the card */
int orig_usr_pnl_delete(int medium, u32 id);
int orig_usr_pnl_read(int medium, u32 id, void *to, int size);     /* bytes read, -104 = there is none */
extern u32 usr_pnl_own_buf[], usr_pnl_own_len;          /* the panel file of the card, read when it is inserted; 0 bytes = none */
u32 orig_cdmp3_dsp_feed(u32 frame, u8 *data, u32 bytes);
extern u32 cdf_pos;                            /* what the original cdf_tell returns */

/* DSP memory seen by the ARM */
#define DSP_WORD(a) (*(vu16 *)(0x40000 + 2 * (a)))

#endif
