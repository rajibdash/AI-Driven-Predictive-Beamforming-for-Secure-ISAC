// Author: Rajib Dash
//
// Setup of a device from a received RRCReconfiguration, as in device_setup.py.
//
// Every number in the message that names a signal, set, or report is followed to its definition.
// A missing, doubled, or contradicting definition refuses the whole message, as a device with half
// a setup would report beams that the base station does not know.
#include <cstdint>

#include "beam_messages.h"
#include "contract.hpp"
#include "rrc_table.hpp"

namespace {

using namespace rrc;

struct Place {
    int32_t group;  // -1: a field of the first release
    int32_t index;
};
#include "rrc_places.inc"

constexpr int32_t kOffsets[7] = {0, 1, 2, 3, 4, 16, 24};  // slots of aperiodicTriggeringOffset
constexpr int32_t kSignals = 192, kSets = 64, kSsbSets = 64, kConfigs = 112, kReports = 48;
constexpr int32_t kLosses = 64, kSrs = 64, kLastSymbol = 13;

// Part of a decoded message: its definition, and its place in the row of numbers. The row comes
// from bm_rrc_decode, so that it always fits the definition.
struct Part {
    const int64_t* row = nullptr;  // null: this part is missing
    const Node* node = nullptr;
    int32_t at = 0;

    explicit operator bool() const { return row != nullptr; }
    int64_t number() const {
        BM_EXPECT(row != nullptr);  // the caller asks first if the part is there
        return row[at];
    }
    int32_t value() const { return static_cast<int32_t>(number()); }
};

const Node* content_of(const Node* n) {
    while (n->kind == kContaining) n = &node_of(kLinks[n->first]);
    return n;
}

// Place behind a value
int32_t end_of(const int64_t* row, const Node& n, int32_t at) {
    switch (n.kind) {
        case kNull: return at;
        case kBits: return at + 2;
        case kOctets: return at + 1 + static_cast<int32_t>(row[at]);
        case kContaining: return end_of(row, node_of(kLinks[n.first]), at);
        case kChoice: return end_of(row, node_of(kLinks[n.first + row[at]]), at + 1);
        case kList: {
            const Node& item = node_of(kLinks[n.first]);
            int32_t next = at + 1;
            for (int64_t i = 0; i < row[at]; ++i) next = end_of(row, item, next);
            return next;
        }
        case kSeq: {
            const uint64_t present = optional_parts(n) > 0 ? static_cast<uint64_t>(row[at++]) : 0;
            const uint64_t added = n.groups > 0 ? static_cast<uint64_t>(row[at++]) : 0;
            for (int32_t i = 0, k = 0; i < n.parts; ++i) {
                const int32_t link = kLinks[n.first + i];
                if (!optional(link) || flag(present, k++)) at = end_of(row, node_of(link), at);
            }
            for (int32_t i = 0; i < n.groups; ++i) {
                if (flag(added, i)) at = end_of(row, node_of(kLinks[n.first + n.parts + i]), at);
            }
            return at;
        }
        default: return at + 1;
    }
}

// Field of a sequence. Missing if the field or the sequence is missing
Part field(const Part& whole, Place place) {
    if (!whole) return {};
    const int64_t* row = whole.row;
    const Node& n = *content_of(whole.node);
    int32_t at = whole.at;
    const uint64_t present = optional_parts(n) > 0 ? static_cast<uint64_t>(row[at++]) : 0;
    const uint64_t added = n.groups > 0 ? static_cast<uint64_t>(row[at++]) : 0;
    for (int32_t i = 0, k = 0; i < n.parts; ++i) {
        const int32_t link = kLinks[n.first + i];
        const bool here = !optional(link) || flag(present, k++);
        if (place.group < 0 && i == place.index) {
            return here ? Part{row, &node_of(link), at} : Part{};
        }
        if (here) at = end_of(row, node_of(link), at);
    }
    for (int32_t i = 0; i < n.groups; ++i) {
        const Node& group = node_of(kLinks[n.first + n.parts + i]);
        if (i == place.group) {
            return flag(added, i) ? field(Part{row, &group, at}, {-1, place.index}) : Part{};
        }
        if (flag(added, i)) at = end_of(row, group, at);
    }
    return {};
}

// Content of a choice. Missing if another alternative was chosen
Part chosen(const Part& whole, Place place) {
    if (!whole || whole.number() != place.index) return {};
    const Node& n = *content_of(whole.node);
    return {whole.row, &node_of(kLinks[n.first + place.index]), whole.at + 1};
}

// Goes over the entries of a list
class Entries {
public:
    explicit Entries(const Part& list) {
        if (!list) return;
        left_ = list.value();
        next_ = {list.row, &node_of(kLinks[list.node->first]), list.at + 1};
    }
    bool more() const { return left_ > 0; }
    int32_t left() const { return left_; }
    Part take() {
        const Part entry = next_;
        if (--left_ > 0) next_.at = end_of(next_.row, *next_.node, next_.at);
        return entry;
    }

private:
    Part next_;
    int32_t left_ = 0;
};

// Entry of a list, counted from 1, or missing
Part entry(const Part& list, int32_t number) {
    Entries entries(list);
    Part found;
    while (entries.more() && number-- > 0) found = entries.take();
    return number > 0 ? Part{} : found;
}

// Entries of a list by their number. Each number is used at most once
template <int32_t kSize>
class Table {
public:
    bool fill(const Part& list, Place number) {
        if (!list) return false;
        for (Entries entries(list); entries.more();) {
            const Part found = entries.take();
            const int32_t n = field(found, number).value();
            if (n < 0 || n >= kSize || entries_[n]) return false;
            entries_[n] = found;
        }
        return true;
    }
    Part get(int32_t number) const {
        return number >= 0 && number < kSize ? entries_[number] : Part{};
    }

private:
    Part entries_[kSize];
};

class Reader {
public:
    explicit Reader(bm_setup& setup) : setup_(setup) {}

