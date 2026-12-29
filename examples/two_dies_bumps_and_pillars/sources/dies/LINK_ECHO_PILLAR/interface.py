# SPDX-License-Identifier: GPL-3.0-or-later
"""What each pad of the echo die connects to, written by hand and not read from the layout."""
from chiplet_die_flow.bondpad_contract import build_contract

MACRO_INSTANCE = "u_core"
MACRO_MASTER = "LINK_ECHO_core"
MAPPING = {"INVERT": "invert",
           "d2d_fclk": "d2d_fclk", "d2d_frst_n": "d2d_frst_n", "d2d_f": "d2d_f", "d2d_r": "d2d_r",
           "VDD": "VDD", "VSS": "VSS"}
PORTS, BINDINGS = build_contract(MAPPING, inputs={"INVERT", "d2d_fclk", "d2d_frst_n", "d2d_f"},
                                 supplies={"VDD": "POWER", "VSS": "GROUND"})
