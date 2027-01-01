// Author: Rajib Dash
//
// RRC messages (TS 38.331) in the unaligned packed encoding rules (X.691).
//
// The code follows the table in rrc_schema.inc, which is generated from the specification. The
// definitions do not contain themselves, so the depth of the calls is limited by the table, and
// the number of steps by the length of the message.
#include <cstdint>
#include <cstring>

#include "beam_messages.h"
#include "bit_fields.hpp"

namespace {

enum Kind : uint8_t {  // same order as KINDS in asn1.py
    kNone, kNull, kBool, kInt, kEnum, kBits, kOctets, kContaining, kSeq, kChoice, kList
};

struct Node {
    uint8_t kind;
    uint8_t extended;  // has an extension bit
    uint16_t first;    // first link
    uint8_t parts;     // fields, alternatives, or the type of the content
    uint8_t groups;    // groups that later releases added. Their links follow the parts
    int32_t low, high; // limits of the value or size. Of an enumeration: number of names
};

// A link is the number of a node times two, plus one if the part is optional.
#include "rrc_schema.inc"

constexpr int32_t kTwoOctets = 1 << 14;  // longer parts would be sent in pieces

const Node& node_of(int32_t link) { return kNodes[link >> 1]; }
bool optional(int32_t link) { return (link & 1) != 0; }

// Bits that choose one of a number of entries
int32_t width_of(const Node& n) { return messages::choice_bits(n.high - n.low + 1); }

int32_t optional_parts(const Node& n) {
    int32_t count = 0;
    for (int32_t i = 0; i < n.parts; ++i) count += optional(kLinks[n.first + i]) ? 1 : 0;
    return count;
}

// True if a set of up to 64 flags has none after the last one
bool fits(uint64_t flags, int32_t count) { return count >= 64 || flags >> count == 0; }

bool flag(uint64_t flags, int32_t i) { return (flags >> i & 1U) != 0; }

class Encoder {
public:
    Encoder(const int64_t* values, int32_t count, uint8_t* data, int32_t capacity)
        : values_(values), count_(count), data_(data), capacity_(int64_t{8} * capacity) {}

    // A complete encoding has whole octets, and at least one.
    int32_t complete(const Node& n) {
        const int64_t start = at_;
        const int32_t status = value(n);
        if (status != BM_OK) return status;
        const int64_t size = at_ - start;
        return put(0, size == 0 ? 8 : static_cast<int32_t>(-size & 7));
    }
    bool all_used() const { return next_ == count_; }
    int32_t octets() const { return static_cast<int32_t>(at_ / 8); }

private:
    bool take(int64_t& v) {
        if (next_ >= count_) return false;
        v = values_[next_++];
        return true;
    }

    int32_t put(uint64_t v, int32_t width) {
        if (at_ + width > capacity_) return BM_ERR_SIZE;
        while (width > 0) {
            const int32_t used = static_cast<int32_t>(at_ & 7);
            const int32_t part = width < 8 - used ? width : 8 - used;
            const uint64_t bits = v >> (width - part) & ((1U << part) - 1);
            uint8_t& octet = data_[at_ >> 3];
            if (used == 0) octet = 0;
            octet = static_cast<uint8_t>(octet | bits << (8 - used - part));
            at_ += part;
            width -= part;
        }
        return BM_OK;
    }

    // Number in a range, sent as the distance to the lower limit
    int32_t ranged(const Node& n, int64_t v) {
        if (v < n.low || v > n.high) return BM_ERR_VALUE;
        return put(static_cast<uint64_t>(v - n.low), width_of(n));
    }

    int32_t value(const Node& n) {
        int64_t v = 0;
        switch (n.kind) {
            case kNull: return BM_OK;
            case kSeq: return fields(n);
            case kContaining: return with_length(node_of(kLinks[n.first]));
            case kNone: return BM_ERR_VALUE;
            default: break;
        }
        if (!take(v)) return BM_ERR_VALUE;
        switch (n.kind) {
            case kBool: return v == 0 || v == 1 ? put(static_cast<uint64_t>(v), 1) : BM_ERR_VALUE;
            case kInt: return ranged(n, v);
            case kEnum: return chosen(n, v, n.high);
            case kBits: return bit_string(n, v);
            case kOctets: return octet_string(v);
            case kChoice: {
                const int32_t status = chosen(n, v, n.parts);
                return status != BM_OK ? status : value(node_of(kLinks[n.first + v]));
            }
            default: break;  // kList
        }
        int32_t status = ranged(n, v);
        const Node& item = node_of(kLinks[n.first]);
        for (int64_t i = 0; i < v && status == BM_OK; ++i) status = value(item);
        return status;
    }

