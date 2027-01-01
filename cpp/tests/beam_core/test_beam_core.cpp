// Author: Rajib Dash
//
// Tests without an external library. Expected slots come from docs/signalling.md and
// docs/specs/measurement.md.
#include <array>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <new>
#include <vector>

#include "beam_core.h"

static std::atomic<long> allocations{0};

// Counts every allocation of the program, to show that the core makes none
void* operator new(std::size_t size) {
    ++allocations;
    if (void* p = std::malloc(size)) return p;
    throw std::bad_alloc();
}
void operator delete(void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }

namespace {

int failures = 0;

void check(bool passed, const char* text, int line) {
    if (passed) return;
    ++failures;
    std::printf("line %d failed: %s\n", line, text);
}
#define CHECK(condition) check((condition), #condition, __LINE__)

const double kNan = std::numeric_limits<double>::quiet_NaN();

bc_timing main_setting() {
    return {{'D', 'D', 'D', 'S', 'U'}, 5, 56, 24, 36, 28, 1, 2, 22, 32, 24.75, 0.125};
}

void test_slots() {
    const bc_timing t = main_setting();
    int64_t slot = -1;
    int32_t kind = -1;
    const std::array<int32_t, 5> kinds{BC_DOWNLINK, BC_DOWNLINK, BC_DOWNLINK, BC_SPECIAL,
                                       BC_UPLINK};
    for (int i = 0; i < 10; ++i) {
        CHECK(bc_slot_kind(&t, i, &kind) == BC_OK && kind == kinds[static_cast<size_t>(i % 5)]);
    }
    CHECK(bc_report_slot(&t, 0, &slot) == BC_OK && slot == 9);
    // Data in slots 0 and 1 is acknowledged in slot 4, and data in slots 2 and 3 in slot 9
    const std::array<int64_t, 4> acks{4, 4, 9, 9};
    // Only grants in slots 0 and 1 reach slot 4
    for (int i = 0; i < 4; ++i) {
        const int64_t expected = acks[static_cast<size_t>(i)];
        CHECK(bc_ack_slot(&t, i, &slot) == BC_OK && slot == expected);
        CHECK(bc_uplink_data_slot(&t, i, &slot) == BC_OK && slot == expected);
        // The same one TDD period, and about a year, later
        CHECK(bc_ack_slot(&t, i + 5, &slot) == BC_OK && slot == expected + 5);
        CHECK(bc_ack_slot(&t, i + 250000000000, &slot) == BC_OK &&
              slot == expected + 250000000000);
    }
    CHECK(bc_use_slot(&t, 19, &slot) == BC_OK && slot == 22);
}

void test_switch() {
    const bc_timing t = main_setting();
    bc_switch_slots s{};
    CHECK(bc_derive_switch(&t, 0.0, &s) == BC_OK);
    CHECK(s.dci_slot == 12 && s.ack_slot == 19 && s.use_slot == 22);
    CHECK(bc_derive_switch(&t, 1.35, &s) == BC_OK);  // alignment, inference, and policy
    CHECK(s.dci_slot == 23 && s.ack_slot == 29 && s.use_slot == 32);
    int64_t slot = 0;
    CHECK(bc_apply_slot(&t, 160, BC_P0, 1, &slot) == BC_OK && slot == 182);
    CHECK(bc_apply_slot(&t, 160, BC_P0_SSB, 1, &slot) == BC_OK && slot == 182);
    CHECK(bc_apply_slot(&t, 160, BC_P1, 1, &slot) == BC_OK && slot == 192);
    CHECK(bc_apply_slot(&t, 160, BC_P3, 0, &slot) == BC_OK && slot == 192 + 198);  // 24.75 ms
}

void test_deadline() {
    const bc_timing t = main_setting();
    int32_t late = -1;
    // 1 ms, or 8 slots, before the use in slot 32
    CHECK(bc_is_late(&t, 1.0, 24, 32, &late) == BC_OK && late == 0);
    CHECK(bc_is_late(&t, 1.0, 25, 32, &late) == BC_OK && late == 1);
    CHECK(bc_is_late(&t, 0.0, 32, 32, &late) == BC_OK && late == 0);
    CHECK(bc_is_late(&t, 0.0, 33, 32, &late) == BC_OK && late == 1);
}

void test_errors() {
    const bc_timing good = main_setting();
    int64_t slot = 77;
    int32_t late = 77;
    bc_switch_slots s{77, 77, 77};
    CHECK(bc_report_slot(nullptr, 0, &slot) == BC_ERR_NULL);
    CHECK(bc_report_slot(&good, 0, nullptr) == BC_ERR_NULL);
    CHECK(bc_report_slot(&good, -1, &slot) == BC_ERR_SLOT);
    CHECK(bc_report_slot(&good, BC_MAX_SLOT, &slot) == BC_OK);
    slot = 77;
    CHECK(bc_report_slot(&good, BC_MAX_SLOT + 1, &slot) == BC_ERR_SLOT);
    CHECK(bc_ack_slot(&good, 4, &slot) == BC_ERR_SLOT);
    CHECK(bc_uplink_data_slot(&good, 4, &slot) == BC_ERR_SLOT);
    CHECK(bc_apply_slot(&good, 3, BC_P1, 1, &slot) == BC_ERR_SLOT);
    CHECK(bc_apply_slot(&good, 0, 5, 1, &slot) == BC_ERR_POLICY);
    CHECK(bc_apply_slot(&good, 0, -1, 1, &slot) == BC_ERR_POLICY);
    CHECK(bc_is_late(&good, kNan, 0, 0, &late) == BC_ERR_INPUT);
    CHECK(bc_is_late(&good, -1.0, 0, 0, &late) == BC_ERR_INPUT);
    CHECK(bc_is_late(&good, 1.0, 0, -1, &late) == BC_ERR_SLOT);
    CHECK(bc_derive_switch(&good, kNan, &s) == BC_ERR_INPUT);

    std::vector<bc_timing> wrong(7, good);
    wrong[0].pattern_slots = 0;
    wrong[1].pattern_slots = BC_MAX_PATTERN + 1;
    wrong[2].tdd_pattern[1] = 'X';
    wrong[3].tdd_pattern[4] = 'D';  // no uplink slot: the search for it must end
    wrong[4].slot_ms = 0.0;
    wrong[5].report_symbols = -1;
    wrong[6].inactive_extra_ms = kNan;
    for (const bc_timing& t : wrong) CHECK(bc_report_slot(&t, 0, &slot) == BC_ERR_CONFIG);
    CHECK(slot == 77 && late == 77 && s.use_slot == 77);  // no output after an error
}

void test_slot_timer() {
    const bc_timing t = main_setting();
    constexpr int64_t start = 1000000;
    bc_slot_timer timer{};
    bc_slot_event e{};
    int64_t wait = -1;
    int32_t overrun = -1;
    CHECK(bc_slot_timer_start(&t, start, 160, 105000, &timer) == BC_OK);
    CHECK(timer.slot_ns == 125000);
    CHECK(bc_slot_timer_wait(&timer, start - 400, &wait) == BC_OK && wait == 400);
    CHECK(bc_slot_timer_tick(&timer, &t, start - 1, &e) == BC_ERR_NOT_DUE);

    CHECK(bc_slot_timer_finish(&timer, start, &overrun) == BC_ERR_NOT_DUE);  // before any slot

    // Slot 0 is a decision time. Its tick is 30 us late
    CHECK(bc_slot_timer_tick(&timer, &t, start + 30000, &e) == BC_OK);
    CHECK(e.slot == 0 && e.missed == 0 && e.decision_slot == 0 && e.lateness_ns == 30000);
    CHECK(e.kind == BC_DOWNLINK && e.frame == 0 && e.slot_in_frame == 0);
    CHECK(bc_slot_timer_finish(&timer, start + 105000, &overrun) == BC_OK && overrun == 0);
    // The delay of slot 0 does not move slot 1
    CHECK(bc_slot_timer_wait(&timer, start + 110000, &wait) == BC_OK && wait == 15000);
    CHECK(bc_slot_timer_tick(&timer, &t, start + 110000, &e) == BC_ERR_NOT_DUE);
    CHECK(bc_slot_timer_tick(&timer, &t, start + 125000, &e) == BC_OK);
    CHECK(e.slot == 1 && e.lateness_ns == 0 && e.decision_slot == -1);
    CHECK(bc_slot_timer_finish(&timer, start + 125000 + 105001, &overrun) == BC_OK &&
          overrun == 1);

    CHECK(bc_slot_timer_wait(&timer, start + 900000, &wait) == BC_OK && wait == 0);

    // A pause until slot 163: 161 slots are missed, and with them the decision of slot 160
    CHECK(bc_slot_timer_tick(&timer, &t, start + 163 * 125000 + 7, &e) == BC_OK);
    CHECK(e.slot == 163 && e.missed == 161 && e.decision_slot == 160 && e.lateness_ns == 7);
    CHECK(e.kind == BC_SPECIAL && e.frame == 2 && e.slot_in_frame == 3);
    // The same slot is not reported twice, and a clock that runs backwards changes nothing
    CHECK(bc_slot_timer_tick(&timer, &t, start + 163 * 125000 + 9, &e) == BC_ERR_NOT_DUE);
    CHECK(bc_slot_timer_tick(&timer, &t, start, &e) == BC_ERR_NOT_DUE);
    CHECK(bc_slot_timer_finish(&timer, start + 163 * 125000 - 1, &overrun) == BC_ERR_INPUT);
    CHECK(bc_slot_timer_finish(&timer, start + 163 * 125000 + 8, &overrun) == BC_OK &&
          overrun == 0);
    CHECK(timer.ticks == 3 && timer.missed_slots == 161 && timer.overruns == 1);
    CHECK(timer.largest_lateness_ns == 30000 && timer.largest_work_ns == 105001);

    // The frame number starts again after 1024 frames of 80 slots
    CHECK(bc_slot_timer_tick(&timer, &t, start + 81920LL * 125000, &e) == BC_OK);
    CHECK(e.slot == 81920 && e.frame == 0 && e.slot_in_frame == 0);

    int64_t slot = 0;
    CHECK(bc_unwrap_slot(&t, 81918, 0, 1, &slot) == BC_OK && slot == 81921);
    CHECK(bc_unwrap_slot(&t, 81921, 1023, 79, &slot) == BC_OK && slot == 81919);
    CHECK(bc_unwrap_slot(&t, 5, 1023, 79, &slot) == BC_OK && slot == 81919);  // none below 0
    CHECK(bc_unwrap_slot(&t, 5, 1024, 0, &slot) == BC_ERR_INPUT);
    CHECK(bc_unwrap_slot(&t, 5, 0, 80, &slot) == BC_ERR_INPUT);

    CHECK(bc_slot_timer_start(&t, start, 0, 105000, &timer) == BC_ERR_INPUT);
    CHECK(bc_slot_timer_start(&t, start, 160, 125001, &timer) == BC_ERR_INPUT);
    CHECK(bc_slot_timer_start(&t, -1, 160, 105000, &timer) == BC_ERR_INPUT);
    bc_slot_timer empty{};
    CHECK(bc_slot_timer_wait(&empty, 0, &wait) == BC_ERR_CONFIG);
    CHECK(bc_slot_timer_tick(&empty, &t, 0, &e) == BC_ERR_CONFIG);
    CHECK(bc_slot_timer_finish(&empty, 0, &overrun) == BC_ERR_CONFIG);
}

struct SmallGru {
    std::vector<float> input = std::vector<float>(129 * 6, 0.0F);
    std::vector<float> bias6 = std::vector<float>(6, 0.0F);
    std::vector<float> state = std::vector<float>(2 * 6, 0.0F);
    std::vector<float> dense = std::vector<float>(3 * 2, 0.0F);
    std::vector<float> bias2 = std::vector<float>(2, 0.0F);
    std::vector<float> out = std::vector<float>(2 * 128, 0.0F);
    std::vector<float> bias128 = std::vector<float>(128, 0.0F);

