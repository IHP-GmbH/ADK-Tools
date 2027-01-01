# A sigma-delta converter split over two processes

An analog-to-digital converter made of two dies from two foundries' processes,
placed face down side by side on an IntM4TM2 silicon interposer. The digital die
(GF180MCU) holds the loop's logic. The analog die (IHP SG13G2) holds the
integrator and the comparator. Four wires between them close the loop.

This folder is a record of one run of the design flow, `2026-12-27_05-56-36Z`:
its input, its settings, the finished layouts and the reports, as the run left
them. The dies and the interposer have not been fabricated.

| | |
|---|---|
| digital die, `U1` | `SD_CORE_BONDPAD`, GF180MCU, 1 mm by 1 mm |
| analog die, `U2` | `SD_AFE_BONDPAD`, IHP SG13G2, 1 mm by 1 mm |
| interposer | 2 mm by 3.5 mm, the dies 0.5 mm apart |
| nets | 13: four between the dies, three supplies, six to the outside only |
| metal routing | 93 segments, 17.98 mm, on two metal layers, with 32 vias |
| attachment | 28 pillars |
| wire-bond pads at the interposer's edge | 9 |

The whole connection between the dies is one line of `system.chiplet`:

    - {ends: [U1, U2], ports: [CLK, DAC, ISHIGH, ISLOW], net_suffix: _n}

The converter's output bits have no wire-bond pad of their own.

## What the run found

| check | rules | violations | report |
|---|---|---|---|
| interposer design rules | 267 | 0 | `reports/interposer_rules.lyrdb` |
| seal ring and metal density of the interposer | 41 | 0 | `reports/seal_ring_and_density_rules.lyrdb` |
| assembly design rules | 14 | 0 | `reports/assembly_rules.lyrdb` |
| main design rules of the analog die | 550 | 0 | `reports/analog_die_rules.lyrdb` |
| wiring of the assembly against the intended connections | 13 nets | 0 | `reports/wiring_check.json` |

The rule counts are the categories in each report.

What the run does not show:

- The digital die borrows IHP's copper pillar. No foundry has confirmed that
  pillar for GF180MCU, and no rule compares the pillars with the die pads, which
  were made for bond wires.
- The run had no rules for the digital die. It took that die's own rule checks,
  and the layout-versus-schematic comparison of both dies, from the records of
  their builds (`inputs/dies/<die>/build-record.json`).
- Supply voltages, currents and voltage drop were not checked.
- The flow has checkpoints for a person. In this run a script passed them.

## Files

| path | what it is |
|---|---|
| `system.chiplet` | the system: dies, places, connections, supplies, wire-bond pads |
| `inputs/dies/<die>/` | a finished die: `layout.gds`, its pads, the record of its build, its outline |
| `inputs/registry/` | the attachment methods the run used, and where they came from |
| `inputs/IDENTITY.sha256` | the hashes of the input files |
| `settings/` | what the run made of the input: the full system file, the pads of each net, the input of the wiring check, the profile of the wire-bond pads, and `run_manifest.json` with every step, command and tool version |
| `outputs/system.oas` | the finished system: interposer, pillars and dies |
| `outputs/interposer.oas` | the finished interposer alone, with its metal fill |
| `outputs/system.*.json` | die outlines, attachment methods and pillars, as the assembly rules read them |
| `outputs/board/` | the KiCad board, schematic and rules, the connection sheet, and the system file written with the layouts |
| `reports/` | the reports named above, and placement, routing, pads, fill density, vias and the smallest margins to the interposer rules |
| `simulation/` | the files and results of the separate simulation, see below |
| `scripts/same_interposer.py` | compares the interposer file with the interposer in the system file |
| `scripts/registry_change.py` | compares the attachment methods with the public ones |
| `files.sha256` | the hashes of all files but this page |

In `outputs/system.oas` the analog die is complete. The digital die is there as
its outline and pads only; its full layout is
`inputs/dies/SD_CORE_BONDPAD/layout.gds`. The wiring check read both full layouts.

The run wrote both layouts as GDS. They stand here as OASIS, converted with
KLayout. Cells and polygons are the same, each as often, and so are the words
and places of the texts. OASIS keeps no size, rotation or alignment of a text,
and the line break in the information texts on layer 63/0 became a `*`. The JSON
files and reports name the GDS files of the run:

