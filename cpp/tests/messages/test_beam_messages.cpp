// Author: Rajib Dash
//
// Tests without an external library. Expected bits are written out from the 3GPP texts.
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <random>
#include <vector>

#include "beam_messages.h"

static std::atomic<long> allocations{0};

// Counts every allocation of the program, to show that the messages need none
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

// True if the first bits of data are those of a text of 0 and 1, where spaces do not count
bool same_bits(const uint8_t* data, const char* text) {
    int i = 0;
    for (; *text; ++text) {
        if (*text == ' ') continue;
        if ((data[i / 8] >> (7 - i % 8) & 1) != *text - '0') return false;
        ++i;
    }
    return true;
}

bm_dci_settings main_setting() { return {264, 0, 16, 16, 8, 1, 1, 4, 3, 0, 0, 4, 0}; }

constexpr std::array<int32_t, BM_DCI_MAX_FIELDS> kDownlink{1, 0, 300, 5, 17, 1, 2, 9, 1,
                                                          1, 6, 4,   3, 5,  0, 1};
constexpr std::array<int32_t, BM_DCI_MAX_FIELDS> kUplink{0, 0, 3, 1, 9, 0, 0, 2, 3,
                                                        1, 0, 0, 2, 0, 6, 0, 0, 0};

void test_crc() {
    const auto* text = reinterpret_cast<const uint8_t*>("123456789");
    uint32_t parity = 0;
    CHECK(bm_crc(BM_CRC24A, text, 72, &parity) == BM_OK && parity == 0xCDE703);
    CHECK(bm_crc(BM_CRC24B, text, 72, &parity) == BM_OK && parity == 0x23EF52);
    CHECK(bm_crc(BM_CRC16, text, 72, &parity) == BM_OK && parity == 0x31C3);
    const uint8_t one = 0x80;  // a single 1 gives the polynomial
    CHECK(bm_crc(BM_CRC24C, &one, 1, &parity) == BM_OK && parity == 0xB2B117);
    CHECK(bm_crc(BM_CRC11, &one, 1, &parity) == BM_OK && parity == 0x621);
    CHECK(bm_crc(BM_CRC6, &one, 1, &parity) == BM_OK && parity == 0x21);
    CHECK(bm_crc(6, &one, 1, &parity) == BM_ERR_CONFIG);
    CHECK(bm_crc(-1, &one, 1, &parity) == BM_ERR_CONFIG);
    CHECK(bm_crc(BM_CRC6, nullptr, 1, &parity) == BM_ERR_NULL);
    CHECK(bm_crc(BM_CRC6, &one, -1, &parity) == BM_ERR_SIZE);
}

