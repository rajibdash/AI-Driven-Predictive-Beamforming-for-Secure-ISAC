// Author: Rajib Dash
//
// MAC control elements for beams, and the transport block that carries them (TS 38.321, 6.1).
#include <cstring>

#include "beam_messages.h"

namespace {

constexpr int32_t kExtended = 34;  // LCID that announces a second octet with the number
constexpr int32_t kPadding = 63;
constexpr int32_t kFirstExtended = 64;
constexpr int32_t kVariable = -1;
constexpr int32_t kUnknown = -2;
constexpr int32_t kLongest = 0xFFFF;

bool within(int32_t value, int32_t low, int32_t high) { return low <= value && value <= high; }

bool is_data(int32_t number) { return within(number, 1, 32); }

// Octets of an element with a fixed size, or whether its subheader has a length
int32_t size_of(int32_t direction, int32_t number) {
    if (is_data(number)) return kVariable;
    if (direction == BM_DIRECTION_DOWNLINK) {
        switch (number) {
            case BM_TIMING_ADVANCE: return 1;
            case 62: return 6;            // contention resolution
            case 60: case 59: return 0;   // DRX commands
            case 52: return 2;            // TCI state for PDCCH
            case BM_TCI_ACTIVATION: return kVariable;
            default: return kUnknown;
        }
    }
    switch (number) {
        case BM_C_RNTI: case 57: return 2;
        case 59: case 61: return 1;       // short buffer status
        case 55: return 0;                // confirmation of a configured grant
        case BM_BEAM_FAILURE: case 60: case 62: return kVariable;
        default: return kUnknown;
    }
}

// Control elements are first in the downlink, and last in the uplink
class Order {
public:
    explicit Order(int32_t direction) : data_first_(direction == BM_DIRECTION_UPLINK) {}
    bool next(int32_t number) {
        const bool first_part = is_data(number) == data_first_;
        if (first_part && second_part_) return false;
        second_part_ = !first_part;
        return true;
    }

private:
    bool data_first_;
    bool second_part_ = false;
};

bool known_direction(int32_t direction) {
    return direction == BM_DIRECTION_DOWNLINK || direction == BM_DIRECTION_UPLINK;
}

}  // namespace