    int32_t chosen(const Node& n, int64_t v, int32_t entries) {
        if (v < 0 || v >= entries) return BM_ERR_VALUE;
        // The extension bit is 0, as only values of the first list are sent.
        return put(static_cast<uint64_t>(v), messages::choice_bits(entries) + n.extended);
    }

    int32_t bit_string(const Node& n, int64_t size) {
        const int32_t status = ranged(n, size);
        int64_t v = 0;
        if (status != BM_OK) return status;
        if (!take(v) || v < 0 || v >> size != 0) return BM_ERR_VALUE;
        return put(static_cast<uint64_t>(v), static_cast<int32_t>(size));
    }

    int32_t octet_string(int64_t size) {
        if (size < 0 || size >= kTwoOctets) return BM_ERR_VALUE;
        int32_t status = size < 128 ? put(static_cast<uint64_t>(size), 8)
                                    : put(0x8000U | static_cast<uint64_t>(size), 16);
        for (int64_t i = 0, v = 0; i < size && status == BM_OK; ++i) {
            if (!take(v) || v < 0 || v > 255) return BM_ERR_VALUE;
            status = put(static_cast<uint64_t>(v), 8);
        }
        return status;
    }

    // Complete encoding after its length. The length takes one octet at first. If the content
    // needs two, it is moved by one octet.
    int32_t with_length(const Node& n) {
        const int64_t start = at_;
        int32_t status = put(0, 8);
        if (status == BM_OK) status = complete(n);
        if (status != BM_OK) return status;
        const int64_t size = (at_ - start) / 8 - 1, end = at_;
        if (size >= kTwoOctets) return BM_ERR_VALUE;
        if (size < 128) {
            over(start, static_cast<uint32_t>(size), 8);
            return BM_OK;
        }
        if (end + 8 > capacity_) return BM_ERR_SIZE;
        const int64_t from = (start + 8) / 8, last = (end - 1) / 8;
        std::memmove(data_ + from + 1, data_ + from, static_cast<size_t>(last - from + 1));
        over(start, 0x8000U | static_cast<uint32_t>(size), 16);
        at_ = end + 8;
        return BM_OK;
    }

    // Replaces bits that were written before
    void over(int64_t at, uint32_t v, int32_t width) {
        for (int32_t i = width - 1; i >= 0; --i, ++at) {
            const uint32_t mask = 0x80U >> (at & 7);
            uint8_t& octet = data_[at >> 3];
            octet = static_cast<uint8_t>((octet & ~mask) | ((v >> i & 1U) != 0 ? mask : 0U));
        }
    }

    int32_t fields(const Node& n) {
        const int32_t choices = optional_parts(n);
        int64_t v = 0;
        if (choices > 0 && !take(v)) return BM_ERR_VALUE;
        const uint64_t present = static_cast<uint64_t>(v);
        v = 0;
        if (n.groups > 0 && !take(v)) return BM_ERR_VALUE;
        const uint64_t added = static_cast<uint64_t>(v);
        if (!fits(present, choices) || !fits(added, n.groups)) return BM_ERR_VALUE;

        int32_t status = n.extended != 0 ? put(added != 0 ? 1 : 0, 1) : BM_OK;
        for (int32_t i = 0; i < choices && status == BM_OK; ++i) status = put(flag(present, i), 1);
        for (int32_t i = 0, k = 0; i < n.parts && status == BM_OK; ++i) {
            const int32_t link = kLinks[n.first + i];
            if (!optional(link) || flag(present, k++)) status = value(node_of(link));
        }
        if (added == 0 || status != BM_OK) return status;
        status = put(static_cast<uint64_t>(n.groups - 1), 7);
        for (int32_t i = 0; i < n.groups && status == BM_OK; ++i) status = put(flag(added, i), 1);
        for (int32_t i = 0; i < n.groups && status == BM_OK; ++i) {
            if (!flag(added, i)) continue;
            // A group is sent only if one of its fields is present.
            const Node& group = node_of(kLinks[n.first + n.parts + i]);
            if (optional_parts(group) == group.parts && next_ < count_ && values_[next_] == 0) {
                return BM_ERR_VALUE;
            }
            status = with_length(group);
        }
        return status;
    }

