// Author: Rajib Dash
//
// Messages inside the base station, a format of this study (signalling/units/internal.py), and the
// rules of slot commands, beam control, and echo samples (signalling/units/slot_command.py).
//
// One walk over the field table writes and one reads any message, so a new message needs no new
// code here. The table has lists of one level only, so the depth of the calls is fixed.
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>

#include "beam_messages.h"
#include "messages/bit_fields.hpp"
#include "contract.hpp"

namespace {

enum Kind : int32_t {
    kU8 = 0, kU16 = 1, kU32 = 2, kI8 = 3, kI16 = 4, kI32 = 5, kF32 = 6, kF64 = 7, kAny32 = 8,
    kList = 9, kBytes = 10, kBits = 11
};

struct Field {
    int32_t kind;
    int32_t count;  // values of a fixed array
    int32_t parts;  // fields of an entry of a list. They follow this field
    double low;     // limits of a value, or of the number of entries, octets, or bits
    double high;
};
#include "internal_schema.inc"

constexpr int32_t kTypes = static_cast<int32_t>(sizeof kStarts / sizeof kStarts[0]) - 1;
static_assert(kTypes == BM_INTERNAL_TYPES, "the table does not fit the header");

constexpr uint32_t kMagic = 0x5349, kVersion = 1;
constexpr int32_t kHeader = 16, kTrailer = 4, kMaxContent = 1 << 20;
constexpr int32_t kSymbols = 14, kMaxBlocks = 275, kWords = (kMaxBlocks + 63) / 64;

constexpr std::array<uint32_t, 256> crc_table() {
    std::array<uint32_t, 256> table{};
    for (uint32_t i = 0; i < 256; ++i) {
        uint32_t rest = i;
        for (int k = 0; k < 8; ++k) rest = (rest >> 1) ^ ((rest & 1U) != 0 ? 0xEDB88320U : 0U);
        table[i] = rest;
    }
    return table;
}
constexpr std::array<uint32_t, 256> kCrc = crc_table();

// CRC-32 of IEEE 802.3, as in zlib
uint32_t crc32(const uint8_t* data, int32_t size) {
    uint32_t rest = 0xFFFFFFFFU;
    for (int32_t i = 0; i < size; ++i) rest = kCrc[(rest ^ data[i]) & 0xFFU] ^ (rest >> 8);
    return ~rest;
}

void put(uint8_t* data, uint64_t value, int32_t octets) {
    for (int32_t i = octets - 1; i >= 0; --i, value >>= 8) data[i] = static_cast<uint8_t>(value);
}

uint64_t get(const uint8_t* data, int32_t octets) {
    uint64_t value = 0;
    for (int32_t i = 0; i < octets; ++i) value = value << 8 | data[i];
    return value;
}

int32_t octets_of(int32_t kind) {
    switch (kind) {
        case kU8: case kI8: return 1;
        case kU16: case kI16: return 2;
        case kF64: return 8;
        default: return 4;
    }
}

bool in_range(const Field& f, double v) {
    if (f.kind == kAny32 && !std::isfinite(v)) return true;
    return v >= f.low && v <= f.high;  // false for NaN
}

// The value is in its range, so that no conversion can overflow
void put_number(uint8_t* data, int32_t kind, double v) {
    BM_EXPECT(kind >= kU8 && kind <= kAny32);
    if (kind == kF64) {
        uint64_t pattern;
        std::memcpy(&pattern, &v, sizeof pattern);
        put(data, pattern, 8);
    } else if (kind == kF32 || kind == kAny32) {
        // One pattern for every NaN, so that equal content gives equal octets
        const float f = std::isnan(v) ? std::numeric_limits<float>::quiet_NaN()
                                      : static_cast<float>(v);
        uint32_t pattern;
        std::memcpy(&pattern, &f, sizeof pattern);
        put(data, pattern, 4);
    } else {
        put(data, static_cast<uint64_t>(static_cast<int64_t>(v)), octets_of(kind));
    }
}

double get_number(const uint8_t* data, int32_t kind) {
    const int32_t octets = octets_of(kind);
    const uint64_t pattern = get(data, octets);
    if (kind == kF64) {
        double v;
        std::memcpy(&v, &pattern, sizeof v);
        return v;
    }
    if (kind == kF32 || kind == kAny32) {
        const auto half = static_cast<uint32_t>(pattern);
        float v;
        std::memcpy(&v, &half, sizeof v);
        return std::isnan(v) ? std::numeric_limits<double>::quiet_NaN() : static_cast<double>(v);
    }
    auto v = static_cast<int64_t>(pattern);
    if (kind >= kI8 && (pattern >> (8 * octets - 1)) != 0) v -= int64_t{1} << (8 * octets);
    return static_cast<double>(v);
}

// Writes the content of a message from a row of numbers
struct Encoder {
    const double* row;
    int32_t count;
    const uint8_t* octets;
    int32_t octets_size;
    uint8_t* data;
    int32_t capacity;
    int32_t used = 0;  // numbers of the row
    int32_t at = 0;    // octets written

