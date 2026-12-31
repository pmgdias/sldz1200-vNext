/* SC processor: settings of the new firmware, their pages in the FUNCTION menu, and what the keys do on the main screen: pitch bend with TYPE - and +, jumps by beats with TRIM - and +
   (beat.c).

   The settings are bits of the last word of the settings block in the EEPROM (1FFC). The original reads and writes this word together with contrast and display
   angle, but never uses it. After INITIALIZE all its bits are 1, so 1 has to mean the default everywhere.
   Bit 3 was PITCH LOCK in 1.1.005 and 1.1.006, with 1 = ORIGINAL. NEW is the default since then, so the setting has moved to bit 4: a unit where NEW was chosen has a 0
   in bit 3, and must not fall back to ORIGINAL. Do not use bit 3 for anything else, because on such units it is not 1.

   Everything runs in the main task. The two variables are properties that the original does not use; they are written without informing anybody. */
#include "ui.h"

/* original program, addresses in fw.ld */
int ctl_keys(u32 id, u32 value);                        /* what the keys do, before the open screen gets them */
int ui_function_screen(u32 id, u32 value);
void ui_function_draw_softkeys(void);
void ui_draw_title_bar(int y, const char *line1, const char *line2);
void lcd_draw_text_box(int x, int y, const char *text, int font, u32 colours, int invert);
extern u32 prop_values[];
extern u32 cfg_block[4];
extern u8 cfg_dirty;                                    /* 1 = the main loop writes the block */
extern u16 ui_function_row;                             /* 0 = contrast, 1 = auto cue level; from FIRST on the lines of the new pages */

enum { P_TEMPO = 0x08, P_RESET = 0x09, P_VINYL = 0x1F, P_EFFECT = 0x21, P_BENDING = 0x18 };     /* the last one: bit 0 = TYPE + is held, bit 1 = TYPE - */
enum { K_TRIM_PLUS = 0x100D, K_TRIM_MINUS = 0x100E, K_TYPE_PLUS = 0x1018, K_TYPE_MINUS = 0x1019 };
enum { FIRST = 2, LINES = 6, ON_PAGE = 3 };
#define NORMAL 10000                                    /* tempo in 0.01 % */
#define FASTEST 15000

struct setting { const char *name; u8 shift, bits; const char *values[4]; };        /* values in the order of the bits */
static const struct setting settings[LINES] = {
    [SET_BEND] = { "PITCH BEND", 0, 2, { "4 %", "1 %", "OFF", "2 %" } },
    [SET_POINTS] = { "CUE PADS, LOOP", 2, 1, { "WHOLE CARD", "EACH SONG" } },
    [SET_LOCK] = { "PITCH LOCK", 4, 1, { "ORIGINAL", "NEW" } },
    [SET_JUMP] = { "BEAT JUMP", 5, 2, { "2 BEATS", "4 BEATS", "8 BEATS", "16 BEATS" } },
    [SET_KEY] = { "SONG KEY", 7, 1, { "6A", "Gm" } },
    [SET_SCREEN] = { "MAIN SCREEN", 8, 1, { "CLASSIC", "HALO" } },
};
static const u8 bend_order[4] = { 2, 1, 3, 0 };         /* what + steps through: off, 1, 2, 4 % */
static const u8 bend_size[4] = { 4, 1, 0, 2 };

static u32 get(int i)
{
    return cfg_block[3] >> settings[i].shift & ((1 << settings[i].bits) - 1);
}
u32 setting(int i) { return get(i); }

static void set(int i, u32 v)
{
    u32 mask = ((1 << settings[i].bits) - 1) << settings[i].shift;
    cfg_block[3] = (cfg_block[3] & ~mask) | v << settings[i].shift;
    cfg_dirty = 1;
}

/* ---- pitch bend */

/* The original calls this for every key, before the open screen gets it. TYPE - and + only choose the type of an effect that is on; without one they did nothing */
int vn_keys(u32 id, u32 value)
{
    u32 key = id & 0xFFFF, bit = key == K_TYPE_PLUS ? 1 : key == K_TYPE_MINUS ? 2 : 0;
    int screen = prop_get(M_OPEN);
    if ((key == K_TRIM_PLUS || key == K_TRIM_MINUS) && (value & 0xFF) && !(value >> 8 & 0xFF) && screen == MAIN)
        beat_key(key == K_TRIM_PLUS);                   /* the original does nothing with them there */
    if (bit && !(value & 0xFF))
        prop_values[P_BENDING] &= ~bit;
    else if (bit && !prop_get(P_VINYL) && !prop_get(P_EFFECT) && (screen == MAIN || screen == BROWSER))
        prop_values[P_BENDING] |= bit;
    return ctl_keys(id, value);
}

