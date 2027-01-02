// Author: Rajib Dash
//
// Tests of the beam decision without Python. Expected values come from docs/specs/policy.md and
// docs/specs/measurement.md. Also built with both sanitizers.
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <new>
#include <random>
#include <thread>
#include <vector>

#include "beam_core.h"
#include "main_settings.hpp"

static std::atomic<long> allocations{0};

// Counts every allocation of the program, to show that a decision makes none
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

constexpr int64_t kSlot = 12800;
constexpr int64_t kTarget = kSlot + 112;
constexpr int32_t kSamples = 64;
const bc_timing kTiming = main_timing();

bc_forecast flat(int64_t target) {
    bc_forecast f{};
    f.target_slot = target;
    std::fill_n(f.mean_dbm, BC_BEAMS, -120.0F);
    std::fill_n(f.std_db, BC_BEAMS, 1.0F);
    return f;
}

bc_beam_state start(int32_t beam) {
    bc_beam_state s{};
    s.beam = beam;
    return s;
}

struct Samples {
    Samples() {
        std::mt19937 random(3);
        std::normal_distribution<double> normal;
        for (double& v : values) v = normal(random);
    }
    std::vector<double> values = std::vector<double>(static_cast<size_t>(kSamples) * BC_BEAMS);
};

bc_decision_input input(const bc_forecast* forecasts, int32_t count) {
    bc_decision_input in{};
    in.slot = kSlot;
    in.ready_slot = kSlot + 21;
    in.forecasts = forecasts;
    in.forecast_count = count;
    in.calibration = {1.0, 0.0, 1.0, 0.0};
    return in;
}

// A refused input must leave both outputs as they were
void refused(const bc_policy& p, const bc_decision_input& in, const bc_beam_state& state,
             int32_t error, int line) {
    bc_beam_state after;
    std::memcpy(&after, &state, sizeof after);
    bc_decision d, before;
    std::memset(&d, 0x5A, sizeof d);
    std::memset(&before, 0x5A, sizeof before);
    const int32_t status = bc_decide(&kTiming, &p, &in, &after, &d);
    check(status == error, "error code", line);
    check(std::memcmp(&d, &before, sizeof d) == 0, "decision is unchanged", line);
    check(std::memcmp(&after, &state, sizeof after) == 0, "state is unchanged", line);
}
#define REFUSED(policy, in, state, error) refused((policy), (in), (state), (error), __LINE__)

// P0: a neighbour is used after 22 slots, and a beam that is not active after 198 more
void test_conventional() {
    const bc_policy p = main_policy(BC_P0);
    for (const auto& [beam, wait] : {std::pair<int32_t, int64_t>{25, 22}, {40, 220}}) {
        bc_search search{};
        search.symbols = 8;
        search.narrow.slot = kSlot;
        search.narrow.count = 2;
        search.narrow.beams[0] = beam;
        search.narrow.beams[1] = 24;
        search.narrow.rsrp_dbm[0] = -80.0;
        search.narrow.rsrp_dbm[1] = -81.0;  // exactly the margin of 1 dB
        bc_decision_input in = input(nullptr, 0);
        in.search = &search;
        bc_beam_state s = start(24);
        bc_decision d{};
        CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
        CHECK(d.beam == beam && d.reason == BC_DIRECT && d.symbols == 8);
        CHECK(d.apply_slot == kSlot + wait);
        CHECK(s.beam == 24 && s.has_pending == 1 && s.pending == beam);
        CHECK(s.reported_after[beam] == kSlot + 1 && s.reported_after[0] == 0);

        search.narrow.rsrp_dbm[1] = -80.9;  // less than the margin
        s = start(24);
        CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
        CHECK(d.beam == 24 && d.reason == BC_KEEP && s.has_pending == 0);
    }
}

