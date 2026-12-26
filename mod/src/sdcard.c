/* SD card access for cards of any size (SD, SDHC, SDXC).

   Register use follows the original polled driver (sdp_*, 00928de4-0092b358). New are CMD8, the high-capacity bit in ACMD41, block addresses, and
   waiting without the original's 2 ms pauses.

   Writing follows sdp_write_blocks (00929218), which the original uses for sample pads. It is only possible at places that card_allow has opened, see storage.c. */
#include "vnext.h"

#define R(o) (*(vu16 *)(0x05100000 + (o)))
#define CLEAR(reg, bits) (R(reg) = 0xFFFF & ~(bits))    /* INFO1, INFO2: a 0 clears a flag, a 1 leaves it, even if it is set at this very moment */
enum { CMD = 0x00, ARG0 = 0x08, ARG1 = 0x0C, STOP = 0x10, BLKCNT = 0x14, RSP = 0x18, INFO1 = 0x38, INFO2 = 0x3C, MASK1 = 0x40, MASK2 = 0x44, CLK = 0x48,
       SIZE = 0x4C, OPTION = 0x50, ERR1 = 0x58, ERR2 = 0x5C, DATA = 0x60 };
#define RESPONSE 0x0001                 /* INFO1 */
#define DATA_END 0x0004
#define NO_ANSWER 0x0044                /* INFO2 */
#define DATA_ERR 0x803E
#define READ_READY 0x0100
#define WRITE_READY 0x0200
#define WRITABLE 0x0080                 /* INFO1: the switch on the card is not at LOCK */
#define BUSY 0x4000
#define ACMD 0x40
#define TYPE_R1 0x0400                  /* "answer is R1" in bits 10-8; the original leaves these bits 0 and lets the controller choose by command number */

static struct {
    u8 ready, standard, high_capacity, form;            /* form of CMD8 that was answered: 0 none, 1 or 2 */
    u8 lines;                                           /* data lines in use */
    u32 rca, sectors, id;                               /* id: made from the card's serial number and maker */
} card;
static struct { int command, code; } fault;             /* the last command that failed, for the message on the display */
static u32 answer;
u32 card_errors, card_retries;

static u32 now(void) { return main_get_ticks_2ms(); }
static int late(u32 since, u32 ms) { return now() - since > ms / 2 + 1; }

/* The contact that reports a card, asked by the new and by the original code. Openings of less than 20 ms, for example from a knock, are ignored here. The original
   takes the card for removed as soon as the contact is open at the moment of the question, or at the fourth of all samples taken since the card was inserted,
   and then wants it to be inserted again. */
int vn_card_switch(void)
{
    static u32 until;
    if (R(INFO1) >> 5 & 1) {
        until = now() + 10;
        if (sdp_detect_state >> 31)
            sdp_detect_state = 0x80000000;              /* forget earlier open samples */
        return 1;
    }
    return (int)(until - now()) > 0;
}

/* Results: 0 = good */
#define SILENT -1                       /* no answer */
#define GARBLED -2                      /* wrong answer, or the controller stays busy */
#define REFUSED -3                      /* the card has no such sector */
#define NO_DATA -4
#define BAD_DATA -5
#define PROTECTED -6

static int send(u32 cmd, u32 arg)
{
    u32 t = now();
    R(CLK) |= 0x100;                                    /* first: without the clock the card stays busy */
    while (R(INFO2) & BUSY)
        if (late(t, 500))
            return GARBLED;
    CLEAR(INFO1, RESPONSE | DATA_END);
    R(INFO2) = 0;
    R(MASK1) = 0x31D;                                   /* no interrupts: this driver polls */
    R(MASK2) = 0x837F;
    R(ERR1) = 0;
    R(ERR2) = 0;
    R(ARG0) = arg;
    R(ARG1) = arg >> 16;
    R(CMD) = cmd;
    if (cmd == 0) {
        dly_tsk(4);
        return 0;
    }
    for (t = now();;) {
        u32 e = R(INFO2), s = R(INFO1);
        if (e & NO_ANSWER)
            return SILENT;
        if (e & 0x0003)                                 /* wrong command number or CRC in the answer */
            return GARBLED;
        if (s & RESPONSE)
            break;
        if (late(t, 20))
            return SILENT;
    }
    CLEAR(INFO1, RESPONSE);
    answer = R(RSP) | (u32)R(RSP + 4) << 16;
    return 0;
}