void test_report() {
    const bm_report sent{4, {5, 0, 7, 2}, 60, {1, 3, 15}};
    uint8_t data[8] = {};
    int32_t bits = 0;
    CHECK(bm_report_encode(&sent, 1, 8, data, 8, &bits) == BM_OK);
    CHECK(bits == 31 + 11);
    CHECK(same_bits(data, "101 000 111 010  0111100  0001 0011 1111"));
    bm_report received = {};
    received.beams = 4;
    CHECK(bm_report_decode(data, bits, 8, &received, 1) == BM_OK);
    CHECK(std::memcmp(&sent, &received, sizeof sent) == 0);
    CHECK(bm_report_decode(data, bits - 1, 8, &received, 1) == BM_ERR_MESSAGE);
    for (int32_t i = 0; i < bits; ++i) {  // every wrong bit is found
        data[i / 8] = static_cast<uint8_t>(data[i / 8] ^ 0x80 >> i % 8);
        CHECK(bm_report_decode(data, bits, 8, &received, 1) == BM_ERR_PARITY);
        data[i / 8] = static_cast<uint8_t>(data[i / 8] ^ 0x80 >> i % 8);
    }
    data[5] |= 1;  // behind the last bit
    CHECK(bm_report_decode(data, bits, 8, &received, 1) == BM_ERR_MESSAGE);
    CHECK(std::memcmp(&sent, &received, sizeof sent) == 0);  // unchanged by errors

    uint8_t small[6] = {1, 1, 1, 1, 1, 1};
    CHECK(bm_report_encode(&sent, 1, 8, small, 5, &bits) == BM_ERR_SIZE && small[0] == 1);
    CHECK(bm_report_encode(&sent, 1, 7, data, 8, &bits) == BM_ERR_VALUE);  // no resource 7
    CHECK(bm_report_encode(&sent, 1, 65, data, 8, &bits) == BM_ERR_CONFIG);
    CHECK(bm_report_encode(&sent, 0, 8, data, 8, &bits) == BM_ERR_CONFIG);
    CHECK(bm_report_encode(&sent, 9, 8, data, 8, &bits) == BM_ERR_CONFIG);
    CHECK(bm_report_encode(nullptr, 1, 8, data, 8, &bits) == BM_ERR_NULL);
    bm_report wrong = sent;
    wrong.resources[3] = 5;  // twice
    CHECK(bm_report_encode(&wrong, 1, 8, data, 8, &bits) == BM_ERR_VALUE);
    wrong = sent;
    wrong.beams = 5;
    CHECK(bm_report_encode(&wrong, 1, 8, data, 8, &bits) == BM_ERR_VALUE);
    CHECK(bm_report_decode(data, 42, 8, &wrong, 1) == BM_ERR_CONFIG);
}

void test_dci() {
    const bm_dci_settings s = main_setting();
    int32_t bits = 0;
    CHECK(bm_dci_size(&s, BM_DCI_1_1, &bits) == BM_OK && bits == 53);
    CHECK(bm_dci_size(&s, BM_DCI_0_1, &bits) == BM_OK && bits == 48);
    uint8_t data[16] = {};
    CHECK(bm_dci_encode(&s, BM_DCI_1_1, 0x4601, kDownlink.data(), data, 16, &bits) == BM_OK);
    CHECK(bits == 77);
    CHECK(same_bits(data,
                    "1 0000000100101100 0101 10001 1 10 1001 01 01 110 100 0011 101 00 1"));
    std::array<int32_t, BM_DCI_MAX_FIELDS> found{};
    CHECK(bm_dci_decode(&s, BM_DCI_1_1, 0x4601, data, bits, found.data()) == BM_OK);
    CHECK(found == kDownlink);
    CHECK(bm_dci_decode(&s, BM_DCI_1_1, 0x4602, data, bits, found.data()) == BM_ERR_PARITY);
    CHECK(bm_dci_decode(&s, BM_DCI_0_1, 0x4601, data, bits, found.data()) == BM_ERR_MESSAGE);
    CHECK(bm_dci_decode(&s, BM_DCI_1_1, 0, data, bits, found.data()) == BM_ERR_CONFIG);
    CHECK(bm_dci_encode(&s, BM_DCI_1_1, 1, kDownlink.data(), data, 9, &bits) == BM_ERR_SIZE);

    CHECK(bm_dci_encode(&s, BM_DCI_0_1, 1, kUplink.data(), data, 16, &bits) == BM_OK);
    CHECK(same_bits(data, "0 0000000000000011 0001 01001 0 00 0010 11 01 010 00 0110 0 0"));
    auto wrong = kUplink;
    wrong[BM_UL_CSI_REQUEST] = 0;  // neither data nor a report
    CHECK(bm_dci_encode(&s, BM_DCI_0_1, 1, wrong.data(), data, 16, &bits) == BM_ERR_VALUE);
    wrong = kDownlink;
    wrong[BM_FREQUENCY] = 34980;  // the first number without an allocation
    CHECK(bm_dci_encode(&s, BM_DCI_1_1, 1, wrong.data(), data, 16, &bits) == BM_ERR_VALUE);
    wrong[BM_FREQUENCY] = 65535;  // change of the beam without data
    CHECK(bm_dci_encode(&s, BM_DCI_1_1, 1, wrong.data(), data, 16, &bits) == BM_OK);
    wrong[BM_DL_TCI] = 8;
    CHECK(bm_dci_encode(&s, BM_DCI_1_1, 1, wrong.data(), data, 16, &bits) == BM_ERR_VALUE);

    bm_dci_settings bad = s;
    bad.csi_request_bits = 7;
    CHECK(bm_dci_size(&bad, BM_DCI_0_1, &bits) == BM_ERR_CONFIG);
    CHECK(bm_dci_size(&s, 2, &bits) == BM_ERR_CONFIG);
    CHECK(bm_dci_size(nullptr, 0, &bits) == BM_ERR_NULL);
}

