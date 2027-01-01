// Author: Rajib Dash
//
// Forecasts for many users in one decision cycle, on several threads.
//
// The slot thread starts a cycle and never waits: it changes one atomic number, and takes no
// lock. The workers then share the users. The user with the least time left comes first, and a
// user whose deadline has passed is skipped, because its older forecast is used in any case
// (docs/scheduler.md). Each result is passed back through Latest.
//
// Who may touch the plan and the results is decided by two numbers:
//   - between two cycles they belong to the slot thread
//   - started_ gives them to the workers, and finished_ gives them back
#ifndef SECURE_ISAC_FORECAST_POOL_HPP
#define SECURE_ISAC_FORECAST_POOL_HPP

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <memory>
#include <numeric>
#include <thread>
#include <vector>

#include "beam_core.h"
#include "latest.hpp"

struct UserForecast {
    int64_t cycle;
    int32_t status;      // error code of the core
    int32_t shortlist[BC_SHORTLIST];
    float mean_dbm[BC_BEAMS];
    float std_db[BC_BEAMS];
    double top1, top4;
};

// Input of one user. The arrays belong to the caller, and must not change during a cycle.
struct UserInput {
    const float* history;    // steps x BC_GRU_INPUTS
    int32_t steps;
    float horizon_s;
    int64_t deadline_ns;     // latest useful time of the result
    const double* normals;   // samples x BC_BEAMS
};

class ForecastPool {
public:
    using Clock = int64_t (*)();

    // The clock is an input, so that a test can choose the time
    ForecastPool(const bc_gru& gru, const bc_probability_calibration& calibration,
                 int32_t samples, size_t users, int threads, Clock clock)
        : gru_(gru), calibration_(calibration), samples_(samples), clock_(clock), plan_(users),
          order_(users), results_(std::make_unique<Latest<UserForecast>[]>(users)) {
        const auto size = static_cast<size_t>(std::max<int64_t>(bc_gru_work_size(&gru_), 0));
        for (int t = 0; t < threads; ++t) work_.emplace_back(size);  // one array per thread
        for (int t = 0; t < threads; ++t) {
            workers_.emplace_back([this, t] { run(static_cast<size_t>(t)); });
        }
    }

    ~ForecastPool() {
        stop_.store(true, std::memory_order_relaxed);
        for (std::thread& w : workers_) w.join();
    }

    ForecastPool(const ForecastPool&) = delete;
    ForecastPool& operator=(const ForecastPool&) = delete;

    // Slot thread: true if all workers are done, so that plan may be written
    bool idle() const {
        return finished_.load(std::memory_order_acquire) ==
               started_.load(std::memory_order_relaxed) * static_cast<int64_t>(workers_.size());
    }

    // Slot thread, only while idle
    std::vector<UserInput>& plan() { return plan_; }

    // Slot thread: start a cycle. False if the last one is still running. Its users that are
    // not finished then miss their deadline, and the slot goes on.
    bool start(int64_t cycle) {
        if (!idle()) return false;
        cycle_ = cycle;
        sorted_.store(false, std::memory_order_relaxed);
        sorting_.store(false, std::memory_order_relaxed);
        next_.store(0, std::memory_order_relaxed);
        skipped_.store(0, std::memory_order_relaxed);
        // release: the workers see the plan and the numbers above
        started_.store(started_.load(std::memory_order_relaxed) + 1, std::memory_order_release);
        return true;
    }

    // Slot thread: newest result of a user, or nullptr
    const UserForecast* read(size_t user) { return results_[user].read(); }

    // Slot thread, only while idle: users of the last cycle that were too late
    size_t skipped() const { return skipped_.load(std::memory_order_relaxed); }

private:
    void run(size_t thread) {
        int64_t seen = 0;
        while (!stop_.load(std::memory_order_relaxed)) {
            if (started_.load(std::memory_order_acquire) == seen) {
                std::this_thread::sleep_for(std::chrono::microseconds(50));
                continue;
            }
            ++seen;  // no cycle is missed, because the next one waits for this thread
            sort_once();
            for (;;) {
                const size_t i = next_.fetch_add(1, std::memory_order_relaxed);
                if (i >= order_.size()) break;
                forecast(order_[i], thread);
            }
            finished_.fetch_add(1, std::memory_order_acq_rel);
        }
    }

    // The first worker sorts the users by their deadline, and the others wait for it. This
    // work would cost the slot thread a part of its 125 us.
    void sort_once() {
        if (!sorting_.exchange(true, std::memory_order_acq_rel)) {
            std::iota(order_.begin(), order_.end(), size_t{0});
            std::sort(order_.begin(), order_.end(), [this](size_t a, size_t b) {
                const int64_t x = plan_[a].deadline_ns, y = plan_[b].deadline_ns;
                return x != y ? x < y : a < b;
            });
            sorted_.store(true, std::memory_order_release);
        }
        while (!sorted_.load(std::memory_order_acquire)) std::this_thread::yield();
    }

    void forecast(size_t user, size_t thread) {
        const UserInput& in = plan_[user];
        if (clock_() >= in.deadline_ns) {
            skipped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        UserForecast& f = results_[user].next();
        f.cycle = cycle_;
        f.status = bc_gru_forecast(&gru_, in.history, in.steps, in.horizon_s,
                                   work_[thread].data(),
                                   static_cast<int64_t>(work_[thread].size()), f.mean_dbm,
                                   f.std_db);
        if (f.status == BC_OK) {
            f.status = bc_beam_probability(f.mean_dbm, f.std_db, all_.data(), in.normals,
                                           samples_, &calibration_, f.shortlist, &f.top1,
                                           &f.top4);
        }
        results_[user].publish();
    }

    const bc_gru gru_;
    const bc_probability_calibration calibration_;
    const int32_t samples_;
    const Clock clock_;
    const std::vector<uint8_t> all_ = std::vector<uint8_t>(BC_BEAMS, 1);  // usable beams
    std::vector<UserInput> plan_;
    std::vector<size_t> order_;
    std::unique_ptr<Latest<UserForecast>[]> results_;
    std::vector<std::vector<float>> work_;
    int64_t cycle_ = -1;
    // Each on its own cache line, so that the threads do not slow each other down
    alignas(64) std::atomic<int64_t> started_{0};   // cycles
    alignas(64) std::atomic<int64_t> finished_{0};  // cycles x threads
    alignas(64) std::atomic<size_t> next_{0};
    alignas(64) std::atomic<size_t> skipped_{0};
    std::atomic<bool> sorting_{false}, sorted_{false};
    std::atomic<bool> stop_{false};
    std::vector<std::thread> workers_;  // last, as the threads use all members above
};

#endif