static int failed(u32 cmd, int code)
{
    fault.command = cmd & 0x3F;
    fault.code = code;
    return code;
}

static int command(u32 cmd, u32 arg)
{
    int r = send(cmd, arg);
    return r ? failed(cmd, r) : 0;
}

static int app_command(u32 cmd, u32 arg)
{
    int r = command(55, card.rca);
    return r ? r : command(ACMD | cmd, arg);
}

static void go_idle(void)
{
    sdp_host_reset();                                   /* also sets the slow clock for the start-up (divider 20) and the 1-bit bus */
    R(CLK) = 0x120;
    dly_tsk(4);                                         /* the card wants 74 clocks before the first command */
    card.rca = 0;
    command(0, 0);
}

/* ACMD41 until the card is ready. 1 = ready */
static int power_up(u32 arg)
{
    u32 t = now(), lost = 0;
    do {
        if (app_command(41, arg)) {
            if (++lost > 3)
                return 0;
        } else if (answer >> 31)
            return 1;
        dly_tsk(4);
    } while (!late(t, 1500) && sdp_card_switch());
    return 0;
}

/* CMD8 announces that the host knows version 2 cards. Without it a high-capacity card never becomes ready; older cards do not answer it.
   The original firmware never sends this command, and nobody knows how the controller treats it, so there are two forms. */
static int ask_version(int form)
{
    return command(form ? 8 : TYPE_R1 | 8, 0x1AA) == 0 && (answer & 0xFFF) == 0x1AA;
}

/* From power-on to "ready". 40000000 = host accepts high capacity; 00100000 = 3.2 to 3.3 V, as in the original */
static int wake_up(void)
{
    int form;
    for (form = 0; form < 2; form++) {
        go_idle();
        if (ask_version(form)) {
            card.form = form + 1;
            return power_up(0x40100000);
        }
    }
    go_idle();                                          /* no answer: an old card, most likely. After this reset everything is as in the original */
    if (power_up(0x00100000))
        return 1;
    for (form = 0; form < 2 && sdp_card_switch(); form++) {      /* perhaps a large card whose answer the controller did not recognise */
        go_idle();
        ask_version(form);
        if (power_up(0x40100000))
            return 1;
    }
    return 0;
}

static int read_once(u32 sector, u16 *p, u32 count)
{
    int r;
    R(STOP) = 0x100;                                    /* stop by itself after BLKCNT blocks */
    R(BLKCNT) = count;
    R(SIZE) = 512;
    r = command(18, card.high_capacity ? sector : sector << 9);
    if (r == 0 && answer >> 30)                         /* status bits OUT_OF_RANGE and ADDRESS_ERROR */
        r = REFUSED;
    while (r == 0 && count--) {
        u32 t = now(), e, i;
        while (!((e = R(INFO2)) & (READ_READY | DATA_ERR)))
            if (late(t, 300) || !sdp_card_switch())
                return failed(18, NO_DATA);
        if (e & DATA_ERR)
            return failed(18, BAD_DATA);
        CLEAR(INFO2, READ_READY);
        for (i = 32; i; i--) {
            p[0] = R(DATA); p[1] = R(DATA); p[2] = R(DATA); p[3] = R(DATA);
            p[4] = R(DATA); p[5] = R(DATA); p[6] = R(DATA); p[7] = R(DATA);
            p += 8;
        }
    }
    if (r == 0) {
        u32 t = now();
        while (!(R(INFO1) & DATA_END))
            if (late(t, 300))
                return failed(18, NO_DATA);
        CLEAR(INFO1, DATA_END);
        if (R(INFO2) & DATA_ERR)                        /* the checksum flag of the last block may come later than its data */
            return failed(18, BAD_DATA);
    }
    R(STOP) = 0;
    return r;
}

