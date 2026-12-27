/* A bump, against what was last near, and on which side of the wheel it lay: known by the firmware, or felt by a whisker. */
#include "n3_core.h"

typedef struct {
    int32_t waits; /* the ticks after which what was near is forgotten */
    n3_kept_i8s_t near;
    n3_kept_u16s_t since;
} bumps_t;

static int bumps_judge(const bumps_t *bumps, const n3_told_t *told)
{
    int8_t *near = bumps->near.at;
    uint16_t *since = bumps->since.at;
    if (told->done[0] > 0) {
        *near = told->toward[0] != 0 ? told->toward[0] : (int8_t)(told->reads[1] - told->reads[0]);
        *since = 0;
    } else if (*near != 0 && ++*since > bumps->waits) {
        *near = 0;
    }
    return told->felt < 0 ? *near : 0;
}

static const char *bumps_refuses(const bumps_t *bumps, const n3_told_t *told)
{
    if (told->n_reads != 2 || told->n_acts != 1) {
        return "it reads the left whisker and the right one, and knows one act";
    }
    return bumps->waits > 0 && bumps->near.count == 1 && bumps->since.count == 1 ? NULL : "it waits for at least one tick";
}

N3_CRITIC(bumps_t) bumps_critic = {
    .judge = bumps_judge,
    .refusal = bumps_refuses,
};