extern "C" {

int32_t bm_activation_encode(const bm_activation* activation, uint8_t* data, int32_t capacity,
                             int32_t* size) noexcept {
    if (!activation || !data || !size) return BM_ERR_NULL;
    const bm_activation& a = *activation;
    if (!within(a.cell, 0, 31) || !within(a.downlink_part, 0, 3) || !within(a.uplink_part, 0, 3) ||
        !within(a.codepoints, 1, BM_MAX_CODEPOINTS)) {
        return BM_ERR_VALUE;
    }
    uint8_t octets[3 + 2 * BM_MAX_CODEPOINTS] = {
        static_cast<uint8_t>(a.cell << 2 | a.downlink_part), static_cast<uint8_t>(a.uplink_part)};
    int32_t used = 3;
    for (int32_t i = 0; i < a.codepoints; ++i) {
        const int32_t down = a.downlink[i], up = a.uplink[i];
        if (!within(down, -1, 127) || !within(up, -1, 63) || (down < 0 && up < 0)) {
            return BM_ERR_VALUE;
        }
        if (down >= 0) octets[used++] = static_cast<uint8_t>(0x80 | down);
        if (up >= 0) octets[used++] = static_cast<uint8_t>(up);
        if (down >= 0 && up >= 0) octets[2] = static_cast<uint8_t>(octets[2] | 0x80 >> i);
    }
    if (capacity < used) return BM_ERR_SIZE;
    std::memcpy(data, octets, static_cast<std::size_t>(used));
    *size = used;
    return BM_OK;
}

int32_t bm_activation_decode(const uint8_t* data, int32_t size,
                             bm_activation* activation) noexcept {
    if (!data || !activation) return BM_ERR_NULL;
    if (size < 4 || (data[0] & 0x80) || (data[1] & 0xFC)) return BM_ERR_MESSAGE;
    bm_activation a = {};
    a.cell = data[0] >> 2;
    a.downlink_part = data[0] & 3;
    a.uplink_part = data[1];
    int32_t at = 3, n = 0;
    for (; at < size && n < BM_MAX_CODEPOINTS; ++n) {
        const bool pair = data[2] & 0x80 >> n;
        const uint8_t octet = data[at++];
        a.downlink[n] = a.uplink[n] = -1;
        if (pair) {
            if (!(octet & 0x80) || at >= size || (data[at] & 0xC0)) return BM_ERR_MESSAGE;
            a.downlink[n] = octet & 0x7F;
            a.uplink[n] = data[at++];
        } else if (octet & 0x80) {
            a.downlink[n] = octet & 0x7F;
        } else if (octet & 0x40) {  // reserved bit
            return BM_ERR_MESSAGE;
        } else {
            a.uplink[n] = octet;
        }
    }
    if (at < size || (data[2] & 0xFF >> n)) return BM_ERR_MESSAGE;
    a.codepoints = n;
    for (; n < BM_MAX_CODEPOINTS; ++n) a.downlink[n] = a.uplink[n] = -1;
    *activation = a;
    return BM_OK;
}

int32_t bm_failure_encode(const bm_failure* failure, uint8_t* data, int32_t capacity,
                          int32_t* size) noexcept {
    if (!failure || !data || !size) return BM_ERR_NULL;
    if (!within(failure->primary, 0, 1)) return BM_ERR_VALUE;
    uint8_t octets[8] = {static_cast<uint8_t>(failure->primary)};
    int32_t used = 1;
    for (int32_t cell = 1; cell < 8; ++cell) {
        if (!within(failure->failed[cell], 0, 1)) return BM_ERR_VALUE;
        if (!failure->failed[cell]) continue;
        const int32_t beam = failure->beam[cell];
        if (!within(beam, -1, 63)) return BM_ERR_VALUE;
        octets[0] = static_cast<uint8_t>(octets[0] | 1 << cell);
        octets[used++] = static_cast<uint8_t>(beam < 0 ? 0 : 0x80 | beam);
    }
    if (!octets[0]) return BM_ERR_VALUE;
    if (capacity < used) return BM_ERR_SIZE;
    std::memcpy(data, octets, static_cast<std::size_t>(used));
    *size = used;
    return BM_OK;
}

int32_t bm_failure_decode(const uint8_t* data, int32_t size, bm_failure* failure) noexcept {
    if (!data || !failure) return BM_ERR_NULL;
    if (size < 1 || size > 8 || !data[0]) return BM_ERR_MESSAGE;
    bm_failure f = {};
    f.primary = data[0] & 1;
    f.beam[0] = -1;
    int32_t at = 1;
    for (int32_t cell = 1; cell < 8; ++cell) {
        f.beam[cell] = -1;
        f.failed[cell] = data[0] >> cell & 1;
        if (!f.failed[cell]) continue;
        if (at >= size) return BM_ERR_MESSAGE;
        const uint8_t octet = data[at++];
        if ((octet & 0x40) || (!(octet & 0x80) && octet)) return BM_ERR_MESSAGE;
        if (octet & 0x80) f.beam[cell] = octet & 0x3F;
    }
    if (at != size) return BM_ERR_MESSAGE;
    *failure = f;
    return BM_OK;
}

int32_t bm_block_encode(int32_t direction, const bm_element* elements, int32_t count,
                        const uint8_t* contents, int32_t contents_size, uint8_t* block,
                        int32_t block_size) noexcept {
    if (!block || (count > 0 && !elements) || (contents_size > 0 && !contents)) return BM_ERR_NULL;
    if (!known_direction(direction) || count < 0 || contents_size < 0 ||
        !within(block_size, 1, BM_MAX_BLOCK)) {
        return BM_ERR_CONFIG;
    }
    Order order(direction);
    int32_t total = 0;
    // First pass: check everything, so that nothing is written in case of an error
    for (int32_t i = 0; i < count; ++i) {
        const bm_element& e = elements[i];
        const int32_t fixed = size_of(direction, e.number);
        if (fixed == kUnknown || !order.next(e.number)) return BM_ERR_VALUE;
        if (!within(e.size, 0, kLongest) || !within(e.start, 0, contents_size) ||
            e.size > contents_size - e.start || (fixed >= 0 && fixed != e.size)) {
            return BM_ERR_VALUE;
        }
        total += 1 + (e.number >= kFirstExtended) + e.size;
        if (fixed == kVariable) total += e.size > 255 ? 2 : 1;
        if (total > block_size) return BM_ERR_SIZE;
    }
    uint8_t* to = block;
    for (int32_t i = 0; i < count; ++i) {
        const bm_element& e = elements[i];
        const bool variable = size_of(direction, e.number) == kVariable, is_long = e.size > 255;
        const int32_t first = e.number >= kFirstExtended ? kExtended : e.number;
        *to++ = static_cast<uint8_t>(first | (is_long ? 0x40 : 0));
        if (e.number >= kFirstExtended) *to++ = static_cast<uint8_t>(e.number - kFirstExtended);
        if (is_long) *to++ = static_cast<uint8_t>(e.size >> 8);
        if (variable) *to++ = static_cast<uint8_t>(e.size & 0xFF);
        if (e.size > 0) std::memcpy(to, contents + e.start, static_cast<std::size_t>(e.size));
        to += e.size;
    }
    if (total < block_size) {
        std::memset(to, 0, static_cast<std::size_t>(block_size - total));
        *to = kPadding;
    }
    return BM_OK;
}

int32_t bm_block_decode(int32_t direction, const uint8_t* block, int32_t block_size,
                        bm_element* elements, int32_t capacity, int32_t* count) noexcept {
    if (!block || !elements || !count) return BM_ERR_NULL;
    if (!known_direction(direction) || capacity < 0 || block_size > BM_MAX_BLOCK) {
        return BM_ERR_CONFIG;
    }
    if (block_size < 1) return BM_ERR_MESSAGE;
    Order order(direction);
    int32_t at = 0, found = 0;
    while (at < block_size) {
        const uint8_t first = block[at++];
        int32_t number = first & 0x3F;
        const bool is_long = first & 0x40;
        if (first & 0x80) return BM_ERR_MESSAGE;
        if (number == kPadding && !is_long) break;
        if (number == kExtended) {
            if (at >= block_size) return BM_ERR_MESSAGE;
            number = kFirstExtended + block[at++];
        }
        int32_t size = size_of(direction, number);
        if (size == kUnknown || (size >= 0 && is_long) || !order.next(number)) {
            return BM_ERR_MESSAGE;
        }
        if (size == kVariable) {
            if (block_size - at < (is_long ? 2 : 1)) return BM_ERR_MESSAGE;
            size = block[at++];
            if (is_long) size = size << 8 | block[at++];
        }
        if (size > block_size - at) return BM_ERR_MESSAGE;
        if (found == capacity) return BM_ERR_SIZE;
        elements[found++] = {number, at, size};
        at += size;
    }
    *count = found;
    return BM_OK;
}

}  // extern "C"
