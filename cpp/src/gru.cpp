// Author: Rajib Dash
//
// Forward pass of the GRU. The equations are those of src/secure_isac/predictors/network.py:
//
//     r, z = sigmoid(W x + U h + b)      reset gate, update gate
//     n    = tanh(W x + b + r * (U h + b))
//     h    = (1 - z) * n + z * h
//
// Each product adds whole rows of the matrix. The compiler can use vector instructions for this
// without a change of the order of additions, so the result does not depend on them. Rows that
// belong to a zero of the input are skipped: a report holds 4 of 64 beams, so about 9 of the 129
// inputs are not zero.
#include <algorithm>
#include <cmath>
#include <initializer_list>

#include "beam_core.h"

namespace {

constexpr int32_t kMaxUnits = 4096;
constexpr int32_t kMaxSteps = 1024;
constexpr int kOutputs = 2 * BC_BEAMS;

// __restrict tells the compiler that the result does not overlap with the matrix, so that it
// needs no check for this at run time
void add_rows(const float* value, const float* const* row, int columns,
              float* __restrict result) {
    const float v0 = value[0], v1 = value[1], v2 = value[2], v3 = value[3];
    const float* __restrict r0 = row[0];
    const float* __restrict r1 = row[1];
    const float* __restrict r2 = row[2];
    const float* __restrict r3 = row[3];
    for (int j = 0; j < columns; ++j) {
        result[j] += v0 * r0[j] + v1 * r1[j] + v2 * r2[j] + v3 * r3[j];
    }
}

// result = bias + x * matrix, where matrix has one row of `columns` values for each x
void product(const float* x, int rows, const float* matrix, const float* bias, int columns,
             float* result) {
    std::copy(bias, bias + columns, result);
    // Four rows at once: the result is then read and written only once for four products
    const float* row[4];
    float value[4];
    int found = 0;
    for (int i = 0; i < rows; ++i) {
        if (x[i] == 0.0F) continue;
        value[found] = x[i];
        row[found++] = matrix + static_cast<ptrdiff_t>(i) * columns;
        if (found < 4) continue;
        add_rows(value, row, columns, result);
        found = 0;
    }
    for (int k = 0; k < found; ++k) {
        for (int j = 0; j < columns; ++j) result[j] += value[k] * row[k][j];
    }
}

// The limit keeps exp from overflowing, as in Python
float sigmoid(float x) { return 1.0F / (1.0F + std::exp(std::min(-x, 80.0F))); }

int32_t check(const bc_gru* g) {
    if (g == nullptr) return BC_ERR_NULL;
    for (const float* p : {g->input, g->input_bias, g->state, g->state_bias, g->dense,
                           g->dense_bias, g->out, g->out_bias}) {
        if (p == nullptr) return BC_ERR_NULL;
    }
    if (g->units < 1 || g->units > kMaxUnits || g->dense_units < 1 ||
        g->dense_units > kMaxUnits) {
        return BC_ERR_CONFIG;
    }
    if (!std::isfinite(g->mean_offset_dbm) || !std::isfinite(g->mean_scale_db) ||
        !std::isfinite(g->calibration) || !std::isfinite(g->max_std_db) ||
        !(g->calibration > 0) || !(g->min_std_db > 0) || !(g->min_std_db < g->max_std_db)) {
        return BC_ERR_CONFIG;
    }
    return BC_OK;
}

}  // namespace

int64_t bc_gru_work_size(const bc_gru* gru) noexcept {
    const int32_t status = check(gru);
    if (status != BC_OK) return status;
    // State and horizon, products of input and state, dense layer, and output
    return (gru->units + 1) + 6 * static_cast<int64_t>(gru->units) + gru->dense_units + kOutputs;
}

int32_t bc_gru_forecast(const bc_gru* gru, const float* history, int32_t steps, float horizon_s,
                        float* work, int64_t work_size, float* mean_dbm,
                        float* std_db) noexcept {
    const int64_t needed = bc_gru_work_size(gru);
    if (needed < 0) return static_cast<int32_t>(needed);
    if (!history || !work || !mean_dbm || !std_db) return BC_ERR_NULL;
    if (steps < 1 || steps > kMaxSteps || work_size < needed) return BC_ERR_SIZE;
    if (!std::isfinite(horizon_s)) return BC_ERR_INPUT;
    const ptrdiff_t values = static_cast<ptrdiff_t>(steps) * BC_GRU_INPUTS;
    if (!std::all_of(history, history + values, [](float v) { return std::isfinite(v); })) {
        return BC_ERR_INPUT;
    }

    const int units = gru->units;
    float* h = work;
    float* from_input = h + units + 1;
    float* from_state = from_input + 3 * units;
    float* dense = from_state + 3 * units;
    float* out = dense + gru->dense_units;

    std::fill(h, h + units, 0.0F);
    for (int32_t step = 0; step < steps; ++step) {
        product(history + static_cast<ptrdiff_t>(step) * BC_GRU_INPUTS, BC_GRU_INPUTS, gru->input,
                gru->input_bias, 3 * units, from_input);
        product(h, units, gru->state, gru->state_bias, 3 * units, from_state);
        for (int i = 0; i < units; ++i) {
            const float r = sigmoid(from_input[i] + from_state[i]);
            const float z = sigmoid(from_input[units + i] + from_state[units + i]);
            const float n = std::tanh(from_input[2 * units + i] + r * from_state[2 * units + i]);
            h[i] = (1.0F - z) * n + z * h[i];
        }
    }

    h[units] = horizon_s;
    product(h, units + 1, gru->dense, gru->dense_bias, gru->dense_units, dense);
    for (int i = 0; i < gru->dense_units; ++i) dense[i] = std::max(dense[i], 0.0F);
    product(dense, gru->dense_units, gru->out, gru->out_bias, kOutputs, out);
    // A wrong weight shows here, before anything is written
    if (!std::all_of(out, out + kOutputs, [](float v) { return std::isfinite(v); })) {
        return BC_ERR_INPUT;
    }
    for (int b = 0; b < BC_BEAMS; ++b) {
        mean_dbm[b] = gru->mean_offset_dbm + gru->mean_scale_db * out[b];
        const float log_variance = std::clamp(out[BC_BEAMS + b], -30.0F, 30.0F);
        std_db[b] = std::clamp(std::exp(log_variance / 2.0F) * gru->calibration, gru->min_std_db,
                               gru->max_std_db);
    }
    return BC_OK;
}