// P1: new forecast, older one after a missed deadline, and no usable one
void test_predicted() {
    const bc_policy p = main_policy(BC_P1);
    bc_forecast forecasts[2] = {flat(kTarget), flat(kTarget + 160)};
    forecasts[0].mean_dbm[24] = -90.0F;
    forecasts[0].mean_dbm[25] = -89.0F;
    bc_decision_input in = input(forecasts, 2);
    bc_beam_state s = start(24);
    bc_decision d{};
    CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
    CHECK(d.beam == 25 && d.reason == BC_DIRECT && d.apply_slot == kSlot + 32);
    CHECK(d.top1 == 0.0 && d.measure == 0 && s.forecast_count == 2);
    CHECK(s.ordered_count == 1 && s.ordered[0].first_slot == kSlot + 32 + 198);

    in.slot += 160;  // the next forecast is late, and the reserve of the last one is used
    in.ready_slot = in.slot + 25;
    in.forecasts = nullptr;
    in.forecast_count = 0;
    CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
    CHECK(d.reason == BC_LATE && d.beam == 25 && s.beam == 25 && d.shortlist[0] == 0);

    forecasts[0].std_db[63] = std::numeric_limits<float>::quiet_NaN();
    in = input(forecasts, 2);
    s = start(24);
    CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
    CHECK(d.reason == BC_INVALID && d.beam == 24 && d.shortlist[0] == -1);
}

// A person, or the model check, has switched the model off: rule of P0
void test_without_model() {
    bc_policy p = main_policy(BC_P1);
    const bc_forecast f = flat(kTarget);
    bc_decision_input in = input(&f, 1);
    bc_beam_state s = start(24);
    s.forecast_count = 1;
    bc_decision d{};
    in.model_failed = 1;
    CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
    CHECK(d.reason == BC_MODEL_CHECK && d.beam == 24 && s.forecast_count == 0);
    p.ai_enabled = 0;
    CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK && d.reason == BC_AI_OFF);
}

// Extended setting: the first call asks for a measurement, and the second one uses its result
void test_two_calls() {
    const Samples samples;
    bc_policy p = main_policy(BC_P1, 1);
    p.top1_limit = 1.0;
    bc_forecast f = flat(kTarget);
    f.mean_dbm[24] = -90.0F;
    f.mean_dbm[25] = -88.5F;
    f.mean_dbm[23] = -89.0F;
    bc_decision_input in = input(&f, 1);
    in.normals = samples.values.data();
    in.samples = kSamples;
    bc_search found{};  // must live as long as the input that points to it
    for (const double limit : {0.5, 1.0}) {
        p.top4_limit = limit;
        const int32_t kind = limit < 1.0 ? BC_PROBE : BC_SEARCH;
        // Almost equal beams in other places make the four best ones unsure
        for (int32_t b = 16; b < 32 && kind == BC_SEARCH; ++b) {
            if (b != 25) f.mean_dbm[b] = -90.0F;
        }
        in.extra = nullptr;
        in.extra_kind = 0;
        bc_beam_state s = start(24);
        bc_beam_state before;
        std::memcpy(&before, &s, sizeof s);
        bc_decision d{};
        CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
        CHECK(d.measure == kind && d.measure_slot == kSlot + 25 && d.beam == 24);
        CHECK(std::memcmp(&before, &s, sizeof s) == 0);
        CHECK((d.measure_beams[0] == 25) == (kind == BC_PROBE));

        found = {};
        found.symbols = 16;
        found.narrow.slot = kSlot + 25;
        found.narrow.count = 1;
        found.narrow.beams[0] = 23;
        found.narrow.rsrp_dbm[0] = -85.0;
        in.extra = &found;
        in.extra_kind = kind == BC_PROBE ? BC_SEARCH : BC_PROBE;
        REFUSED(p, in, s, BC_ERR_INPUT);  // the other measurement
        in.extra_kind = kind;
        CHECK(bc_decide(&kTiming, &p, &in, &s, &d) == BC_OK);
        CHECK(d.reason == kind && d.measure == 0 && d.beam == 23 && s.pending == 23);
        CHECK(d.symbols == (kind == BC_PROBE ? 4 : 16));
        CHECK(d.apply_slot == kSlot + 25 + 22);
        CHECK(s.reported_after[23] == kSlot + 26);
    }
    f.mean_dbm[25] = -95.0F;  // no change is needed, so no measurement was asked for
    REFUSED(p, in, start(24), BC_ERR_INPUT);
}

