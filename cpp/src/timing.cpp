// Author: Rajib Dash
//
// Slot of each event of a beam change, and the deadline of a decision. The rules are those of
// src/secure_isac/timing/slots.py and docs/signalling.md. Both must give equal results.
#include <cmath>
#include <initializer_list>

#include "beam_core.h"

namespace {

constexpr int kAnyKind = (1 << BC_DOWNLINK) | (1 << BC_SPECIAL) | (1 << BC_UPLINK);
constexpr double kSymbols = BC_SYMBOLS_PER_SLOT;

bool symbols_valid(int32_t symbols) { return symbols >= 0 && symbols <= BC_MAX_SYMBOLS; }

// Every comparison is false for NaN, so NaN is refused as well.
bool time_valid(double ms, double slot_ms) { return ms >= 0 && ms / slot_ms <= BC_MAX_SYMBOLS; }

int32_t check(const bc_timing* t) {
    if (t == nullptr) return BC_ERR_NULL;
    if (t->pattern_slots < 1 || t->pattern_slots > BC_MAX_PATTERN) return BC_ERR_CONFIG;
    for (int32_t i = 0; i < t->pattern_slots; ++i) {
        const char c = t->tdd_pattern[i];
        if (c != 'D' && c != 'S' && c != 'U') return BC_ERR_CONFIG;
    }
    for (int32_t symbols : {t->report_symbols, t->decoding_symbols, t->grant_symbols,
                            t->application_symbols, t->control_symbols, t->advance_slots,
                            t->conventional_use_slot, t->predicted_use_slot}) {
        if (!symbols_valid(symbols)) return BC_ERR_CONFIG;
    }
    if (!(t->slot_ms > 0) || !std::isfinite(t->slot_ms)) return BC_ERR_CONFIG;
    if (!time_valid(t->inactive_extra_ms, t->slot_ms)) return BC_ERR_CONFIG;
    return BC_OK;
}

int32_t check(const bc_timing* t, int64_t slot, const void* output) {
    if (output == nullptr) return BC_ERR_NULL;
    const int32_t status = check(t);
    if (status != BC_OK) return status;
    return slot < 0 || slot > BC_MAX_SLOT ? BC_ERR_SLOT : BC_OK;
}

int kind_of(const bc_timing& t, int64_t slot) {
    switch (t.tdd_pattern[slot % t.pattern_slots]) {
        case 'D': return BC_DOWNLINK;
        case 'S': return BC_SPECIAL;
        default: return BC_UPLINK;
    }
}

// First slot of one of the kinds that starts `symbols` after the start of slot `from`, or later.
// The whole slots are kept apart, so that large slot numbers lose no precision.
int32_t first_slot(const bc_timing& t, int64_t from, double symbols, int kinds, int64_t* slot) {
    // The margin absorbs rounding of times in ms, as in Python
    int64_t s = from + static_cast<int64_t>(std::ceil(symbols / kSymbols - 1e-9));
    for (int32_t i = 0; i < t.pattern_slots; ++i, ++s) {
        if (kinds & (1 << kind_of(t, s))) {
            *slot = s;
            return BC_OK;
        }
    }
    return BC_ERR_CONFIG;  // the pattern has no slot of this kind
}

}  // namespace

int32_t bc_interface_version(void) noexcept { return BC_INTERFACE_VERSION; }

int32_t bc_slot_kind(const bc_timing* t, int64_t slot, int32_t* kind) noexcept {
    const int32_t status = check(t, slot, kind);
    if (status == BC_OK) *kind = kind_of(*t, slot);
    return status;
}

int32_t bc_report_slot(const bc_timing* t, int64_t measured_slot, int64_t* slot) noexcept {
    const int32_t status = check(t, measured_slot, slot);
    if (status != BC_OK) return status;
    return first_slot(*t, measured_slot + 1, t->report_symbols, 1 << BC_UPLINK, slot);
}

int32_t bc_ack_slot(const bc_timing* t, int64_t data_slot, int64_t* slot) noexcept {
    const int32_t status = check(t, data_slot, slot);
    if (status != BC_OK) return status;
    if (kind_of(*t, data_slot) == BC_UPLINK) return BC_ERR_SLOT;  // carries no downlink data
    return first_slot(*t, data_slot + 1, t->decoding_symbols, 1 << BC_UPLINK, slot);
}

int32_t bc_uplink_data_slot(const bc_timing* t, int64_t grant_slot, int64_t* slot) noexcept {
    const int32_t status = check(t, grant_slot, slot);
    if (status != BC_OK) return status;
    if (kind_of(*t, grant_slot) == BC_UPLINK) return BC_ERR_SLOT;  // carries no DCI
    return first_slot(*t, grant_slot, t->control_symbols + t->grant_symbols, 1 << BC_UPLINK,
                      slot);
}

int32_t bc_use_slot(const bc_timing* t, int64_t ack_slot, int64_t* slot) noexcept {
    const int32_t status = check(t, ack_slot, slot);
    if (status != BC_OK) return status;
    return first_slot(*t, ack_slot + 1, t->application_symbols, kAnyKind, slot);
}

int32_t bc_derive_switch(const bc_timing* t, double decision_ms,
                         bc_switch_slots* slots) noexcept {
    int32_t status = check(t, 0, slots);
    if (status != BC_OK) return status;
    if (!time_valid(decision_ms, t->slot_ms)) return BC_ERR_INPUT;
    bc_switch_slots found{};
    int64_t report = 0;
    status = bc_report_slot(t, 0, &report);
    if (status != BC_OK) return status;
    const double decision = decision_ms / t->slot_ms * kSymbols;
    status = first_slot(*t, report + 1 + t->advance_slots, decision,
                        (1 << BC_DOWNLINK) | (1 << BC_SPECIAL), &found.dci_slot);
    if (status != BC_OK) return status;
    status = bc_ack_slot(t, found.dci_slot, &found.ack_slot);
    if (status != BC_OK) return status;
    status = bc_use_slot(t, found.ack_slot, &found.use_slot);
    if (status == BC_OK) *slots = found;
    return status;
}

int32_t bc_apply_slot(const bc_timing* t, int64_t measured_slot, int32_t policy, int32_t active,
                      int64_t* slot) noexcept {
    const int32_t status = check(t, measured_slot, slot);
    if (status != BC_OK) return status;
    if (measured_slot % t->pattern_slots != 0) return BC_ERR_SLOT;
    if (policy < BC_P0 || policy > BC_P3) return BC_ERR_POLICY;
    const int32_t use = policy <= BC_P0_SSB ? t->conventional_use_slot : t->predicted_use_slot;
    // nearbyint rounds a half to the even number, as round does in Python
    const double extra = active ? 0.0 : std::nearbyint(t->inactive_extra_ms / t->slot_ms);
    *slot = measured_slot + use + static_cast<int64_t>(extra);
    return BC_OK;
}

int32_t bc_is_late(const bc_timing* t, double margin_ms, int64_t decided_slot,
                   int64_t apply_slot, int32_t* late) noexcept {
    const int32_t status = check(t, decided_slot, late);
    if (status != BC_OK) return status;
    if (apply_slot < 0 || apply_slot > BC_MAX_SLOT) return BC_ERR_SLOT;
    if (!time_valid(margin_ms, t->slot_ms)) return BC_ERR_INPUT;
    *late = static_cast<double>(decided_slot) >
            static_cast<double>(apply_slot) - margin_ms / t->slot_ms;
    return BC_OK;
}