    // Next number of the row as a whole number from low to high
    bool whole(double low, double high, int32_t* value) {
        if (used >= count) return false;
        const double v = row[used++];
        if (!(v >= low && v <= high) || v != std::floor(v)) return false;
        *value = static_cast<int32_t>(v);
        return true;
    }

    int32_t fields(int32_t first, int32_t last) {
        for (int32_t i = first; i < last; i += 1 + kFields[i].parts) {
            const Field& f = kFields[i];
            int32_t status = BM_OK;
            if (f.kind == kList) {
                int32_t entries = 0;
                if (!whole(f.low, f.high, &entries)) return BM_ERR_VALUE;
                if (capacity - at < 2) return BM_ERR_SIZE;
                put(data + at, static_cast<uint64_t>(entries), 2);
                at += 2;
                for (int32_t k = 0; k < entries && status == BM_OK; ++k) {
                    status = fields(i + 1, i + 1 + f.parts);
                }
            } else if (f.kind == kBytes || f.kind == kBits) {
                status = block(f);
            } else {
                status = numbers(f);
            }
            if (status != BM_OK) return status;
        }
        return BM_OK;
    }

    int32_t block(const Field& f) {
        int32_t start = 0, length = 0;
        if (!whole(0, octets_size, &start) || !whole(f.low, f.high, &length)) return BM_ERR_VALUE;
        const int32_t size = f.kind == kBits ? messages::bytes_for(length) : length;
        if (size > octets_size - start) return BM_ERR_VALUE;
        if (f.kind == kBits && !messages::clean_end(octets + start, length)) return BM_ERR_VALUE;
        if (capacity - at < 4 || capacity - at - 4 < size) return BM_ERR_SIZE;
        put(data + at, static_cast<uint64_t>(length), 4);
        if (size > 0) std::memcpy(data + at + 4, octets + start, static_cast<size_t>(size));
        at += 4 + size;
        return BM_OK;
    }

    int32_t numbers(const Field& f) {
        const int32_t octets_each = octets_of(f.kind);
        for (int32_t k = 0; k < f.count; ++k) {
            if (used >= count) return BM_ERR_VALUE;
            const double v = row[used++];
            if (!in_range(f, v) || (f.kind < kF32 && v != std::floor(v))) return BM_ERR_VALUE;
            if (capacity - at < octets_each) return BM_ERR_SIZE;
            put_number(data + at, f.kind, v);
            at += octets_each;
        }
        return BM_OK;
    }
};

// Reads the content of a message into a row of numbers
struct Decoder {
    const uint8_t* data;
    int32_t end;
    double* row;
    int32_t capacity;
    int32_t at;
    int32_t used = 0;

    bool add(double v) {
        if (used >= capacity) return false;
        row[used++] = v;
        return true;
    }

    int32_t fields(int32_t first, int32_t last) {
        for (int32_t i = first; i < last; i += 1 + kFields[i].parts) {
            const Field& f = kFields[i];
            int32_t status = BM_OK;
            if (f.kind == kList) {
                if (end - at < 2) return BM_ERR_MESSAGE;
                const auto entries = static_cast<int32_t>(get(data + at, 2));
                at += 2;
                if (entries < f.low || entries > f.high) return BM_ERR_MESSAGE;
                if (!add(entries)) return BM_ERR_SIZE;
                for (int32_t k = 0; k < entries && status == BM_OK; ++k) {
                    status = fields(i + 1, i + 1 + f.parts);
                }
            } else if (f.kind == kBytes || f.kind == kBits) {
                status = block(f);
            } else {
                status = numbers(f);
            }
            if (status != BM_OK) return status;
        }
        return BM_OK;
    }