    bc_gru view() const {
        return {2, 2, input.data(), bias6.data(), state.data(), bias6.data(), dense.data(),
                bias2.data(), out.data(), bias128.data(), -100.0F, 15.0F, 1.0F, 0.5F, 15.0F};
    }
};

void test_gru() {
    SmallGru net;
    net.input[4] = 0.5F;      // first input to the new state of unit 0
    net.state[4] = 0.25F;     // state of unit 0 to its own new state
    net.dense[0] = 2.0F;      // unit 0 to dense unit 0
    net.dense[2 * 2] = 1.0F;  // horizon to dense unit 0
    net.out[3] = 1.0F;        // dense unit 0 to the mean of beam 3
    net.out[64 + 3] = 4.0F;   // and to its log variance
    const bc_gru g = net.view();
    const int64_t size = bc_gru_work_size(&g);
    CHECK(size == 3 + 12 + 2 + 128);
    std::vector<float> work(static_cast<size_t>(size)), history(2 * 129, 0.0F);
    std::vector<float> mean(64), deviation(64);
    history[0] = 1.0F;
    history[129] = -3.0F;
    const long before = allocations;
    CHECK(bc_gru_forecast(&g, history.data(), 2, 0.1F, work.data(), size, mean.data(),
                          deviation.data()) == BC_OK);
    CHECK(allocations == before);
    // Both gates are 0.5 without weights
    const double h1 = 0.5 * std::tanh(0.5);
    const double h2 = 0.5 * std::tanh(-1.5 + 0.5 * 0.25 * h1) + 0.5 * h1;
    const double d = std::max(2.0 * h2 + 0.1, 0.0);
    CHECK(d == 0.0);  // the negative value is cut by the ReLU
    CHECK(mean[3] == -100.0F && deviation[3] == 1.0F);
    history[129] = 2.0F;
    CHECK(bc_gru_forecast(&g, history.data(), 2, 0.1F, work.data(), size, mean.data(),
                          deviation.data()) == BC_OK);
    const double up = 0.5 * std::tanh(1.0 + 0.5 * 0.25 * h1) + 0.5 * h1;
    const double v = 2.0 * up + 0.1;
    CHECK(std::abs(mean[3] - (-100.0 + 15.0 * v)) < 1e-4);
    CHECK(std::abs(deviation[3] - std::exp(2.0 * v)) < 1e-4);
    CHECK(mean[4] == -100.0F);

    // Errors leave the outputs as they are
    const float old = mean[3];
    const auto run = [&](const bc_gru& n, const std::vector<float>& x, int steps, float horizon,
                         int64_t length) {
        return bc_gru_forecast(&n, x.data(), steps, horizon, work.data(), length, mean.data(),
                               deviation.data());
    };
    CHECK(run(g, history, 0, 0.1F, size) == BC_ERR_SIZE);
    CHECK(run(g, history, 2, 0.1F, size - 1) == BC_ERR_SIZE);
    CHECK(run(g, history, 2, static_cast<float>(kNan), size) == BC_ERR_INPUT);
    std::vector<float> wrong = history;
    wrong[200] = std::numeric_limits<float>::infinity();
    CHECK(run(g, wrong, 2, 0.1F, size) == BC_ERR_INPUT);
    SmallGru broken = net;
    broken.bias128[10] = static_cast<float>(kNan);
    CHECK(run(broken.view(), history, 2, 0.1F, size) == BC_ERR_INPUT);
    bc_gru setting = g;
    setting.calibration = 0.0F;
    CHECK(run(setting, history, 2, 0.1F, size) == BC_ERR_CONFIG);
    setting = g;
    setting.units = 0;
    CHECK(bc_gru_work_size(&setting) == BC_ERR_CONFIG);
    setting = g;
    setting.out = nullptr;
    CHECK(run(setting, history, 2, 0.1F, size) == BC_ERR_NULL);
    CHECK(bc_gru_forecast(&g, nullptr, 2, 0.1F, work.data(), size, mean.data(),
                          deviation.data()) == BC_ERR_NULL);
    CHECK(mean[3] == old);
}

}  // namespace

int main() {
    CHECK(bc_interface_version() == BC_INTERFACE_VERSION);
    test_slots();
    test_switch();
    test_deadline();
    test_errors();
    test_gru();
    test_slot_timer();
    std::printf("%d checks failed\n", failures);
    return failures == 0 ? 0 : 1;
}
