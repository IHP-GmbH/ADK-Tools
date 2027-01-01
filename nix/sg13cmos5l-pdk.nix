# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
#
# PDK_ROOT for a die build with PDK=ihp-sg13cmos5l: what nix/pdk-kit.nix takes
# from IHP-Open-PDK for it, the parts such a build, its DRC and its LVS read. A
# root of its own, because a PDK root states one commit and the ihp-sg13g2 kit
# is at another (nix/sg13g2-pdk.nix).
#
# Two paths of ihp-sg13g2 are in the tree under their own names: the default
# rule values, which ihp-sg13cmos5l.drc opens by a relative path, and the
# submodules, which the statement names where the parent declares them. One file
# of ihp-sg13g2 is in the kit's own folder (`placed`).
{
  lib,
  callPackage,
  parent,
  submodules,
}:
let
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
  # The Python API of the parametric cells takes the folder of the one
  # parameters.tcl below the kit's klayout folder as the place of the callbacks,
  # and without that file the first cell a KLayout process draws comes out empty,
  # a seal ring too, when its Python has tkinter. In the parent the API is a link into
  # ihp-sg13g2 and finds the file there. The other callbacks of ihp-sg13g2 stay
  # out: in the parent this kit does not run them either.
  placed = {
    "${pdk}/libs.tech/klayout/python/sg13cmos5l_pycell_lib/callbacks/parameters.tcl" =
      "ihp-sg13g2/libs.tech/klayout/python/sg13g2_pycell_lib/callbacks/parameters.tcl";
  };
  # The parent writes two of these files for a LibreLane that has renamed some
  # settings; this flake's reads the older names and refuses the kit without
  # them.
  #
  # PAD_LIBS, in the IO cells' file, is the timing of the IO cells, one library
  # per corner. LibreLane 3.0.0rc0 reads that map as a plain list
  # (scripts/openroad/common/io.tcl), takes a corner's name for a file and
  # stops the build. Under a name LibreLane does not know it is not read: a
  # build goes through, and no path through an IO cell is timed (docs/NIX.md).
  # This row goes when this flake's LibreLane reads PAD_LIBS per corner; the
  # build of the kit cannot see that, whoever moves LIBRELANE_REV looks.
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
    "${pdk}/libs.tech/librelane/sg13cmos5l_io/config.tcl" = {
      PAD_LIBS = "PAD_LIBS_BY_CORNER";
    };
  };
in
callPackage ./pdk-kit.nix {
  inherit
    parent
    submodules
    pdk
    parts
    pruned
    linkedSubmodules
    placed
    renamed
    ;
}