    int32_t block(const Field& f) {
        if (end - at < 4) return BM_ERR_MESSAGE;
        const auto length = static_cast<double>(get(data + at, 4));
        at += 4;
        if (length < f.low || length > f.high) return BM_ERR_MESSAGE;
        const auto number = static_cast<int32_t>(length);
        const int32_t size = f.kind == kBits ? messages::bytes_for(number) : number;
        if (end - at < size) return BM_ERR_MESSAGE;
        if (f.kind == kBits && !messages::clean_end(data + at, number)) return BM_ERR_MESSAGE;
        if (!add(at) || !add(length)) return BM_ERR_SIZE;
        at += size;
        return BM_OK;
    }

    int32_t numbers(const Field& f) {
        const int32_t octets_each = octets_of(f.kind);
        if (end - at < f.count * octets_each) return BM_ERR_MESSAGE;
        for (int32_t k = 0; k < f.count; ++k, at += octets_each) {
            const double v = get_number(data + at, f.kind);
            if (!in_range(f, v)) return BM_ERR_MESSAGE;
            if (!add(v)) return BM_ERR_SIZE;
        }
        return BM_OK;
    }
};

bool between(int32_t v, int32_t low, int32_t high) { return v >= low && v <= high; }

bool downlink(int32_t channel) { return channel <= BM_CHANNEL_SENSING; }

// Ranges of the message. The position can still be outside of the slot or the carrier
bool valid(const bm_slot_entry& e) {
    return between(e.channel, 0, BM_CHANNEL_PRACH) && between(e.wide, 0, 1) &&
           between(e.beam, 0, 63) && between(e.first_symbol, 0, 13) &&
           between(e.symbols, 1, kSymbols) && between(e.first_block, 0, kMaxBlocks - 1) &&
           between(e.blocks, 1, kMaxBlocks) && between(e.payload, 0, BM_NO_PAYLOAD);
}

// Bits of a word of 64 resource blocks that an allocation uses
uint64_t blocks_in(int32_t word, int32_t low, int32_t high) {
    const int32_t from = low > 64 * word ? low - 64 * word : 0;
    const int32_t to = high < 64 * (word + 1) ? high - 64 * word : 64;
    if (from >= to) return 0;
    const uint64_t upper = to == 64 ? ~uint64_t{0} : (uint64_t{1} << to) - 1;
    return upper & ~((uint64_t{1} << from) - 1);
}

}  // namespace