    bool read(const Part& message) {
        const Part first = chosen(chosen(field(message, DL_DCCH_Message_message),
                                         DL_DCCH_MessageType_c1),
                                  DL_DCCH_MessageType_c1_rrcReconfiguration);
        const Part content = chosen(field(first, RRCReconfiguration_criticalExtensions),
                                    RRCReconfiguration_criticalExtensions_rrcReconfiguration);
        const Part group = field(field(content, RRCReconfiguration_IEs_nonCriticalExtension),
                                 RRCReconfiguration_v1530_IEs_masterCellGroup);
        const Part mac = field(group, CellGroupConfig_mac_CellGroupConfig);
        const Part cell = field(field(group, CellGroupConfig_spCellConfig),
                                SpCellConfig_spCellConfigDedicated);
        const Part joint = field(chosen(field(cell, ServingCellConfig_mimoParam_r17),
                                        SetupRelease_setup), MIMOParam_r17_unifiedTCI_StateType_r17);
        if (!mac || !joint ||
            joint.number() != MIMOParam_r17_unifiedTCI_StateType_r17_joint.index) return false;
        const Part pdsch = chosen(field(field(cell, ServingCellConfig_initialDownlinkBWP),
                                        BWP_DownlinkDedicated_pdsch_Config), SetupRelease_setup);
        const Part uplink = field(field(cell, ServingCellConfig_uplinkConfig),
                                  UplinkConfig_initialUplinkBWP);
        const Part csi = chosen(field(cell, ServingCellConfig_csi_MeasConfig), SetupRelease_setup);
        const Part time = field(pdsch, PDSCH_Config_beamAppTime_r17);
        if (!pdsch || !uplink || !csi || !time || !tables(pdsch, uplink, csi)) return false;

        setup_.application_symbols = numbers_PDSCH_Config_beamAppTime_r17[time.number()];
        setup_.sleeps = chosen(field(mac, MAC_CellGroupConfig_drx_Config), SetupRelease_setup)
                            ? 1 : 0;
        if (setup_.application_symbols == 0) return false;
        for (int32_t n = 0; n < BM_MAX_STATES; ++n) {
            if (!state(n, setup_.states[n])) return false;
        }
        return rounds(csi) && wide_report(csi) && sounding(uplink);
    }

private:
    bool tables(const Part& pdsch, const Part& uplink, const Part& csi) {
        const Part states = field(
            chosen(field(pdsch, PDSCH_Config_dl_OrJointTCI_StateList_r17),
                   PDSCH_Config_dl_OrJointTCI_StateList_r17_explicitlist),
            PDSCH_Config_dl_OrJointTCI_StateList_r17_explicitlist_dl_OrJointTCI_StateToAddModList_r17);
        set_list_ = field(csi, CSI_MeasConfig_nzp_CSI_RS_ResourceSetToAddModList);
        if (!signals_.fill(field(csi, CSI_MeasConfig_nzp_CSI_RS_ResourceToAddModList),
                           NZP_CSI_RS_Resource_nzp_CSI_RS_ResourceId) ||
            !sets_.fill(set_list_, NZP_CSI_RS_ResourceSet_nzp_CSI_ResourceSetId) ||
            !ssb_sets_.fill(field(csi, CSI_MeasConfig_csi_SSB_ResourceSetToAddModList),
                            CSI_SSB_ResourceSet_csi_SSB_ResourceSetId) ||
            !configs_.fill(field(csi, CSI_MeasConfig_csi_ResourceConfigToAddModList),
                           CSI_ResourceConfig_csi_ResourceConfigId) ||
            !reports_.fill(field(csi, CSI_MeasConfig_csi_ReportConfigToAddModList),
                           CSI_ReportConfig_reportConfigId) ||
            !states_.fill(states, TCI_State_tci_StateId) ||
            !losses_.fill(field(uplink, BWP_UplinkDedicated_pathlossReferenceRSToAddModList_r17),
                          PathlossReferenceRS_r17_pathlossReferenceRS_Id_r17)) return false;

        // What each CSI-RS is used for
        for (Entries sets(set_list_); sets.more();) {
            const Part set = sets.take();
            const bool beams = static_cast<bool>(field(set, NZP_CSI_RS_ResourceSet_repetition));
            const bool tracking = static_cast<bool>(field(set, NZP_CSI_RS_ResourceSet_trs_Info));
            const int32_t id = field(set, NZP_CSI_RS_ResourceSet_nzp_CSI_ResourceSetId).value();
            for (Entries list(field(set, NZP_CSI_RS_ResourceSet_nzp_CSI_RS_Resources));
                 list.more();) {
                const int32_t n = list.take().value();
                if (!signals_.get(n)) return false;
                for_beams_[n] = for_beams_[n] || beams;
                // The same signal twice in one set counts once.
                if (tracking && tracking_set_[n] != id + 1) {
                    tracking_set_[n] = tracking_set_[n] == 0 ? id + 1 : kSeveral;
                }
            }
        }
        return true;
    }

