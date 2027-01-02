// Author: Rajib Dash
//
// Real-time loop over slots of 125 us, with the forecast in a second thread.
//
//   slot_loop [SECONDS]
//
// The slot thread starts each slot by the clock, reads the newest forecast, and decides about the
// beam as soon as it has arrived, or when its deadline has passed. It never waits for the forecast
// (docs/scheduler.md). Every 20 ms it asks for a new one. This program shows that the parts work together, and measures how exactly a slot can
// be started on this computer. A general operating system gives no guarantee, so the result is
// not a proof for a base station.
//
// In a base station, the slot indication of the PHY takes the place of the clock. bc_unwrap_slot
// then turns its frame and slot number into the slot count.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>

#include "beam_core.h"
#include "latest.hpp"
#include "main_settings.hpp"
#include "random_users.hpp"

namespace {

using Clock = std::chrono::steady_clock;

constexpr int64_t kDecisionSlots = 160;    // 20 ms
constexpr int64_t kBudgetNs = 105000;      // 125 us without the reserve of 20 us
constexpr int64_t kTargetSlots = 112;      // to the middle of the next interval, 14 ms
constexpr int64_t kSpinNs = 30000;         // the end of each pause is spent in a loop
constexpr int64_t kUseAfterSlots = 32;     // first slot of a predicted beam, docs/signalling.md
constexpr int kSteps = 8;                  // measurement period of 160 ms
constexpr int kUnits = 128;

int64_t now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch())
        .count();
}

struct Forecast {
    int64_t decision_slot;
    bc_forecast intervals[2];  // next one, and reserve
};

// Second thread: waits for a request, calculates, and publishes
void predict(const std::atomic<int64_t>& requested, const std::atomic<bool>& stop,
             std::atomic<int>& errors, Latest<Forecast>& latest) {
    const RandomNetwork network(kUnits);  // the time does not depend on the weights
    const bc_gru gru = network.view();
    std::vector<float> work(static_cast<size_t>(bc_gru_work_size(&gru)));
    const std::vector<float> history(static_cast<size_t>(kSteps) * BC_GRU_INPUTS, 0.1F);
    int64_t done = -1;
    while (!stop.load(std::memory_order_relaxed)) {
        const int64_t wanted = requested.load(std::memory_order_acquire);
        if (wanted == done) {
            std::this_thread::sleep_for(std::chrono::microseconds(50));
            continue;
        }
        Forecast& f = latest.next();
        for (int i = 0; i < 2; ++i) {
            bc_forecast& interval = f.intervals[i];
            interval.target_slot = wanted + kTargetSlots + i * kDecisionSlots;
            const float horizon_s = static_cast<float>(interval.target_slot - wanted) * 125e-6F;
            if (bc_gru_forecast(&gru, history.data(), kSteps, horizon_s, work.data(),
                                static_cast<int64_t>(work.size()), interval.mean_dbm,
                                interval.std_db) != BC_OK) {
                ++errors;
                return;
            }
        }
        f.decision_slot = done = wanted;
        latest.publish();
    }
}

// Waits for the next slot: first asleep, and then in a loop, because waking up takes time
void wait_for(const bc_slot_timer& timer) {
    int64_t wait = 0;
    while (bc_slot_timer_wait(&timer, now_ns(), &wait) == BC_OK && wait > 0) {
        if (wait > kSpinNs) std::this_thread::sleep_for(std::chrono::nanoseconds(wait - kSpinNs));
    }
}

double quantile(const std::vector<int64_t>& sorted, double share) {
    const auto last = static_cast<double>(sorted.size() - 1);
    return static_cast<double>(sorted[static_cast<size_t>(last * share)]) / 1000.0;
}

}  // namespace

