// Author: Rajib Dash
//
// Main setting of configs/radio, configs/policy, and configs/predictor, for the programs and tests
// in C++ that run without Python. A test in tests/equal_results compares it with the files.
#ifndef SECURE_ISAC_MAIN_SETTINGS_HPP
#define SECURE_ISAC_MAIN_SETTINGS_HPP

#include "beam_core.h"

inline bc_timing main_timing() {
    return {{'D', 'D', 'D', 'S', 'U'}, 5, 56, 24, 36, 28, 1, 2, 22, 32, 24.75, 0.125};
}

inline bc_policy main_policy(int32_t policy, int32_t extended = 0) {
    bc_policy p{};
    p.policy = policy;
    p.extended = extended;
    p.ai_enabled = 1;
    p.columns = 16;
    p.active_beams = 8;
    for (int32_t b = 0; b < BC_BEAMS; ++b) p.wide_of[b] = b % 16 / 2;
    p.switching_margin_db = 1.0;
    p.wide_beam_margin_db = 2.0;
    p.decision_margin_ms = 1.0;
    p.top1_limit = 0.9;
    p.top4_limit = 0.9;
    p.known_beam_ms = 1280.0;
    p.target_slots = 112;
    p.extra_slots = 25;
    p.max_mean_dbm = -44.0F;
    p.min_std_db = 0.5F;
    p.max_std_db = 15.0F;
    return p;
}

#endif
