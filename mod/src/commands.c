/* What SC asks about the card, and what happens when a card comes and goes. */
#include "vnext.h"

#define SD_BIT 0x01000000
#define MOUNT 1

static u32 arg(const u8 *m, int i) { m += 1 + 4 * i; return m[0] | m[1] << 8 | m[2] << 16 | (u32)m[3] << 24; }

static u32 track_length(u32 word)
{
    u32 r, track = song_of(word);
    if (track >= vn.tracks)
        return 0;
    lock();
    r = vn.active && track_examine(&tracks[track], main_get_ticks_2ms() + 100) ? tracks[track].length : 0;     /* 200 ms; 0: SC asks again */
    unlock();
    return r;
}

/* commands 00-03, 05, 07, 09, 0B-0D, 11. Runs in task 1 */
u32 vn_media_cmd_dispatch(const u8 *msg)
{
    u32 a = arg(msg, 0), b = arg(msg, 1), c = arg(msg, 2), album = a >> 12 & 0xFFF, word = a & 0x1FFFFFF;

    if (msg[0] == 0x09 && (a & SD_BIT))
        vn.told = vn.active && vn.message;
    if (!(a & SD_BIT) || !vn.active)
        return orig_media_cmd_dispatch(msg);
    switch (msg[0]) {
    case 0x05:                                          /* send audio: b = first sector, c = number of sectors */
    case 0x0D:                                          /* prepare a track */
        if (media_cur_sd_track != word) {
            cd_deselect();
            media_cur_disc_track = 0xFFFFFFFF;
            media_cur_sd_track = word;
        }
        if (msg[0] == 0x05)
            sdplay_request(a & 0xFFFF, b, c & 0xFFFF);
        return 0;
    case 0x07:
        return (vn.tracks + BLOCK - 1) / BLOCK;
    case 0x09:
        return album * BLOCK >= vn.tracks ? 0 : vn.tracks - album * BLOCK < BLOCK ? vn.tracks - album * BLOCK : BLOCK;
    case 0x0B:
        return track_length(a & 0xFFFFFF);
    case 0x0C:                                          /* only 10 bits for the number of songs */
        return (u32)(vn.tracks > 1023 ? 1023 : vn.tracks) << 22 | (vn.seconds & 0x3FFFFF);
    }
    return orig_media_cmd_dispatch(msg);                /* 00 status, 01 select, 02 stop, 03 type: as for SD-Audio */
}

static void bpm_text(char *to, u32 bpm, int key)
{
    static const char form[] = "BPM:000 KEY:00";
    if (!bpm && key < 0)
        return;
    memcpy(to, form, sizeof form);
    to[4] = '0' + bpm / 100;
    to[5] = '0' + bpm / 10 % 10;
    to[6] = '0' + bpm % 10;
    if (key < 0)
        to[7] = 0;
    else {
        to[12] = '0' + key / 10;
        to[13] = '0' + key % 10;
    }
}

/* Answers about the folders, 32 bytes. Numbers: 'F', 1, then number of folders, number of this one, first song, number of songs, low byte first. Zeros = there is none.
   About the first letter: 'L', 1, then number of the song or folder */
static void folder_answer(u32 part, u32 n, u32 how, char *to)
{
    u32 v[4], i;
    memset(to, 0, 32);
    if (part == 9) {
        if (n >= (how & LETTER_FOLDERS ? group_count : vn.tracks))
            return;
        n = library_letter(n, how);
        to[0] = 'L';
        to[1] = 1;
        to[2] = n;
        to[3] = n >> 8;
        return;
    }
    if (part == 7)
        n = n < vn.tracks ? library_group_of(n) : group_count;
    if (n >= group_count)
        return;
    if (part == 8) {
        memcpy(to, groups[n].name, 32);
        return;
    }
    v[0] = group_count;
    v[1] = n;
    v[2] = groups[n].first;
    v[3] = groups[n].count;
    to[0] = 'F';
    to[1] = 1;
    for (i = 0; i < 4; i++) {
        to[2 + 2 * i] = v[i];
        to[3 + 2 * i] = v[i] >> 8;
    }
}