void test_refused() {
    const bc_policy good = main_policy(BC_P1);
    const bc_forecast f = flat(kTarget);
    const bc_decision_input in = input(&f, 1);
    bc_beam_state s = start(24);
    bc_decision d{};
    CHECK(bc_decide(nullptr, &good, &in, &s, &d) == BC_ERR_NULL);
    CHECK(bc_decide(&kTiming, nullptr, &in, &s, &d) == BC_ERR_NULL);
    CHECK(bc_decide(&kTiming, &good, nullptr, &s, &d) == BC_ERR_NULL);
    CHECK(bc_decide(&kTiming, &good, &in, nullptr, &d) == BC_ERR_NULL);
    CHECK(bc_decide(&kTiming, &good, &in, &s, nullptr) == BC_ERR_NULL);

    const auto policy = [&](auto change, int32_t error) {
        bc_policy p = good;
        change(p);
        REFUSED(p, in, s, error);
    };
    policy([](bc_policy& p) { p.policy = BC_P3; }, BC_ERR_POLICY);
    policy([](bc_policy& p) { p.policy = -1; }, BC_ERR_POLICY);
    policy([](bc_policy& p) { p.columns = 0; }, BC_ERR_CONFIG);
    policy([](bc_policy& p) { p.columns = 7; }, BC_ERR_CONFIG);
    policy([](bc_policy& p) { p.active_beams = 9; }, BC_ERR_CONFIG);
    policy([](bc_policy& p) { p.wide_of[63] = 64; }, BC_ERR_CONFIG);
    policy([](bc_policy& p) { p.switching_margin_db = -1.0; }, BC_ERR_CONFIG);
    policy([](bc_policy& p) { p.extra_slots = BC_MAX_SYMBOLS + 1; }, BC_ERR_CONFIG);

    const auto given = [&](auto change, int32_t error) {
        bc_decision_input i = in;
        change(i);
        REFUSED(good, i, s, error);
    };
    given([](bc_decision_input& i) { i.slot += 1; }, BC_ERR_SLOT);
    given([](bc_decision_input& i) { i.slot = -160; }, BC_ERR_SLOT);
    given([](bc_decision_input& i) { i.forecasts = nullptr; }, BC_ERR_NULL);
    given([](bc_decision_input& i) { i.samples = 1; }, BC_ERR_NULL);
    given([](bc_decision_input& i) { i.forecast_count = 3; }, BC_ERR_SIZE);
    given([](bc_decision_input& i) { i.ready_slot = -1; }, BC_ERR_INPUT);
    REFUSED(main_policy(BC_P1, 1), in, s, BC_ERR_SIZE);  // the extended setting needs samples

    const auto state = [&](auto change, int32_t error) {
        bc_beam_state wrong = s;
        change(wrong);
        REFUSED(good, in, wrong, error);
    };
    state([](bc_beam_state& b) { b.beam = 64; }, BC_ERR_INPUT);
    state([](bc_beam_state& b) { b.has_pending = 2; }, BC_ERR_INPUT);
    state([](bc_beam_state& b) { b.active.count = 9; }, BC_ERR_INPUT);
    state([](bc_beam_state& b) { b.ordered_count = BC_MAX_ORDERS + 1; }, BC_ERR_INPUT);
    state([](bc_beam_state& b) { b.forecast_count = -1; }, BC_ERR_INPUT);
    // All places for an order are taken, and none of them is due
    state([](bc_beam_state& b) {
        b.ordered_count = BC_MAX_ORDERS;
        for (bc_active_set& a : b.ordered) a.first_slot = kSlot + 1000;
    }, BC_ERR_SIZE);
}

