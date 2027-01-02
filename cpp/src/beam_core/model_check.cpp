// Author: Rajib Dash
//
// Guardrails of a model in operation (docs/specs/policy.md, Model guardrails). The rules are those
// of src/secure_isac/policies/guardrails.py.
#include <algorithm>
#include <cmath>

#include "beam_core.h"

int32_t bc_check_forecast(const bc_policy* policy, const bc_forecast* forecast,
                          int64_t expected_slot, int32_t* valid) noexcept {
    if (!policy || !forecast || !valid) return BC_ERR_NULL;
    bool good = forecast->target_slot == expected_slot;
    for (int b = 0; b < BC_BEAMS; ++b) {
        const float mean = forecast->mean_dbm[b], deviation = forecast->std_db[b];
        // Every comparison is false for NaN, so it is not valid
        good &= std::isfinite(mean) && mean <= policy->max_mean_dbm &&
                deviation >= policy->min_std_db && deviation <= policy->max_std_db;
    }
    *valid = good;
    return BC_OK;
}

int32_t bc_model_check_update(const bc_model_limits* limits, const double* errors, int32_t count,
                              bc_model_state* state) noexcept {
    if (!limits || !state || (!errors && count != 0)) return BC_ERR_NULL;
    if (count < 0 || count > BC_BEAMS) return BC_ERR_SIZE;
    if (limits->window < 1 || limits->failures < 1 || !(limits->min_std > 0.0) ||
        !(limits->max_std > limits->min_std) || !std::isfinite(limits->max_std)) {
        return BC_ERR_CONFIG;
    }
    if (state->periods < 0 || state->periods >= limits->window || state->outside < 0 ||
        state->values < 0) {
        return BC_ERR_INPUT;
    }
    if (state->failed || count == 0) return BC_OK;

    double sum = 0.0, squares = 0.0;
    for (int32_t i = 0; i < count; ++i) {
        sum += errors[i];
        squares += errors[i] * errors[i];
    }
    state->total += sum;
    state->squares += squares;
    state->values += count;
    if (++state->periods < limits->window) return BC_OK;

    const double values = static_cast<double>(state->values);
    const double mean = state->total / values;
    const double variance = state->squares / values - mean * mean;
    // Rounding can make the variance of equal errors negative. NaN must stay NaN
    const double deviation = std::sqrt(variance < 0.0 ? 0.0 : variance);
    const bool good = deviation >= limits->min_std && deviation <= limits->max_std;
    state->outside = good ? 0 : state->outside + 1;
    state->failed = state->outside >= limits->failures;
    state->window_std = deviation;
    state->windows = std::min(state->windows, INT32_MAX - 1) + 1;
    state->periods = 0;
    state->values = 0;
    state->total = state->squares = 0.0;
    return BC_OK;
}
