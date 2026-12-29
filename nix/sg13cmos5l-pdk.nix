# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
#
# PDK_ROOT for a die build with PDK=ihp-sg13cmos5l: the parts of
# IHP-Open-PDK's ihp-sg13cmos5l such a build, its DRC and its LVS read, and at
# the root the statement nix/pdk-source.nix makes of the sources. A root of its
# own, because a PDK root states one commit and the ihp-sg13g2 kit is at
# another (nix/sg13g2-pdk.nix).
#
# Not the whole kit: `parts` and `pruned` below say what is in it. No link is
# in it. ihp-sg13cmos5l shares files with ihp-sg13g2 through links; each is
# written as the plain file it leads to in the same parent, so no file can come
# from another commit's ihp-sg13g2 and no path leaves the tree. Two paths of
# ihp-sg13g2 are in the tree under their own names: the default rule values,
# which ihp-sg13cmos5l.drc opens by a relative path, and the submodules, which
# the statement names where the parent declares them.
#
# Every byte is the parent's except in the files of `renamed`. The parent
# writes those for a LibreLane that has renamed some settings; the LibreLane of
# this flake reads the older names and refuses the kit without them. Only the
# names change, each file says so in its first line, and the build stops when a
# name to change is missing or an older one is already there, so a move of the
# parent or of LibreLane cannot pass this unseen. adapted-files.json at the root
# names each with its sha256 in the parent and here.
#
# parent and submodules as nix/pdk-source.nix takes them.
{
  lib,
  runCommandLocal,
  parent,
  submodules,
}:
let
  source = import ./pdk-source.nix { inherit parent submodules; };
  inherit (source) statement;

  pdk = "ihp-sg13cmos5l";
  cells = [
    "cdl"
    "gds"
    "lef"
    "lib"
    "spice"
    "verilog"
  ];
  parts =
    [
      "LICENSE"
      "AUTHORS"
      "ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_tech_default.json"
    ]
    ++ lib.concatMap (library: map (view: "${pdk}/libs.ref/${library}/${view}") cells) [
      "sg13cmos5l_stdcell"
      "sg13cmos5l_io"
    ]
    ++ map (tool: "${pdk}/libs.tech/${tool}") [
      "klayout"
      "librelane"
      "magic"
      "netgen"
    ];
  # Test layouts and documentation. tech/lvs stays whole, its test layouts and
  # a file a merge left there included: a die's build record states one hash
  # over that folder, and it has to be the one a checkout of the parent gives.
  pruned = [
    "${pdk}/libs.tech/klayout/README.md"
    "${pdk}/libs.tech/klayout/sg13cmos5l_tests"
    "${pdk}/libs.tech/klayout/tech/drc/docs"
    "${pdk}/libs.tech/klayout/tech/drc/testing"
  ];
  # The kit reaches these through links in its own python folder.
  linkedSubmodules = {
    "${pdk}/libs.tech/klayout/python/pycell4klayout-api" =
      "ihp-sg13g2/libs.tech/klayout/python/pycell4klayout-api";
    "${pdk}/libs.tech/klayout/python/pypreprocessor" =
      "ihp-sg13g2/libs.tech/klayout/python/pypreprocessor";
  };
  # file -> { name in the parent = name this LibreLane reads; }
  renamed = {
    "${pdk}/libs.tech/librelane/config.tcl" = {
      KLAYOUT_DRC_DEFINES = "KLAYOUT_DRC_OPTIONS";
      KLAYOUT_DENSITY_DEFINES = "KLAYOUT_DENSITY_OPTIONS";
      KLAYOUT_ANTENNA_DEFINES = "KLAYOUT_ANTENNA_OPTIONS";
      KLAYOUT_LVS_DEFINES = "KLAYOUT_LVS_OPTIONS";
    };
    "${pdk}/libs.tech/librelane/sg13cmos5l_stdcell/config.tcl" = {
      CELL_LIBS = "LIB";
    };
  };
  arg = lib.escapeShellArg;
  each = f: attrs: lib.concatStrings (lib.mapAttrsToList f attrs);
in
runCommandLocal "${pdk}-kit-${builtins.substring 0 7 statement.parent.rev}" { } (
  ''
    fail() { echo "${pdk} kit: $*" >&2; exit 1; }
    mkdir "$out"
    cd "$out"
  ''
  + lib.concatMapStrings (part: ''
    mkdir -p "$(dirname ${arg part})"
    cp -rL ${parent.src}/${arg part} ${arg part}
    chmod -R u+w ${arg part}
  '') parts
  + lib.concatMapStrings (path: ''
    [ -e ${arg path} ] || fail ${arg "${path}: nothing there to leave out"}
    rm -r ${arg path}
  '') pruned
  + each (path: s: ''
    mkdir -p ${arg path}
    cp -rL ${s.src}/. ${arg path}/
    chmod -R u+w ${arg path}
  '') submodules
  + each (link: path: ''
    # A submodule's content is not in the parent's tarball, so the copy above
    # wrote an empty folder where the link leads.
    [ -d ${arg link} ] && [ -z "$(ls -A ${arg link})" ] || fail ${arg "${link}: not the empty folder of a submodule"}
    rmdir ${arg link}
    cp -r ${arg path} ${arg link}
  '') linkedSubmodules
  + ''
    comma=
    printf '{"files":[' > adapted-files.json
  ''
  + each (
    file: names:
    each (new: old: ''
      grep -qE '\b${new}\b' ${arg file} || fail ${arg "${file}: no ${new} to rename"}
      ! grep -qE '\b${old}\b' ${arg file} || fail ${arg "${file}: ${old} is already there"}
      sed -i -E 's/\b${new}\b/${old}/g' ${arg file}
    '') names
    + ''
      before="$(sha256sum < ${parent.src}/${arg file} | cut -d ' ' -f 1)"
      sed -i ${arg "1i # Changed from IHP-Open-PDK ${statement.parent.rev}: setting names only, ${
        lib.concatStringsSep ", " (lib.mapAttrsToList (new: old: "${new} -> ${old}") names)
      }."} ${arg file}
      printf '%s{"parent_sha256":"%s","path":"%s","renamed":%s,"sha256":"%s"}' "$comma" "$before" \
        ${arg file} ${arg (builtins.toJSON names)} "$(sha256sum < ${arg file} | cut -d ' ' -f 1)" >> adapted-files.json
      comma=,
    ''
  ) renamed
  + ''
    printf '],"format":"adk-tools-pdk-adapted-files/v1","parent_rev":"%s"}\n' ${statement.parent.rev} >> adapted-files.json
  ''
  + ''
    [ -z "$(find . -type l)" ] || fail "a link is left: $(find . -type l | head -n 3)"
    [ -z "$(find . -type d -empty)" ] || fail "an empty folder is left: $(find . -type d -empty | head -n 3)"
    # The placeholder in the text below becomes this derivation's $out.
    printf '%s\n' ${arg source.json} > ${source.file}
    chmod a-w ${source.file} adapted-files.json
  ''
)