void test_allocation() {
    for (int32_t blocks : {1, 2, 7, 264}) {
        std::vector<char> used(static_cast<std::size_t>(blocks * (blocks + 1) / 2));
        for (int32_t length = 1; length <= blocks; ++length) {
            for (int32_t start = 0; start + length <= blocks; ++start) {
                int32_t value = -1, s = -1, l = -1;
                CHECK(bm_allocation_value(blocks, start, length, &value) == BM_OK);
                CHECK(!used.at(static_cast<std::size_t>(value))++);
                CHECK(bm_allocation(blocks, value, &s, &l) == BM_OK && s == start && l == length);
            }
        }
    }
    int32_t value = 0;
    CHECK(bm_allocation_value(264, 200, 65, &value) == BM_ERR_VALUE);
    CHECK(bm_allocation(264, 34980, &value, &value) == BM_ERR_VALUE);
}

void test_activation() {
    bm_activation a{0, 0, 2, 3, {5, 7, -1, -1, -1, -1, -1, -1}, {6, -1, 63, -1, -1, -1, -1, -1}};
    const std::array<uint8_t, 7> expected{0, 2, 0x80, 0x85, 0x06, 0x87, 0x3F};
    uint8_t data[19] = {};
    int32_t size = 0;
    CHECK(bm_activation_encode(&a, data, 19, &size) == BM_OK && size == 7);
    CHECK(std::memcmp(data, expected.data(), expected.size()) == 0);
    bm_activation b = {};
    CHECK(bm_activation_decode(data, size, &b) == BM_OK && std::memcmp(&a, &b, sizeof a) == 0);
    CHECK(bm_activation_decode(data, 4, &b) == BM_ERR_MESSAGE);
    CHECK(bm_activation_encode(&a, data, 6, &size) == BM_ERR_SIZE);
    a.downlink[1] = -1;  // a codepoint without a state
    CHECK(bm_activation_encode(&a, data, 19, &size) == BM_ERR_VALUE);
    a.codepoints = 9;
    CHECK(bm_activation_encode(&a, data, 19, &size) == BM_ERR_VALUE);
    const uint8_t extra[4] = {0, 0, 0x40, 0x81};  // P2, but one codepoint
    CHECK(bm_activation_decode(extra, 4, &b) == BM_ERR_MESSAGE);
}

void test_failure() {
    bm_failure f = {};
    f.primary = f.failed[2] = f.failed[5] = 1;
    f.beam[2] = 9;
    f.beam[5] = -1;
    uint8_t data[8] = {};
    int32_t size = 0;
    CHECK(bm_failure_encode(&f, data, 8, &size) == BM_OK && size == 3);
    CHECK(data[0] == 0x25 && data[1] == 0x89 && data[2] == 0);
    bm_failure g = {};
    CHECK(bm_failure_decode(data, 3, &g) == BM_OK);
    CHECK(g.primary == 1 && g.failed[2] && g.beam[2] == 9 && g.failed[5] && g.beam[5] == -1);
    CHECK(bm_failure_decode(data, 2, &g) == BM_ERR_MESSAGE);
    CHECK(bm_failure_decode(data, 4, &g) == BM_ERR_MESSAGE);
    data[2] = 1;  // reserved bits
    CHECK(bm_failure_decode(data, 3, &g) == BM_ERR_MESSAGE);
    f = {};
    CHECK(bm_failure_encode(&f, data, 8, &size) == BM_ERR_VALUE);
}

