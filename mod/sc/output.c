/* SC processor: DIGITAL OUT for MP3 and WAV files from the card.

   The original opens the gate of this output when the disc is selected and closes it when the card is selected, whatever is on the card. Panasonic wanted that for the copy
   protection of SD-Audio, so for SD-Audio it stays like this. MD answers questions about folders only for cards that it plays itself (../src/commands.c): then the gate is opened. */
#include "ui.h"

int media_command(void *request);                       /* question to MD, 0 = answered */
void gpio_set_digital_out(int on);
extern u32 media_selected, prop_values[];

static struct { u8 asked, files; u32 medium; } o __attribute__((section(".bss.large")));        /* zero after power-on */

/* in every pass of the main loop */
void output_step(void)
{
    if (prop_values[P_SD] != 1 || prop_values[P_MEDIUM] != 1 || prop_get(M_READY) != 1) {
        if (o.files && prop_values[P_SD] == 1)          /* the card is gone. With the disc selected, the original has done what is right */
            gpio_set_digital_out(0);
        o.asked = o.files = 0;
        return;
    }
    if (!o.asked || o.medium != prop_values[P_MEDIUM_ID]) {
        u8 a[36];
        struct { u32 code, track; u8 *text; u32 part, result; } request = { 0x0A, media_selected, a, 6, 0 };                    /* the numbers of the first folder */
        a[0] = 0;
        o.asked = 1;                                    /* only once for every card: without an answer it takes seconds */
        o.medium = prop_values[P_MEDIUM_ID];
        o.files = media_command(&request) == 0 && a[0] == 'F' && a[1] == 1;
        if (!o.files)
            gpio_set_digital_out(0);
    }
    if (o.files)
        gpio_set_digital_out(1);                        /* again and again, because the original closes it when the card is selected */
}