    // Signal of a QCL-Info, if it is of this kind, and -1 otherwise
    static int32_t source(const Part& info, Place kind) {
        const Part found = chosen(field(info, QCL_Info_referenceSignal), kind);
        return found ? found.value() : -1;
    }

    // SSB of a state that takes all from one SSB (typeC and typeD), and -1 for any other
    int32_t ssb_of(int32_t number) const {
        const Part found = states_.get(number);
        const Part first = field(found, TCI_State_qcl_Type1);
        const Part second = field(found, TCI_State_qcl_Type2);
        if (!second || kind(first) != QCL_Info_qcl_Type_typeC.index ||
            kind(second) != QCL_Info_qcl_Type_typeD.index) return -1;
        const int32_t ssb = source(first, QCL_Info_referenceSignal_ssb);
        return source(second, QCL_Info_referenceSignal_ssb) == ssb ? ssb : -1;
    }
    static int32_t kind(const Part& info) { return field(info, QCL_Info_qcl_Type).value(); }

    // TS 38.214, 5.1.5: the two forms that this study uses
    bool state(int32_t number, bm_state& out) const {
        out = {};
        out.ssb = -1;
        const Part found = states_.get(number);
        if (!found) return true;  // not used
        const Part loss_number = field(found, TCI_State_pathlossReferenceRS_Id_r17);
        if (!loss_number) return false;
        const Part loss = chosen(field(losses_.get(loss_number.value()),
                                       PathlossReferenceRS_r17_referenceSignal_r17),
                                 PathlossReferenceRS_r17_referenceSignal_r17_ssb_Index);
        if (!loss) return false;
        out.path_loss = loss.value();
        out.resource = -1;
        out.ssb = ssb_of(number);
        if (out.ssb >= 0) return true;

        const Part first = field(found, TCI_State_qcl_Type1);
        const Part second = field(found, TCI_State_qcl_Type2);
        if (!second || kind(first) != QCL_Info_qcl_Type_typeA.index ||
            kind(second) != QCL_Info_qcl_Type_typeD.index) return false;
        const int32_t tracking = source(first, QCL_Info_referenceSignal_csi_rs);
        out.resource = source(second, QCL_Info_referenceSignal_csi_rs);
        if (tracking < 0 || out.resource < 0 || !for_beams_[out.resource] ||
            tracking_set_[tracking] <= 0) return false;
        int32_t origin = -1;
        Entries list(field(sets_.get(tracking_set_[tracking] - 1),
                           NZP_CSI_RS_ResourceSet_nzp_CSI_RS_Resources));
        if (list.left() != 2 && list.left() != BM_MAX_TRACKING) return false;
        while (list.more()) {
            const int32_t n = list.take().value();
            const Part from = field(signals_.get(n), NZP_CSI_RS_Resource_qcl_InfoPeriodicCSI_RS);
            if (!from || (origin >= 0 && from.value() != origin)) return false;
            origin = from.value();
            out.tracking[out.tracking_count++] = n;
        }
        out.ssb = ssb_of(origin);
        bm_state unused;
        return out.ssb >= 0 && state(origin, unused);
    }

