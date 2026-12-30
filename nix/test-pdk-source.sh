#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
#
# Tests for nix/pdk-source.nix, nix/sg13g2-pdk.nix and nix/pdk-kit.nix, the
# last through nix/sg13cmos5l-pdk.nix, on stub inputs: stand-in parent and
# submodule trees with made-up revs and narHashes, never the real PDK, so
# nothing is fetched.
#
# The first part evaluates the statement with nix-instantiate alone. The
# second builds the two packages on those stubs with the nixpkgs flake.lock
# names, which must already be in the store: before evaluating anything that
# imports it, it refuses to run when that store path is not valid, and then
# when a dry run would fetch or build anything but its own stub derivations.
# --eval-only skips it (its checks then count as not run, not as passed).
#
# Needs nix, python3 and coreutils. Writes only under one mktemp directory,
# and into the store the stub trees and the trees built from them.
#
# Usage: nix/test-pdk-source.sh [--eval-only]

set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
lock="$here/../flake.lock"
eval_only=0
[ "${1:-}" = "--eval-only" ] && eval_only=1

work="$(mktemp -d "${TMPDIR:-/tmp}/adk-pdk-source-test.XXXXXX")"
trap 'chmod -R u+w "$work" 2>/dev/null; rm -rf "$work"' EXIT
work="$(realpath "$work")"

passed=0
failed=0

# expect <0|1> <description> <command...>
expect() {
    local want="$1" what="$2" got
    shift 2
    ( "$@" ) >"$work/last.out" 2>&1
    got=$?
    [ "$got" -eq 0 ] || got=1
    if [ "$got" -eq "$want" ]; then
        passed=$((passed + 1))
    else
        failed=$((failed + 1))
        echo "FAIL: $what (exit $got, expected $want)"
        sed 's/^/    /' "$work/last.out"
    fi
}

# expect_out <description> <pattern>: a line of the last output matches.
expect_out() {
    if grep -q -E -- "$2" "$work/last.out"; then
        passed=$((passed + 1))
    else
        failed=$((failed + 1))
        echo "FAIL: $1 (no line matches $2)"
        sed 's/^/    /' "$work/last.out"
    fi
}

rev_p=1111111111111111111111111111111111111111
rev_a=2222222222222222222222222222222222222222
rev_b=3333333333333333333333333333333333333333
nar_p="sha256-$(printf 'p%.0s' $(seq 43))="
nar_a="sha256-$(printf 'a%.0s' $(seq 43))="
nar_b="sha256-$(printf 'b%.0s' $(seq 43))="
sub_a=ihp-sg13g2/libs.tech/klayout/python/pycell4klayout-api
sub_b=ihp-sg13g2/libs.tech/klayout/python/pypreprocessor

# The parent's .gitmodules at SG13G2_REF, tab-indented as upstream writes it,
# its entries out of path order.
gitmodules() {
    printf '[submodule "%s"]\n\tpath = %s\n\turl = https://example.invalid/%s\n' \
        ihp-sg13g2/libs.tech/palace ihp-sg13g2/libs.tech/palace p \
        "$sub_b" "$sub_b" b \
        ihp-sg13g2/libs.tech/digital ihp-sg13g2/libs.tech/digital d \
        "$sub_a" "$sub_a" a \
        ihp-sg13g2/libs.tech/openems/openems_ihp_sg13g2 ihp-sg13g2/libs.tech/openems/openems_ihp_sg13g2 o
}