static void stop_transfer(void)
{
    u32 t = now();
    R(STOP) = 1;                                        /* the original aborts a transfer the same way */
    R(CMD) = 12;
    while ((R(INFO2) & BUSY) && !late(t, 300))
        ;
    R(STOP) = 0;
}

static void set_bus(int wide)
{
    if (app_command(6, wide ? 2 : 0) == 0)
        R(OPTION) = wide ? R(OPTION) & 0x7FFF : R(OPTION) | 0x8000;
}

static int start(int wide)
{
    static u16 first[256];
    u32 i;

    card.sectors = card.form = 0;
    if (!wake_up())
        return -2;
    card.high_capacity = answer >> 30 & 1;
    card.standard = !card.high_capacity;

    if (command(2, 0))
        return -3;
    for (card.id = i = 0; i < 8; i++)
        card.id = (card.id << 5 | card.id >> 27) ^ R(RSP + 4 * i);
    for (i = 0; i < 3 && card.rca == 0; i++)
        if (command(3, 0) == 0)
            card.rca = answer & 0xFFFF0000;
    if (card.rca == 0)
        return -3;
    dly_tsk(2);                                         /* the card needs a few more clocks after its answer */
    R(CLK) = R(CLK) & ~0x100;                           /* the divider may only change while the clock is off */
    R(CLK) = 0;

    if (command(9, card.rca) == 0) {                    /* size; the controller delivers bits 127-8 of the CSD in 8 registers */
        u32 w[8];
        for (i = 0; i < 8; i++)
            w[i] = R(RSP + 4 * i);
        if (w[7] >> 6 & 3)
            card.sectors = ((w[2] >> 8 | (w[3] & 0x3FFF) << 8) + 1) << 10;
        else {
            u32 csize = (w[3] >> 6) | (w[4] & 3) << 10, mult = w[2] >> 7 & 7, len = w[4] >> 8 & 15;
            card.sectors = (csize + 1) << (mult + 2) << (len - 9);
        }
    }
    if (command(7, card.rca) || command(16, 512))
        return -4;
    if (wide)
        set_bus(1);
    card.lines = R(OPTION) & 0x8000 ? 1 : 4;
    return read_once(0, first, 1) ? -5 : 0;             /* proves that addressing and data lines work */
}

static char *put(char *p, const char *s)
{
    while (*s)
        *p++ = *s++;
    return p;
}

static char *put_number(char *p, int n)
{
    if (n < 0) {
        *p++ = '-';
        n = -n;
    }
    if (n >= 10)
        *p++ = '0' + n / 10;
    *p++ = '0' + n % 10;
    return p;
}

/* Text for the display when card_start has failed (error = its result) or sectors could not be read (0), 32 characters at most.
   The numbers are explained in docs/modifying.md */
void card_describe(char *p, int error)
{
    p = error ? put_number(put(p, "CARD ERROR "), -error) : put(p, "READ ERROR");
    p = put_number(put(p, " ("), fault.command);
    p = put_number(put(p, ":"), fault.code);
    p = put_number(put(p, " V:"), card.form);
    p = put_number(put(p, " H:"), card.high_capacity);
    put(p, ")");
}

/* 0 = ready, -1 = no card, -2 = the card does not get ready, -3 = no address, -4 = cannot be selected, -5 = no data */
int card_start(void)
{
    int r = -1;
    card.ready = card.standard = card.high_capacity = 0;
    if (sdp_card_switch()) {
        r = start(1);
        if (r == -5)                                    /* four data lines do not work: begin again and use one */
            r = start(0);
    }
    card.ready = r == 0;
    return r;
}

static int read_sectors(u32 sector, void *buf, u32 count)
{
    int i, r;
    for (i = 0; i < 3; i++) {
        if (!card.ready)
            return -1;
        r = read_once(sector, buf, count);
        if (r == 0)
            return 0;
        if (!sdp_card_switch()) {
            card.ready = 0;
            return -1;
        }
        card_retries++;
        stop_transfer();                                /* the card must not be sending any more when it is started again */
        if (r == REFUSED)
            return -1;
        if (i < 2) {
            u32 id = card.id;
            card_start();
            if (card.id != id)                          /* somebody has changed the card: nothing that is known about it is true any more */
                card.ready = 0;
        }
    }
    return -1;
}

