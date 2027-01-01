// Author: Rajib Dash
//
// Definitions of the RRC messages as a table, and the way through it.
#ifndef SECURE_ISAC_RRC_TABLE_HPP
#define SECURE_ISAC_RRC_TABLE_HPP

#include <cstdint>

#include "messages/bit_fields.hpp"

namespace rrc {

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

inline const Node& node_of(int32_t link) { return kNodes[link >> 1]; }
inline bool optional(int32_t link) { return (link & 1) != 0; }

// Bits that choose one of a number of entries
inline int32_t width_of(const Node& n) { return messages::choice_bits(n.high - n.low + 1); }

inline int32_t optional_parts(const Node& n) {
    int32_t count = 0;
    for (int32_t i = 0; i < n.parts; ++i) count += optional(kLinks[n.first + i]) ? 1 : 0;
    return count;
}

inline bool flag(uint64_t flags, int32_t i) { return (flags >> i & 1U) != 0; }

}  // namespace rrc
#endif