    const int64_t* values_;
    int32_t count_, next_ = 0;
    uint8_t* data_;
    int64_t capacity_, at_ = 0;
};

class Decoder {
public:
    Decoder(const uint8_t* data, int32_t octets, int64_t* values, int32_t capacity)
        : data_(data), end_(int64_t{8} * octets), values_(values), capacity_(capacity) {}

    // The encoding must fill its octets, with zeros after the last bit.
    int32_t complete(const Node& n) {
        const int64_t start = at_;
        const int32_t status = value(n);
        if (status != BM_OK) return status;
        const int64_t left = end_ - at_;
        if (left > 8 || (left == 8 && at_ != start)) return BM_ERR_MESSAGE;
        uint64_t rest = 0;
        get(rest, static_cast<int32_t>(left));
        return rest == 0 ? BM_OK : BM_ERR_MESSAGE;
    }
    int32_t count() const { return next_; }

private:
    int32_t give(int64_t v) {
        if (next_ >= capacity_) return BM_ERR_SIZE;
        values_[next_++] = v;
        return BM_OK;
    }

    bool get(uint64_t& v, int32_t width) {
        v = 0;
        if (width > end_ - at_) return false;
        while (width > 0) {
            const int32_t used = static_cast<int32_t>(at_ & 7);
            const int32_t part = width < 8 - used ? width : 8 - used;
            v = v << part | (data_[at_ >> 3] >> (8 - used - part) & ((1U << part) - 1));
            at_ += part;
            width -= part;
        }
        return true;
    }

    bool ranged(const Node& n, int64_t& v) {
        uint64_t distance = 0;
        if (!get(distance, width_of(n))) return false;
        v = n.low + static_cast<int64_t>(distance);
        return v <= n.high;
    }

    int32_t value(const Node& n) {
        int64_t v = 0;
        int32_t status = BM_OK;
        uint64_t bits = 0;
        switch (n.kind) {
            case kNull: return BM_OK;
            case kSeq: return fields(n);
            case kBool:
                return get(bits, 1) ? give(static_cast<int64_t>(bits)) : BM_ERR_MESSAGE;
            case kInt: return ranged(n, v) ? give(v) : BM_ERR_MESSAGE;
            case kEnum: return chosen(n, v, n.high);
            case kChoice:
                status = chosen(n, v, n.parts);
                return status != BM_OK ? status : value(node_of(kLinks[n.first + v]));
            case kList:
                if (!ranged(n, v)) return BM_ERR_MESSAGE;
                status = give(v);
                for (int64_t i = 0; i < v && status == BM_OK; ++i) {
                    status = value(node_of(kLinks[n.first]));
                }
                return status;
            case kBits:
                if (!ranged(n, v) || !get(bits, static_cast<int32_t>(v))) return BM_ERR_MESSAGE;
                status = give(v);
                return status != BM_OK ? status : give(static_cast<int64_t>(bits));
            case kOctets:
                if (!length(v)) return BM_ERR_MESSAGE;
                status = give(v);
                for (int64_t i = 0; i < v && status == BM_OK; ++i) {
                    get(bits, 8);
                    status = give(static_cast<int64_t>(bits));
                }
                return status;
            case kContaining: return with_length(node_of(kLinks[n.first]));
            default: return BM_ERR_MESSAGE;  // a field that is not supported
        }
    }

    // The extension bit of a value from a later release is 1.
    int32_t chosen(const Node& n, int64_t& v, int32_t entries) {
        uint64_t later = 0, index = 0;
        if (!get(later, n.extended) || later != 0) return BM_ERR_MESSAGE;
        if (!get(index, messages::choice_bits(entries))) return BM_ERR_MESSAGE;
        v = static_cast<int64_t>(index);
        return v < entries ? give(v) : BM_ERR_MESSAGE;
    }

    // Length in octets, which must be there
    bool length(int64_t& octets) {
        uint64_t two = 0, v = 0;
        if (!get(two, 1)) return false;
        if (two == 0) {
            if (!get(v, 7)) return false;
        } else if (!get(v, 15) || v >= kTwoOctets) {  // would be sent in pieces
            return false;
        }
        octets = static_cast<int64_t>(v);
        return octets <= (end_ - at_) / 8;
    }

