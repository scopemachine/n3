/* Port codes and the v0 message (spec/arithmetic.md, section 6; spec/protocol.md). */
#include "n3_internal.h"

#define CODE_MAX 15u
#define SECTION_BYTES 2u

/* --- ports ------------------------------------------------------------------------------------------------ */

int n3_ports_open(n3_ports_t *ports, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *head;
    uint32_t units = 0;
    uint8_t p, s;
    int status = n3_open_section(&c, bundle, len, N3_TAG_PORTS);

    if (status != N3_OK) {
        return status;
    }
    head = n3_take(&c, 4, 4);
    if (head == NULL || head[0] == 0) {
        return N3_ERR_BUNDLE;
    }
    if (head[0] > N3_MAX_PORTS) {
        return N3_ERR_UNSUPPORTED;
    }
    ports->n_ports = head[0];
    for (p = 0; p < ports->n_ports; p++) {
        n3_port_t *port = &ports->ports[p];
        uint32_t port_units = 0;
        head = n3_take(&c, 4, 4);
        if (head == NULL || head[1] == 0 || (p > 0 && head[0] <= ports->ports[p - 1].port_id)) {
            return N3_ERR_BUNDLE;
        }
        if (head[1] > N3_MAX_SEGMENTS || (head[0] != N3_PORT_COLUMNAR && head[0] != N3_PORT_WIDE)) {
            return N3_ERR_UNSUPPORTED;
        }
        port->port_id = head[0];
        port->n_segments = head[1];
        for (s = 0; s < port->n_segments; s++) {
            const uint8_t *seg = n3_take(&c, 8, 4);
            if (seg == NULL || seg[4] < 1 || seg[4] > 31) {
                return N3_ERR_BUNDLE;
            }
            port->segments[s].count = n3_rd16(seg);
            port->segments[s].mult = n3_rd16(seg + 2);
            port->segments[s].shift = seg[4];
            port_units += port->segments[s].count;
        }
        if (port_units == 0 || port_units > 255) {
            return N3_ERR_BUNDLE;
        }
        port->units = (uint16_t)port_units;
        units += port_units;
    }
    ports->units = (uint16_t)units;
    return N3_OK;
}

static uint8_t code_of(uint32_t unit, const n3_segment_t *segment)
{
    const uint32_t scaled = (unit * segment->mult + ((uint32_t)1 << (segment->shift - 1))) >> segment->shift;
    return (uint8_t)(scaled < CODE_MAX ? scaled : CODE_MAX);
}

int n3_ports_encode(const n3_ports_t *ports, const uint8_t *columnar, size_t n_columnar, const int32_t *wide,
                    size_t n_wide, uint8_t *codes, size_t codes_len)
{
    size_t at = 0;
    uint8_t p, s;
    uint16_t k;

    if (codes_len < ports->units) {
        return N3_ERR_BUFFER;
    }
    for (p = 0; p < ports->n_ports; p++) {
        const n3_port_t *port = &ports->ports[p];
        const int is_columnar = port->port_id == N3_PORT_COLUMNAR;
        size_t unit = 0;
        if (port->units != (is_columnar ? n_columnar : n_wide)) {
            return N3_ERR_BUNDLE;
        }
        for (s = 0; s < port->n_segments; s++) {
            for (k = 0; k < port->segments[s].count; k++, unit++) {
                codes[at++] = code_of(is_columnar ? columnar[unit] : (uint32_t)wide[unit], &port->segments[s]);
            }
        }
    }
    return N3_OK;
}

/* --- building ----------------------------------------------------------------------------------------------- */

size_t n3_message_size(const n3_ports_t *ports)
{
    size_t size = N3_HEADER_BYTES;
    uint8_t p;
    for (p = 0; p < ports->n_ports; p++) {
        size += SECTION_BYTES + (ports->ports[p].units + 1u) / 2u;
    }
    return size;
}

static void write_header(uint8_t *out, const n3_header_t *header)
{
    out[0] = header->sender_id;
    out[1] = header->node_type;
    out[2] = (uint8_t)(header->sequence & 0xFF);
    out[3] = (uint8_t)(header->sequence >> 8);
    out[4] = header->confidence;
    out[5] = header->kind;
    out[6] = (uint8_t)(header->trace_id & 0xFF);
    out[7] = (uint8_t)(header->trace_id >> 8);
}

int n3_message_build(const n3_ports_t *ports, const n3_header_t *header, const uint8_t *codes, uint8_t *out,
                     size_t out_len, size_t *written)
{
    size_t at = N3_HEADER_BYTES;
    uint8_t p;
    uint16_t k;

    if (out_len < n3_message_size(ports)) {
        return N3_ERR_BUFFER;
    }
    write_header(out, header);
    for (p = 0; p < ports->n_ports; p++) {
        const uint16_t units = ports->ports[p].units;
        out[at++] = ports->ports[p].port_id;
        out[at++] = (uint8_t)units;
        for (k = 0; k < units; k += 2) {
            out[at++] = (uint8_t)((codes[k] << 4) | (k + 1 < units ? codes[k + 1] : 0));
        }
        codes += units;
    }
    *written = at;
    return N3_OK;
}

/* --- reading ------------------------------------------------------------------------------------------------ */

int n3_message_check(const uint8_t *message, size_t len, n3_header_t *header)
{
    uint8_t seen[32] = {0};
    size_t at = N3_HEADER_BYTES;

    if (header == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (message == NULL || len < N3_HEADER_BYTES || message[5] == 0) {
        return N3_ERR_MESSAGE;
    }
    header->sender_id = message[0];
    header->node_type = message[1];
    header->sequence = n3_rd16(message + 2);
    header->confidence = message[4];
    header->kind = message[5];
    header->trace_id = n3_rd16(message + 6);
    if (header->kind != N3_KIND_PORTS) {
        return N3_OK; /* other kinds have their own bodies */
    }
    while (at < len) {
        uint8_t port_id, count;
        if (len - at < SECTION_BYTES) {
            return N3_ERR_MESSAGE;
        }
        port_id = message[at];
        count = message[at + 1];
        if (count == 0 || (count + 1u) / 2u > len - at - SECTION_BYTES || (seen[port_id >> 3] & (1u << (port_id & 7)))) {
            return N3_ERR_MESSAGE;
        }
        seen[port_id >> 3] |= (uint8_t)(1u << (port_id & 7));
        at += SECTION_BYTES + (count + 1u) / 2u;
    }
    return N3_OK;
}

int n3_message_codes(const uint8_t *message, size_t len, uint8_t *codes, size_t codes_len, size_t *count)
{
    size_t at = N3_HEADER_BYTES, n = 0;
    n3_header_t header;
    const int status = n3_message_check(message, len, &header); /* never walk a message that was not checked */

    if (status != N3_OK) {
        return status;
    }
    if (codes == NULL || count == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (header.kind != N3_KIND_PORTS) {
        return N3_ERR_MESSAGE;
    }
    while (at < len) {
        const uint8_t port_id = message[at], units = message[at + 1];
        uint8_t k;
        at += SECTION_BYTES;
        if (port_id == N3_PORT_COLUMNAR || port_id == N3_PORT_WIDE) {
            if (units > codes_len - n) {
                return N3_ERR_BUFFER;
            }
            for (k = 0; k < units; k++) {
                const uint8_t byte = message[at + k / 2];
                codes[n++] = (k & 1) ? (uint8_t)(byte & 0x0F) : (uint8_t)(byte >> 4);
            }
        }
        at += (units + 1u) / 2u;
    }
    *count = n;
    return N3_OK;
}