# A stub parent tree; its .gitmodules is gitmodules() unless given.
parent_tree() {
    local d="$work/$1"
    mkdir -p "$d/ihp-sg13g2/libs.tech/klayout/python"
    echo "parent file" >"$d/ihp-sg13g2/README"
    # Beside it: what every PDK shares, and another PDK, which only a tree of
    # its own holds.
    mkdir -p "$d/ihp-common" "$d/ihp-other/libs.tech"
    echo "shared file" >"$d/ihp-common/README"
    echo "other PDK" >"$d/ihp-other/libs.tech/file"
    if [ $# -gt 1 ]; then printf '%s' "$2" >"$d/.gitmodules"; else gitmodules >"$d/.gitmodules"; fi
    echo "$d"
}
sub_tree() {
    local d="$work/$1"
    mkdir -p "$d"
    echo "$1" >"$d/marker"
    echo "$d"
}

good_parent="$(parent_tree good)"
sa="$(sub_tree sub-a)"
sb="$(sub_tree sub-b)"

# The arguments pdk-source.nix takes, as JSON. case_json <parent dir> and
# key=value edits applied by python (a value of DEL removes the key).
case_json() {
    python3 - "$@" <<'PY'
import json, sys
parent, edits = sys.argv[1], sys.argv[2:]
import os
e = os.environ
a = {
    "parent": {"input": "ihp-open-pdk",
               "src": {"outPath": parent, "rev": e["rev_p"], "narHash": e["nar_p"]}},
    "submodules": {
        e["sub_b"]: {"input": "pypreprocessor",
                     "src": {"outPath": e["sb"], "rev": e["rev_b"], "narHash": e["nar_b"]}},
        e["sub_a"]: {"input": "pycell4klayout-api",
                     "src": {"outPath": e["sa"], "rev": e["rev_a"], "narHash": e["nar_a"]}},
    },
}
for edit in edits:
    key, _, value = edit.partition("=")
    *path, last = key.split(".")
    node = a
    for k in path:
        node = node[{"A": e["sub_a"], "B": e["sub_b"]}.get(k, k)]
    last = {"A": e["sub_a"], "B": e["sub_b"]}.get(last, last)
    if value == "DEL":
        del node[last]
    else:
        node[last] = json.loads(value) if value.startswith(("{", "[")) else value
print(json.dumps(a))
PY
}
export rev_p rev_a rev_b nar_p nar_a nar_b sub_a sub_b sa sb

# statement <parent dir> [edits...]: evaluate, JSON to $work/stmt.json.
statement() {
    nix-instantiate --eval --strict --json --argstr args "$(case_json "$@")" --expr "
      { args }:
      let r = import $here/pdk-source.nix (builtins.fromJSON args);
      in { inherit (r) file format statement json; placeholder = builtins.placeholder \"out\"; }
    " >"$work/stmt.json"
}

# ---- evaluation ------------------------------------------------------------

expect 0 "a parent with two of its five submodules copied" statement "$good_parent"
expect 0 "... states exactly the inputs, sorted, and the three left out" python3 - "$work/stmt.json" <<'PY'
import json, os, sys
e = os.environ
r = json.load(open(sys.argv[1]))
want = {
    "format": "adk-tools-pdk-source/v1",
    "parent": {"input": "ihp-open-pdk", "rev": e["rev_p"], "narHash": e["nar_p"]},
    "submodules": [
        {"path": e["sub_a"], "input": "pycell4klayout-api", "rev": e["rev_a"], "narHash": e["nar_a"]},
        {"path": e["sub_b"], "input": "pypreprocessor", "rev": e["rev_b"], "narHash": e["nar_b"]},
    ],
    "not_fetched": [
        "ihp-sg13g2/libs.tech/digital",
        "ihp-sg13g2/libs.tech/openems/openems_ihp_sg13g2",
        "ihp-sg13g2/libs.tech/palace",
    ],
}
assert r["file"] == "pdk-source.json", r["file"]
assert r["format"] == want["format"], r["format"]
assert r["statement"] == want, r["statement"]
text = json.dumps(dict(want, materialized_at=r["placeholder"]), sort_keys=True, separators=(",", ":"))
assert r["json"] == text, (r["json"], text)
assert "materialized_at" not in r["statement"]
PY

expect 0 "no submodule copied" statement "$good_parent" submodules='{}'
expect 0 "... leaves all five in not_fetched, in order" python3 -c "
import json, sys
r = json.load(open('$work/stmt.json'))['statement']
assert r['submodules'] == [], r
assert r['not_fetched'] == sorted(r['not_fetched']) and len(r['not_fetched']) == 5, r
"

odd="$(parent_tree odd "$(printf '[Submodule "x"]\r\n  Path=%s  \r\n[submodule "y"]\n\tpath\t=\t%s\n# path = a/comment\n' "$sub_a" "$sub_b")")"
expect 0 "a capitalised key, no spaces, CRLF, tabs and a comment line" statement "$odd"
expect 0 "... read as the two paths" python3 -c "
import json
r = json.load(open('$work/stmt.json'))['statement']
assert [s['path'] for s in r['submodules']] == ['$sub_a', '$sub_b'] and r['not_fetched'] == [], r
"

refuse() {
    local what="$1" pattern="$2"
    shift 2
    expect 1 "$what" statement "$@"
    expect_out "... named" "$pattern"
}
refuse "a parent without a rev (a path: input)" "the parent \\(ihp-open-pdk\\) has no 40-hex rev" \
    "$good_parent" parent.src.rev=DEL
refuse "a parent with a dirtyRev only" "the parent \\(ihp-open-pdk\\) has no 40-hex rev" \
    "$good_parent" parent.src.rev=DEL parent.src.dirtyRev="$rev_p-dirty"
refuse "a submodule without a rev" "$sub_b \\(pypreprocessor\\) has no 40-hex rev" \
    "$good_parent" submodules.B.src.rev=DEL
refuse "a short rev" "has no 40-hex rev" "$good_parent" submodules.A.src.rev=2222222
refuse "an uppercase rev" "has no 40-hex rev" "$good_parent" parent.src.rev=ABCDEF1111111111111111111111111111111111
refuse "a parent without a narHash" "the parent \\(ihp-open-pdk\\) has no sha256 narHash" \
    "$good_parent" parent.src.narHash=DEL
refuse "a sha1 narHash" "has no sha256 narHash" "$good_parent" submodules.A.src.narHash=sha1-AAAAAAAAAAAAAAAAAAAAAAAAAAA=
refuse "an empty input name" "the parent names no flake input" "$good_parent" parent.input=
refuse "a copied submodule .gitmodules does not declare" "is copied in, but the parent's .gitmodules does not declare it" \
    "$good_parent" submodules.not/declared='{"input": "x", "src": {"outPath": "/x", "rev": "'$rev_a'", "narHash": "'$nar_a'"}}'
dup="$(parent_tree dup "$(gitmodules; printf '[submodule "again"]\n\tpath = %s\n' ihp-sg13g2/libs.tech/palace)")"
refuse "a path .gitmodules declares twice" "declares ihp-sg13g2/libs.tech/palace more than once" "$dup"
n=0
for line in 'path = "quoted/path"' 'path = a/path ; comment' 'path = a/path # comment' 'path = back\slash' 'path =' 'path =   '; do
    n=$((n + 1))
    bad="$(parent_tree "bad$n" "$(gitmodules; printf '[submodule "z"]\n\t%s\n' "$line")")"
    refuse "a .gitmodules line: $line" "a .gitmodules path line this does not read" "$bad"
done
for text in '[submodule "q"] path = ihp-sg13g2/libs.tech/palace' '[include]\n\tpath = ../shared' \
    '[submodule "a\\"b"]\n\tpath = ihp-sg13g2/libs.tech/palace' '[core]'; do
    n=$((n + 1))
    bad="$(parent_tree "bad$n" "$(gitmodules; printf "$text\n")")"
    refuse "a .gitmodules section line: $text" "a .gitmodules section line this does not read" "$bad"
done
none="$(parent_tree none "")"
rm "$none/.gitmodules"
expect 1 "a parent without .gitmodules, nothing copied" statement "$none" submodules='{}'
expect_out "... named" "opening file '$none/.gitmodules'"

# ---- build -----------------------------------------------------------------

if [ "$eval_only" -eq 1 ]; then
    echo "pdk-source: build part not run (--eval-only)"
    echo "pdk-source: $passed passed, $failed failed"
    [ "$failed" -eq 0 ]
    exit
fi

# nixpkgs as flake.lock names it, from the store only: its path is computed
# from the locked narHash and must be valid before anything imports it. An
# evaluation that fetched it would do so before a dry run could see it.
nixpkgs_hash="$(python3 -c "
import json
print(json.load(open('$lock'))['nodes']['nixpkgs']['locked']['narHash'])
")"
nixpkgs="$(nix-store --print-fixed-path --recursive sha256 \
    "$(nix hash convert --hash-algo sha256 --to nix32 "$nixpkgs_hash")" source)" || {
    echo "FAIL: no store path computed for the locked nixpkgs $nixpkgs_hash"
    exit 1
}
if ! nix-store --check-validity "$nixpkgs" 2>/dev/null; then
    echo "FAIL: the locked nixpkgs ($nixpkgs) is not in the store; not fetching it"
    exit 1
fi
# The package a build is of; the parts below set the others.
package="$here/sg13g2-pdk.nix"
build_expr() {
    cat <<NIX
{ parent, args }:
let
  pkgs = import (builtins.storePath "$nixpkgs") {
    system = builtins.currentSystem; config = { }; overlays = [ ];
  };
  a = builtins.fromJSON args;
  store = name: src: src // { outPath = builtins.path { path = src.outPath; inherit name; }; };
in
pkgs.callPackage $package {
  parent = a.parent // { src = store "stub-parent" (a.parent.src // { outPath = parent; }); };
  submodules = builtins.mapAttrs (p: s: s // { src = store "stub-sub" s.src; }) a.submodules;
}
NIX
}
# build <parent dir> [edits...]: out path on stdout, or a failed build.
build() {
    local p="$1"
    shift
    build_expr >"$work/build.nix"
    nix-build --no-out-link --option substitute false --max-jobs 1 --cores 1 \
        --argstr parent "$p" --argstr args "$(case_json /unused "$@")" "$work/build.nix"
}

# Refuse to go on when anything but the stub trees would be built or fetched:
# a nixpkgs or stdenv that is not in the store would mean a bootstrap.
# only_its_own <parent dir> <the name of its tree>
only_its_own() {
    build_expr >"$work/build.nix"
    if ! nix-build --dry-run --option substitute false --argstr parent "$1" \
        --argstr args "$(case_json /unused)" "$work/build.nix" >"$work/dry.out" 2>&1; then
        echo "FAIL: the dry run of the stub build of $2 failed"
        sed 's/^/    /' "$work/dry.out"
        exit 1
    fi
    if grep -q "will be fetched" "$work/dry.out" \
        || grep -E '^ +/nix/store/' "$work/dry.out" | grep -v -q -E -- "-$2-1111111\.drv\$"; then
        echo "FAIL: the stub build of $2 would fetch or build more than its own tree; not running it"
        sed 's/^/    /' "$work/dry.out"
        exit 1
    fi
}
only_its_own "$good_parent" ihp-open-pdk

check_tree() {
    python3 - "$1" <<'PY'
import json, os, stat, sys
e = os.environ
out = sys.argv[1]
f = os.path.join(out, "pdk-source.json")
st = os.lstat(f)
assert stat.S_ISREG(st.st_mode), "not a regular file"
assert not st.st_mode & 0o222, oct(st.st_mode)
raw = open(f, "rb").read()
assert raw.endswith(b"}\n") and not raw.endswith(b"\n\n"), raw[-3:]
s = json.loads(raw)
assert s["materialized_at"] == os.path.realpath(out) == out, (s["materialized_at"], out)
assert raw == (json.dumps(s, sort_keys=True, separators=(",", ":")) + "\n").encode()
assert s["format"] == "adk-tools-pdk-source/v1"
assert [m["path"] for m in s["submodules"]] == [e["sub_a"], e["sub_b"]]
assert len(s["not_fetched"]) == 3
for m in s["submodules"]:
    assert open(os.path.join(out, m["path"], "marker")).read().strip() in ("sub-a", "sub-b")
assert open(os.path.join(out, "ihp-sg13g2", "README")).read() == "parent file\n"
assert open(os.path.join(out, "ihp-common", "README")).read() == "shared file\n"
assert not os.path.lexists(os.path.join(out, "ihp-other")), "another PDK is in the tree"
PY
}

expect 0 "the stub tree builds" build "$good_parent"
out="$(tail -n 1 "$work/last.out")"
expect 0 "... its pdk-source.json: read-only, one line, materialized_at its own path" check_tree "$out"
expect 0 "... conforms to formats/adk-tools-pdk-source.v1.schema.json" \
    python3 "$here/../tests/formats/check_format.py" \
    "$here/../formats/adk-tools-pdk-source.v1.schema.json" "$out/pdk-source.json"
expect 1 "... and carries no adkIdentity: the context record reads the statement" \
    nix-instantiate --eval --strict --json --option substitute false \
    --argstr parent "$good_parent" --argstr args "$(case_json /unused)" "$work/build.nix" \
    -A adkIdentity
expect_out "... named" "attribute 'adkIdentity' in selection path 'adkIdentity' not found"

stray="$(parent_tree stray)"
echo '{}' >"$stray/pdk-source.json"
expect 1 "a parent that already has a pdk-source.json" build "$stray"
expect_out "... named" "pdk-source.json: already in the parent tree"
link="$(parent_tree link)"
ln -s nowhere "$link/pdk-source.json"
expect 1 "a parent with a dangling pdk-source.json symlink" build "$link"
expect_out "... named" "pdk-source.json: already in the parent tree"
reaches="$(parent_tree reaches)"
ln -s ../ihp-other/libs.tech/file "$reaches/ihp-sg13g2/shared"
expect 1 "a file of ihp-sg13g2 that is a link into the other PDK" build "$reaches"
expect_out "... named" "a link in the tree leads to nothing, and the other PDKs are left out of it: .*/ihp-sg13g2/shared"
full="$(parent_tree full)"
mkdir -p "$full/$sub_a" && echo x >"$full/$sub_a/f"
expect 1 "a submodule path not empty in the parent" build "$full"
expect_out "... named" "$sub_a: not empty in the parent tree"

# ---- the ihp-sg13cmos5l kit ------------------------------------------------

package="$here/sg13cmos5l-pdk.nix"
kit=ihp-sg13cmos5l
tcl="$kit/libs.tech/librelane/config.tcl"
cell_tcl="$kit/libs.tech/librelane/sg13cmos5l_stdcell/config.tcl"
io_tcl="$kit/libs.tech/librelane/sg13cmos5l_io/config.tcl"
shared=ihp-sg13g2/libs.tech/klayout/python/sg13g2_pycell_lib/callbacks/parameters.tcl
placed="$kit/libs.tech/klayout/python/sg13cmos5l_pycell_lib/callbacks/parameters.tcl"

# A stub parent the kit can be cut from: a file in each part it takes, the
# links it follows, what it leaves out, and one folder it does not name.
kit_parent() {
    local d lib view tool
    d="$(parent_tree "$1")"
    echo licence >"$d/LICENSE"
    echo authors >"$d/AUTHORS"
    mkdir -p "$d/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks" "$d/$sub_a" "$d/$sub_b" \
        "$d/$(dirname "$shared")"
    echo 'set currentInst "dummy"' >"$d/$shared"
    echo '{"rule": 1}' >"$d/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_tech_default.json"
    for lib in stdcell io; do
        for view in cdl gds lef lib spice verilog; do
            mkdir -p "$d/$kit/libs.ref/sg13cmos5l_$lib/$view"
            echo "$lib $view" >"$d/$kit/libs.ref/sg13cmos5l_$lib/$view/cells"
        done
    done
    mkdir -p "$d/$kit/libs.tech/"{klayout/{python,sg13cmos5l_tests,tech/drc/{docs,testing}},librelane/{sg13cmos5l_stdcell,sg13cmos5l_io},magic,netgen,xschem}
    for tool in klayout/tech/drc klayout/sg13cmos5l_tests klayout/tech/drc/docs klayout/tech/drc/testing magic netgen xschem; do
        echo "$tool" >"$d/$kit/libs.tech/$tool/file"
    done
    echo readme >"$d/$kit/libs.tech/klayout/README.md"
    ln -s ../../../ihp-sg13g2/README "$d/$kit/libs.tech/klayout/shared.lym"
    ln -s "../../../../$sub_a" "../../../../$sub_b" "$d/$kit/libs.tech/klayout/python/"
    printf 'set ::env(KLAYOUT_%s_DEFINES) x\n' DRC DENSITY ANTENNA LVS >"$d/$tcl"
    echo 'set ::env(CELL_LIBS) y' >"$d/$cell_tcl"
    printf '%s\n' 'set ::env(PAD_LIBS) [dict create]' 'dict set ::env(PAD_LIBS) "*_typ" "typ.lib"' >"$d/$io_tcl"
    echo "$d"
}
kit_good="$(kit_parent kit)"
export kit tcl cell_tcl io_tcl shared placed kit_good
only_its_own "$kit_good" ihp-sg13cmos5l-kit

check_kit() {
    python3 - "$1" <<'PY'
import hashlib, json, os, sys
e, out = os.environ, sys.argv[1]
kit, parent = e["kit"], e["kit_good"]
read = lambda root, path: open(os.path.join(root, path), "rb").read()
files = {os.path.relpath(os.path.join(at, name), out) for at, _, names in os.walk(out) for name in names}
assert not [p for p in files if os.path.islink(os.path.join(out, p))]
assert len(files) == 29, sorted(files)
assert read(out, e["placed"]) == read(parent, e["shared"])
assert e["shared"] not in files
assert read(out, kit + "/libs.tech/klayout/shared.lym") == b"parent file\n"
for left_out in ("klayout/README.md", "klayout/sg13cmos5l_tests", "klayout/tech/drc/docs",
                 "klayout/tech/drc/testing", "xschem"):
    assert not os.path.lexists(os.path.join(out, kit, "libs.tech", left_out)), left_out
for path, want in ((e["sub_a"], b"sub-a\n"), (e["sub_b"], b"sub-b\n")):
    linked = path.replace("ihp-sg13g2", kit, 1)
    assert read(out, path + "/marker") == read(out, linked + "/marker") == want
listed = json.loads(read(out, "adapted-files.json"))
assert listed["parent_rev"] == e["rev_p"] == json.loads(read(out, "pdk-source.json"))["parent"]["rev"]
assert [row["path"] for row in listed["files"]] == [e["tcl"], e["io_tcl"], e["cell_tcl"]]
assert listed["files"][1]["renamed"] == {"PAD_LIBS": "PAD_LIBS_BY_CORNER"}
for row in listed["files"]:
    before, after = read(parent, row["path"]), read(out, row["path"])
    first, rest = after.split(b"\n", 1)
    assert first.startswith(b"# Changed from IHP-Open-PDK " + e["rev_p"].encode()), first
    for in_parent, written in row["renamed"].items():
        before = before.replace(in_parent.encode(), written.encode())
        assert ("%s -> %s" % (in_parent, written)).encode() in first, first
    assert rest == before
    assert hashlib.sha256(read(parent, row["path"])).hexdigest() == row["parent_sha256"]
    assert hashlib.sha256(after).hexdigest() == row["sha256"]
PY
}
expect 0 "the stub ihp-sg13cmos5l kit builds" build "$kit_good"
out="$(tail -n 1 "$work/last.out")"
expect 0 "... with its parts, no link, and the three settings files with changed names" check_kit "$out"
for name in pdk-source adapted-files; do
    expect 0 "... its $name.json conforms to its schema" python3 "$here/../tests/formats/check_format.py" \
        "$here/../formats/adk-tools-pdk-${name#pdk-}.v1.schema.json" "$out/$name.json"
done

# refuse_kit <name> <description> <pattern> <command run in the parent>
refuse_kit() {
    local d
    d="$(kit_parent "$1")"
    ( cd "$d" && eval "$4" )
    expect 1 "$2" build "$d"
    expect_out "... named" "$3"
}
refuse_kit kit-new "a parent without a setting name to change" "config.tcl: no KLAYOUT_LVS_DEFINES to rename" \
    'sed -i /LVS/d "$tcl"'
refuse_kit kit-old "a parent that has the older name already" "config.tcl: LIB is already there" \
    'echo "set ::env(LIB) z" >>"$cell_tcl"'
refuse_kit kit-placed "a parent that has a file where the kit places one" "callbacks/parameters.tcl: is already there" \
    'mkdir -p "$(dirname "$placed")" && echo x >"$placed"'
refuse_kit kit-shared "a parent without the file the kit places" "sg13g2_pycell_lib/callbacks/parameters.tcl.*No such file" \
    'rm "$shared"'
refuse_kit kit-prune "a parent without a folder the kit leaves out" "tech/drc/docs: nothing there to leave out" \
    'rm -r "$kit/libs.tech/klayout/tech/drc/docs"'
refuse_kit kit-sub "a parent whose submodule folder holds files" "pycell4klayout-api: not the empty folder of a submodule" \
    'echo x >"$sub_a/file"'
refuse_kit kit-link "a parent with a link that leads nowhere" "magic/broken.*No such file" \
    'ln -s nowhere "$kit/libs.tech/magic/broken"'
refuse_kit kit-empty "a parent with nothing beside the folders the kit leaves out" "an empty folder is left: .*tech/drc" \
    'rm "$kit/libs.tech/klayout/tech/drc/file"'

# A kit that leaves out, links and renames nothing.
package="$work/plain-kit.nix"
cat >"$package" <<NIX
{ callPackage, parent, submodules }:
callPackage $here/pdk-kit.nix {
  inherit parent submodules;
  pdk = "$kit";
  parts = [ "LICENSE" ];
  pruned = [ ];
  linkedSubmodules = { };
  placed = { };
  renamed = { };
}
NIX
expect 0 "a kit that renames no setting builds" build "$kit_good"
out="$(tail -n 1 "$work/last.out")"
expect 0 "... with its part and its statement" test -s "$out/LICENSE" -a -s "$out/pdk-source.json"
expect 1 "... and no list of adapted files" test -e "$out/adapted-files.json"

echo "pdk-source: $passed passed, $failed failed"
[ "$failed" -eq 0 ]