/* ---- writing */

static struct { u32 first, count; } allowed;            /* nothing outside of this can be written */
void card_allow(u32 first, u32 count) { allowed.first = first; allowed.count = count; }

/* The card may be busy for a quarter of a second after a block (SDXC: half a second). It is ready again when it says so itself: state "transfer", ready for data */
static int wait_written(void)
{
    u32 t = now();
    do {
        if (command(13, card.rca))
            return SILENT;
        if (answer & 0xFDF80000)                        /* any error since the last question, among them "write protected" */
            return failed(13, answer >> 26 & 1 ? PROTECTED : BAD_DATA);
        if ((answer >> 9 & 15) == 4 && answer >> 8 & 1)
            return 0;
    } while (!late(t, 1000) && sdp_card_switch());
    return failed(13, NO_DATA);
}

static int write_once(u32 sector, const u16 *p, u32 count)
{
    int r;
    u32 t, e, i;
    if (!(R(INFO1) & WRITABLE))
        return PROTECTED;
    R(STOP) = 0x100;
    R(BLKCNT) = count;
    R(SIZE) = 512;
    r = command(25, card.high_capacity ? sector : sector << 9);
    if (r)
        return r;
    if (answer & 0xFDF80000)
        return failed(25, answer >> 26 & 1 ? PROTECTED : REFUSED);
    while (count--) {
        for (t = now(); !((e = R(INFO2)) & (WRITE_READY | DATA_ERR));)
            if (late(t, 1000) || !sdp_card_switch())
                return failed(25, NO_DATA);
        if (e & DATA_ERR)
            return failed(25, BAD_DATA);
        CLEAR(INFO2, WRITE_READY);
        for (i = 32; i; i--) {
            R(DATA) = p[0]; R(DATA) = p[1]; R(DATA) = p[2]; R(DATA) = p[3];
            R(DATA) = p[4]; R(DATA) = p[5]; R(DATA) = p[6]; R(DATA) = p[7];
            p += 8;
        }
    }
    for (t = now(); !(R(INFO1) & DATA_END);)
        if (late(t, 1000) || R(INFO2) & DATA_ERR)
            return failed(25, R(INFO2) & DATA_ERR ? BAD_DATA : NO_DATA);
    CLEAR(INFO1, DATA_END);
    R(STOP) = 0;
    return wait_written();
}

int card_writable(void) { return card.ready && R(INFO1) & WRITABLE; }

/* 0 = written. buf at an even address. An interrupted attempt is repeated with the same contents, but never on another card */
int card_write(u32 sector, const void *buf, u32 count)
{
    int i, r;
    if (!count || sector < allowed.first || sector - allowed.first >= allowed.count || count > allowed.count - (sector - allowed.first) || sector + count > card.sectors)
        return -1;
    for (i = 0; i < 3; i++) {
        u32 id = card.id;
        if (!card.ready)
            return -1;
        r = write_once(sector, buf, count);
        if (r == 0)
            return 0;
        R(STOP) = 0;
        if (r == PROTECTED)
            return -1;
        if (!sdp_card_switch()) {
            card.ready = 0;
            return -1;
        }
        card_retries++;
        stop_transfer();
        card_start();
        if (card.id != id)
            card.ready = 0;
    }
    return -1;
}

int card_read(u32 sector, void *buf, u32 count)
{
    int r = read_sectors(sector, buf, count);
    if (r)
        card_errors++;
    return r;
}

/* started, and still in the state in which this driver left it */
int card_ready(void) { return card.ready && command(13, card.rca) == 0 && (answer >> 9 & 15) == 4; }
int card_is_high_capacity(void) { return card.high_capacity; }
int card_is_standard(void) { return card.standard; }
u32 card_sectors(void) { return card.sectors; }
u32 card_ident(void) { return card.id | 1; }
int card_lines(void) { return card.ready ? card.lines : 0; }
