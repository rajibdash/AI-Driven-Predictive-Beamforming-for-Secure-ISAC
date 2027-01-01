// Author: Rajib Dash
//
// Time of one decision cycle for many users and threads, with the GRU of the specification and
// 256 samples for the probabilities. The result belongs to this computer only.
//
//   measure_pool [STEPS]
#include "random_users.hpp"

#include <cstdio>
#include <cstdlib>

namespace {

int64_t now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

}  // namespace

int main(int count, char** arguments) {
    const int steps = count > 1 ? std::atoi(arguments[1]) : 8;
    if (steps < 1 || steps > 64) return 2;
    const RandomNetwork network(128);
    const bc_probability_calibration calibration{1.0, 0.0, 1.0, 0.0};
    std::printf("users  threads  median_ms  p90_ms  ms_per_64_users\n");
    for (size_t users : {64U, 256U, 576U}) {
        const RandomUsers data(users, steps, 256);
        for (int threads : {1, 2, 4, 8}) {
            ForecastPool pool(network.view(), calibration, 256, users, threads, now_ns);
            std::copy(data.inputs.begin(), data.inputs.end(), pool.plan().begin());
            std::vector<double> time;
            for (int64_t cycle = 0; cycle < 21; ++cycle) {
                const int64_t begin = now_ns();
                if (!pool.start(cycle)) return 1;
                while (!pool.idle()) std::this_thread::sleep_for(std::chrono::microseconds(20));
                time.push_back(static_cast<double>(now_ns() - begin) / 1e6);
            }
            std::sort(time.begin(), time.end());
            std::printf("%5zu  %7d  %9.2f  %6.2f  %15.2f\n", users, threads, time[10], time[18],
                        time[10] * 64.0 / static_cast<double>(users));
        }
    }
    return 0;
}
