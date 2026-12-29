# Two small dies on solder bumps and on copper pillars

A one-bit link between two IHP SG13G2 dies, placed face down side by side on an
IntM4TM2 silicon interposer. The same system stands here twice: attached with
solder bumps and attached with copper pillars.

The driver die sends one pseudo-random bit per clock, together with its clock
and its reset. The echo die registers the bit and sends it back. `STATUS` on
the driver goes high after 127 right bits in a row, one whole period of the
pattern, and low again at the first wrong one. `INVERT` on the echo turns the
bit round, so that `STATUS` has to go low.

| | |
|---|---|
| dies | driver and echo, 0.8 mm by 0.8 mm each |
| die pads | 9 on the driver, 7 on the echo |
| nets | 10: four between the dies, two supplies, four to the outside only |
| wire-bond pads at the interposer's edge | 6 |
| pad opening | 60 um for solder bumps, 35 um for copper pillars |

The two system files differ in the attachment method, the route entry and the
die folders. Each method has its own two dies, because the pad opening differs;
the logic is the same.

## What made these files

A development version of the design flow made the dies and the systems. That
version is not published yet, and the released ADK-Tools image cannot build
this example. It also is not one of the image's own checks. The rules of the
release v2026.12.1 can be run on the finished layouts, see below. The dies have
not been fabricated. Their bond pads carry no ESD protection.

In that development version both systems ended with matching nets and with no
finding of the interposer and assembly design rules. Each die passed its own
design rules, its layout-versus-schematic comparison and its timing. The wire
between the dies entered the timing as an estimated range of 0.05 pF to 0.40 pF
and was not extracted from the layout.

## Files

| path | what it is |
|---|---|
| `system.sbump.chiplet`, `system.pillar.chiplet` | the two systems: dies, places, nets, supplies, wire-bond pads |
| `dies/<die>_<method>/` | a finished die: `layout.gds`, its pads (`pins.json`, `die-contract.json`) and the record of its build |
| `dies/<die>_<method>.sha256` | the hashes of that folder |
| `sources/rtl/` | the logic of both dies |
| `sources/tb_link.v` | a simulation of the link, with wires that can be broken |
| `sources/cores/` | how each core was built: settings, constraints, the core's contract |
| `sources/dies/` | how each core got its pads: top module, pad list, settings, constraints, pad netlist |
| `outputs/<method>/system.oas` | the finished system: interposer, attachment and both dies |
| `outputs/<method>/interposer.oas` | the finished interposer alone, with its metal fill |
| `outputs/<method>/system.boundaries.json`, `system.ixn_methods.json` | the die outlines and the attachment method, as the assembly rules read them |
| `outputs/<method>.sha256` | the hashes of that folder |
| `scripts/same_interposer.py` | compares the interposer file with the interposer in the system file |
| `scripts/openings_by_hand.py` | compares the pad openings of the dies with those of an interposer |

The flow wrote both layouts as GDS, 139 MB per method. They stand here as OASIS,
converted with KLayout. Cells and polygons are the same, each as often, and so
are the words and places of the texts. OASIS keeps no size, rotation or
alignment of a text, and the line break in three information texts on layer
63/0 became a `*`. Published numbers about this example were read on the GDS
files, and the JSON files beside the layouts name those GDS files.

The flow puts the metal fill into the interposer file only. The system file
stays without it, because the dies in it draw on the same metal layers.

The settings name files under `inputs/`. The flow puts them there: the logic for
the cores; for the dies the built core and the bond pad cell of the method.

## What you can do with it today

Check that the files are complete:

    (cd dies && sha256sum -c *.sha256)
    (cd outputs && sha256sum -c *.sha256)

Simulate the link with Icarus Verilog:

    cd sources
    iverilog -g2005 -o link tb_link.v rtl/LINK_DRIVER_core.v rtl/LINK_ECHO_core.v
    vvp -n link                    # last=1: STATUS is high at the end
    vvp -n link +net=3 +val=0      # the wire d2d_f is stuck low, last=0
    vvp -n link +invert=1          # INVERT is high, last=0

Open a layout in KLayout, or read one of the two `.chiplet` files: they are plain YAML.

### Run the released rules on the finished layouts

This needs KLayout, Python and two public repositories at the release v2026.12.1,
not the ADK-Tools image. On Ubuntu 24.04, whose own KLayout package is too old
(the rules ask for 0.29.11 or newer):

    sudo apt-get install -y git curl python3-venv
    curl -fLO https://www.klayout.org/downloads/Ubuntu-24/klayout_0.30.5-1_amd64.deb
    sudo apt-get install -y ./klayout_0.30.5-1_amd64.deb
    python3 -m venv ~/adk-venv
    ~/adk-venv/bin/pip install klayout==0.30.5 PyYAML==6.0.3
    git clone --branch v2026.12.1 https://github.com/IHP-GmbH/IHP-Open-ADK.git ~/rules/IHP-Open-ADK
    git clone --branch v2026.12.1 https://github.com/IHP-GmbH/OpenIntM4TM2.git ~/rules/OpenIntM4TM2

Then, in this folder, the assembly rules on the system and the interposer rules
on the interposer, here for solder bumps:

    ~/adk-venv/bin/python3 ~/rules/IHP-Open-ADK/klayout/drc/run_drc.py \
        --path outputs/sbump/system.oas \
        --interposer-adapter intm4tm2 --interconnect-adapter ihp_sbump \
        --interconnect-methods outputs/sbump/system.ixn_methods.json \
        --manifest outputs/sbump/system.boundaries.json \
        --run_dir ~/rules/check/sbump --report ~/rules/check/sbump.lyrdb
    ~/adk-venv/bin/python3 ~/rules/OpenIntM4TM2/libs.tech/klayout/tech/drc/run_drc.py \
        --path outputs/sbump/interposer.oas --topcell INTERPOSER \
        --run_dir ~/rules/check/sbump_interposer

For copper pillars, write `pillar` for `sbump` and `ihp_cupillar` for
`ihp_sbump`. Each command ends with exit code 0. The first prints
`ADK DRC PASSED: No violations detected`, the second
`DRC PASSED: No violations detected`.

### Compare the layouts with each other

The two scripts need Python with the `klayout` module (`pip install klayout`).
In this folder:

    python3 scripts/same_interposer.py outputs/sbump/system.oas outputs/sbump/interposer.oas
    python3 scripts/openings_by_hand.py outputs/sbump/system.oas 60 36 \
        U1=dies/LINK_DRIVER_SBUMP/layout.gds@780,1782 U2=dies/LINK_ECHO_SBUMP/layout.gds@780,780

The first ends with `0 differences`, the second with
`16 die pads, 16 interposer openings, 0 that do not fit`. For copper pillars the
second takes `35 35` and the two `PILLAR` dies.

`scripts/openings_by_hand.py` is here because the flow does not yet compare the
pads of a die with the attachment method: dies with copper-pillar pads on a
solder-bump interposer pass its checks. The script reads the layouts alone and
names every pad whose opening has another size, method or centre than the
interposer's. Give it the dies of the other method to see that.

## Licence

The logic, the settings and the scripts are GPL-3.0-or-later. The die and
system layouts also hold standard cells of the IHP Open PDK, which keep their Apache-2.0
licence; see `NOTICE.md` at the top of this repository.