void test_block() {
    const uint8_t contents[6] = {0, 0, 0, 0x81, 'a', 'b'};
    const bm_element elements[2] = {{BM_TCI_ACTIVATION, 0, 4}, {4, 4, 2}};
    uint8_t block[14] = {};
    const std::array<uint8_t, 13> expected{34, 233, 4, 0, 0, 0, 0x81, 4, 2, 'a', 'b', 63, 0};
    CHECK(bm_block_encode(0, elements, 2, contents, 6, block, 13) == BM_OK);
    CHECK(std::memcmp(block, expected.data(), expected.size()) == 0);
    bm_element found[2] = {};
    int32_t count = 0;
    CHECK(bm_block_decode(0, block, 13, found, 2, &count) == BM_OK && count == 2);
    CHECK(found[0].number == 297 && found[0].start == 3 && found[0].size == 4);
    CHECK(found[1].number == 4 && found[1].start == 9 && found[1].size == 2);
    CHECK(bm_block_decode(0, block, 13, found, 1, &count) == BM_ERR_SIZE);
    CHECK(bm_block_decode(1, block, 13, found, 2, &count) == BM_ERR_MESSAGE);
    CHECK(bm_block_encode(0, elements, 2, contents, 6, block, 10) == BM_ERR_SIZE);
    CHECK(bm_block_encode(0, elements, 2, contents, 5, block, 13) == BM_ERR_VALUE);
    const bm_element reversed[2] = {elements[1], elements[0]};
    CHECK(bm_block_encode(0, reversed, 2, contents, 6, block, 13) == BM_ERR_VALUE);
    CHECK(bm_block_encode(2, elements, 2, contents, 6, block, 13) == BM_ERR_CONFIG);

    std::vector<uint8_t> data(300, 7), large(303);
    const bm_element one{1, 0, 300};
    CHECK(bm_block_encode(1, &one, 1, data.data(), 300, large.data(), 303) == BM_OK);
    CHECK(large[0] == 0x41 && large[1] == 1 && large[2] == 44 && large[302] == 7);
    CHECK(bm_block_decode(1, large.data(), 303, found, 2, &count) == BM_OK && count == 1);
    CHECK(bm_block_decode(1, large.data(), 302, found, 2, &count) == BM_ERR_MESSAGE);
}

// Any bytes can arrive. The buffers have the exact size, so that the address check finds an
// access behind the end
void test_random_bytes() {
    std::mt19937 random(1);
    const bm_dci_settings s = main_setting();
    for (int i = 0; i < 20000; ++i) {
        const int32_t size = static_cast<int32_t>(random() % 20);
        std::vector<uint8_t> data(static_cast<std::size_t>(size) + (size == 0));
        for (uint8_t& b : data) b = static_cast<uint8_t>(random());
        if (i % 2) data[0] = static_cast<uint8_t>(random() % 2 ? 34 : random() % 64);
        bm_element elements[20] = {};
        bm_activation activation = {};
        bm_failure failure = {};
        bm_report report = {};
        report.beams = 4;
        int32_t values[BM_DCI_MAX_FIELDS] = {};
        int32_t count = 0;
        for (int32_t direction : {0, 1}) {
            if (bm_block_decode(direction, data.data(), size, elements, 20, &count) == BM_OK) {
                for (int32_t k = 0; k < count; ++k) {
                    CHECK(elements[k].start + elements[k].size <= size);
                }
            }
        }
        bm_activation_decode(data.data(), size, &activation);
        bm_failure_decode(data.data(), size, &failure);
        bm_report_decode(data.data(), 8 * size, 64, &report, 1);
        bm_dci_decode(&s, BM_DCI_1_1, 1, data.data(), 8 * size, values);
    }
}

