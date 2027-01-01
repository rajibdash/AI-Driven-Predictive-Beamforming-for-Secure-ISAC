// Author: Rajib Dash
//
// Uses both interfaces from plain C.
#include "beam_core.h"
#include "beam_messages.h"

int main(void) {
    bc_timing timing = {{'D', 'D', 'D', 'S', 'U'}, 5, 56, 24, 36, 28, 1, 2, 22, 32, 24.75, 0.125};
    int64_t slot = 0;
    if (bc_interface_version() != BC_INTERFACE_VERSION) return 1;
    if (bc_report_slot(&timing, 0, &slot) != BC_OK || slot != 9) return 2;
    if (bm_interface_version() != BM_INTERFACE_VERSION) return 3;
    int32_t value = 0;
    if (bm_allocation_value(264, 10, 3, &value) != BM_OK || value != 538) return 4;
    return 0;
}
