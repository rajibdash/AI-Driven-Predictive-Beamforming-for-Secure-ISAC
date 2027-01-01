// Author: Rajib Dash
//
// Several threads must give the results of one. Also built with the thread sanitizer.
#include "random_users.hpp"

#include <cstdio>
#include <cstring>

namespace {

int failures = 0;
#define CHECK(condition)                                               \
    do {                                                               \
        if (!(condition)) {                                            \
            std::printf("line %d: %s\n", __LINE__, #condition);        \
            ++failures;                                                \
        }                                                              \
    } while (false)

constexpr int32_t kSamples = 32;
const bc_probability_calibration kCalibration{1.5, 0.5, 1.2, 0.3};

// A clock that moves on by two with each call: one call for each user
std::atomic<int64_t> ticks{0};
int64_t counting_clock() { return ticks.fetch_add(2, std::memory_order_relaxed); }

void wait_for(const ForecastPool& pool) {
    while (!pool.idle()) std::this_thread::yield();
}

void test_equal_to_one_thread() {
    constexpr size_t users = 50;
    const RandomNetwork network(16);
    const bc_gru gru = network.view();
    const RandomUsers data(users, 8, kSamples);
    std::vector<float> work(static_cast<size_t>(bc_gru_work_size(&gru)));
    std::vector<uint8_t> all(BC_BEAMS, 1);
    std::vector<UserForecast> expected(users);
    for (size_t u = 0; u < users; ++u) {
        UserForecast& f = expected[u];
        CHECK(bc_gru_forecast(&gru, data.histories[u].data(), 8, 0.014F, work.data(),
                              static_cast<int64_t>(work.size()), f.mean_dbm, f.std_db) == BC_OK);
        CHECK(bc_beam_probability(f.mean_dbm, f.std_db, all.data(), data.normals.data(),
                                  kSamples, &kCalibration, f.shortlist, &f.top1,
                                  &f.top4) == BC_OK);
    }
    for (int threads : {1, 2, 4}) {
        ForecastPool pool(gru, kCalibration, kSamples, users, threads, counting_clock);
        CHECK(pool.idle() && pool.read(0) == nullptr);
        for (int64_t cycle = 0; cycle < 100; ++cycle) {
            // Every cycle gives each place the input of another user
            for (size_t u = 0; u < users; ++u) {
                pool.plan()[u] = data.inputs[(u + static_cast<size_t>(cycle)) % users];
            }
            CHECK(pool.start(cycle));
            wait_for(pool);
            CHECK(pool.skipped() == 0);
            for (size_t u = 0; u < users; ++u) {
                const UserForecast* f = pool.read(u);
                const UserForecast& e = expected[(u + static_cast<size_t>(cycle)) % users];
                CHECK(f != nullptr && f->cycle == cycle && f->status == BC_OK);
                if (f == nullptr) return;
                CHECK(std::memcmp(f->mean_dbm, e.mean_dbm, sizeof e.mean_dbm) == 0);
                CHECK(std::memcmp(f->std_db, e.std_db, sizeof e.std_db) == 0);
                CHECK(std::memcmp(f->shortlist, e.shortlist, sizeof e.shortlist) == 0);
                CHECK(f->top1 == e.top1 && f->top4 == e.top4);
            }
        }
    }
}

// The clock allows 20 users. These must be the 20 with the earliest deadlines.
void test_least_time_left_first() {
    constexpr size_t users = 40;
    const RandomNetwork network(8);
    const RandomUsers data(users, 8, kSamples);
    for (int threads : {1, 4}) {
        ForecastPool pool(network.view(), kCalibration, kSamples, users, threads,
                          counting_clock);
        for (size_t u = 0; u < users; ++u) {
            pool.plan()[u] = data.inputs[u];
            // 7 u mod 40 gives every order from 0 to 39 once
            const auto order = static_cast<int64_t>(7 * u % users);
            pool.plan()[u].deadline_ns = order < 20 ? 100000 + order : 1;
        }
        // The late ones come first in the order, and are skipped without a calculation
        ticks = 1;
        CHECK(pool.start(0));
        wait_for(pool);
        CHECK(pool.skipped() == 20);
        for (size_t u = 0; u < users; ++u) CHECK((pool.read(u) != nullptr) == (7 * u % users < 20));

        // Now time runs out: the n-th user, from 0 on, is asked at time 2 n
        for (size_t u = 0; u < users; ++u) {
            const auto order = static_cast<int64_t>(7 * u % users);
            pool.plan()[u].deadline_ns = 20 + order;  // more than 2 n for the first 20 only
        }
        ticks = 0;
        CHECK(pool.start(1));
        wait_for(pool);
        if (threads == 1) {
            CHECK(pool.skipped() == 20);
            for (size_t u = 0; u < users; ++u) {
                const UserForecast* f = pool.read(u);
                CHECK((f != nullptr && f->cycle == 1) == (7 * u % users < 20));
            }
        }
    }
}

// A cycle that is still running is neither disturbed nor waited for
std::atomic<bool> blocked{false};
int64_t blocking_clock() {
    while (blocked.load()) std::this_thread::yield();
    return 0;
}

void test_start_never_waits() {
    const RandomNetwork network(8);
    const RandomUsers data(4, 8, kSamples);
    ForecastPool pool(network.view(), kCalibration, kSamples, 4, 2, blocking_clock);
    std::copy(data.inputs.begin(), data.inputs.end(), pool.plan().begin());
    blocked = true;
    CHECK(pool.start(0));
    CHECK(!pool.idle() && !pool.start(1) && pool.read(0) == nullptr);
    blocked = false;
    wait_for(pool);
    for (size_t u = 0; u < 4; ++u) {
        const UserForecast* f = pool.read(u);
        CHECK(f != nullptr && f->cycle == 0);
    }
    CHECK(pool.start(1));
}

void test_errors_stay_with_their_user() {
    const RandomNetwork network(8);
    const RandomUsers data(3, 8, kSamples);
    ForecastPool pool(network.view(), kCalibration, kSamples, 3, 2, counting_clock);
    std::copy(data.inputs.begin(), data.inputs.end(), pool.plan().begin());
    pool.plan()[1].steps = 0;
    CHECK(pool.start(0));
    wait_for(pool);
    const int32_t status[] = {pool.read(0)->status, pool.read(1)->status, pool.read(2)->status};
    CHECK(status[0] == BC_OK && status[1] == BC_ERR_SIZE && status[2] == BC_OK);
}

}  // namespace

int main() {
    test_equal_to_one_thread();
    test_least_time_left_first();
    test_start_never_waits();
    test_errors_stay_with_their_user();
    std::printf("%d failures\n", failures);
    return failures > 0;
}
