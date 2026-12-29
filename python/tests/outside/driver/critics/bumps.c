/* A bump, against what was last near, and on which side of the wheel it lay: known by the firmware, or felt by a whisker. */
#include "n3_core.h"

typedef struct {
    int32_t waits; /* the ticks after which what was near is forgotten */
    n3_kept_i8s_t near;
    n3_kept_u32s_t left; /* the ticks it is still remembered, this one included */
} bumps_t;

static int bumps_judge(const bumps_t *bumps, const n3_told_t *told)
{
    int8_t *near = bumps->near.at;
    uint32_t *left = bumps->left.at;
    int side;
    if (told->done[0] > 0) {
        *near = told->toward[0] != 0 ? told->toward[0] : (int8_t)(told->reads[1] - told->reads[0]);
        *left = (uint32_t)bumps->waits + 1u;
    } else if (*left > 0) {
        --*left;
    }
    side = told->felt < 0 && *left > 0 ? *near : 0;
    *left -= told->skipped < *left ? told->skipped : *left; /* the clock went on, after what it was told of */
    return side;
}

static const char *bumps_refuses(const bumps_t *bumps, const n3_told_t *told)
{
    if (told->n_reads != 2 || told->n_acts != 1) {
        return "it reads the left whisker and the right one, and knows one act";
    }
    return bumps->waits > 0 && bumps->near.count == 1 && bumps->left.count == 1 ? NULL : "it waits for at least one tick";
}

N3_CRITIC(bumps_t) bumps_critic = {
    .judge = bumps_judge,
    .refusal = bumps_refuses,
};
