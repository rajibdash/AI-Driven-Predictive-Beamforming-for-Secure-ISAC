// Author: Rajib Dash
//
// Slot timer without a clock: the time is an input, so each case can be tested exactly.
#include <algorithm>
#include <cmath>

#include "beam_core.h"

namespace {

constexpr int64_t kFrameNs = 10000000;  // 10 ms

// Time of a clock that started at any moment in the last 146 years
bool time_valid(int64_t ns) { return ns >= 0 && ns < (INT64_C(1) << 62); }

bool started(const bc_slot_timer& t) { return t.slot_ns > 0 && t.decision_slots > 0; }

// Whole slots in one frame, or 0 if the frame is not a multiple of the slot
int64_t slots_per_frame(int64_t slot_ns) {
    return slot_ns > 0 && kFrameNs % slot_ns == 0 ? kFrameNs / slot_ns : 0;
}

}  // namespace

int32_t bc_slot_timer_start(const bc_timing* timing, int64_t start_ns, int64_t decision_slots,
                            int64_t budget_ns, bc_slot_timer* timer) noexcept {
    if (timer == nullptr) return BC_ERR_NULL;
    int32_t kind = 0;
    const int32_t status = bc_slot_kind(timing, 0, &kind);  // checks all settings
    if (status != BC_OK) return status;
    if (timing->slot_ms > 10.0) return BC_ERR_CONFIG;
    const int64_t slot_ns = std::llround(timing->slot_ms * 1e6);
    if (slots_per_frame(slot_ns) == 0) return BC_ERR_CONFIG;
    if (!time_valid(start_ns) || decision_slots < 1 || decision_slots > BC_MAX_SLOT ||
        budget_ns < 1 || budget_ns > slot_ns) {
        return BC_ERR_INPUT;
    }
    *timer = bc_slot_timer{};
    timer->start_ns = start_ns;
    timer->slot_ns = slot_ns;
    timer->decision_slots = decision_slots;
    timer->budget_ns = budget_ns;
    timer->current_start_ns = start_ns;
    return BC_OK;
}

int32_t bc_slot_timer_wait(const bc_slot_timer* timer, int64_t now_ns,
                           int64_t* wait_ns) noexcept {
    if (timer == nullptr || wait_ns == nullptr) return BC_ERR_NULL;
    if (!started(*timer)) return BC_ERR_CONFIG;
    if (!time_valid(now_ns)) return BC_ERR_INPUT;
    const int64_t next = timer->start_ns + timer->next_slot * timer->slot_ns;
    *wait_ns = std::max<int64_t>(next - now_ns, 0);
    return BC_OK;
}

int32_t bc_slot_timer_tick(bc_slot_timer* timer, const bc_timing* timing, int64_t now_ns,
                           bc_slot_event* event) noexcept {
    if (timer == nullptr || event == nullptr) return BC_ERR_NULL;
    if (!started(*timer)) return BC_ERR_CONFIG;
    if (!time_valid(now_ns)) return BC_ERR_INPUT;
    if (now_ns < timer->start_ns + timer->next_slot * timer->slot_ns) return BC_ERR_NOT_DUE;

    bc_slot_event e{};
    e.slot = (now_ns - timer->start_ns) / timer->slot_ns;
    const int32_t status = bc_slot_kind(timing, e.slot, &e.kind);
    if (status != BC_OK) return status;
    e.start_ns = timer->start_ns + e.slot * timer->slot_ns;
    e.lateness_ns = now_ns - e.start_ns;
    e.missed = e.slot - timer->next_slot;
    const int64_t decision = e.slot - e.slot % timer->decision_slots;
    e.decision_slot = decision >= timer->next_slot ? decision : -1;
    const int64_t per_frame = slots_per_frame(timer->slot_ns);
    e.frame = static_cast<int32_t>(e.slot / per_frame % BC_FRAMES);
    e.slot_in_frame = static_cast<int32_t>(e.slot % per_frame);

    timer->next_slot = e.slot + 1;
    timer->current_start_ns = e.start_ns;
    timer->ticks += 1;
    timer->missed_slots += e.missed;
    timer->largest_lateness_ns = std::max(timer->largest_lateness_ns, e.lateness_ns);
    *event = e;
    return BC_OK;
}

int32_t bc_slot_timer_finish(bc_slot_timer* timer, int64_t now_ns, int32_t* overrun) noexcept {
    if (timer == nullptr || overrun == nullptr) return BC_ERR_NULL;
    if (!started(*timer)) return BC_ERR_CONFIG;
    if (timer->ticks == 0) return BC_ERR_NOT_DUE;
    if (!time_valid(now_ns) || now_ns < timer->current_start_ns) return BC_ERR_INPUT;
    const int64_t work = now_ns - timer->current_start_ns;
    *overrun = work > timer->budget_ns;
    timer->overruns += *overrun;
    timer->largest_work_ns = std::max(timer->largest_work_ns, work);
    return BC_OK;
}

int32_t bc_unwrap_slot(const bc_timing* timing, int64_t expected_slot, int32_t frame,
                       int32_t slot_in_frame, int64_t* slot) noexcept {
    if (slot == nullptr) return BC_ERR_NULL;
    int32_t kind = 0;
    const int32_t status = bc_slot_kind(timing, expected_slot, &kind);
    if (status != BC_OK) return status;
    if (timing->slot_ms > 10.0) return BC_ERR_CONFIG;
    const int64_t per_frame = slots_per_frame(std::llround(timing->slot_ms * 1e6));
    if (per_frame == 0) return BC_ERR_CONFIG;
    if (frame < 0 || frame >= BC_FRAMES || slot_in_frame < 0 || slot_in_frame >= per_frame) {
        return BC_ERR_INPUT;
    }
    const int64_t cycle = BC_FRAMES * per_frame;
    const int64_t indicated = frame * per_frame + slot_in_frame;
    int64_t found = expected_slot - expected_slot % cycle + indicated;
    if (found - expected_slot > cycle / 2 && found >= cycle) found -= cycle;
    if (expected_slot - found > cycle / 2) found += cycle;
    *slot = found;
    return BC_OK;
}
