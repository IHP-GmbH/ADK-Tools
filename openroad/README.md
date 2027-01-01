# OpenROAD 3Dblox sidecar

Host-side tooling to lint an assembly with OpenROAD's `read_3dbx` and
`check_3dblox`. OpenROAD lives in its own pinned image; nothing here is part
of `adk-tools:<tag>`.

## Why a sidecar and not a bundled tool

The exporter already ships in the image (`chiplet2dbx`, from the ADK
submodule). The linter does not, because OpenROAD is a second multi-gigabyte
toolchain and the payoff is narrow (see Scope). Keeping it outside means the
distribution image stays the size it is, and the OpenROAD version is pinned
independently of the suite's release cadence.

`openroad.pin` is the lockfile: upstream repository, exact commit, image tag.
It plays the same role for OpenROAD that the `tools/` submodules play for the
rest of the suite.

## Use

```bash
./openroad/build-image.sh                    # once; JOBS=8 by default
export ADK_TOOLS_IMAGE=sha256:<64 hex>       # the adk-tools image, by ID
./openroad/check-3dblox.sh path/to/assembly.chiplet --contract U1=path/to/u1-contract ...
./openroad/verify-live.sh                    # regression gate
```

`build-image.sh` clones OpenROAD at the pinned commit into
`openroad/.openroad-src` (git-ignored, around 3 GB) and builds it with
upstream's own Dockerfile. Set `OPENROAD_SRC` to reuse an existing checkout;
it must already be at the pinned commit, the script will not move someone
else's tree. The compile runs `JOBS` jobs because upstream's Dockerfile
otherwise takes every core on the machine. JOBS does not bound the LTO link or
the dependency build, which size their jobs by the CPUs the build sees, and a
cap on the caller does not reach a build, which runs in BuildKit. Inside a
hostslot slot the slot's docker shim runs the build on a BuildKit of the
slot's own, held by docker to the slot's CPUs and memory; JOBS defaults to the
slot's CPUs.

`check-3dblox.sh` runs the exporter from the adk-tools image and the linter
from the OpenROAD image, so what gets exercised is the exporter that actually
ships. It exits non-zero on any linter warning, not only on a crash. Pass
`--contract REF=DIR` once per die anchored at its GDS origin (`gds_origin`):
the die contract's `die.bbox_um` places the die's outline around that origin,
and the exporter refuses such a die without one. Pass
`--pins REF=pins.json` (the `gds_to_kicad` artifact) once per die to make the
export bump-aware and activate the bump-alignment check. The exporter's
container sees the assembly's directory and the out-dir, plus, read-only, each
contract directory, each pin list's directory and each die layout a contract
is checked against (`chiplet2dbx.py --list-layouts` names them first). A layout
named through a variable needs that variable set inside the image, which it is
not, so name the layout by a path relative to the `.chiplet` or an absolute one.

`check-3dblox.sh` takes the adk-tools image the way `run.sh` does:
`ADK_TOOLS_IMAGE` must be the image ID, `sha256:<64 hex>`, there is no default,
and a tag is refused. For an image you built,
`docker image inspect --format '{{.Id}}' adk-tools:dev` prints the ID right
after `./build.sh`.

`verify-live.sh` runs the ADK's `test_chiplet2dbx.py` and
`test_carrier_bumps.py` against the pinned image in a local virtualenv
(`openroad/.venv`, git-ignored). Their live
tests skip themselves when the image is missing, which would make a green run
meaningless, so this script requires the image up front and fails if a live
test skipped anyway. The `chiplet-spec` drift guard skips here by design:
that repository is not a submodule of adk-tools.

## Scope: what a clean check_3dblox does and does not mean

`check_3dblox` lints the **declared 3Dblox model**, not the artwork. It is a
structural consistency check, not verification.

Caught, with the geometry this exporter emits:

| finding | code |
|---|---|
| floating chip set | ODB-0151 |
| overlapping chips | ODB-0156 |
| invalid connection region / face pairing | ODB-0207, ODB-0273 |
| bump outside its parent region (needs `--pins`) | ODB-0463 |

Four of the linter's seven checks are reachable from files. Logical
connectivity would need a netlist-to-verilog path, internal-external does not
apply to this geometry, and alignment-markers cannot be fed from files at all
(the rules are only creatable through a Tcl command).

Not caught, measured on a real two-die assembly: a die displaced from its
intended position, two dies swapped, a die flipped face-up, and a physical
open cut into the interposer artwork all pass **clean**. Use the assembly
DRC and LVS stages for those; this linter cannot see them.

The export is also lossy by declaration: metallurgy per layer, connection
method identity, fab DRC parameters, GDS artwork, polygonal boundaries and
wire-bond `io_pads` have no 3Dblox target and are dropped. The reverse
direction (3Dblox to `.chiplet`) is deliberately not provided.

## Related

Chiplet Studio ships an equivalent two-step flow as an example
(`examples/openroad_3dblox/` in that repository). Its Flow Pipeline panel
lists the two steps and starts neither; they are run in a terminal. The Tcl the
scripts here generate is intentionally identical. At the Studio commit this repository pins, that
example's two dies are anchored at their GDS origin and name neither a layout
nor a contract, so the exporter pinned here refuses it until the example is
updated.

## Known upstream issue

A pure black-box `ChipletDef` with no `APR_tech_file` segfaults `read_3dbv` on
this build: `dbBlock::create` dereferences the chip's technology without a
null check. The exporter works around it by emitting a units-only technology
LEF per `.chiplet` technology. Not reported upstream yet.
