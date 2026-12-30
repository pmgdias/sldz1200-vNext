/* SC processor: the measurement page. It shows how fast decoder and card are on the real unit, which the simulation cannot tell.

   It opens when EXECUTE is held for two seconds on the main screen, and is a part of the browser (browser.c). The figures come from MD (../src/measure.c); only the level
   of the playback buffer is known here. */
#include "ui.h"

int media_command(void *request);                       /* question to MD, 0 = answered */
extern u32 media_selected;
extern int play_ahead;                                  /* blocks of 1/75 s that are ready from the play position on */

enum { PLAYING, DECODER, DECODER_DONE, NO_MP3, CARD, CARD_DONE, FAILED };       /* as in ../src/measure.c */
enum { ASK = 0x10, AGAIN, TEST_DECODER, TEST_CARD };
#define TICK 5                                          /* 0.5 s; unit 96 ms */
#define FULL 500                                        /* the level counts from here on: after a jump the buffer has to be filled first */

struct page {
    int lowest, track;
    u8 counting;
    u8 silent;                                          /* MD does not answer: it is not asked again, because that takes seconds */
    u8 answer[36];
    int turn;
    char last[24];                                      /* the last row while a song plays */
};
#define p (*(struct page *)window_memory())
_Static_assert(sizeof(struct page) <= 1600, "too large");

const u8 figures_signs[4][7] = { { 8, 24, 56, 127, 56, 24, 8 }, { 60, 34, 34, 34, 34, 34, 60 }, { 28, 34, 32, 32, 32, 34, 28 }, { 60, 34, 34, 60, 40, 36, 34 } };   /* back D C R */

/* ---- text */

static char *put(char *to, const char *t) { while ((*to = *t++)) to++; return to; }

static char *number(char *to, u32 v)
{
    u32 d = 1;
    while (v / d >= 10)
        d *= 10;
    for (; d; d /= 10)
        *to++ = '0' + v / d % 10;
    *to = 0;
    return to;
}

/* v in units of 1/one, one = 10 or 100 */
static char *decimals(char *to, u32 v, u32 one)
{
    to = put(number(to, v / one), ".");
    if (one == 100)
        *to++ = '0' + v / 10 % 10;
    *to++ = '0' + v % 10;
    *to = 0;
    return to;
}

static u32 figure(int i) { return p.answer[2 * i] | p.answer[2 * i + 1] << 8; }

/* While a song plays, the last row takes turns every two seconds: how long SC needs for one pass of its main loop, which serves keys, display and platter; and with the new pitch
   lock (pitch.c) its jumps in six seconds and those that came too late, then for how much of the time it was in charge, and how much of the time it needed for that. If the processor is too slow, it shows here first */
static void own_figures(void)
{
    int second, n, turn = p.turn >> 2, wait = p.turn & 3;
    p.turn = p.turn >= 11 ? 0 : p.turn + 1;
    if (wait)
        return;
    if (turn == 2) {
        n = loop_figures(&second);
        put(number(put(decimals(put(p.last, "LOOP "), n, 10), " MAX "), second), " MS");
    } else if (pitch_figures(0) < 0)
        put(p.last, "PAUSE FOR TESTS");
    else if (turn) {
        n = pitch_share(&second);
        put(number(put(number(put(p.last, "NEW "), n), "% LOAD "), second), "%");
    } else {
        n = pitch_figures(&second);
        number(put(number(put(p.last, "JUMPS "), n < 0 ? 0 : n), " LATE "), second);
    }
}

/* ---- the page */

static void ask(int code)
{
    struct { u32 code, track; u8 *text; u32 part, result; } request =
        { 0x0A, media_selected + ((prop_get(P_ALBUM) & 0xFFF) << 12 | (prop_get(P_TRACK) & 0xFFF)), p.answer, code | prop_get(P_FRAME) << 8, 0 };
    if (p.silent)
        return;
    p.answer[0] = 0;
    p.silent = media_command(&request) != 0;
}

static void speed_line(int i, u32 kb, u32 ms)
{
    char t[40];
    put(number(put(number(t, kb), " MAX "), ms), " MS");
    window_line(i, t);
}

