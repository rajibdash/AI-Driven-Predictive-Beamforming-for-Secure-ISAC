// Author: Rajib Dash
//
// Time of one beam decision of P1, without and with the probabilities of 256 samples. The result
// belongs to this computer only.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <random>
#include <vector>

#include "beam_core.h"
#include "main_settings.hpp"

int main() {
    using Clock = std::chrono::steady_clock;
    constexpr int32_t kSamples = 256;
    std::mt19937 random(0);
    std::normal_distribution<double> normal;
    std::vector<double> normals(static_cast<size_t>(kSamples) * BC_BEAMS);
    for (double& v : normals) v = normal(random);
    const bc_timing timing = main_timing();
    const bc_policy policy = main_policy(BC_P1);
    std::printf("samples  median_us  p99_us\n");
    for (const int32_t samples : {0, kSamples}) {
        bc_beam_state state{};
        bc_forecast forecasts[2] = {};
        std::vector<double> time;
        for (int64_t i = 0; i < 20000; ++i) {
            for (int k = 0; k < 2; ++k) {
                forecasts[k].target_slot = 160 * (i + k) + policy.target_slots;
                std::fill_n(forecasts[k].std_db, BC_BEAMS, 3.0F);
                for (float& v : forecasts[k].mean_dbm) {
                    v = -90.0F + 3.0F * static_cast<float>(normal(random));
                }
            }
            bc_decision_input input{};
            input.slot = 160 * i;
            input.ready_slot = input.slot + 21;
            input.forecasts = forecasts;
            input.forecast_count = 2;
            input.normals = normals.data();
            input.samples = samples;
            input.calibration = {1.0, 0.0, 1.0, 0.0};
            bc_decision decision{};
            const auto begin = Clock::now();
            const int32_t status = bc_decide(&timing, &policy, &input, &state, &decision);
            const std::chrono::duration<double, std::micro> taken = Clock::now() - begin;
            if (status != BC_OK) return 1;
            time.push_back(taken.count());
        }
        std::sort(time.begin(), time.end());
        std::printf("%7d  %9.2f  %6.2f\n", samples, time[time.size() / 2],
                    time[time.size() * 99 / 100]);
    }
    return 0;
}