void test_model_check() {
    const bc_model_limits limits{2, 2, 0.5, 1.5};
    const double good[2] = {1.0, -1.0}, bad[2] = {3.0, -3.0};
    const double missing = std::numeric_limits<double>::quiet_NaN();
    bc_model_state s{};
    const auto add = [&](const double* errors, int32_t count) {
        CHECK(bc_model_check_update(&limits, errors, count, &s) == BC_OK);
    };
    add(bad, 2);
    add(bad, 2);
    CHECK(s.outside == 1 && !s.failed && s.window_std == 3.0);
    add(good, 2);
    add(good, 2);
    CHECK(s.outside == 0 && s.windows == 2 && s.window_std == 1.0);
    add(nullptr, 0);  // a lost report
    CHECK(s.periods == 0);
    for (int i = 0; i < 4; ++i) add(i % 2 ? good : &missing, i % 2 ? 2 : 1);
    CHECK(s.failed && s.outside == 2);
    add(good, 2);  // stays failed
    CHECK(s.failed && s.periods == 0);

    CHECK(bc_model_check_update(nullptr, good, 2, &s) == BC_ERR_NULL);
    CHECK(bc_model_check_update(&limits, nullptr, 2, &s) == BC_ERR_NULL);
    CHECK(bc_model_check_update(&limits, good, -1, &s) == BC_ERR_SIZE);
    const bc_model_limits wrong{2, 2, 1.5, 0.5};
    CHECK(bc_model_check_update(&wrong, good, 2, &s) == BC_ERR_CONFIG);
}

// A chain of decisions for one user, with random forecasts. Returns a checksum of all of them
uint64_t run_user(unsigned seed, const Samples& samples, long* allocated) {
    const bc_policy p = main_policy(BC_P1);
    std::mt19937 random(seed);
    std::normal_distribution<float> noise(0.0F, 2.0F);
    bc_beam_state s = start(static_cast<int32_t>(seed % BC_BEAMS));
    bc_forecast f[2];
    uint64_t sum = 1469598103934665603U;  // FNV-1a
    const long before = allocations;
    for (int64_t i = 0; i < 300; ++i) {
        for (int k = 0; k < 2; ++k) {
            f[k] = flat(kTarget + 160 * (i + k));
            for (float& v : f[k].mean_dbm) v = -90.0F + noise(random);
        }
        bc_decision_input in = input(f, 2);
        in.slot = kSlot + 160 * i;
        in.ready_slot = in.slot + (i % 7 == 0 ? 25 : 21);
        in.normals = samples.values.data();
        in.samples = kSamples;
        bc_decision d{};
        if (bc_decide(&kTiming, &p, &in, &s, &d) != BC_OK) return 0;
        for (const int64_t v : {d.apply_slot, int64_t{d.beam}, int64_t{d.reason},
                                static_cast<int64_t>(d.top1 * 1e9)}) {
            sum = (sum ^ static_cast<uint64_t>(v)) * 1099511628211U;
        }
    }
    if (allocated) *allocated = allocations - before;
    return sum;
}

void test_threads() {
    const Samples samples;
    constexpr unsigned users = 16;
    uint64_t alone[users], together[users] = {};
    long allocated = -1;
    for (unsigned u = 0; u < users; ++u) alone[u] = run_user(u, samples, &allocated);
    CHECK(allocated == 0 && alone[0] != 0 && alone[0] != alone[1]);
    std::vector<std::thread> threads;
    for (unsigned t = 0; t < 4; ++t) {
        threads.emplace_back([&, t] {
            for (unsigned u = t; u < users; u += 4) together[u] = run_user(u, samples, nullptr);
        });
    }
    for (std::thread& t : threads) t.join();
    CHECK(std::equal(alone, alone + users, together));
}

}  // namespace

int main() {
    test_conventional();
    test_predicted();
    test_without_model();
    test_two_calls();
    test_refused();
    test_model_check();
    test_threads();
    std::printf("%d checks failed\n", failures);
    return failures == 0 ? 0 : 1;
}