    struct Report {
        Part timing, source;
        int32_t beams = 0;
    };

    // Settings of a report, its source, and the number of beams
    bool report(int32_t number, Place when, Place quantity, Report& out) const {
        const Part found = reports_.get(number);
        if (!found || !chosen(field(found, CSI_ReportConfig_reportQuantity), quantity)) return false;
        const Part single = chosen(field(found, CSI_ReportConfig_groupBasedBeamReporting),
                                   CSI_ReportConfig_groupBasedBeamReporting_disabled);
        if (!single) return false;
        const Part beams = field(single,
                                 CSI_ReportConfig_groupBasedBeamReporting_disabled_nrofReportedRS);
        out.beams = beams ? beams.value() + 1 : 1;  // n1 to n4. Missing: one
        out.timing = chosen(field(found, CSI_ReportConfig_reportConfigType), when);
        out.source = chosen(
            field(configs_.get(field(found, CSI_ReportConfig_resourcesForChannelMeasurement)
                                   .value()), CSI_ResourceConfig_csi_RS_ResourceSetList),
            CSI_ResourceConfig_csi_RS_ResourceSetList_nzp_CSI_RS_SSB);
        return out.timing && out.source;
    }

    // Wide beams of a set in the list of a source. The number is counted from 1
    bool ssb_set(const Part& source, int32_t number, int32_t* resources, int32_t& count) const {
        const Part id = entry(
            field(source, CSI_ResourceConfig_csi_RS_ResourceSetList_nzp_CSI_RS_SSB_csi_SSB_ResourceSetList),
            number);
        if (!id) return false;
        const Part set = ssb_sets_.get(id.value());
        if (!set) return false;
        count = copy(field(set, CSI_SSB_ResourceSet_csi_SSB_ResourceList), resources);
        return true;
    }

    // The definitions limit every list of this kind to 64 entries.
    static int32_t copy(const Part& list, int32_t* out) {
        int32_t count = 0;
        for (Entries entries(list); entries.more() && count < BM_MAX_RESOURCES;) {
            out[count++] = entries.take().value();
        }
        return count;
    }

