/* A node's front (spec/front.md): a FRONT section opened against the plug-ins the runtime offers (bundle.md, 2), and
 * every step's units checked at the boundary (arithmetic.md, 4). */
#include <string.h>

#include "n3_internal.h"

#define HEADER_BYTES 48
#define PORT_BYTES 8
#define LARGEST_MAX 0x7FFFFFFFu

/* CRC-32 (IEEE 802.3, as zlib's crc32), four bits at a time: 64 bytes of table instead of 1 KB. */
static uint32_t crc32_of(const uint8_t *data, size_t len)
{
    static const uint32_t nibble[16] = {0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu, 0x76DC4190u, 0x6B6B51F4u,
                                        0x4DB26158u, 0x5005713Cu, 0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu,
                                        0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu};
    uint32_t crc = 0xFFFFFFFFu;
    size_t i;
    for (i = 0; i < len; i++) {
        crc ^= data[i];
        crc = (crc >> 4) ^ nibble[crc & 15u];
        crc = (crc >> 4) ^ nibble[crc & 15u];
    }
    return ~crc;
}

static int is_name_byte(uint8_t b)
{
    return (b >= 'a' && b <= 'z') || (b >= 'A' && b <= 'Z') || (b >= '0' && b <= '9') || b == '-';
}

/* 1-24 name bytes, then zero bytes to the end of the field. */
static int well_formed_name(const uint8_t *field, uint8_t length)
{
    uint8_t i;
    if (length == 0 || length > N3_FRONT_NAME_MAX) {
        return 0;
    }
    for (i = 0; i < N3_FRONT_NAME_MAX; i++) {
        if (i < length ? !is_name_byte(field[i]) : field[i] != 0) {
            return 0;
        }
    }
    return 1;
}

static const n3_front_plugin_t *offered(const n3_plugins_t *plugins, const uint8_t *name, uint8_t length,
                                        uint16_t version)
{
    uint8_t i;
    for (i = 0; i < plugins->count; i++) {
        const n3_front_plugin_t *p = plugins->list[i];
        if (p != NULL && p->name != NULL && p->version == version && strlen(p->name) == length &&
            memcmp(p->name, name, length) == 0) {
            return p;
        }
    }
    return NULL;
}

/* front.md, section 2: what any declaration must hold. */
static int declarations_hold(const n3_front_declared_t *d)
{
    uint8_t i;
    if (d->in_h == 0 || d->in_w == 0 || d->in_c == 0 || d->n_ports == 0 || d->n_ports > N3_MAX_PORTS) {
        return 0;
    }
    for (i = 0; i < d->n_ports; i++) {
        const n3_front_port_t *p = &d->ports[i];
        if (p->port_id == 0 || (i > 0 && p->port_id <= d->ports[i - 1].port_id) || p->units == 0 || p->largest == 0 ||
            p->largest > LARGEST_MAX) {
            return 0;
        }
    }
    return 1;
}

static int same_declarations(const n3_front_declared_t *a, const n3_front_declared_t *b)
{
    uint8_t i;
    if (a->in_h != b->in_h || a->in_w != b->in_w || a->in_c != b->in_c || a->n_ports != b->n_ports ||
        a->scratch_bytes != b->scratch_bytes || a->cost != b->cost) {
        return 0;
    }
    for (i = 0; i < a->n_ports; i++) {
        if (a->ports[i].port_id != b->ports[i].port_id || a->ports[i].units != b->ports[i].units ||
            a->ports[i].largest != b->ports[i].largest) {
            return 0;
        }
    }
    return 1;
}

/* The header's declarations; N3_ERR_UNSUPPORTED for more ports than this runtime holds. */
static int read_header(n3_cursor_t *c, const uint8_t *f, n3_front_declared_t *header)
{
    uint8_t i;
    memset(header, 0, sizeof *header);
    if (f[35] > N3_MAX_PORTS) {
        return N3_ERR_UNSUPPORTED;
    }
    header->in_h = f[32];
    header->in_w = f[33];
    header->in_c = f[34];
    header->n_ports = f[35];
    header->scratch_bytes = n3_rd32(f + 36);
    header->cost = n3_rd32(f + 40);
    for (i = 0; i < header->n_ports; i++) {
        const uint8_t *p = n3_take(c, PORT_BYTES, 4);
        if (p == NULL || p[1] != 0) {
            return N3_ERR_BUNDLE;
        }
        header->ports[i].port_id = p[0];
        header->ports[i].units = n3_rd16(p + 2);
        header->ports[i].largest = n3_rd32(p + 4);
    }
    return declarations_hold(header) ? N3_OK : N3_ERR_BUNDLE;
}

int n3_front_open(n3_front_t *front, const n3_plugins_t *plugins, const uint8_t *bundle, size_t len, uint16_t tag)
{
    n3_cursor_t c;
    n3_front_declared_t header, declared;
    const uint8_t *f, *blob;
    size_t blob_len;
    uint32_t units = 0;
    uint8_t i;
    int status;

    if (front == NULL || plugins == NULL || bundle == NULL || (plugins->count != 0 && plugins->list == NULL)) {
        return N3_ERR_ARGUMENT;
    }
    memset(front, 0, sizeof *front);
    if ((status = n3_open_section(&c, bundle, len, tag)) != N3_OK) {
        return status;
    }
    f = n3_take(&c, HEADER_BYTES, 4);
    if (f == NULL || f[3] != 0 || !well_formed_name(f + 4, f[2])) {
        return N3_ERR_BUNDLE;
    }
    if ((status = read_header(&c, f, &header)) != N3_OK) {
        return status;
    }
    blob = c.data + c.at;
    blob_len = c.len - c.at;
    if (blob_len != n3_rd32(f + 44) || crc32_of(blob, blob_len) != n3_rd32(f + 28)) {
        return N3_ERR_BUNDLE;
    }
    front->plugin = offered(plugins, f + 4, f[2], n3_rd16(f));
    if (front->plugin == NULL || front->plugin->open == NULL || front->plugin->step == NULL) {
        return N3_ERR_UNSUPPORTED;
    }
    memset(&declared, 0, sizeof declared);
    status = front->plugin->open(front->params, blob, blob_len, &declared);
    if (status != N3_OK) {
        return status == N3_ERR_UNSUPPORTED ? status : N3_ERR_BUNDLE;
    }
    if (!declarations_hold(&declared) || !same_declarations(&header, &declared)) {
        return N3_ERR_BUNDLE;
    }
    for (i = 0; i < declared.n_ports; i++) {
        units += declared.ports[i].units;
    }
    if (units > N3_MAX_UNITS) {
        return N3_ERR_UNSUPPORTED;
    }
    front->declared = declared;
    front->units = (uint16_t)units;
    return N3_OK;
}

int n3_front_run(const n3_front_t *front, const uint8_t *input, uint8_t *scratch, size_t scratch_len, int32_t *units)
{
    uint16_t at = 0;
    uint8_t p;

    if (front == NULL || front->plugin == NULL || input == NULL || units == NULL || scratch == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (scratch_len < front->declared.scratch_bytes) {
        return N3_ERR_BUFFER;
    }
    if (front->plugin->step(front->params, input, scratch, units) != N3_OK) {
        return N3_ERR_FRONT;
    }
    for (p = 0; p < front->declared.n_ports; p++) {
        const n3_front_port_t *port = &front->declared.ports[p];
        const uint16_t end = (uint16_t)(at + port->units);
        for (; at < end; at++) {
            if (units[at] < 0 || (uint32_t)units[at] > port->largest) {
                return N3_ERR_FRONT;
            }
        }
    }
    return N3_OK;
}
