#!/bin/bash
# Export a .chiplet assembly to 3Dblox and lint it with OpenROAD.
#
# Usage: ./openroad/check-3dblox.sh <assembly.chiplet> [out-dir]
#            [--contract REF=DIR ...] [--pins REF=pins.json ...]
#            [--pillars pillars.json] [--netlist design.chiplet]
#
#   out-dir     default: <assembly dir>/build_3dblox
#   --contract  the die contract directory of a die; one per gds_origin die,
#               since its die.bbox_um places the die's outline around its GDS
#               origin. The exporter refuses a gds_origin die without one.
#   --pins      per-die pin list (gds_to_kicad's *.pins.json) making the export
#               bump-aware; repeatable, one per die reference.
#   --pillars   the assembly's pillar manifest (*.pillars.json): gives the
#               interposer its bumps, so each die bump is compared with the
#               bump under it. Needs --pins for each flipped die.
#   --netlist   the design's .chiplet, for the nets of an assembly without a
#               netlist of its own; only with --pillars.
#
# The exporter's container sees the assembly's directory and the out-dir, and
# read-only each contract directory, each pin list's directory and each die
# layout a contract is checked against (the exporter's --list-layouts names
# them, resolved as the .chiplet does, in a first run of the same image).
#
#   ADK_TOOLS_IMAGE   ID of the image providing the exporter, sha256:<64 hex>.
#                     Required: there is no default, and a tag is refused
#                     (the rule run.sh applies)
#
# The image providing read_3dbx/check_3dblox is the fixed tag openroad.pin
# sets in OPENROAD_3DBLOX_IMAGE. The script sources that file, so a value of
# OPENROAD_3DBLOX_IMAGE in the environment is not read.
#
# Two containers on purpose: the exporter runs from the adk-tools image, so
# what gets tested is the exporter that actually ships, and OpenROAD stays in
# its own sidecar image (see README.md).
#
# Exits non-zero on any linter WARNING or ERROR, not only on a crash. Note
# what a clean run does and does not mean: check_3dblox lints the declared
# 3Dblox model, not the artwork. It catches self-inconsistent geometry
# (z gaps, overlaps, bumps outside their region). Without --pillars it is
# blind to a die that is merely placed wrong or swapped; with it, each die
# bump without an interposer bump within 1 um is a finding. A wrong wire is
# never seen here: Assembly LVS is the tool for that.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

# shellcheck source=openroad.pin
source "$HERE/openroad.pin"
IMAGE="${OPENROAD_3DBLOX_IMAGE}"

# The exporter image is named by its ID, never by a tag: the same rule and the
# same answer as run.sh, whose comment says why. Checked before the arguments
# are read, so a refusal creates nothing, not even the out-dir.
ADK_IMAGE="${ADK_TOOLS_IMAGE:-}"
if [[ ! "$ADK_IMAGE" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    if [ -z "$ADK_IMAGE" ]; then
        echo "error: ADK_TOOLS_IMAGE is unset or empty; check-3dblox.sh has no default image" >&2
    else
        echo "error: ADK_TOOLS_IMAGE must be an image ID, sha256:<64 hex> (got '$ADK_IMAGE')" >&2
    fi
    echo "       A tag is not taken: the daemon is shared and a tag can be moved." >&2
    echo "       For an image you built, read its ID right after ./build.sh:" >&2
    echo "         docker image inspect --format '{{.Id}}' adk-tools:dev" >&2
    exit 1
fi

CHIPLET=""
OUT_DIR=""
PINS=()
CONTRACTS=()
PILLARS=""
NETLIST=""
while [ $# -gt 0 ]; do
    case "$1" in
        --pins) PINS+=("${2:?--pins needs REF=path}"); shift 2 ;;
        --contract) CONTRACTS+=("${2:?--contract needs REF=DIR}"); shift 2 ;;
        --pillars) PILLARS="${2:?--pillars needs a path}"; shift 2 ;;
        --netlist) NETLIST="${2:?--netlist needs a path}"; shift 2 ;;
        -*) echo "unknown option: $1" >&2; exit 1 ;;
        *)  if [ -z "$CHIPLET" ]; then CHIPLET="$1"
            elif [ -z "$OUT_DIR" ]; then OUT_DIR="$1"
            else echo "unexpected argument: $1" >&2; exit 1
            fi; shift ;;
    esac
done
[ -n "$CHIPLET" ] || { echo "usage: check-3dblox.sh <assembly.chiplet> [out-dir] [--contract REF=DIR ...] [--pins REF=pins.json ...] [--pillars pillars.json] [--netlist design.chiplet]" >&2; exit 1; }
if [ -n "$NETLIST" ] && [ -z "$PILLARS" ]; then
    echo "--netlist is only read with --pillars" >&2; exit 1
fi
[ -f "$CHIPLET" ] || { echo "no such .chiplet: $CHIPLET" >&2; exit 1; }

# Both images are looked up before the out-dir is made, so an image the
# daemon does not hold creates nothing either.
for image in "$ADK_IMAGE" "$IMAGE"; do
    docker image inspect "$image" >/dev/null 2>&1 || {
        echo "missing image: $image" >&2
        [ "$image" = "$IMAGE" ] && echo "build it with ./openroad/build-image.sh" >&2
        exit 1; }
done

CHIPLET=$(cd "$(dirname "$CHIPLET")" && pwd)/$(basename "$CHIPLET")
SRC_DIR=$(dirname "$CHIPLET")
NAME=$(basename "$CHIPLET" .chiplet)

