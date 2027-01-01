// Author: Rajib Dash
//
// Probability that the chosen beam is the best one (docs/specs/policy.md, steps 3 to 5).
#include <algorithm>
#include <cmath>

#include "beam_core.h"

namespace {

// Share of samples, kept half a sample away from 0 and 1, and then corrected
double calibrated(int32_t count, int32_t samples, double slope, double offset) {
    const double edge = 1.0 / (2.0 * samples);
    const double p = std::clamp(static_cast<double>(count) / samples, edge, 1.0 - edge);
    return 1.0 / (1.0 + std::exp(-(slope * std::log(p / (1.0 - p)) + offset)));
}

}  // namespace

int32_t bc_beam_probability(const float* mean_dbm, const float* std_db, const uint8_t* usable,
                            const double* normals, int32_t samples,
                            const bc_probability_calibration* calibration, int32_t* shortlist,
                            double* top1, double* top4) noexcept {
    if (!mean_dbm || !std_db || !usable || !normals || !calibration || !shortlist || !top1 ||
        !top4) {
        return BC_ERR_NULL;
    }
    if (samples < 1 || samples > BC_MAX_SAMPLES) return BC_ERR_SIZE;
    const bc_probability_calibration& c = *calibration;
    if (!std::isfinite(c.top1_slope) || !std::isfinite(c.top1_offset) ||
        !std::isfinite(c.top4_slope) || !std::isfinite(c.top4_offset) || c.top1_slope < 0.0 ||
        c.top4_slope < 0.0) {
        return BC_ERR_CONFIG;
    }
    // Only the usable beams, without gaps
    int32_t beam[BC_BEAMS];
    double mean[BC_BEAMS], deviation[BC_BEAMS];
    int beams = 0;
    for (int b = 0; b < BC_BEAMS; ++b) {
        if (!usable[b]) continue;
        if (!std::isfinite(mean_dbm[b]) || !std::isfinite(std_db[b]) || std_db[b] < 0.0F) {
            return BC_ERR_INPUT;
        }
        beam[beams] = b;
        mean[beams] = static_cast<double>(mean_dbm[b]);
        deviation[beams++] = static_cast<double>(std_db[b]);
    }
    if (beams == 0) return BC_ERR_INPUT;

    // Four highest means. Of two equal beams, the one with the lower ID comes first
    int first[BC_SHORTLIST];
    const int length = std::min(beams, BC_SHORTLIST);
    bool in_shortlist[BC_BEAMS] = {};
    for (int k = 0; k < length; ++k) {
        int best = -1;
        for (int i = 0; i < beams; ++i) {
            if (!in_shortlist[i] && (best < 0 || mean[i] > mean[best])) best = i;
        }
        first[k] = best;
        in_shortlist[best] = true;
    }

    int32_t right1 = 0, right4 = 0;
    for (int32_t s = 0; s < samples; ++s) {
        const double* normal = normals + static_cast<ptrdiff_t>(s) * BC_BEAMS;
        int best = 0;
        double highest = mean[0] + deviation[0] * normal[beam[0]];
        for (int i = 1; i < beams; ++i) {
            const double value = mean[i] + deviation[i] * normal[beam[i]];
            if (value > highest) {
                highest = value;
                best = i;
            }
        }
        right1 += best == first[0];
        right4 += in_shortlist[best];
    }
    for (int k = 0; k < BC_SHORTLIST; ++k) shortlist[k] = k < length ? beam[first[k]] : -1;
    *top1 = calibrated(right1, samples, c.top1_slope, c.top1_offset);
    *top4 = calibrated(right4, samples, c.top4_slope, c.top4_offset);
    return BC_OK;
}
