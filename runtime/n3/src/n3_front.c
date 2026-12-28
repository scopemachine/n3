/* A view's front (spec/front.md): what it runs, n³'s operations or a core, opened from a FRONT section (bundle.md, 2) or
 * from its blob alone, and every step's units checked at the boundary (arithmetic.md, 4). */
#include <string.h>

#include "n3_core.h"
#include "n3_internal.h"

#define LARGEST_MAX 0x7FFFFFFFu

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

static int is_named(const char *name, const uint8_t *asked, size_t length)
{
    return strlen(name) == length && memcmp(name, asked, length) == 0;
}

/* What the front runs, by name and version; N3_ERR_UNSUPPORTED when it is neither n³'s operations nor one of `cores`. */
static int find(n3_front_t *front, const uint8_t *name, size_t length, uint16_t version, const n3_cores_t *cores)
{
    uint8_t i;
    if (is_named(N3_GRAPH, name, length)) {
        return version == N3_GRAPH_VERSION ? N3_OK : N3_ERR_UNSUPPORTED;
    }
    for (i = 0; i < cores->count; i++) {
        const n3_core_t *core = cores->list[i];
        if (core->version == version && is_named(core->name, name, length)) {
            front->core = core;
            return N3_OK;
        }
    }
    return N3_ERR_UNSUPPORTED;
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
        if (!n3_is_port(p->port_id) || (i > 0 && p->port_id <= d->ports[i - 1].port_id) || p->units == 0 ||
            p->largest == 0 || p->largest > LARGEST_MAX) {
            return 0;
        }
    }
    return 1;
}

