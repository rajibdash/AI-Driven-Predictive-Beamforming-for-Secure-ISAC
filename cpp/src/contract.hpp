// Author: Rajib Dash
//
// Contracts between functions inside the libraries, for debugging only.
//
// BM_EXPECT stops the program if our own code breaks a rule, for example a field that is wider
// than its value. It exists only in builds with BM_CONTRACTS, which are those with a sanitizer. In
// the normal build it costs nothing, and the condition is not evaluated.
//
// It is never used for input of a caller or for a received message. These are checked in every
// build, and give an error code.
#ifndef SECURE_ISAC_CONTRACT_HPP
#define SECURE_ISAC_CONTRACT_HPP

#if defined(BM_CONTRACTS)
#include <cstdio>
#include <cstdlib>
#define BM_EXPECT(condition)                                                                 \
    do {                                                                                     \
        if (!(condition)) {                                                                  \
            std::fprintf(stderr, "%s:%d: contract broken: %s\n", __FILE__, __LINE__, #condition); \
            std::abort();                                                                    \
        }                                                                                    \
    } while (false)
#else
#define BM_EXPECT(condition) static_cast<void>(sizeof(!(condition)))
#endif

#endif
