/* n3_reward: a reward critic for an output that acts (spec/critics/reward.md). It turns a late, unlabelled good or
 * bad into at most one side a tick, which the firmware hands to n3_device_side. C99, integers only, no dynamic memory:
 * the critic lives in memory its caller gives. Written against n3.h alone, for its results. All of it is experimental.
 */
#ifndef N3_REWARD_H
#define N3_REWARD_H

#include <stddef.h>
#include <stdint.h>

#include "n3.h"

#ifdef __cplusplus
extern "C" {
#endif

#define N3_REWARD_MAX_INPUTS 31   /* readings and acts together (reward.md, 4) */
#define N3_REWARD_MAX_HORIZON 12  /* S: a horizon of at most 4,096 ticks */
#define N3_REWARD_READING_MAX 2097151 /* |x| <= 2^21 - 1 */
#define N3_REWARD_REWARD_MAX 255
#define N3_REWARD_DECLARED 1      /* own effects (reward.md, 3): 0 is unstated, and refused */
#define N3_REWARD_LEARNED 2

typedef struct {
    uint8_t readings;   /* R */
    uint8_t acts;       /* K, at least 1 */
    uint8_t horizon;    /* S: a horizon of 2^S ticks */
    uint8_t own_effect; /* N3_REWARD_DECLARED or N3_REWARD_LEARNED */
    uint32_t declared[N3_REWARD_MAX_INPUTS]; /* declared only: per act, bit i set if it changes reading i; else 0 */
} n3_reward_settings_t;

typedef struct {
    int64_t verdict;  /* Q20 of the reward's unit; 0 on a tick without one */
    int64_t surprise; /* delta, Q20 */
    int64_t value;    /* V after the tick, Q20 */
    int8_t side;      /* -1, 0 or +1: given to n3_device_side when not 0 */
    uint8_t judged;   /* 1 if a verdict was taken */
    uint8_t lessons;  /* acts that gave a lesson */
} n3_reward_report_t;

typedef struct n3_reward n3_reward_t;

int n3_reward_bytes(const n3_reward_settings_t *settings, size_t *bytes); /* @experimental */
int n3_reward_start(void *memory, size_t bytes, const n3_reward_settings_t *settings,
                    n3_reward_t **critic); /* @experimental */
/* One tick (reward.md, 6): x[readings], the reward felt since the last call, c[acts] and s[acts]. */
int n3_reward_step(n3_reward_t *critic, const int32_t *x, int32_t reward, const uint8_t *c, const int8_t *s,
                   n3_reward_report_t *report); /* @experimental */

#ifdef __cplusplus
}
#endif

#endif /* N3_REWARD_H */