// RRC (TS 38.331). The octets are worked out by hand in tests/unit/signalling/test_l3_encoding.py.
void test_rrc() {
    uint8_t data[16] = {};
    int32_t size = 0, count = 0;
    int64_t values[32] = {};

    // c1, securityModeCommand, transaction 1, its first version, no optional field, NIA2 is
    // present, NEA2, NIA2
    const int64_t command[] = {0, 4, 1, 0, 0, 1, 2, 2};
    CHECK(bm_rrc_encode(BM_RRC_DOWNLINK, command, 8, data, 16, &size) == BM_OK);
    CHECK(size == 3 && data[0] == 0x22 && data[1] == 0x09 && data[2] == 0x10);
    CHECK(bm_rrc_decode(BM_RRC_DOWNLINK, data, 3, values, 32, &count) == BM_OK);
    CHECK(count == 8 && std::equal(command, command + 8, values));

    // Every shorter message, buffer, and row is refused, and nothing is written behind the end
    for (int32_t n = 0; n < 3; ++n) {
        uint8_t small[4] = {0xAA, 0xAA, 0xAA, 0xAA};
        CHECK(bm_rrc_decode(BM_RRC_DOWNLINK, data, n, values, 32, &count) == BM_ERR_MESSAGE);
        CHECK(bm_rrc_encode(BM_RRC_DOWNLINK, command, 8, small, n, &size) == BM_ERR_SIZE);
        CHECK(small[n] == 0xAA);
    }
    for (int32_t n = 0; n < 8; ++n) {
        int64_t few[9] = {};
        few[n] = 77;
        CHECK(bm_rrc_decode(BM_RRC_DOWNLINK, data, 3, few, n, &count) == BM_ERR_SIZE);
        CHECK(few[n] == 77);
        CHECK(bm_rrc_encode(BM_RRC_DOWNLINK, command, n, data, 16, &size) == BM_ERR_VALUE);
    }
    const int64_t too_many[] = {0, 4, 1, 0, 0, 1, 2, 2, 0};
    CHECK(bm_rrc_encode(BM_RRC_DOWNLINK, too_many, 9, data, 16, &size) == BM_ERR_VALUE);
    const int64_t unsupported[] = {0, 1};  // rrcResume
    CHECK(bm_rrc_encode(BM_RRC_DOWNLINK, unsupported, 2, data, 16, &size) == BM_ERR_VALUE);

    CHECK(bm_rrc_encode(BM_RRC_ROOTS, command, 8, data, 16, &size) == BM_ERR_CONFIG);
    CHECK(bm_rrc_decode(-1, data, 3, values, 32, &count) == BM_ERR_CONFIG);
    CHECK(bm_rrc_encode(BM_RRC_DOWNLINK, nullptr, 8, data, 16, &size) == BM_ERR_NULL);
    CHECK(bm_rrc_decode(BM_RRC_DOWNLINK, data, 3, nullptr, 32, &count) == BM_ERR_NULL);
}

// Any octets give a result or an error. The sanitizer builds find a wrong access.
void test_rrc_with_random_octets() {
    std::vector<int64_t> values(4096);
    std::vector<uint8_t> again(BM_RRC_MAX_OCTETS);
    uint32_t state = 1;
    int32_t accepted = 0;
    for (int32_t n = 0; n < 40000; ++n) {
        std::vector<uint8_t> data(1 + static_cast<size_t>(n) % 120);
        for (uint8_t& octet : data) {
            state = state * 1664525U + 1013904223U;
            octet = static_cast<uint8_t>(state >> 24 & (n % 3 == 0 ? state >> 16 : 0xFFU));
        }
        const int32_t length = static_cast<int32_t>(data.size());
        int32_t count = 0, size = 0;
        const int32_t status = bm_rrc_decode(n % BM_RRC_ROOTS, data.data(), length,
                                             values.data(), 4096, &count);
        CHECK(status == BM_OK || status == BM_ERR_MESSAGE || status == BM_ERR_SIZE);
        if (status != BM_OK) continue;
        ++accepted;
        CHECK(bm_rrc_encode(n % BM_RRC_ROOTS, values.data(), count, again.data(),
                            BM_RRC_MAX_OCTETS, &size) == BM_OK);
    }
    CHECK(accepted > 0);
}

