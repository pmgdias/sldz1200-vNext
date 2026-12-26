/* SC processor: PITCH LOCK steps aside while the platter is moved by hand, so that scratching sounds like a record. When the platter runs steadily again, it comes back.

   The DSP plays with pitch lock from a second place, which is up to 40 ms away from that of the platter. Switching over at full volume would be a loud click, so the
   sound is faded out before. The original does the same when the platter changes its direction: it sets the volume of the DSP to 0, and its own function for the speed
   turns it up again with the next message of the platter, 12 ms later, if the DSP has reached 0 and the player still wants to be heard. In the other direction the DSP
   begins at the place of the platter, and there is no click.

   From half of normal speed on, the DSP fades in 3 ms, below that it can take 90, and the beginning of the scratch would be lost. So the speed is not less than half in
   the 12 ms of fading out and in the 12 ms of fading in. That moves the place in the song by a few milliseconds.

   Called from the interrupt of the panel processor, for every message with the speed of the platter. No variables of its own. */
#include "ui.h"

#define AWAY 0x200                                      /* a quarter of normal speed. Less than that is a correction by hand, a new tempo or the motor: the pitch stays */
#define LOCKED 41                                       /* messages near the right speed, after which the original plays with exactly this speed: 0.5 s */
#define PITCH_LOCK 0x0C                                 /* setting: 1 = the key is on */
#define HALF 0x400                                      /* the DSP fades fast from 0x3F5 on */
#define STILL 0x133                                     /* 15 %: a platter that is held is not to be heard */

void platter_speed_update(int raw);
extern volatile u16 dsp_mb_pitch_lock, dsp_mb_deck_gain, dsp_mb_deck_gain_now;
extern volatile short dsp_mb_speed;
extern volatile u16 platter_follow;                     /* 0 = the speed does not depend on the platter at the moment (INSTANT CHANGE) */
extern volatile short platter_speed;                    /* 0x800 = normal */
extern volatile int platter_nominal_speed, platter_lock_count, play_speed_max, play_speed_min;
extern volatile u8 dsp_program;                         /* 0 = the player */
extern u32 prop_values[];

static int away(void)
{
    int d = platter_speed - platter_nominal_speed;
    return platter_follow && (d > AWAY || d < -AWAY);
}

/* Speeds between least and half become half, but never more than the player allows: it stops everything if there is no audio left */
static void fast_fade(int least)
{
    int v = dsp_mb_speed;
    if (v >= least && v < HALF && play_speed_max >= HALF)
        dsp_mb_speed = HALF;
    else if (v <= -least && v > -HALF && play_speed_min <= -HALF)
        dsp_mb_speed = -HALF;
}

void vn_platter(int raw)
{
    int on = prop_values[PITCH_LOCK] == 1 && dsp_program == 0, released = 0;

    if (on && away() && dsp_mb_pitch_lock && dsp_mb_deck_gain_now == 0) {
        dsp_mb_pitch_lock = 0;                          /* silent since the last message */
        released = 1;
    }
    platter_speed_update(raw);
    if (!on)
        return;
    if (released)
        fast_fade(STILL);
    if (away()) {
        if (dsp_mb_pitch_lock && dsp_mb_deck_gain_now) {
            dsp_mb_deck_gain = 0;
            fast_fade(0);
        }
    } else if (!dsp_mb_pitch_lock && (!platter_follow || platter_lock_count >= LOCKED))
        dsp_mb_pitch_lock = 1;
}
