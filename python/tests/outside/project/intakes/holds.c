/* Each pad's pressure, and for how many ticks it has been held, up to a longest. */
#include "n3_core.h"

typedef struct {
    int32_t longest;
    n3_kept_u16s_t ticks;
    n3_units_t pressure, held;
} holds_t;

static void holds_step(const holds_t *holds, const n3_frame_t *takes)
{
    uint32_t k;
    for (k = 0; k < takes->count; k++) {
        if (takes->at[k] == 0) {
            holds->ticks.at[k] = 0;
        } else if (holds->ticks.at[k] < holds->longest) {
            holds->ticks.at[k]++;
        }
        holds->pressure.at[k] = takes->at[k];
        holds->held.at[k] = holds->ticks.at[k];
    }
}

static const char *holds_refuses(const holds_t *holds, const n3_frame_t *takes)
{
    if (holds->ticks.count != takes->count || holds->pressure.count != takes->count || holds->held.count != takes->count) {
        return "it keeps and gives one of each for every pad it takes";
    }
    return holds->longest > 0 ? NULL : "a hold is counted to at least one tick";
}

N3_CORE(holds_t) holds_core = {
    .step = holds_step,
    .refusal = holds_refuses,
};
