// Author: Rajib Dash
//
// Bit fields in a buffer of the caller. The first bit is the most significant one of a byte.
#ifndef SECURE_ISAC_BIT_FIELDS_HPP
#define SECURE_ISAC_BIT_FIELDS_HPP

#include <cstdint>

#include "contract.hpp"

namespace messages {

// Number of bytes that hold a number of bits
constexpr int32_t bytes_for(int32_t bits) { return (bits + 7) / 8; }

// Bits needed to choose one of a number of entries
constexpr int32_t choice_bits(int32_t number) {
    int32_t bits = 0;
    while ((int64_t{1} << bits) < number) ++bits;
    return bits;
}

inline uint32_t bit_at(const uint8_t* data, int32_t i) {
    return static_cast<uint32_t>(data[i / 8] >> (7 - i % 8)) & 1U;
}

// True if the bits after the last one are 0, as the sender leaves them
inline bool clean_end(const uint8_t* data, int32_t bits) {
    return bits % 8 == 0 || (data[bits / 8] & (0xFF >> (bits % 8))) == 0;
}

// Adds fields. The caller checks the size of the buffer before.
class Writer {
public:
    explicit Writer(uint8_t* data) : data_(data) {}
    void write(uint32_t value, int32_t width) {
        BM_EXPECT(width >= 0 && width <= 32 && (width == 32 || value >> width == 0));
        for (int32_t i = width - 1; i >= 0; --i, ++bits_) {
            if (bits_ % 8 == 0) data_[bits_ / 8] = 0;
            data_[bits_ / 8] = static_cast<uint8_t>(
                data_[bits_ / 8] | ((value >> i & 1U) << (7 - bits_ % 8)));
        }
    }
    int32_t bits() const { return bits_; }

private:
    uint8_t* data_;
    int32_t bits_ = 0;
};

// Takes fields. The caller checks the length of the message before.
class Reader {
public:
    explicit Reader(const uint8_t* data) : data_(data) {}
    int32_t read(int32_t width) {
        BM_EXPECT(width >= 0 && width < 32);
        uint32_t value = 0;
        for (int32_t i = 0; i < width; ++i) value = value << 1 | bit_at(data_, at_++);
        return static_cast<int32_t>(value);
    }

private:
    const uint8_t* data_;
    int32_t at_ = 0;
};

// Shift register for the parity bits of up to 24 bits
class Parity {
public:
    Parity(uint32_t polynomial, int32_t length)
        : polynomial_(polynomial), length_(length), mask_((1U << length) - 1) {}
    void add(uint32_t bit) {
        const uint32_t out = (rest_ >> (length_ - 1) & 1U) ^ bit;
        rest_ = (rest_ << 1 & mask_) ^ (out ? polynomial_ : 0U);
    }
    void add(const uint8_t* data, int32_t bits) {
        for (int32_t i = 0; i < bits; ++i) add(bit_at(data, i));
    }
    uint32_t value() const { return rest_; }

private:
    uint32_t polynomial_;
    int32_t length_;
    uint32_t mask_;
    uint32_t rest_ = 0;
};

struct Polynomial {
    uint32_t terms;  // below the highest power
    int32_t length;
};
constexpr Polynomial kPolynomials[6] = {{0x864CFB, 24}, {0x800063, 24}, {0xB2B117, 24},
                                        {0x1021, 16},   {0x621, 11},    {0x21, 6}};

inline uint32_t parity_of(int32_t kind, const uint8_t* data, int32_t bits) {
    Parity parity(kPolynomials[kind].terms, kPolynomials[kind].length);
    parity.add(data, bits);
    return parity.value();
}

}  // namespace messages
#endif
