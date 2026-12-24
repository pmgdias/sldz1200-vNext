/* SC processor: shows which MD firmware is running, below the text DZ1200 when the unit is switched on.
   This is the only new code in SC. It lies in flash behind the original program, runs there, and has no variables of its own.

   The text comes from MD, because that is where the new firmware runs: a fixed text in SC would also appear with the wrong MD file. It is the answer to
   command 08, "album title", which the original SC program never sends and the original MD program answers with 32 zeros. */
typedef unsigned char u8;
typedef unsigned int u32;

/* functions of the original program, addresses in fw.ld */
void lcd_draw_text(int x, int y, const char *text, int font, u32 colours);     /* colours 1: lit dots on a dark ground */
void lcd_update(void);                                                          /* shows what has been drawn */
int media_command(void *request);               /* question to MD, 0 = answered. Five attempts: takes 2.5 to 5 s if MD is silent, up to 14 s if it also signals "busy" */

/* The display is round. At these heights there is room for 10 characters of 8 x 16 dots and for 12 of 6 x 8 dots; the text stays as far from the edge as the
   lowest line of the original main screen, and does not touch the corner that shows card access. */
static void draw(const char *large, const char *small)
{
    static const struct { int y, font, width, room; } rows[2] = { { 0x52, 0, 8, 10 }, { 0x66, 3, 6, 12 } };
    char line[16];
    int i, n;
    for (i = 0; i < 2; i++) {
        const char *text = i ? small : large;
        for (n = 0; n < rows[i].room && text[n] >= ' ' && text[n] < 0x7F; n++)
            line[n] = text[n];
        line[n] = 0;
        lcd_draw_text(64 - n * rows[i].width / 2, rows[i].y, line, rows[i].font, 1);
    }
}

/* Called in place of lcd_update after DZ1200 has been drawn. Main task. */
void vn_show_version(void)
{
    char answer[36];                                    /* two lines of 16 characters */
    struct { u32 code, album; char *text; u32 unused, result; } request = { 8, 0, answer, 0, 0 };
    int i;

    lcd_update();                                       /* DZ1200 appears at once, and the display is not locked while MD is asked */
    for (i = 0; i < 36; i++)
        answer[i] = 0;
    if (media_command(&request))
        draw("NO ANSWER", "FROM MD");
    else if (answer[0] == 0)                            /* the original MD program, or one from before version 1.1 */
        draw("MD FILE", "NOT UPDATED");
    else
        draw(answer, answer + 16);
    lcd_update();
}