    int32_t with_length(const Node& n) {
        int64_t size = 0;
        if (!length(size)) return BM_ERR_MESSAGE;
        const int64_t outer = end_;
        end_ = at_ + 8 * size;
        const int32_t status = complete(n);
        end_ = outer;
        return status;
    }

    int32_t fields(const Node& n) {
        uint64_t added = 0, present = 0;
        if (!get(added, n.extended)) return BM_ERR_MESSAGE;
        const int32_t choices = optional_parts(n);
        for (int32_t i = 0; i < choices; ++i) {
            uint64_t bit = 0;
            if (!get(bit, 1)) return BM_ERR_MESSAGE;
            present |= bit << i;
        }
        int32_t status = choices > 0 ? give(static_cast<int64_t>(present)) : BM_OK;
        const int32_t groups_at = next_;
        if (status == BM_OK && n.groups > 0) status = give(0);
        for (int32_t i = 0, k = 0; i < n.parts && status == BM_OK; ++i) {
            const int32_t link = kLinks[n.first + i];
            if (!optional(link) || flag(present, k++)) status = value(node_of(link));
        }
        return added == 0 || status != BM_OK ? status : later_groups(n, groups_at);
    }

    int32_t later_groups(const Node& n, int32_t groups_at) {
        uint64_t sent = 0, groups = 0;
        if (!get(groups, 7) || groups > 63) return BM_ERR_MESSAGE;
        for (uint64_t i = 0; i <= groups; ++i) {
            uint64_t bit = 0;
            if (!get(bit, 1)) return BM_ERR_MESSAGE;
            sent |= bit << i;
        }
        for (int32_t i = 0; i < 64; ++i) {
            if (!flag(sent, i)) continue;
            int64_t size = 0;
            const int64_t start = at_;
            if (!length(size) || size == 0) return BM_ERR_MESSAGE;
            if (i >= n.groups) {  // from a later release
                at_ += 8 * size;
                continue;
            }
            at_ = start;
            const Node& group = node_of(kLinks[n.first + n.parts + i]);
            const int32_t first = next_;
            const int32_t status = with_length(group);
            if (status != BM_OK) return status;
            if (optional_parts(group) == group.parts && values_[first] == 0) {
                return BM_ERR_MESSAGE;  // no field is present
            }
            values_[groups_at] = static_cast<int64_t>(
                static_cast<uint64_t>(values_[groups_at]) | uint64_t{1} << i);
        }
        return BM_OK;
    }

    const uint8_t* data_;
    int64_t end_, at_ = 0;
    int64_t* values_;
    int32_t capacity_, next_ = 0;
};

bool known_root(int32_t root) { return root >= 0 && root < BM_RRC_ROOTS; }

static_assert(sizeof(kRoots) / sizeof(kRoots[0]) == BM_RRC_ROOTS, "one number for each message");

}  // namespace

extern "C" {

int32_t bm_rrc_encode(int32_t root, const int64_t* values, int32_t count, uint8_t* data,
                      int32_t capacity, int32_t* octets) noexcept {
    if (values == nullptr || data == nullptr || octets == nullptr) return BM_ERR_NULL;
    if (!known_root(root) || count < 0 || capacity < 0) return BM_ERR_CONFIG;
    Encoder encoder(values, count, data, capacity);
    const int32_t status = encoder.complete(kNodes[kRoots[root]]);
    if (status != BM_OK) return status;
    if (!encoder.all_used() || encoder.octets() > BM_RRC_MAX_OCTETS) return BM_ERR_VALUE;
    *octets = encoder.octets();
    return BM_OK;
}

int32_t bm_rrc_decode(int32_t root, const uint8_t* data, int32_t octets, int64_t* values,
                      int32_t capacity, int32_t* count) noexcept {
    if (data == nullptr || values == nullptr || count == nullptr) return BM_ERR_NULL;
    if (!known_root(root) || capacity < 0) return BM_ERR_CONFIG;
    if (octets < 1 || octets > BM_RRC_MAX_OCTETS) return BM_ERR_MESSAGE;
    Decoder decoder(data, octets, values, capacity);
    const int32_t status = decoder.complete(kNodes[kRoots[root]]);
    if (status != BM_OK) return status;
    *count = decoder.count();
    return BM_OK;
}

}  // extern "C"