/* Commands 08 and 0A: titles. The original SC always sends 0 as the third argument of 0A. The main screen of the modified SC (../sc/mainscreen.c) asks for
   1, 2 = artist and 3, 4 = title, first and second 32 characters, taken from the tag. Without a tag, and for SD-Audio, it gets what there is.
   5 = beats per minute and key from the tag, as the text BPM:128 KEY:19, or BPM:128, or nothing. 000 = not there; the numbers of the keys are those of track_key.
   The browser (../sc/browser.c) asks for the folders: 6 = numbers of folder n, 7 = numbers of the
   folder with song n, 8 = name of folder n, 9 = song or folder where the first letter changes, bits 8-31 = LETTER_... in vnext.h. 10 to 13 (hexadecimal) = measurements, see measure.c; bits 8-31 are a position in the song.
   20 to 2E = what is stored on the card, see storage.c. */
u32 vn_media_cmd_title(const u8 *msg)
{
    static u8 reply[0x25];
    u32 a = arg(msg, 0), more = msg[0] == 0x0A ? arg(msg, 2) : 0, part = more & 0xFF, song = song_of(a & 0xFFFFFF), i;
    static char copy[NAME_SIZE];
    const char *text = 0;

    if (!(a & SD_BIT) || (!vn.active && (part == 0 || part == 3)))
        return orig_media_cmd_title(msg);
    if (part >= 0x10 && part <= 0x13 && vn.active && song < vn.tracks) {
        for (i = 0; i < 5; i++)
            reply[i] = msg[i];
        measure_answer(part, a & 0xFFFFFF, more >> 8, reply + 5);
        link_send_packet(reply, sizeof reply);
        return 0;
    }
    if (part >= 0x20 && part <= 0x2E) {
        storage_answer(part, a & 0xFFFFFF, more >> 8, (u8 *)copy);
        if (!vn.active || vn.message)
            memset(copy, 0, 32);
        for (i = 0; i < 5; i++)
            reply[i] = msg[i];
        memcpy(reply + 5, copy, 32);
        link_send_packet(reply, sizeof reply);
        storage_work();
        return 0;
    }
    if (part >= 6 && part <= 9 && vn.active && !vn.message) {
        folder_answer(part, part == 7 || (part == 9 && !(more >> 8 & LETTER_FOLDERS)) ? song : a & 0xFFF, more >> 8, copy);
        for (i = 0; i < 5; i++)
            reply[i] = msg[i];
        memcpy(reply + 5, copy, 32);
        link_send_packet(reply, sizeof reply);
        return 0;
    }
    if (!vn.active || part > 5)
        text = "";
    else if (msg[0] == 0x08)
        text = "SD CARD";
    else if (song < vn.tracks) {
        text = tracks[song].title;
        if (part && vn.message)
            text = part == 3 ? text : "";
        else if (part) {
            lock();
            copy[0] = 0;
            if (vn.active && part == 5)
                bpm_text(copy, track_bpm(&tracks[song]), track_key(&tracks[song]));
            else if (vn.active)
                memcpy(copy, track_name(&tracks[song], part < 3), sizeof copy);
            unlock();
            text = part & 1 ? copy : strlen(copy) > 32 ? copy + 32 : "";
        }
    }
    for (i = 0; i < 5; i++)
        reply[i] = msg[i];
    for (i = 0; i < 32; i++)
        reply[5 + i] = !text ? 0xFF : *text ? *text++ : 0;
    link_send_packet(reply, sizeof reply);
    return 0;
}

/* SC takes this number as the identity of the card (cue points are stored under it) and its low 22 bits as the total playing time in seconds. It has to be
   the same every time. Examining a file takes 10 to 20 ms, and nothing else is served meanwhile, not even the disc. So only the first files are examined. The time
   of the others, and of files that would have to be read completely, is calculated from their size with the average bit rate of the examined ones. */
#define EXAMINED 40
static u32 total_seconds(void)
{
    unsigned long long known = 0, length = 0, rest = 0, wav = 0;
    u32 i;
    for (i = 0; i < vn.tracks; i++) {
        struct track *t = &tracks[i];
        int examined = i < EXAMINED && card_errors < MAX_ERRORS && track_examine(t, 0);
        if (examined && t->length == BAD_TRACK)
            continue;
        if (t->wav)
            wav += examined ? t->length : t->size / 2352;
        else if (!examined)
            rest += t->size;
        else {
            known += t->size;
            length += t->length;
        }
    }
    return (length + wav + (known ? rest * length / known : rest / 320)) / 75;              /* 320 bytes in 1/75 s = 192 kbps */
}