    bool rounds(const Part& csi) {
        const Part size = field(csi, CSI_MeasConfig_reportTriggerSize);
        const Part list = chosen(field(csi, CSI_MeasConfig_aperiodicTriggerStateList),
                                 SetupRelease_setup);
        if (!size || !list || list.number() >= int64_t{1} << size.number()) return false;
        setup_.round_count = 0;
        for (Entries triggers(list); triggers.more();) {
            if (!round(triggers.take(), setup_.rounds[setup_.round_count++])) return false;
        }
        return true;
    }

    // Measurement behind one value of the CSI request
    bool round(const Part& trigger, bm_round& out) const {
        Entries infos(field(trigger, CSI_AperiodicTriggerState_associatedReportConfigInfoList));
        if (infos.left() != 1) return false;
        const Part info = infos.take();
        const Part signal = field(info, CSI_AssociatedReportConfigInfo_resourcesForChannel);
        const Part beams = chosen(signal,
                                  CSI_AssociatedReportConfigInfo_resourcesForChannel_nzp_CSI_RS);
        const Part ssb = chosen(
            signal, CSI_AssociatedReportConfigInfo_resourcesForChannel_csi_SSB_ResourceSet);
        out = {};
        out.is_ssb = ssb ? 1 : 0;
        Report found;
        if (!report(field(info, CSI_AssociatedReportConfigInfo_reportConfigId).value(),
                    CSI_ReportConfig_reportConfigType_aperiodic,
                    ssb ? CSI_ReportConfig_reportQuantity_ssb_Index_RSRP
                        : CSI_ReportConfig_reportQuantity_cri_RSRP, found)) return false;
        out.reported = found.beams;
        // One time for all rows of the time allocation, so that the grant cannot change it
        Entries slots(field(found.timing,
                            CSI_ReportConfig_reportConfigType_aperiodic_reportSlotOffsetList));
        out.reported_after = slots.take().value();
        while (slots.more()) {
            if (slots.take().value() != out.reported_after) return false;
        }
        if (ssb) {
            out.measured_after = -1;
            for (int32_t& state : out.states) state = -1;
            return ssb_set(found.source, ssb.value(), out.resources, out.count) &&
                   out.reported <= out.count;
        }
        return csi_round(beams, found.source, out) && out.reported <= out.count;
    }

    bool csi_round(const Part& beams, const Part& source, bm_round& out) const {
        const Part id = entry(
            field(source, CSI_ResourceConfig_csi_RS_ResourceSetList_nzp_CSI_RS_SSB_nzp_CSI_RS_ResourceSetList),
            field(beams, CSI_AssociatedReportConfigInfo_resourcesForChannel_nzp_CSI_RS_resourceSet)
                .value());
        if (!id) return false;
        const Part set = sets_.get(id.value());
        if (!field(set, NZP_CSI_RS_ResourceSet_repetition) ||
            field(set, NZP_CSI_RS_ResourceSet_aperiodicTriggeringOffset_r16) ||
            field(set, NZP_CSI_RS_ResourceSet_aperiodicTriggeringOffset_r17)) return false;
        out.count = copy(field(set, NZP_CSI_RS_ResourceSet_nzp_CSI_RS_Resources), out.resources);
        const int32_t states = copy(
            field(beams, CSI_AssociatedReportConfigInfo_resourcesForChannel_nzp_CSI_RS_qcl_info),
            out.states);
        if (states != out.count) return false;
        for (int32_t i = 0; i < states; ++i) {
            if (!states_.get(out.states[i])) return false;
        }
        const Part offset = field(set, NZP_CSI_RS_ResourceSet_aperiodicTriggeringOffset);
        out.measured_after = kOffsets[offset ? offset.value() : 0];
        return out.measured_after < out.reported_after;
    }

