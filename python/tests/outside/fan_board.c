/* A board for docs/guide.md's firmware, on a computer: always 25 °C, and what the firmware does printed as it changes. The
 * environment tells it the rest: BUNDLE and KEPT, two files; SECONDS, how long it runs; PRESS_AT, when its button is pressed. */
#include <stdio.h>
#include <stdlib.h>

#include "board.h"

static uint64_t bundle[1024];
static long now;
static int fan = -1, warning = -1;

static size_t whole(const char *path, void *room, size_t bytes)
{
    FILE *file = fopen(path, "rb");
    size_t len = 0;
    if (file != NULL) {
        len = fread(room, 1, bytes, file);
        fclose(file);
    }
    return len;
}

const uint8_t *board_bundle(size_t *bytes)
{
    *bytes = whole(getenv("BUNDLE"), bundle, sizeof bundle);
    return (const uint8_t *)bundle;
}

int32_t board_temperature(void) { return 250; }

int board_button(void) { return now == atol(getenv("PRESS_AT")); }

size_t board_kept(uint8_t *kept, size_t room) { return whole(getenv("KEPT"), kept, room); }

static void changed(const char *what, int *was, int on)
{
    if (*was != (on != 0)) {
        *was = on != 0;
        printf("%ld %s %s\n", now, what, on ? "on" : "off");
    }
}

void board_fan(int on) { changed("fan", &fan, on); }

void board_warning(int on) { changed("warning", &warning, on); }

void board_keep(const uint8_t *kept, size_t bytes)
{
    FILE *file = fopen(getenv("KEPT"), "wb");
    if (file == NULL || fwrite(kept, 1, bytes, file) != bytes || fclose(file) != 0) {
        exit(8);
    }
}

void board_next_second(void)
{
    if (++now == atol(getenv("SECONDS"))) {
        exit(0);
    }
}