static int bend(void)
{
    u32 held = prop_values[P_BENDING] & 3;
    return held == 1 ? bend_size[get(0)] * 100 : held == 2 ? -bend_size[get(0)] * 100 : 0;
}

/* These two take the place of prop_get where the main loop calculates the speed (009115c4). The platter keeps its own speed: up to about 7 % beside it, SC ignores
   the difference and plays with exactly the calculated speed */
int vn_tempo(u32 id)
{
    int b = bend(), tempo = b && prop_get(P_RESET) ? NORMAL : prop_get(id);
    return b > 0 && tempo + b > FASTEST ? (tempo > FASTEST ? tempo : FASTEST) : tempo + b;
}

int vn_reset(u32 id)                                    /* RESET does not look at the tempo at all, so it has to be off for this */
{
    return bend() ? 0 : prop_get(id);
}

/* ---- the pages in the FUNCTION menu */

static void draw_lines(void)
{
    int i, top = (ui_function_row - FIRST) / ON_PAGE * ON_PAGE;
    for (i = top; i < LINES && i < top + ON_PAGE; i++) {
        const char *value = settings[i].values[get(i)];
        int y = 44 + 20 * (i - top), on = ui_function_row == FIRST + i, n = 0;          /* from the title bar (row 41) down to the key legend, which begins in row 105 at the sides */
        short r[4] = { 24, y - 1, 103, y + 18 };
        while (value[n])
            n++;
        lcd_fill_rect(r, on);
        lcd_draw_text_box(26, y, settings[i].name, 3, 0x00000001, on);
        lcd_draw_text_box(102 - 6 * n, y + 9, value, 3, 0x00000001, on);
    }
}

static void draw_page(void)
{
    lcd_clear();
    ui_draw_title_bar(0, "SETTINGS", 0);
    ui_function_draw_softkeys();
    draw_lines();
    lcd_update();
}

static void change(int step)
{
    int i = ui_function_row - FIRST, k;
    if (i == 0) {
        for (k = 0; bend_order[k] != get(0); k++)
            ;
        k += step;
        if (k < 0 || k > 3)
            return;
        set(0, bend_order[k]);
    } else {
        k = get(i) + step;
        if (k < 0 || k >= 1 << settings[i].bits)
            return;
        set(i, k);
    }
    draw_lines();
    lcd_update();
}

/* screen 1D: PREVIOUS goes down and NEXT goes up, as the legend beside the keys shows */
int vn_function_screen(u32 id, u32 value)
{
    u32 event = id & 0xFFFF;
    int pressed = (value & 0xFF) != 0, first = pressed && !(value >> 8 & 0xFF), mine = ui_function_row >= FIRST;

    if (event == M_OPEN || event == M_CLOSE || (!mine && !(event == K_PREVIOUS && first && ui_function_row == 1)))
        return ui_function_screen(id, value);
    if (event == P_ANGLE)
        draw_page();                                    /* the legend changes */
    if (event != K_PREVIOUS && event != K_NEXT && event != K_PLUS && event != K_MINUS)
        return event < 0x1000 ? 0 : ui_function_screen(id, value);      /* the original also closes the menu */
    if (!first)
        return 0;
    prop_set(BY_SCREEN | M_TIMEOUT, 50);                /* 4.8 s more, as in the original */
    if (event == K_PLUS || event == K_MINUS)
        change(event == K_PLUS ? 1 : -1);
    else if (event == K_NEXT && ui_function_row == FIRST) {
        ui_function_screen(M_OPEN, 0x1D);               /* begins with contrast; */
        ui_function_screen(K_PREVIOUS, 0x7F);           /* one line down is auto cue level */
    } else if (event == K_NEXT) {
        ui_function_row--;
        draw_page();
    } else if (ui_function_row < FIRST + LINES - 1) {
        ui_function_row++;
        draw_page();
    }
    return 0;
}
