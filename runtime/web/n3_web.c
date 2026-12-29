/* n³ for a page: what n3.js needs beside n3.h's own calls, which it makes directly (compile.sh exports them). An input is wired to
 * a place in memory that n3.js writes before a tick, and what a tick did is read through one record of addresses. */
#include <stddef.h>
#include <string.h>

#include "n3.h"

#define EXPORT(name) __attribute__((export_name(name)))
#define PAGE 65536u

extern unsigned char __heap_base; /* the linker's: where the module's own memory ends */

/* All of it words, in the order n3.js reads them. */
static struct {
    uint32_t night, n_views, n_readers, n_outputs, n_feedback, n_frames;
    const uint8_t *feedback, *decisions;
    const n3_report_t *views;
    const n3_reader_report_t *readers;
    const uint8_t *const *frames;
    const size_t *frame_len;
    const uint8_t *acting_feedback, *acting_outputs;
    const n3_acting_report_t *acting;
    uint32_t n_beats;
} ticked;

/* n3.js reads these by their bytes. */
_Static_assert(offsetof(n3_seen_view_t, keeps) == 4 && offsetof(n3_seen_view_t, looked) == 14, "n3_seen_view_t");
_Static_assert(sizeof(n3_seen_output_t) == 4 && offsetof(n3_seen_output_t, decided) == 3, "n3_seen_output_t");
_Static_assert(sizeof(n3_seen_word_t) == 4 && offsetof(n3_seen_word_t, named) == 3, "n3_seen_word_t");
_Static_assert(offsetof(n3_seen_reward_t, felt) == 4 && offsetof(n3_seen_reward_t, before) == 8 && offsetof(n3_seen_reward_t, after) == 16 &&
                   offsetof(n3_seen_reward_t, chosen) == 24 && offsetof(n3_seen_reward_t, judged) == 25 && sizeof(n3_seen_reward_t) <= 64,
               "n3_seen_reward_t");
_Static_assert(sizeof(n3_acting_report_t) == 8, "n3_acting_report_t");

/* Room that is never given back, aligned to 8 and 0 throughout: a page takes it once, when it opens its device. NULL: the browser
 * gives no more. */
EXPORT("room") void *room(size_t bytes)
{
    static uintptr_t next;
    uintptr_t at, end;
    if (next == 0) {
        next = ((uintptr_t)&__heap_base + 7u) & ~(uintptr_t)7u;
    }
    at = next;
    end = at + ((bytes + 7u) & ~(size_t)7u);
    if (end < at) {
        return NULL;
    }
    if (end > __builtin_wasm_memory_size(0) * PAGE &&
        __builtin_wasm_memory_grow(0, (end - __builtin_wasm_memory_size(0) * PAGE + PAGE - 1u) / PAGE) == (size_t)-1) {
        return NULL;
    }
    next = end;
    return (void *)at;
}

static int32_t reading_at(void *context) { return *(const int32_t *)context; }
static void frame_at(void *context, uint8_t *frame, size_t bytes) { memcpy(frame, context, bytes); }

EXPORT("reading") int reading(n3_device_t *device, const char *name, int32_t *at)
{
    return n3_device_input(device, name, reading_at, at);
}

EXPORT("frame") int frame(n3_device_t *device, const char *name, uint8_t *at)
{
    return n3_device_frame(device, name, frame_at, at);
}

EXPORT("ticked") const void *ticked_at(void) { return &ticked; }

EXPORT("tick") int tick(n3_device_t *device)
{
    static n3_device_report_t report;
    static n3_device_acting_report_t acting;
    int status = n3_device_tick(device, &report, sizeof report);
    if (status == N3_OK) {
        status = n3_device_acting(device, &acting);
    }
    if (status != N3_OK) {
        return status;
    }
    ticked.night = report.night;
    ticked.n_views = report.n_views;
    ticked.n_readers = report.n_readers;
    ticked.n_outputs = report.n_outputs;
    ticked.n_feedback = report.n_feedback;
    ticked.n_frames = report.n_frames;
    ticked.feedback = report.feedback;
    ticked.decisions = report.decisions;
    ticked.views = report.views;
    ticked.readers = report.readers;
    ticked.frames = report.frames;
    ticked.frame_len = report.frame_len;
    ticked.acting_feedback = acting.feedback;
    ticked.acting_outputs = acting.outputs;
    ticked.acting = acting.acting;
    ticked.n_beats = report.n_beats;
    return N3_OK;
}