| file here | SHA-256 of the GDS file of the run |
|---|---|
| `outputs/system.oas` | `8bd6b6248fa6a1f41495ca5022f3b108e13a210fe426f6384d6f5f81a24f879c` |
| `outputs/interposer.oas` | `8a5bb0596a5103a5a2b980398a053a40f6d6af4e5e49bef0d8d293242e0e9449` |

Some reports stand under a plainer name than in the run; their content is
unchanged. Paths that begin with `/work/`, `/opt/` or `/nix/` are places inside
the container of the run.

## What you can repeat today

All of this needs public files only. It was tried on Ubuntu 24.04.

Check that the files are complete, in this folder:

    sha256sum -c --quiet files.sha256
    (cd inputs && sha256sum -c --quiet IDENTITY.sha256)

### Get KLayout and the public rules

Ubuntu's own KLayout package is too old; the rules ask for 0.29.11 or newer.

    sudo apt-get install -y git curl python3-venv
    curl -fLO https://www.klayout.org/downloads/Ubuntu-24/klayout_0.30.5-1_amd64.deb
    sudo apt-get install -y ./klayout_0.30.5-1_amd64.deb
    python3 -m venv ~/adk-venv
    ~/adk-venv/bin/pip install klayout==0.30.5 PyYAML==6.0.3
    git clone --branch v2026.12.1 https://github.com/IHP-GmbH/IHP-Open-ADK.git ~/rules/IHP-Open-ADK
    git clone --branch v2026.12.1 https://github.com/IHP-GmbH/OpenIntM4TM2.git ~/rules/OpenIntM4TM2
    git clone --branch v2026.12.1 https://github.com/IHP-GmbH/IHP-Interconnect-IntM4TM2.git ~/rules/IHP-Interconnect-IntM4TM2

### Run the assembly and interposer rules

In this folder:

    ~/adk-venv/bin/python3 ~/rules/IHP-Open-ADK/klayout/drc/run_drc.py \
        --path outputs/system.oas \
        --interposer-adapter intm4tm2 --interconnect-adapter ihp_cupillar \
        --interconnect-methods outputs/system.ixn_methods.json \
        --manifest outputs/system.boundaries.json \
        --run_dir ~/rules/check/assembly --report ~/rules/check/assembly.lyrdb
    ~/adk-venv/bin/python3 ~/rules/OpenIntM4TM2/libs.tech/klayout/tech/drc/run_drc.py \
        --path outputs/interposer.oas --topcell INTERPOSER \
        --run_dir ~/rules/check/interposer
    ~/adk-venv/bin/python3 ~/rules/OpenIntM4TM2/libs.tech/klayout/tech/drc/run_drc.py \
        --path outputs/interposer.oas --topcell INTERPOSER \
        --deck sealring --density --require_sealring \
        --run_dir ~/rules/check/seal_ring_and_density

Each command ends with exit code 0. The first prints
`ADK DRC PASSED: No violations detected`, the other two
`DRC PASSED: No violations detected`.

### Run the foundries' rules on the two dies

These are the public KLayout rules of the two process design kits, at the
versions the dies were built with. Only the rule files are fetched:

    git clone --filter=blob:none --no-checkout https://github.com/IHP-GmbH/IHP-Open-PDK.git ~/rules/IHP-Open-PDK
    git -C ~/rules/IHP-Open-PDK sparse-checkout set ihp-sg13g2/libs.tech/klayout
    git -C ~/rules/IHP-Open-PDK checkout 22f43352dd8219f9007eb659e422e0d5fe28c5fb
    git clone --filter=blob:none --no-checkout https://github.com/wafer-space/gf180mcu.git ~/rules/gf180mcu
    git -C ~/rules/gf180mcu sparse-checkout set gf180mcuD/libs.tech/klayout
    git -C ~/rules/gf180mcu checkout 77cb86086e6bcded39e5e3f2d25ab234b6cdee65

The analog die's main rules, as in the run, without the recommended ones:

    klayout -b -zz -r ~/rules/IHP-Open-PDK/ihp-sg13g2/libs.tech/klayout/tech/drc/ihp-sg13g2.drc \
        -rd input=inputs/dies/SD_AFE_BONDPAD/layout.gds -rd report=$HOME/rules/check/analog_die.lyrdb \
        -rd no_recommended=true -rd run_mode=deep -rd threads=2
    grep -c '<item>' ~/rules/check/analog_die.lyrdb