static int same_declarations(const n3_front_declared_t *a, const n3_front_declared_t *b)
{
    uint8_t i;
    if (a->in_h != b->in_h || a->in_w != b->in_w || a->in_c != b->in_c || a->n_ports != b->n_ports ||
        a->scratch_bytes != b->scratch_bytes || a->cost != b->cost || a->state_bytes != b->state_bytes) {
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

/* The header's declarations; N3_ERR_UNSUPPORTED for more ports or state than this runtime holds. */
static int read_header(n3_cursor_t *c, const uint8_t *f, n3_front_declared_t *header)
{
    uint8_t i;
    memset(header, 0, sizeof *header);
    if (f[67] != 0) {
        return N3_ERR_BUNDLE;
    }
    if (f[N3_FRONT_N_PORTS_AT] > N3_MAX_PORTS) {
        return N3_ERR_UNSUPPORTED;
    }
    header->in_h = n3_rd16(f + 60);
    header->in_w = n3_rd16(f + 62);
    header->in_c = n3_rd16(f + 64);
    header->n_ports = f[N3_FRONT_N_PORTS_AT];
    header->scratch_bytes = n3_rd32(f + 68);
    header->cost = n3_rd32(f + 72);
    header->state_bytes = n3_rd32(f + 76);
    for (i = 0; i < header->n_ports; i++) {
        const uint8_t *p = n3_take(c, N3_FRONT_PORT_BYTES, 4);
        if (p == NULL || p[1] != 0) {
            return N3_ERR_BUNDLE;
        }
        header->ports[i].port_id = p[0];
        header->ports[i].units = n3_rd16(p + 2);
        header->ports[i].largest = n3_rd32(p + 4);
    }
    return declarations_hold(header) ? N3_OK : N3_ERR_BUNDLE;
}

/* The front of a blob whose digest it already has. */
static int open_blob(n3_front_t *front, const uint8_t *name, size_t length, uint16_t version, const uint8_t *blob,
                     size_t len, const n3_cores_t *cores)
{
    uint32_t units = 0;
    uint8_t i;
    int status = find(front, name, length, version, cores);
    if (status != N3_OK) {
        return status;
    }
    status = front->core == NULL ? n3_graph_open(front->params, blob, len, &front->declared)
                                 : n3_core_open(front->core, front->params, blob, len, &front->declared);
    if (status != N3_OK) {
        return status == N3_ERR_UNSUPPORTED ? status : N3_ERR_BUNDLE;
    }
    if (!declarations_hold(&front->declared)) {
        return N3_ERR_BUNDLE;
    }
    for (i = 0; i < front->declared.n_ports; i++) {
        units += front->declared.ports[i].units;
    }
    if (units > N3_MAX_UNITS) {
        return N3_ERR_UNSUPPORTED;
    }
    front->units = (uint16_t)units;
    return N3_OK;
}

static int cores_given(const n3_cores_t *cores)
{
    return cores != NULL && (cores->count == 0 || cores->list != NULL);
}

int n3_front_from_blob(n3_front_t *front, const char *name, uint16_t version, const uint8_t *blob, size_t len,
                       const n3_cores_t *cores)
{
    if (front == NULL || name == NULL || blob == NULL || ((uintptr_t)blob & 3u) != 0 || !cores_given(cores)) {
        return N3_ERR_ARGUMENT;
    }
    memset(front, 0, sizeof *front);
    n3_sha256(blob, len, front->digest);
    return open_blob(front, (const uint8_t *)name, strlen(name), version, blob, len, cores);
}

int n3_front_open(n3_front_t *front, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    n3_cursor_t c;
    n3_front_declared_t header;
    const uint8_t *f, *blob;
    size_t blob_len;
    int status;

    if (front == NULL || bundle == NULL || !cores_given(cores)) {
        return N3_ERR_ARGUMENT;
    }
    memset(front, 0, sizeof *front);
    if ((status = n3_open_section(&c, bundle, len, N3_TAG_FRONT)) != N3_OK) {
        return status;
    }
    f = n3_take(&c, N3_FRONT_HEADER_BYTES, 4);
    if (f == NULL || f[3] != 0 || !well_formed_name(f + 4, f[2])) {
        return N3_ERR_BUNDLE;
    }
    if ((status = read_header(&c, f, &header)) != N3_OK) {
        return status;
    }
    blob = c.data + c.at;
    blob_len = c.len - c.at;
    n3_sha256(blob, blob_len, front->digest);
    if (blob_len != n3_rd32(f + 80) || memcmp(front->digest, f + N3_FRONT_DIGEST_AT, N3_DIGEST_BYTES) != 0) {
        return N3_ERR_BUNDLE;
    }
    if ((status = open_blob(front, f + 4, f[2], n3_rd16(f), blob, blob_len, cores)) != N3_OK) {
        return status;
    }
    return same_declarations(&header, &front->declared) ? N3_OK : N3_ERR_BUNDLE;
}

/* A front that opened has units; one that did not, or was never opened, runs nothing. */
static int is_open(const n3_front_t *front)
{
    return front != NULL && front->units != 0;
}

/* Two buffers of n bytes that share one: compared as addresses, since they may belong to different objects. */
static int overlap(const uint8_t *a, const uint8_t *b, uint32_t n)
{
    const uintptr_t x = (uintptr_t)a, y = (uintptr_t)b;
    return x < y + n && y < x + n;
}

int n3_front_start(const n3_front_t *front, uint8_t *state, size_t state_len)
{
    if (!is_open(front) || (front->declared.state_bytes != 0 && state == NULL)) {
        return N3_ERR_ARGUMENT;
    }
    if (state_len < front->declared.state_bytes) {
        return N3_ERR_BUFFER;
    }
    if (front->declared.state_bytes != 0) {
        if (front->core == NULL) {
            n3_graph_start(front->params, state);
        } else {
            n3_core_start(front->core, front->params, state);
        }
    }
    return N3_OK;
}

int n3_front_run(const n3_front_t *front, const uint8_t *input, uint32_t skipped, uint8_t *scratch, size_t scratch_len,
                 const uint8_t *before, uint8_t *after, int32_t *units)
{
    const uint32_t state_bytes = front != NULL ? front->declared.state_bytes : 0;
    uint16_t at = 0;
    uint8_t p;
    int status;

    if (!is_open(front) || input == NULL || units == NULL || scratch == NULL ||
        (state_bytes != 0 && (before == NULL || after == NULL || overlap(before, after, state_bytes)))) {
        return N3_ERR_ARGUMENT;
    }
    if (scratch_len < front->declared.scratch_bytes) {
        return N3_ERR_BUFFER;
    }
    if (state_bytes == 0) {
        before = after = NULL;
    }
    status = front->core == NULL ? n3_graph_step(front->params, input, skipped, scratch, before, after, units)
                                 : n3_core_step(front->core, front->params, input, skipped, scratch, before, after, units);
    if (status != N3_OK) {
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
