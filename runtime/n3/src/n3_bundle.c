/* The bundle container (spec/bundle.md, section 1). */
#include <string.h>

#include "n3_internal.h"

#define CONTAINER_BYTES 8
#define SECTION_BYTES 8
#define FORMAT_VERSION 1
#define FORMAT_FIRST 1 /* 1.0's: a runtime reads every version since (bundle.md, 1) */

static int target_can_read_in_place(const uint8_t *bundle)
{
    const uint16_t one = 1;
    return *(const uint8_t *)&one == 1 && ((uintptr_t)bundle & 3u) == 0;
}

int n3_bundle_section(const uint8_t *bundle, size_t len, uint16_t tag, const uint8_t **payload, size_t *payload_len)
{
    size_t at = CONTAINER_BYTES;
    uint16_t sections, version, i;
    int found = 0;

    if (bundle == NULL || len < CONTAINER_BYTES || memcmp(bundle, "N3B\0", 4) != 0) {
        return N3_ERR_BUNDLE;
    }
    version = n3_rd16(bundle + 4);
    if (version < FORMAT_FIRST || version > FORMAT_VERSION) {
        return N3_ERR_UNSUPPORTED;
    }
    if (!target_can_read_in_place(bundle)) {
        return N3_ERR_UNSUPPORTED;
    }
    sections = n3_rd16(bundle + 6);
    for (i = 0; i < sections; i++) {
        size_t length, padded;
        if (len - at < SECTION_BYTES) {
            return N3_ERR_BUNDLE;
        }
        length = n3_rd32(bundle + at + 4);
        if (length > len - at - SECTION_BYTES) {
            return N3_ERR_BUNDLE;
        }
        if (n3_rd16(bundle + at) == tag) {
            if (found) {
                return N3_ERR_BUNDLE;
            }
            found = 1;
            *payload = bundle + at + SECTION_BYTES;
            *payload_len = length;
        }
        padded = (length + 3u) / 4u * 4u;
        at += SECTION_BYTES + (padded > len - at - SECTION_BYTES ? length : padded);
    }
    return found ? N3_OK : N3_ERR_MISSING;
}
