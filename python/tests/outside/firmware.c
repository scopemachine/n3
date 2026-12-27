/* A firmware for the project beside it, from the folder `n3 build` wrote alone: it gives the frames of a file to the
 * device's one frame input, presses its button on the ticks another file marks, and writes each tick's decision.
 *
 *   firmware <bundle> <frames> <presses> <decisions>      a frame and a byte (0 or 1) a tick */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "n3.h"
#include "n3_plugins.h"

#define FRAME 4
#define ROOM 65536u

static const uint8_t *now;

static void fill(void *context, uint8_t *frame, size_t bytes)
{
    (void)context;
    memcpy(frame, now, bytes);
}

static const uint8_t *whole(const char *path, uint64_t *room, size_t *len)
{
    FILE *file = fopen(path, "rb");
    if (file == NULL) {
        exit(2);
    }
    *len = fread(room, 1, ROOM, file);
    fclose(file);
    return (const uint8_t *)room;
}

int main(int argc, char **argv)
{
    static uint64_t block[ROOM / 8], bundle_room[ROOM / 8], frames_room[ROOM / 8], presses_room[ROOM / 8];
    size_t bundle_len, frames_len, ticks, needs, t;
    n3_device_report_t report;
    n3_device_t *device;
    const uint8_t *bundle, *frames, *presses;
    FILE *decisions;
    int button;
    if (argc != 5) {
        return 2;
    }
    bundle = whole(argv[1], bundle_room, &bundle_len);
    frames = whole(argv[2], frames_room, &frames_len);
    presses = whole(argv[3], presses_room, &ticks);
    if (frames_len != ticks * FRAME ||
        n3_device_needs(bundle, bundle_len, &n3_standard_plugins, &needs, NULL) != N3_OK || needs > sizeof block ||
        n3_device_open(block, sizeof block, bundle, bundle_len, &n3_standard_plugins, &device, NULL) != N3_OK ||
        n3_device_frame(device, "pads", fill, NULL) != N3_OK || (button = n3_device_feedback(device, "button")) < 0) {
        return 3;
    }
    decisions = fopen(argv[4], "wb");
    for (t = 0; t < ticks; t++) {
        now = frames + t * FRAME;
        if ((presses[t] && n3_device_press(device, button) < 0) || n3_device_tick(device, &report, sizeof report) < 0) {
            return 4;
        }
        fputc(report.decisions[0], decisions);
    }
    return fclose(decisions);
}