    bool wide_report(const Part& csi) {
        int32_t number = -1;
        for (Entries list(field(csi, CSI_MeasConfig_csi_ReportConfigToAddModList)); list.more();) {
            const Part found = list.take();
            if (!chosen(field(found, CSI_ReportConfig_reportConfigType),
                        CSI_ReportConfig_reportConfigType_periodic)) continue;
            if (number >= 0) return false;  // only one is supported
            number = field(found, CSI_ReportConfig_reportConfigId).value();
        }
        Report found;
        if (!report(number, CSI_ReportConfig_reportConfigType_periodic,
                    CSI_ReportConfig_reportQuantity_ssb_Index_RSRP, found) ||
            !ssb_set(found.source, 1, setup_.wide_resources, setup_.wide_count)) return false;
        const Part time = field(found.timing,
                                CSI_ReportConfig_reportConfigType_periodic_reportSlotConfig);
        setup_.wide_reported = found.beams;
        setup_.wide_period = numbers_CSI_ReportPeriodicityAndOffset[time.number()];
        setup_.wide_offset = static_cast<int32_t>(time.row[time.at + 1]);
        const Part place = entry(
            field(found.timing, CSI_ReportConfig_reportConfigType_periodic_pucch_CSI_ResourceList), 1);
        setup_.pucch_resource = field(place, PUCCH_CSI_Resource_pucch_Resource).value();
        return found.beams <= setup_.wide_count;
    }

    bool sounding(const Part& uplink) {
        const Part srs = chosen(field(uplink, BWP_UplinkDedicated_srs_Config), SetupRelease_setup);
        Table<kSrs> resources;
        if (!srs || !resources.fill(field(srs, SRS_Config_srs_ResourceToAddModList),
                                    SRS_Resource_srs_ResourceId)) return false;
        Part set;
        for (Entries sets(field(srs, SRS_Config_srs_ResourceSetToAddModList)); sets.more();) {
            const Part found = sets.take();
            if (field(found, SRS_ResourceSet_usage).number() !=
                SRS_ResourceSet_usage_beamManagement.index) continue;
            if (set) return false;  // only one is supported
            set = found;
        }
        const Part list = field(set, SRS_ResourceSet_srs_ResourceIdList);
        if (!list) return false;
        setup_.srs_count = 0;
        for (Entries numbers(list); numbers.more(); ++setup_.srs_count) {
            const Part found = resources.get(numbers.take().value());
            const Part time = field(chosen(field(found, SRS_Resource_resourceType),
                                           SRS_Resource_resourceType_periodic),
                                    SRS_Resource_resourceType_periodic_periodicityAndOffset_p);
            if (!time || time.number() == 0) return false;  // sl1 has no offset
            const int32_t period = numbers_SRS_PeriodicityAndOffset[time.number()];
            if (setup_.srs_count > 0 && period != setup_.srs_period) return false;
            setup_.srs_period = period;
            setup_.srs_slots[setup_.srs_count] = static_cast<int32_t>(time.row[time.at + 1]);
            setup_.srs_symbols[setup_.srs_count] = kLastSymbol -
                field(field(found, SRS_Resource_resourceMapping),
                      SRS_Resource_resourceMapping_startPosition).value();
        }
        return true;
    }

    static constexpr int32_t kSeveral = -1;  // in more than one tracking set

    bm_setup& setup_;
    Part set_list_;
    Table<kSignals> signals_;
    Table<kSets> sets_;
    Table<kSsbSets> ssb_sets_;
    Table<kConfigs> configs_;
    Table<kReports> reports_;
    Table<BM_MAX_STATES> states_;
    Table<kLosses> losses_;
    bool for_beams_[kSignals] = {};
    int32_t tracking_set_[kSignals] = {};  // number of its tracking set plus 1, or 0
};

}  // namespace

extern "C" int32_t bm_setup_read(const uint8_t* data, int32_t octets, int64_t* values,
                                 int32_t capacity, bm_setup* setup) noexcept {
    if (setup == nullptr) return BM_ERR_NULL;
    int32_t count = 0;
    const int32_t status = bm_rrc_decode(BM_RRC_DOWNLINK, data, octets, values, capacity, &count);
    if (status != BM_OK) return status;
    *setup = {};
    Reader reader(*setup);
    return reader.read(Part{values, &kNodes[kRoots[BM_RRC_DOWNLINK]], 0}) ? BM_OK
                                                                         : BM_ERR_MESSAGE;
}