int main(int count, char** arguments) {
    const double seconds = count > 1 ? std::atof(arguments[1]) : 2.0;
    if (!(seconds > 0.0 && seconds <= 3600.0)) {
        std::printf("give a time from 0 to 3600 seconds\n");
        return 2;
    }
    const auto slots = static_cast<int64_t>(seconds * 8000.0);
    const bc_timing timing = main_timing();
    const bc_policy policy = main_policy(BC_P1);
    bc_beam_state user{};
    user.beam = 24;
    Latest<Forecast> latest;
    std::atomic<int64_t> requested{-1};
    std::atomic<bool> stop{false};
    std::atomic<int> errors{0};
    std::thread predictor([&] { predict(requested, stop, errors, latest); });

    std::vector<int64_t> lateness;
    lateness.reserve(static_cast<size_t>(slots) + 1);  // no allocation inside of the loop
    std::vector<int64_t> decision_ns;
    decision_ns.reserve(static_cast<size_t>(slots / kDecisionSlots) + 1);
    int64_t requests = 0, on_time = 0, late = 0, pending = -1;
    bc_slot_timer timer{};
    bc_slot_event event{};
    int32_t status = bc_slot_timer_start(&timing, now_ns() + 5000000, kDecisionSlots, kBudgetNs,
                                         &timer);
    while (status == BC_OK && timer.next_slot < slots) {
        wait_for(timer);
        status = bc_slot_timer_tick(&timer, &timing, now_ns(), &event);
        if (status != BC_OK) break;
        lateness.push_back(event.lateness_ns);

        const Forecast* newest = latest.read();
        if (pending >= 0) {
            int32_t missed = 0;
            status = bc_is_late(&timing, policy.decision_margin_ms, event.slot,
                                pending + kUseAfterSlots, &missed);
            const bool ready = newest != nullptr && newest->decision_slot == pending;
            if (status == BC_OK && (ready || missed)) {
                // A forecast that is too late is passed on too: its reserve is still of use
                bc_decision_input input{};
                input.slot = pending;
                input.ready_slot = event.slot;
                input.forecasts = ready ? newest->intervals : nullptr;
                input.forecast_count = ready ? 2 : 0;
                bc_decision decision{};
                const int64_t begin = now_ns();
                status = bc_decide(&timing, &policy, &input, &user, &decision);
                decision_ns.push_back(now_ns() - begin);
                ++(decision.reason == BC_LATE ? late : on_time);
                pending = -1;
            }
        }
        if (status == BC_OK && event.decision_slot >= 0) {
            pending = event.decision_slot;
            ++requests;
            requested.store(pending, std::memory_order_release);
        }
        int32_t overrun = 0;
        if (status == BC_OK) status = bc_slot_timer_finish(&timer, now_ns(), &overrun);
    }
    stop = true;
    predictor.join();
    if (status != BC_OK || errors != 0 || lateness.empty()) {
        std::printf("stopped with error %d\n", status);
        return 1;
    }
    std::sort(lateness.begin(), lateness.end());
    std::sort(decision_ns.begin(), decision_ns.end());
    std::printf("slots %lld, started %lld, missed %lld, over budget %lld\n",
                static_cast<long long>(timer.next_slot), static_cast<long long>(timer.ticks),
                static_cast<long long>(timer.missed_slots),
                static_cast<long long>(timer.overruns));
    std::printf("start of a slot after its time: median %.1f us, 99%% %.1f us, largest %.1f us\n",
                quantile(lateness, 0.5), quantile(lateness, 0.99), quantile(lateness, 1.0));
    const int64_t due = (timer.next_slot + kDecisionSlots - 1) / kDecisionSlots;
    std::printf("decisions %lld, skipped %lld: on time %lld, late %lld, open at the end %d\n",
                static_cast<long long>(requests), static_cast<long long>(due - requests),
                static_cast<long long>(on_time), static_cast<long long>(late),
                pending >= 0 ? 1 : 0);
    if (!decision_ns.empty()) {
        std::printf("time of a beam decision: median %.1f us, largest %.1f us\n",
                    quantile(decision_ns, 0.5), quantile(decision_ns, 1.0));
    }
    return 0;
}
