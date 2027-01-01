// Author: Rajib Dash
//
// Ciphering state and limits in the decision path of the DU, as in signalling/units/network.py.
// A message from outside can make the policy more careful, but never less.
#include <cstdint>

#include "beam_messages.h"

extern "C" {

int32_t bm_ciphering_update(bm_ciphering* state, uint32_t sequence,
                            const bm_bearer_state* bearers, int32_t count,
                            int32_t* used) noexcept {
    if (state == nullptr || used == nullptr || (bearers == nullptr && count > 0)) {
        return BM_ERR_NULL;
    }
    if (count < 0 || count > BM_MAX_BEARERS) return BM_ERR_VALUE;
    for (int32_t i = 0; i < count; ++i) {
        const bm_bearer_state& b = bearers[i];
        if (b.bearer < 1 || b.bearer > BM_MAX_BEARERS || (b.ciphered != 0 && b.ciphered != 1)) {
            return BM_ERR_VALUE;
        }
    }
    *used = 0;
    // The numbers start again after the largest one, so their distance decides what is newer
    const uint32_t distance = sequence - state->sequence;
    if (state->received != 0 && (distance == 0 || distance >= 0x80000000U)) return BM_OK;
    state->received = 1;
    state->sequence = sequence;
    state->ciphered = 0;
    uint32_t seen = 0, ciphered = 0;
    for (int32_t i = 0; i < count; ++i) {
        const uint32_t bit = uint32_t{1} << (bearers[i].bearer - 1);
        if ((seen & bit) != 0) return BM_ERR_VALUE;  // neither entry can be trusted: all off
        seen |= bit;
        if (bearers[i].ciphered == 1) ciphered |= bit;
    }
    state->ciphered = ciphered;
    *used = 1;
    return BM_OK;
}

int32_t bm_ciphering_clear(bm_ciphering* state) noexcept {
    if (state == nullptr) return BM_ERR_NULL;
    state->ciphered = 0;  // the sequence number stays, so that an old message stays old
    return BM_OK;
}

int32_t bm_ciphering_active(const bm_ciphering* state, uint32_t bearers) noexcept {
    if (state == nullptr || state->received == 0 || bearers == 0) return 0;
    return (state->ciphered & bearers) == bearers ? 1 : 0;
}

int32_t bm_limits_apply(const bm_limits* configured, const bm_limits* received,
                        uint32_t first_slot, uint32_t end_slot, uint32_t slot,
                        bm_limits* used) noexcept {
    if (configured == nullptr || received == nullptr || used == nullptr) return BM_ERR_NULL;
    *used = *configured;  // also after an error
    if (first_slot >= end_slot) return BM_ERR_VALUE;
    // Written so that NaN is refused
    if (!(received->max_outage >= 0 && received->max_outage <= configured->max_outage &&
          received->min_rate >= configured->min_rate)) return BM_ERR_VALUE;
    if (slot >= first_slot && slot < end_slot) *used = *received;
    return BM_OK;
}

}  // extern "C"