static void draw(void)
{
    static const char *const formats[3] = { "44.1K", "48K", "32K" };
    char t[40], *e;
    u32 state = p.answer[1], kbps = figure(2), card = state == CARD || state == CARD_DONE;

    if (p.silent || p.answer[0] != 'M') {               /* silent, SD-Audio, or an older MD program */
        window_line(3, "NO FIGURES FROM MD");
        lcd_update();
        return;
    }
    /* The first row is the narrowest: 15 characters if the legend is at the side, then 17 and 19 */
    e = p.answer[7] ? put(t, p.answer[7] >> 4 ? "AIF " : "WAV ") : t;
    e = kbps ? put(number(e, kbps), "K ") : put(e, "VBR ");
    put(e, formats[p.answer[6] < 3 ? p.answer[6] : 0]);
    window_line(state == PLAYING ? 0 : 1, t);
    if (state == PLAYING) {
        e = decimals(put(t, "BUF "), (play_ahead < 0 ? 0 : play_ahead) * 10 / 75, 10);
        if (p.lowest >= 0)
            decimals(put(e, " MIN "), p.lowest * 10 / 75, 10);
        window_line(1, t);
    } else
        window_line(0, !card ? "DECODER TEST" : figure(14) == 1 ? "CARD, 1 LINE" : figure(14) == 4 ? "CARD, 4 LINES" : "CARD TEST");    /* data lines in use */
    if (card)
        speed_line(1, figure(8), figure(9));            /* in order */

    if (card)
        put(t, "KB/S IN ORDER");
    else {
        e = decimals(put(t, "SPEED "), figure(4), 100);
        if (figure(5))
            decimals(put(e, " MIN "), figure(5), 100);
    }
    window_line(2, t);

    if (card)
        speed_line(3, figure(10), figure(11));
    else {
        number(put(decimals(put(t, "DECODE "), figure(6), 10), " MAX "), figure(7));
        window_line(3, t);
    }

    if (card)
        window_line(4, "KB/S SCATTERED");
    else {
        number(put(number(put(t, "CARD "), figure(8)), " MAX "), figure(9));
        window_line(4, t);
    }

    number(put(number(put(t, "ERRORS "), figure(12)), " RETRY "), figure(13));
    window_line(5, t);

    if (state == DECODER || state == CARD)
        put(number(put(t, "RUNNING "), figure(1)), "%");
    else
        put(t, state == NO_MP3 ? "NOT AN MP3 FILE" : state == FAILED ? "FAILED" : state != PLAYING ? "DONE" : prop_get(P_PLAY) == 1 ? p.last : "D=DECODER C=CARD");
    window_line(6, t);
    lcd_update();
}

static void begin_again(void)
{
    p.lowest = -1;
    p.counting = 0;
    ask(AGAIN);
}

/* on every pass of the main loop: the lowest level while the song goes on. It has to sink at a jump, and at the end of the last song */
static void watch(void)
{
    int track = prop_get(P_TRACK);
    if (prop_get(P_PLAY) != 1 || track != p.track || (track + 1 >= prop_get(P_TRACKS) && prop_get(P_LENGTH) - prop_get(P_FRAME) < 900))
        p.counting = 0;
    else if (play_ahead >= FULL)
        p.counting = 1;
    p.track = track;
    if (p.counting && (p.lowest < 0 || play_ahead < p.lowest))
        p.lowest = play_ahead < 0 ? 0 : play_ahead;
}

static void show(void)
{
    window_open("MEASUREMENT");
    draw();
}

void figures_open(void)
{
    p.silent = 0;
    p.track = -1;
    p.turn = 0;
    own_figures();
    begin_again();
    show();
    prop_set(BY_SCREEN | M_TICK, TICK);
}

static void key(u32 id)
{
    if (id == K_EXECUTE || id == K_PREVIOUS)
        window_close();
    else if (id == K_NEXT)
        begin_again();
    else if (prop_get(P_PLAY) == 1)                     /* a test takes time from the player */
        return;
    else if (id == K_MINUS)
        ask(TEST_DECODER);
    else if (id == K_PLUS)
        ask(TEST_CARD);
    else
        return;
    if (id == K_MINUS || id == K_PLUS || id == K_NEXT)
        draw();
}

void figures_event(u32 id, u32 value)
{
    switch (id) {
    case M_LOOP:
        watch();
        break;
    case M_TICK:
        if (value)
            break;
        prop_set(BY_SCREEN | M_TICK, TICK);
        ask(ASK);
        own_figures();
        draw();
        break;
    case P_ANGLE:
        show();
        break;
    case M_CLOSE:
        ask(AGAIN);                                     /* ends a test */
        break;
    default:
        if (id >= 0x1000 && id < 0x1030 && (value & 0xFF) && !(value >> 8 & 0xFF))
            key(id);
    }
}