# Inputs outside the assembly's directory are passed as absolute paths, each
# with the directory the container must see; a missing one stops the run
# before the out-dir is made.
REF_ARGS=()
INPUT_DIRS=()
absolute() {  # <option> <REF=path> <test flag>
    local ref="${2%%=*}" path="${2#*=}"
    if [ "$ref" = "$2" ] || [ -z "$ref" ] || [ -z "$path" ]; then
        echo "$1 expects REF=PATH, got '$2'" >&2; exit 1
    fi
    [ "$3" "$path" ] || { echo "$1 $2: no such ${4}: $path" >&2; exit 1; }
    if [ -d "$path" ]; then path=$(cd "$path" && pwd)
    else path=$(cd "$(dirname "$path")" && pwd)/$(basename "$path"); fi
    REF_ARGS+=("$1" "$ref=$path")
    if [ -d "$path" ]; then INPUT_DIRS+=("$path")
    else INPUT_DIRS+=("$(dirname "$path")"); fi
}
for spec in "${CONTRACTS[@]}"; do absolute --contract "$spec" -d directory; done
CONTRACT_ARGS=("${REF_ARGS[@]}")
for spec in "${PINS[@]}"; do absolute --pins "$spec" -f file; done
for option in "--pillars=$PILLARS" "--netlist=$NETLIST"; do
    path="${option#*=}"
    [ -n "$path" ] || continue
    [ -f "$path" ] || { echo "${option%%=*}: no such file: $path" >&2; exit 1; }
    path=$(cd "$(dirname "$path")" && pwd)/$(basename "$path")
    REF_ARGS+=("${option%%=*}" "$path")
    INPUT_DIRS+=("$(dirname "$path")")
done

# Bind the host uid so the exported files stay writable and readable on both
# sides; neither image runs as the invoking user by default.
USER_ARGS=(--rm --user "$(id -u):$(id -g)")
EXPORTER=(--entrypoint /opt/adk-tools/venv/bin/python3 "$ADK_IMAGE"
          /opt/adk-tools/adk/openroad/chiplet2dbx.py --chiplet "$CHIPLET")

# The layouts the contracts are checked against, as the exporter resolves
# them. A layout outside every mounted directory would read as missing.
if [ ${#CONTRACTS[@]} -gt 0 ]; then
    layouts=$(docker run "${USER_ARGS[@]}" -v "$SRC_DIR:$SRC_DIR:ro" \
        "${EXPORTER[@]}" --list-layouts "${CONTRACT_ARGS[@]}") || exit 1
    while IFS= read -r layout; do
        [ -n "$layout" ] && INPUT_DIRS+=("$(dirname "$layout")")
    done <<< "$layouts"
fi

OUT_DIR="${OUT_DIR:-$SRC_DIR/build_3dblox}"
mkdir -p "$OUT_DIR"
OUT_DIR=$(cd "$OUT_DIR" && pwd)

DOCKER_COMMON=("${USER_ARGS[@]}" -v "$SRC_DIR:$SRC_DIR")
[ "$OUT_DIR" = "$SRC_DIR" ] || DOCKER_COMMON+=(-v "$OUT_DIR:$OUT_DIR")
EXPORT_MOUNTS=()
declare -A mounted=(["$SRC_DIR"]=1 ["$OUT_DIR"]=1)
for dir in "${INPUT_DIRS[@]}"; do
    [ -n "${mounted[$dir]:-}" ] && continue
    mounted["$dir"]=1
    EXPORT_MOUNTS+=(-v "$dir:$dir:ro")
done

echo "== export: $NAME -> $OUT_DIR"
docker run "${DOCKER_COMMON[@]}" "${EXPORT_MOUNTS[@]}" -w "$OUT_DIR" \
    "${EXPORTER[@]}" --out-dir "$OUT_DIR" --name "$NAME" "${REF_ARGS[@]}"

# With --pillars the exporter writes the commands itself: they read the model,
# set the rule for the bumps and check.
COMMANDS="read_3dbx $NAME.3dbx
puts \"READ_3DBX_OK\"
check_3dblox"
[ -z "$PILLARS" ] || COMMANDS="source {$NAME.check.tcl}"
cat > "$OUT_DIR/check_3dblox.tcl" <<EOF
$COMMANDS
puts "CHECK_3DBLOX_OK"
exit
EOF

echo "== check_3dblox: $IMAGE"
log=$(docker run "${DOCKER_COMMON[@]}" -w "$OUT_DIR" \
    "$IMAGE" -exit "$OUT_DIR/check_3dblox.tcl" 2>&1)
echo "$log"

if printf '%s' "$log" | grep -qE '\[(WARNING|ERROR)'; then
    echo "check_3dblox reported findings (see log above)" >&2
    exit 1
fi
printf '%s' "$log" | grep -q "CHECK_3DBLOX_OK" || {
    echo "check_3dblox did not complete" >&2; exit 1; }
# The net check passes over a die bump whose interposer bump is not on the very
# same point: then there are no findings, and no clean verdict either.
compared=$(printf '%s\n' "$log" | sed -n 's/^Nets compared at \([0-9]* of [0-9]*\) die bumps.*/\1/p' | tail -1)
if [ -n "$PILLARS" ] && [ -z "$compared" ]; then
    echo "the check did not say at how many die bumps nets were compared" >&2; exit 1
fi
if [ -n "$PILLARS" ] && [ "${compared% of *}" != "${compared#* of }" ]; then
    echo "== no findings; every die bump is within 1 um of an interposer bump, but nets were compared only at $compared, those on the same point"
    exit 0
fi
echo "== clean (declared-model lint only; artwork is not checked)"
