/* SC processor: cue pads and loop belong to the song. When another song starts, its points are fetched from the card and take the place of the old ones; when the user
   changes one, it is stored there. MD does the reading and writing (../src/storage.c). The places of the cue bank stay as they are, for the whole card.

   The points are ordinary settings of the original (24 to 36), so its keys, lamps and player go on as before. Only its own memory for them, the EEPROM, is kept out of it
   while this is active: there the points for the whole card stay as they were, for the case that the user switches back in the menu or to the original firmware.

   If the card does not have the file yet, the user is asked once after it was inserted, as soon as nothing plays. The question is a page of the browser (browser.c).

   Everything runs in the main task, one question to MD in each pass at most. */
#include "ui.h"

int media_command(void *request);                       /* question to MD, 0 = answered */
u32 main_get_ticks(void);                               /* unit 2 ms */
int panel_on_property(u32 id, u32 value);
int panel_find_current(void);
int panel_apply(int record);
int ctl_screen_events(u32 id, u32 value);
extern u32 media_selected;
extern u8 panel_dirty[19];                              /* what has to be written into the EEPROM: 13 to 16 cue pads, 17, 18 loop */

enum { P_LOOP = 0x23, P_LOOP_IN = 0x24, P_LOOP_OUT = 0x27, P_PADS = 0x2B, P_LAST = 0x36 };
enum { POINTS = 6, NONE = 0xFFFFFF };
enum { STATE = 0x20, CREATE, LOOK, POINT = 0x28, STORE = 0x2E };                /* questions, as in ../src/storage.c */
enum { NOT_POSSIBLE, MISSING, READY, LOCKED, FAILED };                          /* MD's answers */
enum { IDLE, ASK, QUESTION, ASKED, CREATING, OFF, ACTIVE };                     /* state. OFF: until another card comes, everything is as in the original */

struct points {
    u8 state, sending, tries, page;                     /* sending: 1 to 7 = next command for the song that has changed; page: what the browser shows */
    int song;                                           /* whose points these are, as album and track; -1 = none yet */
    u32 medium, due;
    u32 last[POINTS];                                   /* as they are on the card */
};
extern struct points song_points;                       /* see link.ld */
#define p song_points
_Static_assert(sizeof(struct points) <= 72, "too large for its place");

static int reached(u32 time) { return (int)(main_get_ticks() - time) >= 0; }
static int id_of(int i) { return i < 4 ? P_PADS + 3 * i : i == 4 ? P_LOOP_IN : P_LOOP_OUT; }

static int question(int code, int song, u32 value, u8 *answer)
{
    struct { u32 code, track; u8 *text; u32 part, result; } request = { 0x0A, media_selected + song, answer, code | value << 8, 0 };
    answer[0] = 0;
    if (media_command(&request) == 0)
        return 1;
    p.state = OFF;                                      /* MD is silent, which takes seconds every time. It is not asked again until another card comes */
    p.sending = 0;
    return 0;
}

/* state of the card as MD sees it, -1 = no answer, or the card is being loaded */
static int card_state(int code)
{
    u8 a[36];
    return question(code, 0, 0, a) && a[0] == 'S' && a[1] == 1 ? a[2] : -1;
}

static u32 current(int i)
{
    int id = id_of(i);
    u32 at = prop_get(id + 2);
    return at < NONE && ((prop_get(id) & 0xFFF) << 12 | (prop_get(id + 1) & 0xFFF)) == p.song ? at : NONE;
}

static int changed(void)
{
    int i;
    for (i = 0; i < POINTS; i++)
        if (current(i) != p.last[i])
            return 1;
    return 0;
}

/* the way in which the original sets and erases a point */
static void set_point(int i, u32 at)
{
    int id = id_of(i), set = at < NONE;
    if (!set && (u32)prop_get(id + 2) >= NONE)
        return;
    prop_set(BY_CONTROL | id, set ? p.song >> 12 : 0);
    prop_set(BY_CONTROL | (id + 1), set ? p.song & 0xFFF : 0);
    prop_set(BY_CONTROL | (id + 2), set ? at : 0xFFFFFFFF);
}

static void show(int page)
{
    p.page = page;
    prop_set(BY_SCREEN | M_OPEN, BROWSER);
}

static void finish(void)                                /* another medium, or switched off in the menu */
{
    int n;
    if (p.state == ACTIVE && prop_get(M_READY) == 1 && prop_get(P_MEDIUM) == 1 && (u32)prop_get(P_MEDIUM_ID) == p.medium && (n = panel_find_current()) >= 0)
        panel_apply(n);                                 /* the points for the whole card */
    p.state = IDLE;
    p.sending = 0;
}

