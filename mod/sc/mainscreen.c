/* SC processor: what every main screen needs to know: artist, title, BPM and key of a song on the card, and where its points are. And which of the screens in halo.c is open.

   The original screen goes on doing its work. An MP3 disc keeps its picture, too, because the lengths of its songs are not known in advance.

   Everything runs in the main task and must not wait. The variables share the buffer of the browser: only one of the two screens is open at a time. */
#include "mainscreen.h"

/* original program, addresses in fw.ld */
int media_command(void *request);                       /* question to MD, 0 = answered */
int play_get_bpm(void);
extern u32 media_selected;

#define SETTLE 100                                      /* 0.2 s: with a held track key MD is not asked about every song */
static int same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }

char *number(char *to, int v, int digits)
{
    int d = digits;
    while (d--)
        to[d] = '0' + v % 10, v /= 10;
    to[digits] = 0;
    return to + digits;
}

/* step of a place in the song, 0 to wide - 1. Songs are shorter than 450,000 frames, so nothing overflows */
static int step(u32 frame, int wide)
{
    u32 length = prop_get(P_LENGTH);
    return frame >= length ? wide - 1 : (int)(frame * wide / length);
}

int point(int id, int wide)
{
    u32 frame = prop_get(id + 2);
    if (frame >= 0xFFFFFF || prop_get(id) != prop_get(P_ALBUM) || prop_get(id + 1) != prop_get(P_TRACK))
        return -1;
    return step(frame, wide);
}

int tempo(void) { return prop_get(P_RESET) == 1 ? NORMAL : prop_get(P_TEMPO); }

/* The key that is heard: without pitch lock it moves with the tempo, by a semitone for about 6 % */
static int heard_key(void)
{
    static const u16 up[7] = { 10293, 10905, 11554, 12241, 12968, 13740, 14557 };       /* from here on one semitone more: 2 ^ (1 / 24), 2 ^ (3 / 24) ... */
    static const u16 down[12] = { 9715, 9170, 8655, 8170, 7711, 7278, 6870, 6484, 6120, 5777, 5453, 5147 };
    int key = song_bpm.key - 1, note, t = tempo(), i;
    if (key < 0 || key > 23 || song_bpm.track != s.track)
        return 0;
    note = key % 12 + 12;
    if (prop_get(P_PITCH_LOCK) != 1) {
        for (i = 0; i < 7 && t >= up[i]; i++)
            note++;
        for (i = 0; i < 12 && t <= down[i]; i++)
            note--;
    }
    return note % 12 + key / 12 * 12 + 1;
}

void key_name(char *t)
{
    static const char names[12][3] = { "C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B" };
    int note = (s.key - 1) % 12, minor = s.key > 12, n = 0, i;
    if (!s.key)
        ;
    else if (setting(SET_KEY)) {
        while (n < 2 && names[note][n]) {
            t[n] = names[note][n];
            n++;
        }
        if (minor)
            t[n++] = 'm';
    } else {                                            /* the circle of fifths: 8B = C major, 8A = A minor */
        i = (7 * note + (minor ? 4 : 7)) % 12 + 1;
        if (i > 9)
            t[n++] = '1';
        t[n++] = '0' + i % 10;
        t[n++] = minor ? 'A' : 'B';
    }
    t[n] = 0;
}

/* what does not come as an event: the digits after the dot, the key from the tag */
void follow_row(void)
{
    int bpm = beat_bpm();
    s.bpm = bpm ? (bpm * tempo() + NORMAL / 2) / NORMAL << 1 : prop_get(P_BPM) << 1 | 1;
    s.key = heard_key();
}

/* Called by the original main screen instead of lcd_update when it has drawn something, and when it shows PLEASE WAIT */
void vn_main_update(void)
{
    if (prop_get(M_OPEN) == MAIN && s.halo.wanted)
        halo_update();
    else
        lcd_update();
}

/* ---- texts */

/* BPM:128 KEY:19, or only the first part; 000 = not in the tag. See track_key in ../src/tags.c */
static void take_bpm(const char *t)
{
    if (t[0] != 'B' || t[1] != 'P' || t[2] != 'M' || t[3] != ':')
        return;
    song_bpm.medium = prop_get(P_MEDIUM_ID);
    song_bpm.track = s.track;
    song_bpm.value = (t[4] - '0') * 100 + (t[5] - '0') * 10 + t[6] - '0';
    song_bpm.key = t[7] == ' ' && t[8] == 'K' ? (t[12] - '0') * 10 + t[13] - '0' + 1 : 0;
}

/* The original asks its beat detector here, on every pass of the main loop, and corrects the answer by the tempo. The value from the tag goes first, if it belongs to the
   song that plays. Without the main screen nobody asks MD for the next song: then the detector is used until the main screen is open again. */
