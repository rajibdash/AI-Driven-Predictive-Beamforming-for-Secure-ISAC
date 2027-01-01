// Author: Rajib Dash
//
// Parity bits and beam report of the device (TS 38.212, 5.1 and 6.3.1).
#include "beam_messages.h"
#include "messages/bit_fields.hpp"

namespace {

using messages::bytes_for;

constexpr int32_t kValueBits = 7;
constexpr int32_t kDifferenceBits = 4;

bool valid_report(const bm_report& r, int32_t set_size) {
    if (r.beams < 1 || r.beams > BM_MAX_BEAMS || r.beams > set_size) return false;
    if (r.strongest < 0 || r.strongest >= 1 << kValueBits) return false;
    for (int32_t i = 0; i < r.beams; ++i) {
        if (r.resources[i] < 0 || r.resources[i] >= set_size) return false;
        for (int32_t k = 0; k < i; ++k) {
            if (r.resources[k] == r.resources[i]) return false;
        }
    }
    for (int32_t i = 0; i + 1 < r.beams; ++i) {
        if (r.differences[i] < 0 || r.differences[i] >= 1 << kDifferenceBits) return false;
    }
    return true;
}

int32_t report_bits(int32_t beams, int32_t set_size) {
    return beams * messages::choice_bits(set_size) + kValueBits + (beams - 1) * kDifferenceBits;
}

// Parity bits for a number of bits without them, or -1 for none (TS 38.212, 6.3.1.2)
int32_t parity_kind(int32_t bits) {
    return bits >= 20 ? BM_CRC11 : bits >= 12 ? BM_CRC6 : -1;
}

int32_t with_parity(int32_t bits) {
    const int32_t kind = parity_kind(bits);
    return kind < 0 ? bits : bits + messages::kPolynomials[kind].length;
}

}  // namespace

extern "C" {

int32_t bm_interface_version(void) noexcept { return BM_INTERFACE_VERSION; }

int32_t bm_crc(int32_t kind, const uint8_t* data, int32_t bits, uint32_t* parity) noexcept {
    if (!data || !parity) return BM_ERR_NULL;
    if (kind < BM_CRC24A || kind > BM_CRC6) return BM_ERR_CONFIG;
    if (bits < 0 || bits > 8 * BM_MAX_BLOCK) return BM_ERR_SIZE;
    *parity = messages::parity_of(kind, data, bits);
    return BM_OK;
}

int32_t bm_report_encode(const bm_report* reports, int32_t count, int32_t set_size,
                         uint8_t* data, int32_t capacity, int32_t* bits) noexcept {
    if (!reports || !data || !bits) return BM_ERR_NULL;
    if (set_size < 1 || set_size > BM_MAX_RESOURCES || count < 1 || count > BM_MAX_REPORTS) {
        return BM_ERR_CONFIG;
    }
    int32_t plain = 0;
    for (int32_t i = 0; i < count; ++i) {
        if (!valid_report(reports[i], set_size)) return BM_ERR_VALUE;
        plain += report_bits(reports[i].beams, set_size);
    }
    const int32_t total = with_parity(plain);
    if (capacity < bytes_for(total)) return BM_ERR_SIZE;

    messages::Writer writer(data);
    const int32_t width = messages::choice_bits(set_size);
    for (int32_t i = 0; i < count; ++i) {
        const bm_report& r = reports[i];
        for (int32_t k = 0; k < r.beams; ++k) {
            writer.write(static_cast<uint32_t>(r.resources[k]), width);
        }
        writer.write(static_cast<uint32_t>(r.strongest), kValueBits);
        for (int32_t k = 0; k + 1 < r.beams; ++k) {
            writer.write(static_cast<uint32_t>(r.differences[k]), kDifferenceBits);
        }
    }
    const int32_t kind = parity_kind(plain);
    if (kind >= 0) writer.write(messages::parity_of(kind, data, plain), total - plain);
    *bits = total;
    return BM_OK;
}

int32_t bm_report_decode(const uint8_t* data, int32_t bits, int32_t set_size, bm_report* reports,
                         int32_t count) noexcept {
    if (!data || !reports) return BM_ERR_NULL;
    if (set_size < 1 || set_size > BM_MAX_RESOURCES || count < 1 || count > BM_MAX_REPORTS) {
        return BM_ERR_CONFIG;
    }
    int32_t plain = 0;
    for (int32_t i = 0; i < count; ++i) {
        if (reports[i].beams < 1 || reports[i].beams > BM_MAX_BEAMS ||
            reports[i].beams > set_size) {
            return BM_ERR_CONFIG;
        }
        plain += report_bits(reports[i].beams, set_size);
    }
    if (bits != with_parity(plain) || !messages::clean_end(data, bits)) return BM_ERR_MESSAGE;

    bm_report found[BM_MAX_REPORTS] = {};
    messages::Reader reader(data);
    const int32_t width = messages::choice_bits(set_size);
    for (int32_t i = 0; i < count; ++i) {
        bm_report& r = found[i];
        r.beams = reports[i].beams;
        for (int32_t k = 0; k < r.beams; ++k) r.resources[k] = reader.read(width);
        r.strongest = reader.read(kValueBits);
        for (int32_t k = 0; k + 1 < r.beams; ++k) r.differences[k] = reader.read(kDifferenceBits);
    }
    const int32_t kind = parity_kind(plain);
    if (kind >= 0 && static_cast<uint32_t>(reader.read(bits - plain)) !=
                         messages::parity_of(kind, data, plain)) {
        return BM_ERR_PARITY;
    }
    for (int32_t i = 0; i < count; ++i) {
        if (!valid_report(found[i], set_size)) return BM_ERR_MESSAGE;
    }
    for (int32_t i = 0; i < count; ++i) reports[i] = found[i];
    return BM_OK;
}

}  // extern "C"