// RRCReconfiguration of the main setting. A Python test keeps the octets up to date.
const uint8_t kSetup[] = {
#include "setup_message.inc"
};
constexpr int32_t kSetupSize = static_cast<int32_t>(sizeof(kSetup));

void test_setup() {
    static int64_t values[16 * kSetupSize];
    static bm_setup setup;
    CHECK(bm_setup_read(kSetup, kSetupSize, values, 16 * kSetupSize, &setup) == BM_OK);
    CHECK(setup.application_symbols == 28 && setup.sleeps == 0);
    // Beam 17 is in column 1 and row 1, so it is under wide beam 0
    CHECK(setup.states[17].ssb == 0 && setup.states[17].resource == 17);
    CHECK(setup.states[17].tracking_count == 4 && setup.states[17].tracking[0] == 64);
    CHECK(setup.states[71].ssb == 7 && setup.states[71].resource == -1);
    CHECK(setup.states[72].ssb == -1);
    CHECK(setup.round_count == 9 && setup.rounds[8].is_ssb == 1);
    const int32_t under_wide_beam_1[8] = {2, 3, 18, 19, 34, 35, 50, 51};
    CHECK(std::equal(under_wide_beam_1, under_wide_beam_1 + 8, setup.rounds[1].resources));
    CHECK(setup.rounds[1].reported == 4 && setup.rounds[1].measured_after == 4 &&
          setup.rounds[1].reported_after == 13);
    CHECK(setup.wide_period == 160 && setup.wide_count == 8 && setup.srs_count == 16);

    CHECK(bm_setup_read(kSetup, kSetupSize, values, 16 * kSetupSize, nullptr) == BM_ERR_NULL);
    CHECK(bm_setup_read(nullptr, kSetupSize, values, 16, &setup) == BM_ERR_NULL);
    CHECK(bm_setup_read(kSetup, kSetupSize, values, 16, &setup) == BM_ERR_SIZE);
    // A valid message that is no setup: the security mode command
    const uint8_t other[] = {0x22, 0x09, 0x10};
    CHECK(bm_setup_read(other, 3, values, 16, &setup) == BM_ERR_MESSAGE);
}

// Wrong bits in a real message reach the deep parts of the reader
void test_damaged_setup() {
    std::vector<uint8_t> data(kSetup, kSetup + kSetupSize);
    std::vector<int64_t> values(16 * data.size());
    std::vector<bm_setup> setup(1);
    std::mt19937 random(7);
    int32_t accepted = 0, refused = 0;
    for (int32_t n = 0; n < 6000; ++n) {
        const size_t at = random() % data.size();
        const uint8_t old = data[at];
        data[at] = static_cast<uint8_t>(old ^ (1U << random() % 8));
        const int32_t status = bm_setup_read(data.data(), kSetupSize, values.data(),
                                             static_cast<int32_t>(values.size()), setup.data());
        CHECK(status == BM_OK || status == BM_ERR_MESSAGE);
        (status == BM_OK ? accepted : refused) += 1;
        data[at] = old;
    }
    CHECK(accepted > 0 && refused > 0);
}