/* What the original function does when an SD-Audio card is gone. It is repeated here because the original looks at the card switch again and would start whatever
   card is in the slot by then; with SDHC that never ends. */
static int forget_card(void)
{
    u32 i;
    sda_track_count = sda_total_seconds = 0;
    for (i = 0; i < 999; i++)
        sda_track_table[i] = 0xFFFF;
    sda_reader_stop();
    sda_reset_all();
    sda_reader_start();
    for (i = 0; i < 50 && !sda_reader_running; i++)     /* the original does not wait. If the task is started once more before it runs, it can never be ended again */
        dly_tsk(1);
    return 0;
}

static u8 sd_audio;                                     /* the original code has mounted this card */
static int card_error, file_error;                      /* results of the last attempt, 0 = good */

static int start_card(int again)
{
    card_error = again ? card_start() : 0;
    file_error = card_error ? 0 : library_mount();
    return card_error || file_error;
}

#define MESSAGE_SECONDS 10
#define MESSAGE_ID (1 << 22 | MESSAGE_SECONDS)          /* what SC takes as the identity of every card that shows a message, see command 0C */

/* A card that cannot be played is offered as one track with ten seconds of silence; its title says why. The original shows NO SD AUDIO TRACK in all these cases.
   It still does so for a card up to 2 GB that is in order and just has no music on it: SC treats a card with a track as a medium of its own, and the display and the
   buttons would no longer behave as usual for somebody who uses the card for sample pads. */
static int show_error(int answered)
{
    static const char format[] = "NOT FAT32/EXFAT: FORMAT ON A PC", own[] = "NO FILE SYSTEM: USE SD FORMAT", none[] = "NO MP3 FILES ON THIS CARD";
    int faulty = card_error || card_errors || !answered;
    if (!faulty && !file_error && card_is_standard())
        return -1;
    lock();
    memset(&tracks[0], 0, sizeof tracks[0]);
    if (faulty)
        card_describe(tracks[0].title, card_error);
    else if (!file_error)
        memcpy(tracks[0].title, none, sizeof none);
    else if (card_is_standard())                        /* FAT32 would do for music, but not for sample pads */
        memcpy(tracks[0].title, own, sizeof own);
    else
        memcpy(tracks[0].title, format, sizeof format);
    tracks[0].length = 75 * MESSAGE_SECONDS;
    vn.tracks = vn.message = 1;
    vn.seconds = MESSAGE_SECONDS;
    vn.active = 1;
    unlock();
    return 0;
}

/* SC offers to save panel data (cue points) for every card with a track, and first deletes what is on the card. A message has no panel data, and the card may only be
   unreadable for the moment. -20 = NO DATA on the display */
static int is_message(int medium, u32 id) { return medium == 1 && id == MESSAGE_ID; }
int vn_usr_pnl_create(int medium, u32 id, u32 size) { return is_message(medium, id) ? -20 : orig_usr_pnl_create(medium, id, size); }
int vn_usr_pnl_delete(int medium, u32 id) { return is_message(medium, id) ? -20 : orig_usr_pnl_delete(medium, id); }

/* The panel file of a card has the same name whatever is on the card. If its songs have been changed on a PC, the file belongs to a medium that does not exist any more:
   SC would not use it, but not its own newer cue points either (B2). So the answer is "there is none", and SC takes its own. The file stays until panel data are saved again */
int vn_usr_pnl_read(int medium, u32 id, void *to, int size)
{
    if (medium == 1 && usr_pnl_own_len >= 0x1C && (memcmp(usr_pnl_own_buf, "DZ1200 PANELINFO", 16) || usr_pnl_own_buf[5] != 1 || usr_pnl_own_buf[6] != id))
        return -104;
    return orig_usr_pnl_read(medium, id, to, size);
}

