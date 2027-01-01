"""The cocotb side of the sigma-delta case on the two built dies, at the input VIN:
die A's gate view closes a first-order loop around die B's integrator and
comparator. Over 64 loop cycles after 24 settling ones, the DAC's ones are the
input's density, 64 (1.2 - vin) / 1.2, within two counts, and every comparator
decision is clean. This module and its twin differ only in VIN, the input its
bench applies; each case pairs one bench with the module of the same input.

Die A's CLK and DAC pads carry the complement of its core's clk and dac, high
under reset (the core drives each through an inverter). So a loop cycle starts
on CLK's fall, the core's clk rise; the undecided check samples 9 ns after it,
1 ns before the decision is latched on CLK's rise; and a loop cycle's bit is
DAC low, the core's dac high. SEL is on no net: the test holds it low, and
nothing in die A's core reads it.

It also logs each cycle's clock-to-decision at die A: from the fall of CLK to
the first rise of ISHIGH or ISLOW, as die A's gate view sees them, within the
10 ns CLK is low. The log judges nothing; what judges the window is the
undecided check."""

import statistics
from fractions import Fraction

import cocotb
from cocotb.simtime import get_sim_time
from cocotb.triggers import FallingEdge, RisingEdge, Timer

from cosim_cocotb_lib import DesignMismatch, drive, handle, observe

VIN = Fraction("0.45")  # the input the paired bench applies; the twin module differs only here
SETTLE, COUNTED = 24, 64
VDD_B = Fraction("1.2")
BAND = 2
SAMPLE_PS, LOW_PS = 9000, 10000  # the undecided check, and CLK's low time


async def master_clock(dut):
    """100 MHz on MCLK, low first."""
    while True:
        drive(dut, "A__MCLK", 0)
        await Timer(5, "ns")
        drive(dut, "A__MCLK", 1)
        await Timer(5, "ns")


async def rises(dut, name, seen):
    """The time of every rise of a decision port, in ps."""
    port = handle(dut, name)
    while True:
        await RisingEdge(port)
        seen.append(get_sim_time("ps"))


@cocotb.test()
async def density_in_band(dut):
    drive(dut, "A__RST_N", 0)
    drive(dut, "A__SEL", 0)
    cocotb.start_soon(master_clock(dut))
    seen = []
    cocotb.start_soon(rises(dut, "A__ISHIGH", seen))
    cocotb.start_soon(rises(dut, "A__ISLOW", seen))
    await Timer(20, "ns")
    drive(dut, "A__RST_N", 1)
    clk = handle(dut, "A__CLK")
    bits, undecided, starts = [], [], []
    for k in range(SETTLE + COUNTED):
        await FallingEdge(clk)
        starts.append(get_sim_time("ps"))
        await Timer(SAMPLE_PS, "ps")  # 1 ns before the decision is latched
        if observe(dut, "A__ISHIGH") == observe(dut, "A__ISLOW"):
            undecided.append(k)
        await RisingEdge(clk)
        await Timer(1, "ns")
        bits.append(1 - observe(dut, "A__DAC"))
    ones = sum(bits[SETTLE:])
    expected = COUNTED * (VDD_B - VIN) / VDD_B
    delays = []
    for start in starts:
        within = [t - start for t in seen if start < t <= start + LOW_PS]
        delays.append(min(within) if within else None)
    decided = [d for d in delays if d is not None]
    dut._log.info("bits %s", "".join(str(bit) for bit in bits))
    dut._log.info("ones %d of %d, input %s V, expected %.2f, undecided %s",
                  ones, COUNTED, VIN, float(expected), undecided)
    dut._log.info("clock-to-decision ps per cycle %s",
                  " ".join("-" if d is None else f"{d:.1f}" for d in delays))
    if decided:
        dut._log.info("clock-to-decision decided %d of %d, ps min %.1f median %.1f max %.1f; "
                      "sample at %d, latch at %d", len(decided), len(delays), min(decided),
                      statistics.median(decided), max(decided), SAMPLE_PS, LOW_PS)
    else:
        dut._log.info("clock-to-decision decided 0 of %d", len(delays))
    if undecided or abs(ones - expected) > BAND:
        raise DesignMismatch(f"{ones} ones in {COUNTED} cycles at input {VIN} V, band "
                             f"{float(expected):.2f} +- {BAND}; undecided cycles {undecided}")
