// Author: Rajib Dash
//
// DCI formats 1_1 and 0_1 with parity bits for one device (TS 38.212, 7.3.1 and 7.3.2).
#include "beam_messages.h"
#include "messages/bit_fields.hpp"

namespace {

constexpr int32_t kParityBits = 24;
constexpr int32_t kHighestRnti = 0xFFF2;  // for one device (TS 38.321, Table 7.1-1)
constexpr int32_t kMaxBlocks = 275;

struct Layout {
    int32_t width[BM_DCI_MAX_FIELDS];
    int32_t fields;
    int32_t total;  // with padding
    int32_t used;
};

constexpr int32_t allocations(int32_t blocks) { return blocks * (blocks + 1) / 2; }

bool within(int32_t value, int32_t low, int32_t high) { return low <= value && value <= high; }

bool valid(const bm_dci_settings& s) {
    return within(s.resource_blocks, 1, kMaxBlocks) && within(s.bandwidth_part_bits, 0, 2) &&
           within(s.downlink_time_entries, 1, 16) && within(s.uplink_time_entries, 1, 16) &&
           within(s.harq_timing_entries, 1, 8) && within(s.dynamic_harq_codebook, 0, 1) &&
           within(s.tci_in_dci, 0, 1) && within(s.downlink_antenna_port_bits, 4, 6) &&
           within(s.uplink_antenna_port_bits, 2, 5) && within(s.srs_resource_bits, 0, 4) &&
           within(s.precoding_bits, 0, 6) && within(s.csi_request_bits, 0, 6) &&
           (s.beta_offset_bits == 0 || s.beta_offset_bits == 2);
}

// Width of each field, and the padding of step 2 in TS 38.212, 7.3.1.0
Layout layout_of(const bm_dci_settings& s, int32_t format) {
    using messages::choice_bits;
    const bool downlink = format == BM_DCI_1_1;
    const int32_t frequency = choice_bits(allocations(s.resource_blocks));
    Layout l = {};
    l.width[BM_IDENTIFIER] = 1;
    l.width[BM_BANDWIDTH_PART] = s.bandwidth_part_bits;
    l.width[BM_FREQUENCY] = frequency;
    l.width[BM_TIME] = choice_bits(downlink ? s.downlink_time_entries : s.uplink_time_entries);
    l.width[BM_MCS] = 5;
    l.width[BM_NDI] = 1;
    l.width[BM_RV] = 2;
    l.width[BM_HARQ_PROCESS] = 4;
    l.width[BM_DAI] = s.dynamic_harq_codebook ? 2 : downlink ? 0 : 1;
    l.width[BM_TPC] = 2;
    if (downlink) {
        l.width[BM_DL_PUCCH_RESOURCE] = 3;
        l.width[BM_DL_HARQ_TIMING] = choice_bits(s.harq_timing_entries);
        l.width[BM_DL_ANTENNA_PORTS] = s.downlink_antenna_port_bits;
        l.width[BM_DL_TCI] = s.tci_in_dci ? 3 : 0;
        l.width[BM_DL_SRS_REQUEST] = 2;
        l.width[BM_DL_DMRS_INIT] = 1;
        l.fields = BM_DL_FIELDS;
    } else {
        l.width[BM_UL_SRS_RESOURCE] = s.srs_resource_bits;
        l.width[BM_UL_PRECODING] = s.precoding_bits;
        l.width[BM_UL_ANTENNA_PORTS] = s.uplink_antenna_port_bits;
        l.width[BM_UL_SRS_REQUEST] = 2;
        l.width[BM_UL_CSI_REQUEST] = s.csi_request_bits;
        l.width[BM_UL_BETA_OFFSET] = s.beta_offset_bits;
        l.width[BM_UL_DMRS_INIT] = 1;
        l.width[BM_UL_SCH] = 1;
        l.fields = BM_UL_FIELDS;
    }
    for (int32_t i = 0; i < l.fields; ++i) l.used += l.width[i];
    const int32_t fallback = 28 + frequency;  // format 1_0
    l.total = l.used + (l.used == fallback ? 1 : 0);
    return l;
}

// Rules that the width of a field does not show
bool valid_fields(const bm_dci_settings& s, int32_t format, const Layout& l, const int32_t* v) {
    for (int32_t i = 0; i < l.fields; ++i) {
        if (v[i] < 0 || v[i] >= 1 << l.width[i]) return false;
    }
    const bool downlink = format == BM_DCI_1_1;
    if (v[BM_IDENTIFIER] != (downlink ? 1 : 0)) return false;
    // All ones: a format 1_1 that changes the beam without data (TS 38.214, 5.1.5)
    const bool all_ones = v[BM_FREQUENCY] == (1 << l.width[BM_FREQUENCY]) - 1;
    if (v[BM_FREQUENCY] >= allocations(s.resource_blocks) && !(downlink && all_ones)) return false;
    return downlink || v[BM_UL_SCH] != 0 || v[BM_UL_CSI_REQUEST] != 0;
}

uint32_t parity_for(int32_t rnti, const uint8_t* data, int32_t bits) {
    messages::Parity parity(messages::kPolynomials[BM_CRC24C].terms, kParityBits);
    for (int32_t i = 0; i < kParityBits; ++i) parity.add(1U);
    parity.add(data, bits);
    return parity.value() ^ static_cast<uint32_t>(rnti);
}

int32_t check_settings(const bm_dci_settings& s, int32_t format, int32_t rnti) {
    const bool known = format == BM_DCI_1_1 || format == BM_DCI_0_1;
    return known && valid(s) && within(rnti, 1, kHighestRnti) ? BM_OK : BM_ERR_CONFIG;
}

}  // namespace

