// Author: Rajib Dash
//
// C interface of the beam core (docs/software-architecture.md, C++ beam core).
//
// Rules for every function:
//   - It returns BC_OK or a negative error code. Outputs are written only with BC_OK.
//   - It allocates no memory, takes no lock, reads no clock or file, and keeps no state.
//   - Its number of steps has a fixed upper limit for a given size of the input.
//   - Limits and settings are inputs. This file holds array sizes and error codes only.
#ifndef SECURE_ISAC_BEAM_CORE_H
#define SECURE_ISAC_BEAM_CORE_H

#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32)
#define BC_API __declspec(dllexport)
#else
#define BC_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
#define BC_NOEXCEPT noexcept
extern "C" {
#else
#define BC_NOEXCEPT
#endif

#define BC_INTERFACE_VERSION 2  // raised with every change of a structure or function
#define BC_BEAMS 64
#define BC_GRU_INPUTS 129       // 64 values, 64 mask values, and the time
#define BC_SYMBOLS_PER_SLOT 14
#define BC_MAX_PATTERN 16       // slots in one TDD period
#define BC_MAX_SLOT ((int64_t)1 << 40)  // more than 4 years of 0.125 ms. Prevents overflow
#define BC_FRAMES 1024          // the system frame number (SFN) starts again after this
#define BC_SHORTLIST 4
#define BC_MAX_SAMPLES 100000   // for the beam probability
#define BC_MAX_SYMBOLS 100000   // highest processing time. Prevents overflow

enum {
    BC_OK = 0,
    BC_ERR_NULL = -1,      // a pointer is missing
    BC_ERR_CONFIG = -2,    // a setting is outside of its range
    BC_ERR_SLOT = -3,      // a slot is out of range, or of the wrong kind
    BC_ERR_POLICY = -4,    // unknown policy
    BC_ERR_SIZE = -5,      // an array is too small or too large
    BC_ERR_INPUT = -6,     // an input value is not a finite number, or out of range
    BC_ERR_NOT_DUE = -7    // the next slot has not started yet
};

enum { BC_DOWNLINK = 0, BC_SPECIAL = 1, BC_UPLINK = 2 };
enum { BC_P0 = 0, BC_P0_SSB = 1, BC_P1 = 2, BC_P2 = 3, BC_P3 = 4 };

// Carrier and processing times, filled from configs/radio.
typedef struct {
    char tdd_pattern[BC_MAX_PATTERN];  // D, S, or U for each slot
    int32_t pattern_slots;
    int32_t report_symbols;        // from the CSI-RS to the beam report
    int32_t decoding_symbols;      // from the data to the HARQ-ACK
    int32_t grant_symbols;         // from the uplink grant to the uplink data
    int32_t application_symbols;   // from the HARQ-ACK to the new beam
    int32_t control_symbols;       // at the start of a slot
    int32_t advance_slots;         // the scheduler works ahead
    int32_t conventional_use_slot; // first slot with the new beam, P0 and P0-SSB
    int32_t predicted_use_slot;    // the same for P1 to P3
    double inactive_extra_ms;      // additional time if the beam was not active
    double slot_ms;
} bc_timing;

typedef struct {
    int64_t dci_slot;
    int64_t ack_slot;
    int64_t use_slot;
} bc_switch_slots;

// Version of this interface. A caller compares it with BC_INTERFACE_VERSION.
BC_API int32_t bc_interface_version(void) BC_NOEXCEPT;

// Timing -----------------------------------------------------------------------------------

BC_API int32_t bc_slot_kind(const bc_timing* timing, int64_t slot, int32_t* kind) BC_NOEXCEPT;
BC_API int32_t bc_report_slot(const bc_timing* timing, int64_t measured_slot,
                              int64_t* slot) BC_NOEXCEPT;
BC_API int32_t bc_ack_slot(const bc_timing* timing, int64_t data_slot,
                           int64_t* slot) BC_NOEXCEPT;
BC_API int32_t bc_uplink_data_slot(const bc_timing* timing, int64_t grant_slot,
                                   int64_t* slot) BC_NOEXCEPT;
BC_API int32_t bc_use_slot(const bc_timing* timing, int64_t ack_slot,
                           int64_t* slot) BC_NOEXCEPT;

// Slots of a beam change for a measurement in slot 0. decision_ms is the time from the report
// to the decision, and 0 for P0.
BC_API int32_t bc_derive_switch(const bc_timing* timing, double decision_ms,
                                bc_switch_slots* slots) BC_NOEXCEPT;

// First slot with the new beam. active is 0 if MAC CE must activate the beam first.
BC_API int32_t bc_apply_slot(const bc_timing* timing, int64_t measured_slot, int32_t policy,
                             int32_t active, int64_t* slot) BC_NOEXCEPT;

// Deadline rule: late is 1 if the decision was made less than margin_ms before the beam is used.
BC_API int32_t bc_is_late(const bc_timing* timing, double margin_ms, int64_t decided_slot,
                          int64_t apply_slot, int32_t* late) BC_NOEXCEPT;

// Slot timer -------------------------------------------------------------------------------
//
// The caller reads the clock, and passes the time in. The start of each slot is calculated from
// the first one, and not from the slot before, so delays never add up. A slot that has passed
// is not repeated: the timer goes on with the current slot, and reports how many were missed.

// State of one timer. It belongs to the caller, and is written by the functions below only.
typedef struct {
    int64_t start_ns;             // start of slot 0
    int64_t slot_ns;
    int64_t decision_slots;       // one beam decision in this number of slots
    int64_t budget_ns;            // longest work in one slot, counted from its start
    int64_t next_slot;            // first slot that has not been reported
    int64_t current_start_ns;     // start of the slot that was reported last
    int64_t ticks;                // reported slots
    int64_t missed_slots;
    int64_t overruns;             // slots whose work ended after the budget
    int64_t largest_lateness_ns;  // from the start of a slot to its tick
    int64_t largest_work_ns;      // from the start of a slot to the end of its work
} bc_slot_timer;

typedef struct {
    int64_t slot;            // counted from the start of the timer
    int64_t start_ns;
    int64_t lateness_ns;
    int64_t missed;          // slots that passed since the last tick without one
    int64_t decision_slot;   // newest decision time since the last tick, or -1. It is smaller
                             // than slot if the slot of the decision was missed
    int32_t frame;           // system frame number, 0 to 1023
    int32_t slot_in_frame;
    int32_t kind;            // BC_DOWNLINK, BC_SPECIAL, or BC_UPLINK
} bc_slot_event;

BC_API int32_t bc_slot_timer_start(const bc_timing* timing, int64_t start_ns,
                                   int64_t decision_slots, int64_t budget_ns,
                                   bc_slot_timer* timer) BC_NOEXCEPT;

// Time until the next slot starts, or 0 if it has started.
BC_API int32_t bc_slot_timer_wait(const bc_slot_timer* timer, int64_t now_ns,
                                  int64_t* wait_ns) BC_NOEXCEPT;

// Start of the work of a slot. BC_ERR_NOT_DUE if the next slot has not started.
BC_API int32_t bc_slot_timer_tick(bc_slot_timer* timer, const bc_timing* timing, int64_t now_ns,
                                  bc_slot_event* event) BC_NOEXCEPT;

// End of the work of a slot. overrun is 1 if it took longer than the budget.
BC_API int32_t bc_slot_timer_finish(bc_slot_timer* timer, int64_t now_ns,
                                    int32_t* overrun) BC_NOEXCEPT;

// Slot count for a slot indication of the PHY, which has the frame number and the slot in it.
// The frame number repeats every 10.24 s, so the count nearest to the expected one is used.
BC_API int32_t bc_unwrap_slot(const bc_timing* timing, int64_t expected_slot, int32_t frame,
                              int32_t slot_in_frame, int64_t* slot) BC_NOEXCEPT;

// GRU forecast -----------------------------------------------------------------------------

// Trained network. The arrays belong to the caller, with the rows one after the other.
typedef struct {
    int32_t units;
    int32_t dense_units;
    const float* input;        // 129 x 3 units: reset gate, update gate, new state
    const float* input_bias;   // 3 units
    const float* state;        // units x 3 units
    const float* state_bias;   // 3 units
    const float* dense;        // (units + 1) x dense units. The last row is the horizon
    const float* dense_bias;   // dense units
    const float* out;          // dense units x 128: 64 means and 64 log variances
    const float* out_bias;     // 128
    float mean_offset_dbm;
    float mean_scale_db;
    float calibration;         // factor for all deviations
    float min_std_db;
    float max_std_db;
} bc_gru;

// Number of float values that bc_gru_forecast needs as work space, or a negative error code.
BC_API int64_t bc_gru_work_size(const bc_gru* gru) BC_NOEXCEPT;

// Mean in dBm and deviation in dB of 64 beams. history has steps x 129 values, with the oldest
// measurement first. work must not be shared by two threads.
BC_API int32_t bc_gru_forecast(const bc_gru* gru, const float* history, int32_t steps,
                               float horizon_s, float* work, int64_t work_size,
                               float* mean_dbm, float* std_db) BC_NOEXCEPT;

// Beam probability -------------------------------------------------------------------------

// Corrects ln(p / (1 - p)) of a share p of samples. Fitted once per model (M1.5).
typedef struct {
    double top1_slope, top1_offset;
    double top4_slope, top4_offset;
} bc_probability_calibration;

// Calibrated probability that the beam with the highest mean, or one of the four highest, is
// the best. usable holds 64 values, and beams with 0 are left out. normals holds normal random
// values, samples x 64. shortlist gets the four beams, highest mean first, or -1.
BC_API int32_t bc_beam_probability(const float* mean_dbm, const float* std_db,
                                   const uint8_t* usable, const double* normals,
                                   int32_t samples, const bc_probability_calibration* calibration,
                                   int32_t* shortlist, double* top1, double* top4) BC_NOEXCEPT;

#ifdef __cplusplus
}
#endif
#endif
