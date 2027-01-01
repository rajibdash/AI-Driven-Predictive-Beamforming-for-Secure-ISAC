// Author: Rajib Dash
//
// Uses the interface from plain C.
#include "beam_core.h"

int main(void) {
    bc_timing timing = {{'D', 'D', 'D', 'S', 'U'}, 5, 56, 24, 36, 28, 1, 2, 22, 32, 24.75, 0.125};
    int64_t slot = 0;
    if (bc_interface_version() != BC_INTERFACE_VERSION) return 1;
    if (bc_report_slot(&timing, 0, &slot) != BC_OK || slot != 9) return 2;
    return 0;
}
