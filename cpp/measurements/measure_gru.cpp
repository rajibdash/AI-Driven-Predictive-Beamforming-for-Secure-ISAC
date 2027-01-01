// Author: Rajib Dash
//
// Time of one GRU forecast with the size of the specification. The result belongs to this
// computer only. Random weights are enough, because the number of steps does not depend on them.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <random>
#include <vector>

#include "beam_core.h"

int main() {
    constexpr int units = 128;
    constexpr int runs = 3000;
    std::mt19937 random(0);
    std::uniform_real_distribution<float> weight(-0.08F, 0.08F);
    const auto matrix = [&](size_t size) {
        std::vector<float> m(size);
        for (float& v : m) v = weight(random);
        return m;
    };
    const auto input = matrix(129 * 3 * units), state = matrix(units * 3 * units);
    const auto bias = matrix(3 * units), dense = matrix((units + 1) * units);
    const auto out = matrix(units * 128);
    const bc_gru gru{units, units, input.data(), bias.data(), state.data(), bias.data(),
                     dense.data(), bias.data(), out.data(), bias.data(), -100.0F, 15.0F, 1.0F,
                     0.5F, 15.0F};
    const int64_t size = bc_gru_work_size(&gru);
    std::vector<float> work(static_cast<size_t>(size)), mean(64), deviation(64);
    std::printf("steps  median_us  p99_us  max_us\n");
    for (int steps : {8, 16, 32, 64}) {
        std::vector<float> history(static_cast<size_t>(steps) * 129, 0.0F);
        for (size_t s = 0; s < static_cast<size_t>(steps); ++s) {
            for (size_t b = 0; b < 4; ++b) {  // four reported beams in each step
                history[s * 129 + 20 + b] = weight(random);
                history[s * 129 + 84 + b] = 1.0F;
            }
            history[s * 129 + 128] = 0.1F;
        }
        std::vector<double> time;
        for (int i = 0; i < runs; ++i) {
            const auto begin = std::chrono::steady_clock::now();
            if (bc_gru_forecast(&gru, history.data(), steps, 0.1F, work.data(), size, mean.data(),
                                deviation.data()) != BC_OK) {
                return 1;
            }
            const std::chrono::duration<double, std::micro> passed =
                std::chrono::steady_clock::now() - begin;
            time.push_back(passed.count());
        }
        std::sort(time.begin(), time.end());
        std::printf("%5d  %9.1f  %6.1f  %6.1f\n", steps, time[runs / 2], time[runs * 99 / 100],
                    time.back());
    }
    return 0;
}
