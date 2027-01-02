// Author: Rajib Dash
//
// Beam decision of P0, P0-SSB, P1, and P2 (docs/specs/policy.md, docs/specs/measurement.md). The
// rules are those of src/secure_isac/policies, and both must give equal results.
//
// bc_decide works on a copy of the state, and writes it back only if the decision is complete.
#include <algorithm>
#include <cmath>
#include <cstdlib>

#include "beam_core.h"
#include "contract.hpp"

namespace {

// Beams in the order in which they are preferred
struct BeamList {
    int32_t count = 0;
    int32_t beams[BC_BEAMS];

    void add(int32_t beam) {
        BM_EXPECT(count < BC_BEAMS);
        beams[count++] = beam;
    }
    bool contains(int32_t beam) const {
        return std::find(beams, beams + count, beam) != beams + count;
    }
};

// Checks of the input ----------------------------------------------------------------------

bool flag(int32_t value) { return value == 0 || value == 1; }
bool beam_valid(int32_t beam) { return beam >= 0 && beam < BC_BEAMS; }
bool slot_valid(int64_t slot) { return slot >= 0 && slot <= BC_MAX_SLOT; }
bool not_negative(double value) { return value >= 0.0 && std::isfinite(value); }

bool beams_valid(const int32_t* beams, int32_t count, int32_t longest) {
    return count >= 0 && count <= longest && std::all_of(beams, beams + count, beam_valid);
}

int32_t check(const bc_policy& p) {
    if (p.policy < BC_P0 || p.policy > BC_P2) return BC_ERR_POLICY;
    if (!flag(p.extended) || !flag(p.ai_enabled) || p.columns < 1 || BC_BEAMS % p.columns != 0 ||
        p.active_beams < 1 || p.active_beams > BC_ACTIVE_BEAMS ||
        !std::all_of(p.wide_of, p.wide_of + BC_BEAMS, beam_valid)) {
        return BC_ERR_CONFIG;
    }
    for (double value : {p.switching_margin_db, p.wide_beam_margin_db, p.decision_margin_ms,
                         p.top1_limit, p.top4_limit, p.known_beam_ms}) {
        if (!not_negative(value)) return BC_ERR_CONFIG;
    }
    if (p.target_slots < 0 || p.target_slots > BC_MAX_SYMBOLS || p.extra_slots < 0 ||
        p.extra_slots > BC_MAX_SYMBOLS) {
        return BC_ERR_CONFIG;
    }
    return BC_OK;
}

// A report names each beam once, strongest first
bool valid(const bc_report& r) {
    if (!slot_valid(r.slot) || !beams_valid(r.beams, r.count, BC_BEAMS)) return false;
    uint64_t seen = 0;
    for (int32_t i = 0; i < r.count; ++i) {
        const uint64_t bit = uint64_t{1} << r.beams[i];
        if ((seen & bit) || !std::isfinite(r.rsrp_dbm[i])) return false;
        if (i > 0 && r.rsrp_dbm[i] > r.rsrp_dbm[i - 1]) return false;
        seen |= bit;
    }
    return true;
}

bool valid(const bc_search& s) {
    return s.symbols >= 0 && s.symbols <= BC_MAX_SYMBOLS && flag(s.has_wide) && valid(s.narrow) &&
           (!s.has_wide || valid(s.wide));
}

bool valid(const bc_active_set& a) { return beams_valid(a.beams, a.count, BC_ACTIVE_BEAMS); }

bool valid(const bc_beam_state& s) {
    return beam_valid(s.beam) && flag(s.has_pending) &&
           (!s.has_pending || (beam_valid(s.pending) && slot_valid(s.pending_slot))) &&
           beams_valid(s.last_report, s.last_report_count, BC_SHORTLIST) && valid(s.active) &&
           s.ordered_count >= 0 && s.ordered_count <= BC_MAX_ORDERS &&
           std::all_of(s.ordered, s.ordered + s.ordered_count,
                       [](const bc_active_set& a) { return valid(a); }) &&
           s.forecast_count >= 0 && s.forecast_count <= 2 && slot_valid(s.forecasts_ready);
}

int32_t check(const bc_policy& p, const bc_decision_input& in) {
    if ((in.forecast_count > 0 && !in.forecasts) || (in.samples > 0 && !in.normals)) {
        return BC_ERR_NULL;
    }
    if (in.forecast_count < 0 || in.forecast_count > 2 || in.samples < 0 ||
        in.samples > BC_MAX_SAMPLES) {
        return BC_ERR_SIZE;
    }
    if (!slot_valid(in.ready_slot) || !flag(in.model_failed)) return BC_ERR_INPUT;
    if (in.search && !valid(*in.search)) return BC_ERR_INPUT;
    // Only P0-SSB follows the wide beams between two searches
    if (in.ssb && (p.policy != BC_P0_SSB || !valid(*in.ssb))) return BC_ERR_INPUT;
    if (in.extra && (!p.extended || !valid(*in.extra))) return BC_ERR_INPUT;
    // The extended setting decides by the probabilities
    if (p.policy >= BC_P1 && p.extended && in.samples == 0) return BC_ERR_SIZE;
    return BC_OK;
}

// State ------------------------------------------------------------------------------------

// A pending beam comes into use in its slot
void move_to(bc_beam_state& s, int64_t slot) {
    if (s.has_pending && slot >= s.pending_slot) {
        s.beam = s.pending;
        s.has_pending = s.pending = 0;
        s.pending_slot = 0;
    }
}

void order(bc_beam_state& s, int32_t beam, int64_t slot) {
    s.has_pending = 1;
    s.pending = beam;
    s.pending_slot = slot;
}

void remember(int64_t* reported_after, const bc_report& r) {
    for (int32_t i = 0; i < r.count; ++i) reported_after[r.beams[i]] = r.slot + 1;
}

void add_search(bc_beam_state& s, const bc_search& found) {
    remember(s.reported_after, found.narrow);
    if (found.has_wide) remember(s.wide_reported_after, found.wide);
    s.last_report_count = std::min(found.narrow.count, BC_SHORTLIST);
    std::copy_n(found.narrow.beams, s.last_report_count, s.last_report);
}

// The newest set of active beams that the device can use in this slot
void use_ordered(bc_beam_state& s, int64_t slot) {
    int32_t left = 0;
    for (int32_t i = 0; i < s.ordered_count; ++i) {
        if (s.ordered[i].first_slot <= slot) {
            s.active = s.ordered[i];
        } else {
            s.ordered[left++] = s.ordered[i];
        }
    }
    s.ordered_count = left;
}

// The beam itself and the nearest ones in its row. Of two at the same distance, the higher ID
BeamList neighbours(const bc_policy& p, int32_t beam) {
    BeamList found;
    const int32_t row = beam - beam % p.columns, end = row + p.columns;
    found.add(beam);
    for (int32_t d = 1; d < p.columns; ++d) {
        for (int32_t b : {beam + d, beam - d}) {
            if (b >= row && b < end && found.count < p.active_beams) found.add(b);
        }
    }
    return found;
}

// Beams that a DCI can select, the one in use first
BeamList active_beams(const bc_policy& p, const bc_beam_state& s) {
    if (s.active.count == 0) return neighbours(p, s.beam);
    BeamList found;
    found.add(s.beam);
    for (int32_t i = 0; i < s.active.count && found.count < p.active_beams; ++i) {
        if (s.active.beams[i] != s.beam) found.add(s.active.beams[i]);
    }
    return found;
}

// A beam is known after a report of itself, or of the wide beam that covers it
bool known(const bc_policy& p, const bc_beam_state& s, double oldest, int32_t beam) {
    const auto recent = [&](int64_t after) {
        return after > 0 && static_cast<double>(after - 1) >= oldest;
    };
    return recent(s.reported_after[beam]) || recent(s.wide_reported_after[p.wide_of[beam]]);
}

// Output -----------------------------------------------------------------------------------

void fill(int32_t* output, int32_t length, const int32_t* beams, int32_t count) {
    for (int32_t i = 0; i < length; ++i) output[i] = i < count ? beams[i] : -1;
}

// P0 and P0-SSB ----------------------------------------------------------------------------

// Strongest reported beam, if it is better by the margin or if the current one is missing
int32_t strongest(const bc_report& r, int32_t current, double margin_db) {
    if (r.count == 0) return current;
    for (int32_t i = 0; i < r.count; ++i) {
        if (r.beams[i] == current && r.rsrp_dbm[0] - r.rsrp_dbm[i] < margin_db) return current;
    }
    return r.beams[0];
}

// Beam in the same row under a wide beam that is stronger than that of the current beam
int32_t follow_wide_beam(const bc_policy& p, const bc_report& ssb, int32_t current) {
    const int32_t covering = p.wide_of[current];
    const int32_t best = strongest(ssb, covering, p.wide_beam_margin_db);
    if (best == covering) return current;
    const int32_t row = current - current % p.columns;
    int32_t nearest = -1;
    for (int32_t b = row; b < row + p.columns; ++b) {
        if (p.wide_of[b] == best &&
            (nearest < 0 || std::abs(b - current) < std::abs(nearest - current))) {
            nearest = b;
        }
    }
    return nearest;  // -1 if the codebook has no such wide beam
}

int32_t decide_conventional(const bc_timing& t, const bc_policy& p, int32_t policy,
                            const bc_decision_input& in, bc_beam_state& s, bc_decision& d) {
    move_to(s, in.slot);
    if (in.search) add_search(s, *in.search);
    const BeamList active = neighbours(p, s.beam);

    d.beam = s.beam;
    d.reason = BC_KEEP;
    if (s.has_pending) {  // a new measurement does not restart an activation
        d.beam = s.pending;
        d.apply_slot = s.pending_slot;
    } else {
        if (in.search) {
            d.beam = strongest(in.search->narrow, s.beam, p.switching_margin_db);
        } else if (in.ssb) {
            d.beam = follow_wide_beam(p, *in.ssb, s.beam);
            if (d.beam < 0) return BC_ERR_INPUT;
        }
        const int32_t status =
            bc_apply_slot(&t, in.slot, policy, active.contains(d.beam), &d.apply_slot);
        if (status != BC_OK) return status;
        if (d.beam != s.beam) {
            d.reason = BC_DIRECT;
            order(s, d.beam, d.apply_slot);
        }
    }
    fill(d.active_beams, BC_ACTIVE_BEAMS, active.beams, active.count);
    fill(d.shortlist, BC_SHORTLIST, s.last_report, s.last_report_count);
    d.symbols = in.search ? in.search->symbols : 0;
    return BC_OK;
}

// P1 and P2 --------------------------------------------------------------------------------

// Forecast for the interval, and the reason if it is not the newest one
int32_t usable_forecast(const bc_timing& t, const bc_policy& p, const bc_decision_input& in,
                        const bc_beam_state& s, int64_t apply, const bc_forecast** found,
                        int32_t* reason) {
    const int64_t target = in.slot + p.target_slots;
    int32_t late = 0, old_late = 0, usable = 0;
    int32_t status = bc_is_late(&t, p.decision_margin_ms, in.ready_slot, apply, &late);
    if (status == BC_OK) {
        status = bc_is_late(&t, p.decision_margin_ms, s.forecasts_ready, apply, &old_late);
    }
    if (status != BC_OK) return status;

    *reason = BC_KEEP;
    if (!late && in.forecast_count > 0) {
        status = bc_check_forecast(&p, in.forecasts, target, &usable);
        if (status != BC_OK || usable) {
            *found = in.forecasts;
            return status;
        }
    }
    // A forecast that never arrived is a missed deadline too
    *reason = late || in.forecast_count == 0 ? BC_LATE : BC_INVALID;
    *found = nullptr;
    // A very slow model has not finished the older forecast either
    for (int32_t i = 0; !old_late && i < s.forecast_count && !*found; ++i) {
        status = bc_check_forecast(&p, &s.forecasts[i], target, &usable);
        if (status != BC_OK) return status;
        if (usable) *found = &s.forecasts[i];
    }
    return BC_OK;
}

// All beams, highest mean first. Of two equal beams, the one with the lower ID comes first
BeamList by_mean(const bc_forecast& f) {
    BeamList all;
    for (int32_t b = 0; b < BC_BEAMS; ++b) all.add(b);
    std::sort(all.beams, all.beams + BC_BEAMS, [&f](int32_t a, int32_t b) {
        return f.mean_dbm[a] != f.mean_dbm[b] ? f.mean_dbm[a] > f.mean_dbm[b] : a < b;
    });
    return all;
}

// Order the next set of active beams: the best beam, and the best ones that the device knows
int32_t order_activation(const bc_timing& t, const bc_policy& p, int64_t slot, int64_t apply,
                         const BeamList& ranking, bc_beam_state& s) {
    if (s.ordered_count == BC_MAX_ORDERS) return BC_ERR_SIZE;
    bc_active_set& next = s.ordered[s.ordered_count++];
    // nearbyint rounds a half to the even number, as round does in Python
    next.first_slot =
        apply + static_cast<int64_t>(std::nearbyint(t.inactive_extra_ms / t.slot_ms));
    next.count = 0;
    const double oldest = static_cast<double>(slot) - p.known_beam_ms / t.slot_ms;
    for (int32_t i = 0; i < ranking.count && next.count < p.active_beams; ++i) {
        const int32_t b = ranking.beams[i];
        if (i == 0 || known(p, s, oldest, b)) next.beams[next.count++] = b;
    }
    return BC_OK;
}

// Extended setting: measure before a change if the forecast is not sure enough. usable holds the
// active beams, highest mean first.
int32_t confirm(const bc_timing& t, const bc_policy& p, const bc_decision_input& in,
                const bc_forecast& f, const BeamList& ranking, const BeamList& usable,
                bc_beam_state& s, bc_decision& d) {
    double top1 = d.top1, top4 = d.top4;
    if (usable.beams[0] != ranking.beams[0]) {
        // The probabilities of all 64 beams do not fit if the best of them is not active
        uint8_t mask[BC_BEAMS] = {};
        for (int32_t i = 0; i < usable.count; ++i) mask[usable.beams[i]] = 1;
        int32_t ignored[BC_SHORTLIST];
        const int32_t status = bc_beam_probability(f.mean_dbm, f.std_db, mask, in.normals,
                                                   in.samples, &in.calibration, ignored, &top1,
                                                   &top4);
        if (status != BC_OK) return status;
    }
    d.beam = usable.beams[0];
    d.reason = BC_DIRECT;
    if (top1 >= p.top1_limit) return in.extra ? BC_ERR_INPUT : BC_OK;

    d.reason = top4 >= p.top4_limit ? BC_PROBE : BC_SEARCH;
    const int32_t probed = std::min(usable.count, BC_SHORTLIST);
    if (!in.extra) {
        d.beam = s.beam;  // until the result arrives
        d.measure = d.reason;
        d.measure_slot = in.slot + p.extra_slots;
        if (d.reason == BC_PROBE) fill(d.measure_beams, BC_SHORTLIST, usable.beams, probed);
        return BC_OK;
    }
    if (in.extra_kind != d.reason) return BC_ERR_INPUT;
    const bc_report& report = in.extra->narrow;
    d.beam = s.beam;
    int32_t cost = in.extra->symbols;
    if (d.reason == BC_PROBE) {
        for (int32_t i = 0; i < report.count; ++i) {  // only the beams that were asked for
            if (std::find(usable.beams, usable.beams + probed, report.beams[i]) ==
                usable.beams + probed) {
                return BC_ERR_INPUT;
            }
        }
        remember(s.reported_after, report);
        if (report.count > 0) d.beam = report.beams[0];
        cost = probed;
    } else {
        // A stronger beam that is not active is activated by the next decisions
        add_search(s, *in.extra);
        for (int32_t i = 0; i < report.count; ++i) {
            if (usable.contains(report.beams[i])) {
                d.beam = report.beams[i];
                break;
            }
        }
    }
    d.symbols += cost;
    if (cost > 0) d.apply_slot = in.slot + p.extra_slots + t.conventional_use_slot;
    return BC_OK;
}

int32_t decide_predicted(const bc_timing& t, const bc_policy& p, const bc_decision_input& in,
                         const bc_beam_state& before, bc_beam_state& s, bc_decision& d) {
    int32_t status = bc_apply_slot(&t, in.slot, p.policy, 1, &d.apply_slot);
    if (status != BC_OK) return status;
    const int64_t apply = d.apply_slot;
    move_to(s, in.slot);
    use_ordered(s, apply);
    if (in.search) add_search(s, *in.search);
    const BeamList active = active_beams(p, s);

    const bc_forecast* forecast = nullptr;
    status = usable_forecast(t, p, in, before, apply, &forecast, &d.reason);
    if (status != BC_OK) return status;
    // Also a late forecast is kept: its second part is the reserve of the next decision
    s.forecast_count = in.forecast_count;
    std::copy_n(in.forecasts, in.forecast_count, s.forecasts);
    s.forecasts_ready = in.ready_slot;

    d.beam = s.beam;
    d.symbols = in.search ? in.search->symbols : 0;
    fill(d.active_beams, BC_ACTIVE_BEAMS, active.beams, active.count);
    fill(d.shortlist, BC_SHORTLIST, nullptr, 0);
    bool extra_used = false;
    if (forecast) {
        const BeamList ranking = by_mean(*forecast);
        fill(d.shortlist, BC_SHORTLIST, ranking.beams, BC_SHORTLIST);
        status = order_activation(t, p, in.slot, apply, ranking, s);
        if (status != BC_OK) return status;
        BeamList usable;
        for (int32_t b : ranking.beams) {
            if (active.contains(b)) usable.add(b);
        }
        BM_EXPECT(usable.count == active.count);
        const int32_t best = usable.beams[0];
        const double gain = static_cast<double>(forecast->mean_dbm[best]) -
                            static_cast<double>(forecast->mean_dbm[s.beam]);
        const bool change = best != s.beam && gain >= p.switching_margin_db;
        if (in.samples > 0) {
            uint8_t all[BC_BEAMS];
            std::fill_n(all, BC_BEAMS, uint8_t{1});
            int32_t ignored[BC_SHORTLIST];
            status = bc_beam_probability(forecast->mean_dbm, forecast->std_db, all, in.normals,
                                         in.samples, &in.calibration, ignored, &d.top1, &d.top4);
            if (status != BC_OK) return status;
        }
        if (change) d.beam = best;
        if (d.reason == BC_KEEP && change) {
            d.reason = BC_DIRECT;
            if (p.extended) {
                status = confirm(t, p, in, *forecast, ranking, usable, s, d);
                if (status != BC_OK) return status;
                extra_used = in.extra != nullptr;
            }
        }
    }
    if (in.extra && !extra_used) return BC_ERR_INPUT;  // this decision did not ask for it
    if (d.beam != s.beam) order(s, d.beam, d.apply_slot);
    return BC_OK;
}

// Rule of P0. Between two searches it keeps the beam, so it starts with the next one
int32_t decide_without_model(const bc_timing& t, const bc_policy& p, const bc_decision_input& in,
                             bc_beam_state& s, bc_decision& d) {
    const int32_t status = decide_conventional(t, p, BC_P0, in, s, d);
    // The beams of P0 replace the active ones, and an old forecast must not be used later
    s.active.count = s.ordered_count = s.forecast_count = 0;
    d.reason = p.ai_enabled ? BC_MODEL_CHECK : BC_AI_OFF;
    return status;
}

}  // namespace

int32_t bc_decide(const bc_timing* timing, const bc_policy* policy, const bc_decision_input* input,
                  bc_beam_state* state, bc_decision* decision) noexcept {
    if (!timing || !policy || !input || !state || !decision) return BC_ERR_NULL;
    int32_t status = check(*policy);
    if (status == BC_OK) status = check(*policy, *input);
    if (status != BC_OK) return status;
    if (!valid(*state)) return BC_ERR_INPUT;

    bc_beam_state after = *state;
    bc_decision found{};
    fill(found.measure_beams, BC_SHORTLIST, nullptr, 0);
    if (policy->policy <= BC_P0_SSB) {
        status = decide_conventional(*timing, *policy, policy->policy, *input, after, found);
    } else if (!policy->ai_enabled || input->model_failed) {
        status = decide_without_model(*timing, *policy, *input, after, found);
    } else {
        status = decide_predicted(*timing, *policy, *input, *state, after, found);
    }
    if (status != BC_OK) return status;
    if (found.measure == 0) *state = after;
    *decision = found;
    return BC_OK;
}