int vn_bpm(void)
{
    if (song_bpm.value && prop_get(P_MEDIUM) == 1 && (u32)prop_get(P_MEDIUM_ID) == song_bpm.medium
        && ((prop_get(P_ALBUM) & 0xFFF) << 12 | (prop_get(P_TRACK) & 0xFFF)) == song_bpm.track)
        return song_bpm.value;
    return play_get_bpm();
}

/* Asks MD for 32 characters. Not more than one question in a pass of the main loop, because the keys and the platter wait for it */
static void ask(void)
{
    char answer[36];
    struct { u32 code, track; char *text; u32 part, result; } request = { 0x0A, media_selected + s.track, answer, s.part, 0 };
    int which = s.part < 3 ? ARTIST : TITLE, second = !(s.part & 1), i;
    char *to = s.text[which] + 32 * second;

    for (i = 0; i < 36; i++)
        answer[i] = 0;
    if (media_command(&request)) {                      /* MD is silent. It is not asked again, because that takes seconds */
        s.part = 0;
        return;
    }
    if ((u8)answer[0] == 0xFF) {                        /* not known yet */
        s.due = main_get_ticks() + SETTLE;
        if (++s.tries < 20)
            return;
        answer[0] = 0;
    }
    if (s.part == 5) {
        s.part = 0;
        take_bpm(answer);
        return;
    }
    for (i = 0; i < 32 && answer[i]; i++) {
        char c = answer[i];
        to[i] = c >= 'a' && c <= 'z' ? c - 32 : c < ' ' || c > '~' ? '_' : c;
    }
    to[i] = 0;
    s.part += i == 32 || second ? 1 : 2;                /* the second half only if the first one is full */
    if (s.part < 5)
        return;                                         /* 5: the names are complete */
    if (same(s.text[ARTIST], s.text[TITLE]))            /* an MD program that does not know the question answers with the title every time */
        s.text[ARTIST][0] = 0;
    s.names = 1;
}

static void forget(u32 delay)
{
    s.track = -1;
    s.part = s.tries = 0;
    song_bpm.value = song_bpm.key = 0;
    s.due = main_get_ticks() + delay;
    s.text[ARTIST][0] = s.text[TITLE][0] = 0;
    s.names = 1;
}

/* before every pass of the original screen: which song is it? */
static void follow(void)
{
    int track = -1;
    if (ui_main_ready == 1 && prop_get(P_MEDIUM) == 1 && prop_get(P_TRACKS) > 0)
        track = (prop_get(P_ALBUM) & 0xFFF) << 12 | (prop_get(P_TRACK) & 0xFFF);
    if (track != s.track) {
        forget(s.track < 0 ? 0 : SETTLE);
        s.track = track;
        s.part = track >= 0;
        s.total = track >= 0 ? songs_on_card() : 0;
    }
    if (s.part && reached(s.due))
        ask();
}

static void begin(void)
{
    u32 face = 7 - setting(SET_SCREEN);
    s.halo.wanted = prop_get(P_MEDIUM) != 2;
    s.halo.face = face < FACES ? face : F_HALO;
    s.layout = prop_get(P_SD) == 1;
    forget(0);
    halo_begin();
}

static int original(u32 id, u32 value) { return s.halo.wanted ? halo_original(id, value) : ui_main_screen(id, value); }

static void again(void)                                 /* draw everything again, as the original does after PLEASE WAIT */
{
    begin();
    original(M_CLOSE, MAIN);
    original(M_OPEN, MAIN);
}

/* screen 11 */
int vn_main_screen(u32 id, u32 value)
{
    int r;
    u32 event = id & 0xFFFF;

    if (event == K_EXECUTE && (value & 0xFF) && !(value >> 8 & 0xFF) && !ui_main_wait_shown && browser_can_open()) {
        prop_set(BY_SCREEN | M_OPEN, BROWSER);
        return 0;
    }
    if (event == M_OPEN)
        begin();
    if (!s.halo.wanted) {
        r = ui_main_screen(id, value);
        if ((event == P_SD && (value == 1) != s.layout) || (event == P_MEDIUM && value != 2))       /* PLAY SELECT, or no longer an MP3 disc */
            again();
        return r;
    }
    if (event == M_TITLE)                               /* the original would show a title in place of the time */
        return 0;
    if (event == M_LOOP && s.layout)
        follow();
    r = original(id, value);
    if (event >= K_PAD && event < K_PAD + 4 && (value & 0xFF) && !(value >> 8 & 0xFF)) {
        s.halo.pressed = event - K_PAD + 1;
        s.halo.until = main_get_ticks() + 800;
    }
    if (s.layout && (event == P_MEDIUM || event == P_MEDIUM_ID || event == M_READY || event == P_TRACKS))
        forget(0);                                      /* perhaps another card */
    if (event == M_LOOP)
        halo_pass();
    if ((event == P_SD && (value == 1) != s.layout) || (event == P_MEDIUM && value == 2))
        again();
    return r;
}