// One bearer, with the octets of tests/unit/signalling/test_unit_messages.py
void test_internal() {
    const double row[] = {1, 0x4601, 4, 70000, 12};
    const uint8_t content[] = {0x53, 0x49, 1, 1, 0, 0, 0, 5, 0, 0, 1, 0x41, 0, 0, 0, 11,
                               0, 1, 0x46, 1, 4, 0, 1, 0x11, 0x70, 0, 12};
    uint8_t data[64];
    int32_t size = 0, count = 0;
    CHECK(bm_internal_encode(BM_BUFFER_STATUS, 5, 321, row, 5, nullptr, 0, data, 64, &size) ==
          BM_OK);
    CHECK(size == 31 && std::memcmp(data, content, sizeof content) == 0);
    bm_internal_header header{};
    double read[8] = {};
    CHECK(bm_internal_decode(data, size, &header, read, 8, &count) == BM_OK);
    CHECK(header.type == BM_BUFFER_STATUS && header.sequence == 5 && header.slot == 321);
    CHECK(count == 5 && std::memcmp(read, row, sizeof row) == 0);
    CHECK(bm_internal_decode(data, size, &header, read, 4, &count) == BM_ERR_SIZE);
    CHECK(bm_internal_decode(data, size - 1, &header, read, 8, &count) == BM_ERR_MESSAGE);
    data[20] ^= 1;
    CHECK(bm_internal_decode(data, size, &header, read, 8, &count) == BM_ERR_PARITY);
    for (int32_t room = 0; room < 31; ++room) {  // writes nothing behind the end
        data[room] = 0xA5;
        CHECK(bm_internal_encode(1, 5, 321, row, 5, nullptr, 0, data, room, &size) == BM_ERR_SIZE);
        CHECK(data[room] == 0xA5);
    }
    CHECK(bm_internal_encode(1, 0, 0, row, 4, nullptr, 0, data, 64, &size) == BM_ERR_VALUE);
    CHECK(bm_internal_encode(BM_INTERNAL_TYPES + 1, 0, 0, row, 5, nullptr, 0, data, 64, &size) == BM_ERR_CONFIG);
    // Octets that the caller does not have
    const double payload[] = {0, 1, 1, 9};
    const uint8_t octets[2] = {0xFF, 0x80};
    CHECK(bm_internal_encode(BM_SLOT_COMMAND, 0, 0, payload, 4, octets, 2, data, 64, &size) ==
          BM_ERR_VALUE);
}

void test_slot_rules() {
    bm_slot_rules rules{264, 5, {0, 0, 0, 1, 2}, 10, 2};
    bm_slot_entry e[2] = {{BM_CHANNEL_PDCCH, 0, 23, 0, 2, 0, 264, 0},
                          {BM_CHANNEL_PDSCH, 0, 24, 2, 12, 0, 264, 1}};
    int32_t result = -1, count = 0;
    CHECK(bm_slot_check(&rules, 5, e, 2, 2, &result) == BM_OK && result == BM_SLOT_OK);
    CHECK(bm_slot_check(&rules, 3, e, 2, 2, &result) == BM_OK && result == BM_SLOT_DIRECTION);
    bm_beam_section sections[BM_MAX_SECTIONS];
    CHECK(bm_beam_control(e, 2, sections, 14, &count) == BM_OK && count == 2);
    CHECK(sections[1].first_symbol == 2 && sections[1].symbols == 12 && sections[1].beam == 24);
    CHECK(bm_beam_control(e, 2, sections, 13, &count) == BM_ERR_SIZE);
    e[1].first_symbol = 1;
    CHECK(bm_slot_check(&rules, 0, e, 2, 2, &result) == BM_OK && result == BM_SLOT_BEAMS);
    e[1].beam = 23;
    CHECK(bm_slot_check(&rules, 0, e, 2, 2, &result) == BM_OK && result == BM_SLOT_OVERLAP);
    e[1].beam = 64;
    CHECK(bm_slot_check(&rules, 0, e, 2, 2, &result) == BM_ERR_VALUE);
    rules.pattern_slots = 0;
    CHECK(bm_slot_check(&rules, 0, e, 2, 2, &result) == BM_ERR_CONFIG);
}