extern "C" {

int32_t bm_dci_size(const bm_dci_settings* settings, int32_t format, int32_t* bits) noexcept {
    if (!settings || !bits) return BM_ERR_NULL;
    if (check_settings(*settings, format, 1) != BM_OK) return BM_ERR_CONFIG;
    *bits = layout_of(*settings, format).total;
    return BM_OK;
}

int32_t bm_dci_encode(const bm_dci_settings* settings, int32_t format, int32_t rnti,
                      const int32_t* values, uint8_t* data, int32_t capacity,
                      int32_t* bits) noexcept {
    if (!settings || !values || !data || !bits) return BM_ERR_NULL;
    if (check_settings(*settings, format, rnti) != BM_OK) return BM_ERR_CONFIG;
    const Layout l = layout_of(*settings, format);
    if (!valid_fields(*settings, format, l, values)) return BM_ERR_VALUE;
    if (capacity < messages::bytes_for(l.total + kParityBits)) return BM_ERR_SIZE;

    messages::Writer writer(data);
    for (int32_t i = 0; i < l.fields; ++i) {
        writer.write(static_cast<uint32_t>(values[i]), l.width[i]);
    }
    writer.write(0, l.total - l.used);
    writer.write(parity_for(rnti, data, l.total), kParityBits);
    *bits = writer.bits();
    return BM_OK;
}

int32_t bm_dci_decode(const bm_dci_settings* settings, int32_t format, int32_t rnti,
                      const uint8_t* data, int32_t bits, int32_t* values) noexcept {
    if (!settings || !data || !values) return BM_ERR_NULL;
    if (check_settings(*settings, format, rnti) != BM_OK) return BM_ERR_CONFIG;
    const Layout l = layout_of(*settings, format);
    if (bits != l.total + kParityBits || !messages::clean_end(data, bits)) return BM_ERR_MESSAGE;

    int32_t found[BM_DCI_MAX_FIELDS] = {};
    messages::Reader reader(data);
    for (int32_t i = 0; i < l.fields; ++i) found[i] = reader.read(l.width[i]);
    const int32_t padding = reader.read(l.total - l.used);
    if (static_cast<uint32_t>(reader.read(kParityBits)) != parity_for(rnti, data, l.total)) {
        return BM_ERR_PARITY;
    }
    if (padding != 0 || !valid_fields(*settings, format, l, found)) return BM_ERR_MESSAGE;
    for (int32_t i = 0; i < BM_DCI_MAX_FIELDS; ++i) values[i] = found[i];
    return BM_OK;
}

int32_t bm_allocation_value(int32_t blocks, int32_t start, int32_t length,
                            int32_t* value) noexcept {
    if (!value) return BM_ERR_NULL;
    if (!within(blocks, 1, kMaxBlocks)) return BM_ERR_CONFIG;
    if (!within(length, 1, blocks) || !within(start, 0, blocks - length)) return BM_ERR_VALUE;
    *value = length - 1 <= blocks / 2
                 ? blocks * (length - 1) + start
                 : blocks * (blocks - length + 1) + blocks - 1 - start;
    return BM_OK;
}

int32_t bm_allocation(int32_t blocks, int32_t value, int32_t* start, int32_t* length) noexcept {
    if (!start || !length) return BM_ERR_NULL;
    if (!within(blocks, 1, kMaxBlocks)) return BM_ERR_CONFIG;
    if (!within(value, 0, allocations(blocks) - 1)) return BM_ERR_VALUE;
    int32_t l = value / blocks + 1;
    int32_t s = value % blocks;
    if (s + l > blocks) {  // the second form was used
        l = blocks - l + 2;
        s = blocks - 1 - s;
    }
    *start = s;
    *length = l;
    return BM_OK;
}

}  // extern "C"
