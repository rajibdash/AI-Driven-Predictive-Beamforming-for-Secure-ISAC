// Author: Rajib Dash
//
// Exchange between two threads. Also built with the thread sanitizer, which finds data races.
#include "latest.hpp"

#include <atomic>
#include <cstdio>
#include <thread>

int main() {
    struct Value {
        int64_t number;
        int64_t copies[40];  // a half-written value would hold different numbers
    };
    Latest<Value> latest;
    if (latest.read() != nullptr) return 1;
    latest.next().number = 5;
    latest.publish();
    latest.next().number = 6;
    latest.publish();
    if (latest.read()->number != 6 || latest.read()->number != 6) return 2;  // only the newest

    constexpr int64_t count = 200000;
    std::atomic<int> error{0};
    std::thread writer([&] {
        for (int64_t i = 7; i <= count; ++i) {
            Value& v = latest.next();
            v.number = i;
            for (int64_t& c : v.copies) c = i;
            latest.publish();
        }
    });
    int64_t last = 6;
    while (last < count) {
        const Value* v = latest.read();
        if (v->number < last) error = 3;  // never an older value than before
        if (v->number > 6) {
            for (int64_t c : v->copies) {
                if (c != v->number) error = 4;
            }
        }
        last = v->number;
        if (error) break;
    }
    writer.join();
    std::printf("error %d\n", error.load());
    return error;
}