static void follow_song(void)
{
    int song = (prop_get(P_ALBUM) & 0xFFF) << 12 | (prop_get(P_TRACK) & 0xFFF), i;
    u8 a[36];

    if (p.sending) {                                    /* six points, then the order to store them */
        i = p.sending - 1;
        if (i < POINTS) {
            p.last[i] = current(i);
            if (question(POINT + i, p.song, p.last[i], a))
                p.sending++;
            return;
        }
        if (i == POINTS) {
            if (question(STORE, p.song, 0, a))
                p.sending++;
            p.due = main_get_ticks() + 250;
            return;
        }
        if (!reached(p.due))
            return;
        p.sending = 0;
        if (card_state(STATE) == FAILED) {
            p.state = OFF;
            show(PAGE_NOT_SAVED);
        }
        return;
    }
    if (p.song >= 0 && changed()) {
        if (song == p.song && !reached(p.due))          /* perhaps the user is still at it, for example trimming the loop */
            return;
        if (song == p.song && p.tries != 0xFF) {
            p.tries = 0xFF;
            p.due = main_get_ticks() + 250;
            return;
        }
        p.sending = 1;
        p.tries = 0;
        return;
    }
    if (song == p.song || (prop_get(P_TRACK) & 0xFFF) >= BLOCK)
        return;
    if (p.tries == 0) {                                 /* another song: the old points must not be used any more */
        if (prop_get(P_LOOP) == 1)
            prop_set(BY_CONTROL | P_LOOP, 0);
        for (i = 0; i < POINTS; i++) {
            p.last[i] = NONE;
            set_point(i, NONE);
        }
        p.song = -2 - song;                             /* being looked for */
        p.tries = 1;
        p.due = main_get_ticks() + 50;                  /* with a held track key MD is not asked about every song */
        return;
    }
    if (p.song != -2 - song) {
        p.tries = 0;
        return;
    }
    if (!reached(p.due))
        return;
    p.due = main_get_ticks() + 50;
    if (!question(LOOK, song, 0, a))
        return;
    if (a[0] != 'P')
        a[2] = 0;
    if (!a[2] && ++p.tries < 40)
        return;
    p.song = song;
    p.tries = 0;
    for (i = 0; i < POINTS; i++) {
        p.last[i] = a[2] ? a[3 + 3 * i] | a[4 + 3 * i] << 8 | a[5 + 3 * i] << 16 : NONE;
        if (current(i) == NONE)                         /* otherwise the user has set it in the meantime, which counts more */
            set_point(i, p.last[i]);
    }
}

static void step(void)
{
    int state;
    if (!setting(SET_POINTS) || prop_get(P_CD_PLAYER) == 1 || prop_get(P_SD) != 1 || prop_get(P_MEDIUM) != 1 || prop_get(M_READY) != 1) {
        if (p.state == CREATING && setting(SET_POINTS) && prop_get(P_SD) == 1)
            return;                                     /* the card is loaded once more */
        if (p.state != IDLE)
            finish();
        return;
    }
    if (p.state == IDLE || (u32)prop_get(P_MEDIUM_ID) != p.medium) {
        p.medium = prop_get(P_MEDIUM_ID);
        p.state = ASK;
        p.song = -1;
        p.sending = p.tries = 0;
        p.due = main_get_ticks() + 100;
    }
    if (p.state == ACTIVE) {
        follow_song();
        return;
    }
    if (p.state == QUESTION && prop_get(P_PLAY) == 0 && prop_get(M_OPEN) == MAIN) {
        p.state = ASKED;
        show(PAGE_QUESTION);
    }
    if ((p.state != ASK && p.state != CREATING) || !reached(p.due))
        return;
    p.due = main_get_ticks() + 250;
    state = card_state(STATE);
    if (state < 0 || (p.state == CREATING && state == MISSING && ++p.tries < 120))
        return;                                         /* being loaded */
    if (p.state == CREATING && state != READY)
        show(PAGE_NOT_CREATED);
    p.state = state == READY ? ACTIVE : state == MISSING && p.state == ASK ? QUESTION : OFF;
    p.tries = 0;
}

/* what the browser has to show instead of the songs, 0 = nothing */
int points_page(void)
{
    int page = p.page;
    p.page = 0;
    return page;
}

void points_answer(int yes)
{
    if (p.state != ASKED)
        return;
    p.state = OFF;
    if (yes && card_state(CREATE) == MISSING) {
        p.state = CREATING;
        p.tries = 0;
        p.due = main_get_ticks() + 500;
    }
}

/* ---- places in the table of listeners of the original */

/* messages about screens and timers; 3011 comes in every pass of the main loop */
int vn_screen_events(u32 id, u32 value)
{
    int r = ctl_screen_events(id, value);
    if ((id & 0xFFFF) == M_LOOP) {
        loop_pass();
        step();
        output_step();
        beat_step();
        pitch_step();
    }
    return r;
}

/* stores settings in the EEPROM. It is the last one in the table: the function for the player, which comes before, has already marked the point because of a value that
   only MP3 discs need. Writing takes up to 24 ms, and keys and display would wait for it at every new song */
int vn_panel_property(u32 id, u32 value)
{
    u32 n = id & 0xFFFF;
    if (p.state != ACTIVE || n < P_LOOP_IN || n > P_LAST)
        return panel_on_property(id, value);
    panel_dirty[n >= P_PADS ? 13 + (n - P_PADS) / 3 : 17 + (n - P_LOOP_IN) / 3] = 0;
    return 0;
}
