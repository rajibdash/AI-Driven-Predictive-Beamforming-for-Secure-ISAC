// Author: Rajib Dash
//
// C interface of the L1, L2, and L3 messages for beams (src/secure_isac/signalling/README.md).
//
// The rules of beam_core.h apply here as well: no allocation, lock, clock, or file, no state,
// and a fixed upper limit of steps. Input can come from the air, so every value is checked.
//
// Bits are stored in bytes, with the first bit as the most significant one of the first byte.
#ifndef SECURE_ISAC_BEAM_MESSAGES_H
#define SECURE_ISAC_BEAM_MESSAGES_H

#include <stdint.h>

#if defined(_WIN32)
#define BM_API __declspec(dllexport)
#else
#define BM_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
#define BM_NOEXCEPT noexcept
extern "C" {
#else
#define BM_NOEXCEPT
#endif

#define BM_INTERFACE_VERSION 5  // raised with every change of a structure or function
#define BM_MAX_BEAMS 4          // in one report
#define BM_MAX_REPORTS 8        // in one message
#define BM_MAX_RESOURCES 64     // in one resource set
#define BM_MAX_BITS 1012        // from here on, TS 38.212 needs two code blocks
#define BM_DCI_MAX_FIELDS 18
#define BM_MAX_CODEPOINTS 8     // active TCI states that a DCI can select
#define BM_MAX_BLOCK 200000     // octets of a transport block

enum {
    BM_OK = 0,
    BM_ERR_NULL = -1,      // a pointer is missing
    BM_ERR_CONFIG = -2,    // a setting is outside of its range
    BM_ERR_VALUE = -3,     // a value cannot be sent
    BM_ERR_SIZE = -4,      // the output is too small
    BM_ERR_MESSAGE = -5,   // a received message has wrong content or a wrong length
    BM_ERR_PARITY = -6     // wrong parity bits: damaged, or for another device
};

// Parity bits (TS 38.212, 5.1) ----------------------------------------------------------------

enum { BM_CRC24A = 0, BM_CRC24B = 1, BM_CRC24C = 2, BM_CRC16 = 3, BM_CRC11 = 4, BM_CRC6 = 5 };

BM_API int32_t bm_interface_version(void) BM_NOEXCEPT;
BM_API int32_t bm_crc(int32_t kind, const uint8_t* data, int32_t bits,
                      uint32_t* parity) BM_NOEXCEPT;

// Beam report (TS 38.212, 6.3.1) --------------------------------------------------------------

typedef struct {
    int32_t beams;                          // 1 to 4. Also an input of the decoder
    int32_t resources[BM_MAX_BEAMS];        // CRI or SSBRI, strongest first
    int32_t strongest;                      // 7 bits
    int32_t differences[BM_MAX_BEAMS - 1];  // 4 bits each
} bm_report;

// set_size is the number of resources in the set. The parity bits are included.
BM_API int32_t bm_report_encode(const bm_report* reports, int32_t count, int32_t set_size,
                                uint8_t* data, int32_t capacity, int32_t* bits) BM_NOEXCEPT;
BM_API int32_t bm_report_decode(const uint8_t* data, int32_t bits, int32_t set_size,
                                bm_report* reports, int32_t count) BM_NOEXCEPT;

// DCI (TS 38.212, 7.3.1 and 7.3.2) ------------------------------------------------------------

enum { BM_DCI_1_1 = 0, BM_DCI_0_1 = 1 };

// Options that set the width of the fields, from configs/signalling
typedef struct {
    int32_t resource_blocks;  // size of the bandwidth part
    int32_t bandwidth_part_bits;
    int32_t downlink_time_entries;
    int32_t uplink_time_entries;
    int32_t harq_timing_entries;
    int32_t dynamic_harq_codebook;
    int32_t tci_in_dci;
    int32_t downlink_antenna_port_bits;
    int32_t uplink_antenna_port_bits;
    int32_t srs_resource_bits;
    int32_t precoding_bits;
    int32_t csi_request_bits;
    int32_t beta_offset_bits;
} bm_dci_settings;

// Position of each field. Up to TPC, both formats are equal
enum {
    BM_IDENTIFIER = 0, BM_BANDWIDTH_PART = 1, BM_FREQUENCY = 2, BM_TIME = 3, BM_MCS = 4,
    BM_NDI = 5, BM_RV = 6, BM_HARQ_PROCESS = 7, BM_DAI = 8, BM_TPC = 9,
    BM_DL_PUCCH_RESOURCE = 10, BM_DL_HARQ_TIMING = 11, BM_DL_ANTENNA_PORTS = 12, BM_DL_TCI = 13,
    BM_DL_SRS_REQUEST = 14, BM_DL_DMRS_INIT = 15, BM_DL_FIELDS = 16,
    BM_UL_SRS_RESOURCE = 10, BM_UL_PRECODING = 11, BM_UL_ANTENNA_PORTS = 12,
    BM_UL_SRS_REQUEST = 13, BM_UL_CSI_REQUEST = 14, BM_UL_BETA_OFFSET = 15,
    BM_UL_DMRS_INIT = 16, BM_UL_SCH = 17, BM_UL_FIELDS = 18
};

// Payload bits, without the 24 parity bits
BM_API int32_t bm_dci_size(const bm_dci_settings* settings, int32_t format,
                           int32_t* bits) BM_NOEXCEPT;
// values holds BM_DCI_MAX_FIELDS numbers. Those behind the last field of a format are not used.
BM_API int32_t bm_dci_encode(const bm_dci_settings* settings, int32_t format, int32_t rnti,
                             const int32_t* values, uint8_t* data, int32_t capacity,
                             int32_t* bits) BM_NOEXCEPT;
BM_API int32_t bm_dci_decode(const bm_dci_settings* settings, int32_t format, int32_t rnti,
                             const uint8_t* data, int32_t bits, int32_t* values) BM_NOEXCEPT;
BM_API int32_t bm_allocation_value(int32_t blocks, int32_t start, int32_t length,
                                   int32_t* value) BM_NOEXCEPT;
BM_API int32_t bm_allocation(int32_t blocks, int32_t value, int32_t* start,
                             int32_t* length) BM_NOEXCEPT;

// MAC (TS 38.321, 6.1) ------------------------------------------------------------------------

enum { BM_DIRECTION_DOWNLINK = 0, BM_DIRECTION_UPLINK = 1 };
enum { BM_TIMING_ADVANCE = 61, BM_BEAM_FAILURE = 50, BM_C_RNTI = 58, BM_TCI_ACTIVATION = 297 };

// Unified TCI States Activation/Deactivation. -1 marks a state that is not there.
typedef struct {
    int32_t cell;
    int32_t downlink_part;
    int32_t uplink_part;
    int32_t codepoints;
    int32_t downlink[BM_MAX_CODEPOINTS];  // joint or downlink state
    int32_t uplink[BM_MAX_CODEPOINTS];
} bm_activation;

BM_API int32_t bm_activation_encode(const bm_activation* activation, uint8_t* data,
                                    int32_t capacity, int32_t* size) BM_NOEXCEPT;
BM_API int32_t bm_activation_decode(const uint8_t* data, int32_t size,
                                    bm_activation* activation) BM_NOEXCEPT;

// Beam failure. failed[c] is 1 if second cell c has failed. beam[c] is its new beam, or -1.
typedef struct {
    int32_t primary;
    int32_t failed[8];  // entry 0 is not used
    int32_t beam[8];
} bm_failure;

BM_API int32_t bm_failure_encode(const bm_failure* failure, uint8_t* data, int32_t capacity,
                                 int32_t* size) BM_NOEXCEPT;
BM_API int32_t bm_failure_decode(const uint8_t* data, int32_t size,
                                 bm_failure* failure) BM_NOEXCEPT;

// Part of a transport block: a control element, or data of a logical channel
typedef struct {
    int32_t number;  // LCID, or 64 and more for an extended one
    int32_t start;   // position of the content: in the input when writing, in the block when
                     // reading
    int32_t size;
} bm_element;

// Writes the elements, and fills the rest of the block with padding. contents holds the octets
// of all elements.
BM_API int32_t bm_block_encode(int32_t direction, const bm_element* elements, int32_t count,
                               const uint8_t* contents, int32_t contents_size, uint8_t* block,
                               int32_t block_size) BM_NOEXCEPT;
// Finds the elements. count gets their number, and capacity limits it.
BM_API int32_t bm_block_decode(int32_t direction, const uint8_t* block, int32_t block_size,
                               bm_element* elements, int32_t capacity,
                               int32_t* count) BM_NOEXCEPT;

// RRC messages (TS 38.331) ---------------------------------------------------------------------

#define BM_RRC_MAX_OCTETS 9000  // largest data unit of PDCP (TS 38.323, 4.3.1)
#define BM_RRC_ROOTS 4

enum {
    BM_RRC_DOWNLINK = 0,       // DL-DCCH-Message
    BM_RRC_UPLINK = 1,         // UL-DCCH-Message
    BM_RRC_UPLINK_COMMON = 2,  // UL-CCCH-Message
    BM_RRC_CAPABILITY = 3      // UE-NR-Capability
};

// A message is a row of numbers, in the order of the definition in TS 38.331:
//   SEQUENCE      flags of the optional fields if it has any (bit 0 is the first one), flags of
//                 the added groups if it has any, the fields, and then the groups. A group is a
//                 SEQUENCE
//   CHOICE        number of the alternative from 0, and its value
//   SEQUENCE OF   number of entries, and the entries
//   BIT STRING    number of bits, and the bits as one number
//   OCTET STRING  number of octets, and one number for each. If it contains a message, only the
//                 numbers of that message
//   ENUMERATED    number of the name from 0
//   INTEGER, BOOLEAN: the value. NULL: nothing
// A message that needs more numbers than the caller has room for gives BM_ERR_SIZE.
BM_API int32_t bm_rrc_encode(int32_t root, const int64_t* values, int32_t count, uint8_t* data,
                             int32_t capacity, int32_t* octets) BM_NOEXCEPT;
BM_API int32_t bm_rrc_decode(int32_t root, const uint8_t* data, int32_t octets, int64_t* values,
                             int32_t capacity, int32_t* count) BM_NOEXCEPT;

// Setup of a device by RRCReconfiguration. The content is the same as in device_setup.py.

#define BM_MAX_STATES 128
#define BM_MAX_ROUNDS 63     // values of a CSI request with 6 bits, without 0
#define BM_MAX_TRACKING 4    // CSI-RS of one tracking signal
#define BM_MAX_SRS 16        // in one resource set

typedef struct {
    int32_t ssb;             // wide beam at the end of the chain. -1: this state does not exist
    int32_t tracking_count;
    int32_t tracking[BM_MAX_TRACKING];
    int32_t resource;        // CSI-RS on the same beam, or -1 if there is only the SSB
    int32_t path_loss;       // SSB for the uplink power
} bm_state;

typedef struct {
    int32_t is_ssb;          // 1: the wide beams are measured on their SSB
    int32_t count;
    int32_t resources[BM_MAX_RESOURCES];  // in the order of the index in the report
    int32_t states[BM_MAX_RESOURCES];     // TCI state of each CSI-RS, and -1 for an SSB
    int32_t reported;        // beams in the report
    int32_t measured_after;  // slots after the DCI, or -1 for the last SSB
    int32_t reported_after;  // slots after the DCI
} bm_round;

typedef struct {
    int32_t application_symbols;  // from the HARQ-ACK to the new beam
    bm_state states[BM_MAX_STATES];
    int32_t round_count;
    bm_round rounds[BM_MAX_ROUNDS];  // the CSI request n stands for entry n - 1
    int32_t wide_count;              // periodic report of the wide beams
    int32_t wide_resources[BM_MAX_RESOURCES];
    int32_t wide_reported;
    int32_t wide_period;             // slots
    int32_t wide_offset;
    int32_t pucch_resource;
    int32_t srs_count;
    int32_t srs_period;              // slots
    int32_t srs_slots[BM_MAX_SRS];
    int32_t srs_symbols[BM_MAX_SRS];
    int32_t sleeps;                  // discontinuous reception
} bm_setup;

// values is working memory of the caller, as for bm_rrc_decode. 16 numbers for each octet are
// enough for a message of this kind. After an error, the content of setup is not defined.
BM_API int32_t bm_setup_read(const uint8_t* data, int32_t octets, int64_t* values,
                             int32_t capacity, bm_setup* setup) BM_NOEXCEPT;

// Messages inside the base station, and between network units -----------------------------------
//
// FORMAT OF THIS STUDY, defined in src/secure_isac/signalling/units/internal.py. It carries the content
// of the FAPI, O-RAN, F1, E1, and Xn interfaces, but not their bits, and does not work with a product.

enum {
    BM_BUFFER_STATUS = 1,    // I5: RLC to MAC
    BM_SEND_REQUEST = 2,     // I6: MAC to RLC
    BM_SLOT_COMMAND = 3,     // S20: MAC to PHY
    BM_SLOT_TICK = 4,        // S20: PHY to MAC
    BM_UPLINK_RESULT = 5,    // S20: PHY to MAC
    BM_BEAM_CONTROL = 6,     // S9: PHY to radio unit
    BM_BEAM_WEIGHTS = 7,     // S10: PHY to radio unit
    BM_ECHO_SAMPLES = 8,     // S11: radio unit to sensing receiver
    BM_SENSING_RESULT = 9,   // I11: sensing to trust gate
    BM_OBSERVATION = 10,     // S16: records of docs/specs/records.md
    BM_BEAM_FORECAST = 11,
    BM_BEAM_DECISION = 12,
    BM_CONTEXT_REQUEST = 13, // S8, S22: CU to DU
    BM_CONTEXT_ANSWER = 14,  // S8: DU to CU
    BM_LINK_FAILURE = 15,    // S8: DU to CU
    BM_CELL_LOAD = 16,       // S8: DU to CU
    BM_BEARER_SECURITY = 17, // S23: control plane to user plane of the CU
    BM_BEARER_SECURITY_RESULT = 18,
    BM_CIPHERING_STATE = 19, // I15: CU to the policy
    BM_POLICY_LIMITS = 20,   // S12: management to the policy
    BM_MODEL_COMMAND = 21,   // S13
    BM_MODEL_STATUS = 22,
    BM_COUNTER_REPORT = 23,  // S25
    BM_NEIGHBOUR_BEAMS = 24, // S14: between two base stations
    BM_INTERNAL_TYPES = 24
};

typedef struct {
    int32_t type;
    uint32_t sequence;  // a gap shows a lost message
    uint32_t slot;      // when the command is executed, or the result was measured
} bm_internal_header;

// The content is a row of numbers in the order of the fields: each value, a list as its number of
// entries and the entries, and octets as their start and length. For a payload, the length counts
// bits. The start refers to octets when writing, and to data when reading.
// After an error, data is not defined. One number per octet of a message is enough for row.
BM_API int32_t bm_internal_encode(int32_t type, uint32_t sequence, uint32_t slot,
                                  const double* row, int32_t count, const uint8_t* octets,
                                  int32_t octets_size, uint8_t* data, int32_t capacity,
                                  int32_t* size) BM_NOEXCEPT;
// header and count are written only if the whole message is valid. Ignore row after an error.
BM_API int32_t bm_internal_decode(const uint8_t* data, int32_t size, bm_internal_header* header,
                                  double* row, int32_t capacity, int32_t* count) BM_NOEXCEPT;

// Ciphering state (I15) and limits (S12) in the DU

#define BM_MAX_BEARERS 32

typedef struct {
    int32_t bearer;    // 1 to 32
    int32_t ciphered;  // 0 or 1
} bm_bearer_state;

// State of one device. All zeros at the start: no bearer counts as ciphered
typedef struct {
    int32_t received;
    uint32_t sequence;
    uint32_t ciphered;  // bit 0 is bearer 1
} bm_ciphering;

typedef struct {
    double max_outage;
    double min_rate;  // bit/s/Hz
} bm_limits;

// used gets 0 if the message is not newer than the last one. It is then ignored. A bearer that is
// not listed is off. After a bearer that is listed twice, all are off.
BM_API int32_t bm_ciphering_update(bm_ciphering* state, uint32_t sequence,
                                   const bm_bearer_state* bearers, int32_t count,
                                   int32_t* used) BM_NOEXCEPT;
// After a link failure: off until a newer message arrives
BM_API int32_t bm_ciphering_clear(bm_ciphering* state) BM_NOEXCEPT;
// Returns 1 only if all bearers of the mask are ciphered. In doubt, it returns 0.
BM_API int32_t bm_ciphering_active(const bm_ciphering* state, uint32_t bearers) BM_NOEXCEPT;
// Limits for a slot. They hold from first_slot to before end_slot. Limits looser than configured
// give BM_ERR_VALUE, and used gets the configured ones.
BM_API int32_t bm_limits_apply(const bm_limits* configured, const bm_limits* received,
                               uint32_t first_slot, uint32_t end_slot, uint32_t slot,
                               bm_limits* used) BM_NOEXCEPT;

// Rules of a slot command, and beams for the radio unit

#define BM_MAX_ALLOCATIONS 64
#define BM_MAX_PATTERN 80      // slots
#define BM_NO_PAYLOAD 65535
#define BM_MAX_SECTIONS 14     // one per symbol

enum {
    BM_CHANNEL_SSB = 0, BM_CHANNEL_PDCCH = 1, BM_CHANNEL_PDSCH = 2, BM_CHANNEL_CSI_RS = 3,
    BM_CHANNEL_TRS = 4, BM_CHANNEL_SENSING = 5, BM_CHANNEL_PUCCH = 6, BM_CHANNEL_PUSCH = 7,
    BM_CHANNEL_SRS = 8, BM_CHANNEL_PRACH = 9
};
enum { BM_SLOT_DOWNLINK = 0, BM_SLOT_SPECIAL = 1, BM_SLOT_UPLINK = 2 };
enum {
    BM_SLOT_OK = 0,
    BM_SLOT_OUTSIDE = 1,    // after the end of the slot or carrier, or no such wide beam
    BM_SLOT_DIRECTION = 2,  // downlink in uplink symbols, or the other way round
    BM_SLOT_BEAMS = 3,      // two beams in one symbol
    BM_SLOT_OVERLAP = 4,    // a resource block is used twice
    BM_SLOT_PAYLOAD = 5     // data without content, or content without data
};

typedef struct {
    int32_t resource_blocks;
    int32_t pattern_slots;
    int32_t pattern[BM_MAX_PATTERN];  // BM_SLOT_DOWNLINK, _SPECIAL, or _UPLINK
    int32_t special_downlink;         // symbols of the special slot
    int32_t special_uplink;
} bm_slot_rules;

typedef struct {
    int32_t channel;
    int32_t wide;  // 1: beam is one of the 8 wide beams
    int32_t beam;
    int32_t first_symbol;
    int32_t symbols;
    int32_t first_block;
    int32_t blocks;
    int32_t payload;  // number of the payload, or BM_NO_PAYLOAD
} bm_slot_entry;

typedef struct {
    int32_t first_symbol;
    int32_t symbols;
    int32_t uplink;
    int32_t wide;
    int32_t beam;
} bm_beam_section;

// result gets the first rule that the command breaks
BM_API int32_t bm_slot_check(const bm_slot_rules* rules, uint32_t slot,
                             const bm_slot_entry* entries, int32_t count, int32_t payloads,
                             int32_t* result) BM_NOEXCEPT;
// For a checked command. sections needs room for BM_MAX_SECTIONS.
BM_API int32_t bm_beam_control(const bm_slot_entry* entries, int32_t count,
                               bm_beam_section* sections, int32_t capacity,
                               int32_t* number) BM_NOEXCEPT;

// Echo samples: 16 bits for each real and imaginary part, and one exponent for all of them

#define BM_MAX_ECHO_PARTS 6600  // 3300 subcarriers
#define BM_MAX_EXPONENT 112

BM_API int32_t bm_echo_pack(const float* parts, int32_t count, uint8_t* data, int32_t capacity,
                            int32_t* exponent) BM_NOEXCEPT;
BM_API int32_t bm_echo_unpack(const uint8_t* data, int32_t size, int32_t exponent, float* parts,
                              int32_t capacity) BM_NOEXCEPT;

#ifdef __cplusplus
}
#endif
#endif