extern "C" {

int32_t bm_internal_encode(int32_t type, uint32_t sequence, uint32_t slot, const double* row,
                           int32_t count, const uint8_t* octets, int32_t octets_size,
                           uint8_t* data, int32_t capacity, int32_t* size) noexcept {
    if (row == nullptr || data == nullptr || size == nullptr ||
        (octets == nullptr && octets_size > 0)) return BM_ERR_NULL;
    if (type < 1 || type > kTypes) return BM_ERR_CONFIG;
    if (count < 0 || octets_size < 0) return BM_ERR_VALUE;
    if (capacity < kHeader + kTrailer) return BM_ERR_SIZE;
    Encoder out{row, count, octets, octets_size, data + kHeader, capacity - kHeader - kTrailer};
    const int32_t status = out.fields(kStarts[type - 1], kStarts[type]);
    if (status != BM_OK) return status;
    if (out.used != count) return BM_ERR_VALUE;
    if (out.at > kMaxContent) return BM_ERR_SIZE;
    put(data, kMagic, 2);
    put(data + 2, kVersion, 1);
    put(data + 3, static_cast<uint64_t>(type), 1);
    put(data + 4, sequence, 4);
    put(data + 8, slot, 4);
    put(data + 12, static_cast<uint64_t>(out.at), 4);
    const int32_t end = kHeader + out.at;
    put(data + end, crc32(data, end), 4);
    *size = end + kTrailer;
    return BM_OK;
}

int32_t bm_internal_decode(const uint8_t* data, int32_t size, bm_internal_header* header,
                           double* row, int32_t capacity, int32_t* count) noexcept {
    if (data == nullptr || header == nullptr || row == nullptr || count == nullptr) {
        return BM_ERR_NULL;
    }
    if (size < kHeader + kTrailer || size > kHeader + kMaxContent + kTrailer) {
        return BM_ERR_MESSAGE;
    }
    const auto type = static_cast<int32_t>(data[3]);
    if (get(data, 2) != kMagic || data[2] != kVersion || type < 1 || type > kTypes ||
        get(data + 12, 4) != static_cast<uint64_t>(size - kHeader - kTrailer)) {
        return BM_ERR_MESSAGE;
    }
    const int32_t end = size - kTrailer;
    if (crc32(data, end) != get(data + end, 4)) return BM_ERR_PARITY;
    Decoder in{data, end, row, capacity, kHeader};
    const int32_t status = in.fields(kStarts[type - 1], kStarts[type]);
    if (status != BM_OK) return status;
    if (in.at != end) return BM_ERR_MESSAGE;
    *header = {type, static_cast<uint32_t>(get(data + 4, 4)),
               static_cast<uint32_t>(get(data + 8, 4))};
    *count = in.used;
    return BM_OK;
}

int32_t bm_slot_check(const bm_slot_rules* rules, uint32_t slot, const bm_slot_entry* entries,
                      int32_t count, int32_t payloads, int32_t* result) noexcept {
    if (rules == nullptr || result == nullptr || (entries == nullptr && count > 0)) {
        return BM_ERR_NULL;
    }
    if (!between(rules->resource_blocks, 1, kMaxBlocks) ||
        !between(rules->pattern_slots, 1, BM_MAX_PATTERN) ||
        !between(rules->special_downlink, 0, kSymbols) ||
        !between(rules->special_uplink, 0, kSymbols - rules->special_downlink)) {
        return BM_ERR_CONFIG;
    }
    for (int32_t i = 0; i < rules->pattern_slots; ++i) {
        if (!between(rules->pattern[i], BM_SLOT_DOWNLINK, BM_SLOT_UPLINK)) return BM_ERR_CONFIG;
    }
    if (!between(count, 0, BM_MAX_ALLOCATIONS) || !between(payloads, 0, BM_MAX_ALLOCATIONS)) {
        return BM_ERR_VALUE;
    }
    for (int32_t i = 0; i < count; ++i) {
        if (!valid(entries[i])) return BM_ERR_VALUE;
    }
    const int32_t kind = rules->pattern[slot % static_cast<uint32_t>(rules->pattern_slots)];
    // Symbols before down_end are downlink, and those from up_start on are uplink
    const int32_t down_end = kind == BM_SLOT_DOWNLINK  ? kSymbols
                             : kind == BM_SLOT_SPECIAL ? rules->special_downlink : 0;
    const int32_t up_start = kind == BM_SLOT_DOWNLINK  ? kSymbols
                             : kind == BM_SLOT_SPECIAL ? kSymbols - rules->special_uplink : 0;
    int32_t beams[kSymbols];
    uint64_t used[kSymbols][kWords] = {};
    for (int32_t& b : beams) b = -1;
    uint64_t sent = 0;  // payloads that an allocation uses
    for (int32_t i = 0; i < count; ++i) {
        const bm_slot_entry& e = entries[i];
        const int32_t last = e.first_symbol + e.symbols, high = e.first_block + e.blocks;
        if (last > kSymbols || high > rules->resource_blocks || (e.wide == 1 && e.beam > 7)) {
            *result = BM_SLOT_OUTSIDE;
            return BM_OK;
        }
        if (downlink(e.channel) ? last > down_end : e.first_symbol < up_start) {
            *result = BM_SLOT_DIRECTION;
            return BM_OK;
        }
        const int32_t beam = e.beam + 64 * e.wide;
        for (int32_t s = e.first_symbol; s < last; ++s) {
            if (beams[s] != -1 && beams[s] != beam) {
                *result = BM_SLOT_BEAMS;
                return BM_OK;
            }
            beams[s] = beam;
        }
        for (int32_t s = e.first_symbol; s < last; ++s) {
            for (int32_t w = 0; w < kWords; ++w) {
                const uint64_t wanted = blocks_in(w, e.first_block, high);
                if ((used[s][w] & wanted) != 0) {
                    *result = BM_SLOT_OVERLAP;
                    return BM_OK;
                }
                used[s][w] |= wanted;
            }
        }
        const bool data = e.channel == BM_CHANNEL_PDCCH || e.channel == BM_CHANNEL_PDSCH;
        const bool has = e.payload != BM_NO_PAYLOAD;
        if (data != has || (has && e.payload >= payloads)) {
            *result = BM_SLOT_PAYLOAD;
            return BM_OK;
        }
        if (has) sent |= uint64_t{1} << e.payload;
    }
    const uint64_t all = payloads == 64 ? ~uint64_t{0} : (uint64_t{1} << payloads) - 1;
    *result = sent == all ? BM_SLOT_OK : BM_SLOT_PAYLOAD;
    return BM_OK;
}

int32_t bm_beam_control(const bm_slot_entry* entries, int32_t count, bm_beam_section* sections,
                        int32_t capacity, int32_t* number) noexcept {
    if ((entries == nullptr && count > 0) || sections == nullptr || number == nullptr) {
        return BM_ERR_NULL;
    }
    if (!between(count, 0, BM_MAX_ALLOCATIONS)) return BM_ERR_VALUE;
    if (capacity < kSymbols) return BM_ERR_SIZE;
    const bm_slot_entry* beams[kSymbols] = {};
    for (int32_t i = 0; i < count; ++i) {
        const bm_slot_entry& e = entries[i];
        if (!valid(e) || e.first_symbol + e.symbols > kSymbols) return BM_ERR_VALUE;
        for (int32_t s = 0; s < e.symbols; ++s) beams[e.first_symbol + s] = &e;
    }
    int32_t found = 0;
    for (int32_t s = 0; s < kSymbols; ++s) {
        if (beams[s] == nullptr) continue;
        const int32_t uplink = downlink(beams[s]->channel) ? 0 : 1;
        if (s > 0 && beams[s - 1] != nullptr) {
            bm_beam_section& last = sections[found - 1];
            if (last.uplink == uplink && last.wide == beams[s]->wide &&
                last.beam == beams[s]->beam) {
                ++last.symbols;
                continue;
            }
        }
        sections[found++] = {s, 1, uplink, beams[s]->wide, beams[s]->beam};
    }
    *number = found;
    return BM_OK;
}

int32_t bm_echo_pack(const float* parts, int32_t count, uint8_t* data, int32_t capacity,
                     int32_t* exponent) noexcept {
    if (parts == nullptr || data == nullptr || exponent == nullptr) return BM_ERR_NULL;
    if (!between(count, 2, BM_MAX_ECHO_PARTS) || count % 2 != 0) return BM_ERR_VALUE;
    if (capacity < 2 * count) return BM_ERR_SIZE;
    double largest = 0;
    for (int32_t i = 0; i < count; ++i) {
        if (!std::isfinite(parts[i])) return BM_ERR_VALUE;
        const double size = std::fabs(static_cast<double>(parts[i]));
        if (size > largest) largest = size;
    }
    int shift = 0;
    if (largest > 0) {
        std::frexp(largest, &shift);
        shift -= 15;
        if (std::nearbyint(std::ldexp(largest, -shift)) > 32767) ++shift;
    }
    if (shift < -126) shift = -126;
    if (shift > BM_MAX_EXPONENT) return BM_ERR_VALUE;
    const double scale = std::ldexp(1.0, -shift);  // a power of 2, so the product is exact
    for (int32_t i = 0; i < count; ++i) {
        const auto v = static_cast<int32_t>(std::nearbyint(scale * static_cast<double>(parts[i])));
        put(data + 2 * i, static_cast<uint64_t>(static_cast<int64_t>(v)), 2);
    }
    *exponent = shift;
    return BM_OK;
}

int32_t bm_echo_unpack(const uint8_t* data, int32_t size, int32_t exponent, float* parts,
                       int32_t capacity) noexcept {
    if (data == nullptr || parts == nullptr) return BM_ERR_NULL;
    if (!between(size, 4, 2 * BM_MAX_ECHO_PARTS) || size % 4 != 0 ||
        !between(exponent, -126, BM_MAX_EXPONENT)) return BM_ERR_MESSAGE;
    if (capacity < size / 2) return BM_ERR_SIZE;
    const double scale = std::ldexp(1.0, exponent);
    for (int32_t i = 0; i < size / 2; ++i) {
        parts[i] = static_cast<float>(scale * get_number(data + 2 * i, kI16));
    }
    return BM_OK;
}

}  // extern "C"