void test_ciphering() {
    bm_ciphering state{};
    const bm_bearer_state on[2] = {{1, 1}, {32, 1}}, twice[2] = {{1, 1}, {1, 0}};
    int32_t used = -1;
    CHECK(bm_ciphering_active(&state, 1) == 0);  // no message yet
    CHECK(bm_ciphering_update(&state, 0xFFFFFFFFU, on, 2, &used) == BM_OK && used == 1);
    CHECK(bm_ciphering_active(&state, 0x80000001U) == 1);
    CHECK(bm_ciphering_active(&state, 3) == 0 && bm_ciphering_active(&state, 0) == 0);
    CHECK(bm_ciphering_update(&state, 0, nullptr, 0, &used) == BM_OK && used == 1);  // newer
    CHECK(bm_ciphering_active(&state, 1) == 0);
    CHECK(bm_ciphering_update(&state, 0xFFFFFFFFU, on, 2, &used) == BM_OK && used == 0);
    CHECK(bm_ciphering_active(&state, 1) == 0);
    CHECK(bm_ciphering_update(&state, 1, on, 2, &used) == BM_OK);
    CHECK(bm_ciphering_update(&state, 2, twice, 2, &used) == BM_ERR_VALUE);
    CHECK(bm_ciphering_active(&state, 1) == 0 && bm_ciphering_active(nullptr, 1) == 0);
}

void test_limits() {
    const bm_limits configured{0.05, 1.0}, strict{0.01, 2.0}, loose{0.06, 2.0};
    bm_limits used{};
    CHECK(bm_limits_apply(&configured, &strict, 10, 20, 10, &used) == BM_OK);
    CHECK(used.max_outage == 0.01 && used.min_rate == 2.0);
    CHECK(bm_limits_apply(&configured, &strict, 10, 20, 20, &used) == BM_OK);
    CHECK(used.max_outage == 0.05 && used.min_rate == 1.0);
    CHECK(bm_limits_apply(&configured, &loose, 10, 20, 15, &used) == BM_ERR_VALUE);
    CHECK(used.max_outage == 0.05);
    CHECK(bm_limits_apply(&configured, &strict, 20, 20, 20, &used) == BM_ERR_VALUE);
}

// Every type with random octets and a right checksum. The sanitizers look for wrong accesses
void test_random_internal() {
    std::mt19937 random(7);
    std::vector<double> row(5000);
    for (int i = 0; i < 20000; ++i) {
        std::vector<uint8_t> data(20 + random() % 400);
        for (uint8_t& d : data) d = static_cast<uint8_t>(random() % 4 == 0 ? random() : 0);
        const auto size = static_cast<int32_t>(data.size());
        const auto content = static_cast<uint32_t>(size - 20);
        const uint8_t head[4] = {0x53, 0x49, 1, static_cast<uint8_t>(1 + random() % BM_INTERNAL_TYPES)};
        std::memcpy(data.data(), head, 4);
        data[12] = data[13] = 0;
        data[14] = static_cast<uint8_t>(content >> 8);
        data[15] = static_cast<uint8_t>(content);
        uint32_t rest = 0xFFFFFFFFU;  // CRC-32, bit by bit
        for (int32_t k = 0; k < size - 4; ++k) {
            rest ^= data[static_cast<size_t>(k)];
            for (int b = 0; b < 8; ++b) rest = (rest >> 1) ^ ((rest & 1U) ? 0xEDB88320U : 0U);
        }
        for (int k = 0; k < 4; ++k) {
            data[data.size() - 1 - static_cast<size_t>(k)] = static_cast<uint8_t>(~rest >> 8 * k);
        }
        bm_internal_header header;
        int32_t count = 0;
        const int32_t status = bm_internal_decode(data.data(), size, &header, row.data(), 5000,
                                                  &count);
        CHECK(status == BM_OK || status == BM_ERR_MESSAGE);
    }
}

}  // namespace

int main() {
    CHECK(bm_interface_version() == BM_INTERFACE_VERSION);
    const long before = allocations;
    test_crc();
    test_report();
    test_dci();
    test_activation();
    test_failure();
    test_rrc();
    test_setup();
    test_internal();
    test_slot_rules();
    test_ciphering();
    test_limits();
    CHECK(allocations == before);
    test_allocation();
    test_block();
    test_random_bytes();
    test_rrc_with_random_octets();
    test_damaged_setup();
    test_random_internal();
    if (failures == 0) std::printf("all tests passed\n");
    return failures == 0 ? 0 : 1;
}
