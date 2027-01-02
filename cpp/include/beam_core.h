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

#define BC_INTERFACE_VERSION 3  // raised with every change of a structure or function
#define BC_BEAMS 64
#define BC_GRU_INPUTS 129       // 64 values, 64 mask values, and the time
#define BC_SYMBOLS_PER_SLOT 14
#define BC_MAX_PATTERN 16       // slots in one TDD period
#define BC_MAX_SLOT ((int64_t)1 << 40)  // more than 4 years of 0.125 ms. Prevents overflow
#define BC_FRAMES 1024          // the system frame number (SFN) starts again after this
#define BC_SHORTLIST 4
#define BC_ACTIVE_BEAMS 8       // that a DCI can select
#define BC_MAX_ORDERS 8         // sets of active beams that are ordered, and not in use yet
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

// Beam decision (M1.7, docs/specs/policy.md and docs/specs/measurement.md) -----------------
//
// One call of bc_decide for each user every 20 ms. Each user has a state of its own, so several
// threads can decide for different users at the same time.

// In the order of the numbers in the messages (beam_messages.h)
enum {
    BC_KEEP = 0, BC_DIRECT = 1, BC_PROBE = 2, BC_SEARCH = 3, BC_LATE = 4, BC_AI_OFF = 5,
    BC_MODEL_CHECK = 6, BC_INVALID = 7, BC_NOT_SECURE = 8
};

// Settings of one policy, filled from configs/policy, radio, and predictor.
typedef struct {
    int32_t policy;               // BC_P0 to BC_P2. BC_P3 follows with the secrecy table
    int32_t extended;             // 1: an unsure decision may ask for a measurement
    int32_t ai_enabled;           // 0: a person has switched the AI off
    int32_t columns;              // beams in one row of the codebook
    int32_t active_beams;         // at most BC_ACTIVE_BEAMS
    int32_t wide_of[BC_BEAMS];    // wide beam that covers each narrow beam
    double switching_margin_db;
    double wide_beam_margin_db;   // for P0-SSB between two searches
    double decision_margin_ms;    // T2
    double top1_limit;
    double top4_limit;
    double known_beam_ms;         // a beam is known for this time after its report
    int64_t target_slots;         // from a decision to the target of its first forecast
    int64_t extra_slots;          // from a decision to the measurement that it asks for
    float max_mean_dbm;           // limits of a valid forecast
    float min_std_db;
    float max_std_db;
} bc_policy;

typedef struct {
    int64_t target_slot;
    float mean_dbm[BC_BEAMS];
    float std_db[BC_BEAMS];
} bc_forecast;

// Reported beams, strongest first. count is 0 if the report was lost.
typedef struct {
    int64_t slot;
    int32_t count;
    int32_t beams[BC_BEAMS];      // narrow beams, or numbers of wide beams
    double rsrp_dbm[BC_BEAMS];
} bc_report;

typedef struct {
    int32_t symbols;              // downlink symbols that it takes
    int32_t has_wide;             // 0 for an exhaustive search
    bc_report wide;
    bc_report narrow;
} bc_search;

// Set of active beams that the device can use from first_slot on
typedef struct {
    int64_t first_slot;
    int32_t count;
    int32_t beams[BC_ACTIVE_BEAMS];
} bc_active_set;

// What lasts from one decision to the next. It belongs to the caller, and only bc_decide writes
// it. To start a user, set all bytes to 0, and then beam.
typedef struct {
    int32_t beam;                            // in use
    int32_t has_pending;                     // 1: a beam is ordered, and not in use yet
    int32_t pending;
    int32_t last_report_count;
    int32_t last_report[BC_SHORTLIST];       // strongest beams of the last report
    int64_t pending_slot;                    // first slot with the pending beam
    int64_t reported_after[BC_BEAMS];        // slot of the last report + 1, or 0 if none
    int64_t wide_reported_after[BC_BEAMS];
    bc_active_set active;                    // count 0: the neighbours of the beam, as for P0
    int32_t ordered_count;
    int32_t forecast_count;
    bc_active_set ordered[BC_MAX_ORDERS];    // oldest order first
    int64_t forecasts_ready;                 // slot from which on these could be used
    bc_forecast forecasts[2];                // newest ones: next interval, and reserve
} bc_beam_state;

// Input of one decision. Pointers may be null if there is no such input.
typedef struct {
    int64_t slot;                  // start of a TDD period
    int64_t ready_slot;            // from which on the forecasts can be used
    const bc_search* search;       // null between two measurements
    const bc_report* ssb;          // wide beams, for P0-SSB between two searches only
    const bc_forecast* forecasts;  // next interval, and reserve
    int32_t forecast_count;        // 0 if they did not arrive
    int32_t model_failed;          // 1 after a failed model check
    const double* normals;         // samples x 64 normal random values
    int32_t samples;               // 0 in the main setting: the probabilities are left out
    int32_t extra_kind;            // BC_PROBE or BC_SEARCH if extra is given
    const bc_search* extra;        // result of the measurement that this decision asked for
    bc_probability_calibration calibration;
} bc_decision_input;

typedef struct {
    int64_t apply_slot;            // first slot with the beam
    int32_t beam;
    int32_t reason;                // BC_KEEP to BC_INVALID
    int32_t active_beams[BC_ACTIVE_BEAMS];  // filled with -1
    int32_t shortlist[BC_SHORTLIST];        // highest mean first, filled with -1
    int32_t symbols;               // downlink symbols of all measurements
    int32_t measure;               // BC_PROBE or BC_SEARCH if a measurement is needed, or 0
    int32_t measure_beams[BC_SHORTLIST];    // for BC_PROBE, filled with -1
    int64_t measure_slot;
    double top1;                   // 0 without a forecast, or without samples
    double top4;
} bc_decision;

// Guardrail 1: valid is 1 if all values are numbers within their limits, for expected_slot.
BC_API int32_t bc_check_forecast(const bc_policy* policy, const bc_forecast* forecast,
                                 int64_t expected_slot, int32_t* valid) BC_NOEXCEPT;

// Decision for the next interval, and the new state.
//
// In the extended setting, the decision can need a measurement. measure is then not 0, the state
// is unchanged, and the current beam stays in use. The same call again, with the result in
// extra, completes the decision. The function therefore never waits.
BC_API int32_t bc_decide(const bc_timing* timing, const bc_policy* policy,
                         const bc_decision_input* input, bc_beam_state* state,
                         bc_decision* decision) BC_NOEXCEPT;

// Guardrail 2: compares the errors of a model with the deviation that it states.
typedef struct {
    int32_t window;                // measurement periods
    int32_t failures;              // windows in a row outside of the limits
    double min_std;
    double max_std;
} bc_model_limits;

// One state for each model, over all users. Set all bytes to 0 to start, or to switch a failed
// model on again, which only a person may do.
typedef struct {
    int32_t periods;               // in the current window
    int32_t outside;               // windows in a row outside of the limits
    int32_t failed;
    int32_t windows;               // complete ones
    int64_t values;
    double total;
    double squares;
    double window_std;             // of the last complete window
} bc_model_state;

// Errors of one measurement period: reported minus forecast RSRP, divided by the square root of
// the variance of the forecast plus that of the measurement. An error that is not a number
// makes its window fail. Without an error, as after a lost report, nothing changes.
BC_API int32_t bc_model_check_update(const bc_model_limits* limits, const double* errors,
                                     int32_t count, bc_model_state* state) BC_NOEXCEPT;

#ifdef __cplusplus
}
#endif
#endif
