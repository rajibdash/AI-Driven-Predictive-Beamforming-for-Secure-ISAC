// Author: Rajib Dash
//
// Passes the newest value from one thread to another, without a lock. The writer never waits for
// the reader, and the reader never waits for the writer and never sees a half-written value.
#ifndef SECURE_ISAC_LATEST_HPP
#define SECURE_ISAC_LATEST_HPP

#include <array>
#include <atomic>
#include <cstdint>

// Three places: one belongs to the writer, one to the reader, and the one in the middle is
// exchanged. Bit 2 of `middle_` tells that it holds a value that has not been read.
template <typename T>
class Latest {
public:
    // Writer thread: fill this place, and then call publish
    T& next() { return places_[write_]; }

    void publish() {
        // release: the value is complete before the reader can see it
        write_ = middle_.exchange(write_ | kNew, std::memory_order_acq_rel) & kIndex;
    }

    // Reader thread: newest value, or nullptr if nothing has been published. It stays unchanged
    // until the next call.
    const T* read() {
        if (middle_.load(std::memory_order_relaxed) & kNew) {
            read_ = middle_.exchange(read_, std::memory_order_acq_rel) & kIndex;
            any_ = true;
        }
        return any_ ? &places_[read_] : nullptr;
    }

private:
    static constexpr uint32_t kNew = 4;
    static constexpr uint32_t kIndex = 3;

    std::array<T, 3> places_{};
    alignas(64) std::atomic<uint32_t> middle_{0};
    alignas(64) uint32_t write_ = 1;  // used by the writer only
    alignas(64) uint32_t read_ = 2;   // used by the reader only
    bool any_ = false;
};

static_assert(std::atomic<uint32_t>::is_always_lock_free);

#endif