The digital die's main, density and antenna rules, also without the recommended
ones. The run did not have these:

    G=~/rules/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc
    D=inputs/dies/SD_CORE_BONDPAD/layout.gds
    klayout -b -zz -r $G/gf180mcu.drc -rd input=$D -rd report=$HOME/rules/check/digital_die.lyrdb \
        -rd feol=true -rd beol=true -rd dummy=true -rd dummy_no_sub_prev=true \
        -rd offgrid=true -rd conn_drc=true -rd wedge=true -rd run_mode=deep -rd thr=2
    klayout -b -zz -r $G/rule_decks/density.drc -rd input=$D \
        -rd report=$HOME/rules/check/digital_die_density.lyrdb -rd run_mode=tiling -rd thr=2
    klayout -b -zz -r $G/rule_decks/antenna.drc -rd input=$D \
        -rd report=$HOME/rules/check/digital_die_antenna.lyrdb -rd run_mode=deep -rd thr=2
    grep -c '<item>' ~/rules/check/digital_die*.lyrdb

KLayout ends with exit code 0 whether it finds violations or not, so the last
line of each block counts them. Every count is 0, and `grep` ends with exit code
1 when it finds nothing. The density rules print each measured share of metal;
their report names a rule only when it is violated.

### Compare the files with each other

The attachment methods are a copy of some files of IHP-Interconnect-IntM4TM2
v2026.12.1. The content of one file is changed: it has one more method, for the
digital die.

    ~/adk-venv/bin/python3 scripts/registry_change.py ~/rules/IHP-Interconnect-IntM4TM2

It names that method and nothing else.

The interposer file is the interposer of the system file plus its metal fill.
The flow leaves the system file without fill, because the dies in it draw on
the same metal layers.

    ~/adk-venv/bin/python3 scripts/same_interposer.py outputs/system.oas outputs/interposer.oas

It ends with `0 differences`.

## What you cannot repeat yet

Placing and routing the system, the wiring check and the simulation need parts
of the flow whose repositories are still private: packaging-flow,
interposer-pnr, assembly-lvs and chiplet-cosim. The dies were built with
chiplet-die-flow, which is private too. The run used the container image of the
ADK-Tools release v2026.12.1. That image is not offered for download, and it
cannot be built without those repositories.

## The simulation

`simulation/` belongs to a separate simulation of 2026-12-26, made with a
development version of chiplet-cosim. It is not part of the run above. The
digital die is its gate netlist, without delays. The analog die is its
transistor netlist. Each of the four wires is a fixed model of a 1 mm line, not
the routed wire. The supplies are ideal.

| input | ones in 64 cycles | expected |
|---|---|---|
| 0.45 V | 40 | 40.00 |
| 0.70 V | 26 | 26.67 |

This tests the logic. It says nothing about timing, precision or the routed
layout.

| path | what it is |
|---|---|
| `sd_built_tt_<input>.cosim.yaml`, `.cosim.lock` | the case, and the hashes of the transistor models it read |
| `sd_built.chiplet` | the connections between the dies |
| `eda/netlist/`, `eda/sim_model/` | the gate netlist of the digital die and the empty model of its bond pad; `eda/eda-views.json` lists all files of that die, most of which the simulation does not read and which are not here |
| `view/` | the transistor netlist of the analog die, without its decoupling and filler cells |
| `channel_*.spice`, `channel_origin.json` | the wire models and how they were calculated |
| `a/`, `bench/` | the loads of the pads, the input source and the test |
| `results/<input>/` | the verdict and the simulator's output |

The models of the process design kits are not here. The kits are public, at the
versions named above. The Verilog models of the digital die's cells are
`gf180mcu_fd_sc_mcu7t5v0.v` and `primitives.v` in
`gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/verilog/` of gf180mcu;
`eda/eda-views.json` gives their hashes. The `.cosim.lock` files name the
transistor models and give theirs.

## Licence

The system, the dies' own design, the simulation case and the script are
GPL-3.0-or-later. Parts from others keep their Apache-2.0 licence: the cells of
both process design kits, the attachment methods, the interposer's seal ring and
pads, and the amplifier and the comparator of the analog die, which are changed
copies of IHP__OTA1336 and IHP__CMP7345 by Krzysztof Herman. `NOTICE.md` at the
top of this repository names each source and the files it is in.