/* One attempt to mount the card in the slot. 0 = ready to play, -1 = nothing to play on it, 1 = it stopped answering on the way: worth another attempt */
static int mount(void)
{
    u32 again, t = main_get_ticks_2ms();
    int r, asked = 0;                                   /* asked = the original code has had its chance */

    /* The original start-up never ends with an SDHC card, so look first what kind of card this is. */
    lock();
    card_errors = 0;
    r = start_card(!card_ready() || !card_is_high_capacity() || sdp_changed);           /* an SDHC card stays ready, because nobody else uses it */
    again = !card_error || main_get_ticks_2ms() - t < 500;                              /* no second attempt if the card had its time and did not get ready */
    if (card_is_standard() && (r || library_has_sd_audio())) {  /* SD-Audio, or a small card that only the original code may be able to read */
        unlock();
        if (orig_sda_mount_and_index() == 0) {          /* playable tracks found: leave everything to the original code */
            sd_audio = 1;
            return 0;
        }
        asked = 1;
        lock();
        r = start_card(1);
    }
    if (r == 0) {
        dec_index_clear();                              /* entries of the previous card would have the same track numbers */
        cdmp3_track_word = 0xFFFFFFFF;
        play_forget();
        tags_forget();
        measure_forget();
        storage_open();
        vn.tracks = library_scan();
        vn.seconds = total_seconds();
        t = main_get_ticks_2ms();
        while (vn.tracks && !track_examine(&tracks[0], main_get_ticks_2ms() + 20) && main_get_ticks_2ms() - t < 5000) {
            unlock();                                   /* SC's display stands still from "card ready" until it knows the length of the first track */
            dly_tsk(1);
            lock();
        }
        vn.active = vn.tracks != 0 && card_ready();     /* the card may have been pulled out or changed in the meantime */
    }
    r = vn.active ? 0 : again && (card_errors || !card_ready()) ? 1 : -1;
    unlock();
    if (r < 0 && !asked && card_is_standard() && orig_sda_mount_and_index() == 0) {     /* nothing found: do what the original does with such a card */
        sd_audio = 1;
        r = 0;
    }
    return r;
}

/* Called by sda_manager_poll (task 2) when a card is to be mounted, was removed, or is to be released for the unit's own files. */
int vn_sda_mount_and_index(void)
{
    u32 had_sd_audio = sd_audio;
    int r;

    lock();
    vn.active = vn.message = 0;
    storage_close();
    unlock();
    sd_audio = 0;
    if (sda_request != MOUNT || !sdp_card_switch()) {   /* the card has been released or is gone */
        if (!had_sd_audio)
            return 0;                                   /* nothing of it is known to the original code */
        if (sdp_changed || !sdp_card_switch())          /* changed: another card is in the slot now, perhaps SDHC */
            return forget_card();
        return orig_sda_mount_and_index();              /* released: the original starts the card once more */
    }
    r = mount();
    if (r > 0) {
        dly_tsk(200);                                   /* the original also makes two attempts */
        if (sdp_card_switch())
            r = mount();
        if (r > 0 && card_is_standard() && !sdp_changed && sdp_card_switch() && orig_sda_mount_and_index() == 0) {
            sd_audio = 1;                               /* the original driver gets on better with this small card. (changed: another card is in the slot by now, perhaps SDHC) */
            r = 0;
        }
    }
    if (r && sdp_card_switch())
        r = show_error(r < 0);
    return r ? -1 : 0;
}

/* Block device of the FFS file system (sample pads, panel data). It only knows FAT12 and FAT16, and its start-up waits 5 seconds for an SDHC card in vain:
   report an error at once. As a side effect the unit cannot format such a card by mistake.
   Tasks 1 and 2 both come here; the lock keeps them, and the new driver, from using the controller at the same time. */
u32 vn_sdp_block_request(const u16 *req)
{
    enum { START = 0, READ = 3, WRITE = 4 };
    static u8 refused;                                  /* the card in the slot is SDHC or SDXC */
    u32 r = 0xFD;
    if (req[0] == WRITE && sdp_changed)
        return 4;                                       /* Not the card the data are meant for. The original fails here, because the new card has not been started;
                                                           as the new code may have started it, the data would get there. */
    lock();
    if (sdp_changed)
        refused = 0;
    if (!refused && (req[0] == START || (req[0] == READ && sdp_changed))) {
        card_start();
        refused = card_is_high_capacity();
        if (refused)
            sdp_ack_media_change(1);
    }
    if (!refused && sdp_card_switch())                  /* cards that did not start go to the original, too: it also knows MultiMediaCards */
        r = orig_sdp_block_request(req);
    unlock();
    return r;
}
