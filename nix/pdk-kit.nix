# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
#
# PDK_ROOT for a die build with one kit of IHP-Open-PDK that is at a commit of
# its own: the parts of the parent the kit's file names, and at the root the
# statement nix/pdk-source.nix makes of the sources. One file per kit calls
# this (nix/sg13cmos5l-pdk.nix) and holds what differs between kits:
#
#   pdk               the kit's folder in the parent
#   parts             the files and folders of the parent that are copied
#   pruned            what is left out of them again
#   linkedSubmodules  { link of the kit = submodule path it leads to; }
#   placed            { file written = file of the parent it is a copy of; }
#   renamed           { file = { name in the parent = name written; }; }
#
# No link is in the tree. A kit shares files with another through links; each
# is written as the plain file it leads to in the same parent, so no file can
# come from another commit's kit and no path leaves the tree.
#
# Every byte is the parent's, or a submodule's at the commit the statement
# names, except in the files of `renamed`: a setting the parent writes by a name
# this flake's LibreLane does not read gets the name it reads, and one it cannot
# take gets a name it does not know, which drops it. Only the names change, each
# file says so in its first line, and the build stops when a name to change is
# missing or the name to write is already there, so a move of the parent cannot
# pass this unseen. A move of LibreLane can: the kit's file says what to look at.
# adapted-files.json at the root names each with its sha256 in the parent and
# here; a kit that renames nothing has no such file.
#
# A file of `placed` is a file of the parent, unchanged, in another place, for a
# reader that looks for it there. The build stops when that place is taken.
#
# parent and submodules as nix/pdk-source.nix takes them.
{
  lib,
  runCommandLocal,
  parent,
  submodules,
  pdk,
  parts,
  pruned,
  linkedSubmodules,
  placed,
  renamed,
}:
let
  source = import ./pdk-source.nix { inherit parent submodules; };
  inherit (source) statement;
  arg = lib.escapeShellArg;
  adapts = renamed != { };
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
  + each (path: inParent: ''
    [ ! -e ${arg path} ] || fail ${arg "${path}: is already there"}
    mkdir -p "$(dirname ${arg path})"
    cp -L ${parent.src}/${arg inParent} ${arg path}
    chmod u+w ${arg path}
  '') placed
  + lib.optionalString adapts ''
    comma=
    printf '{"files":[' > adapted-files.json
  ''
  + each (
    file: names:
    each (inParent: written: ''
      grep -qE '\b${inParent}\b' ${arg file} || fail ${arg "${file}: no ${inParent} to rename"}
      ! grep -qE '\b${written}\b' ${arg file} || fail ${arg "${file}: ${written} is already there"}
      sed -i -E 's/\b${inParent}\b/${written}/g' ${arg file}
    '') names
    + ''
      before="$(sha256sum < ${parent.src}/${arg file} | cut -d ' ' -f 1)"
      sed -i ${arg "1i # Changed from IHP-Open-PDK ${statement.parent.rev}: setting names only, ${
        lib.concatStringsSep ", " (lib.mapAttrsToList (inParent: written: "${inParent} -> ${written}") names)
      }."} ${arg file}
      printf '%s{"parent_sha256":"%s","path":"%s","renamed":%s,"sha256":"%s"}' "$comma" "$before" \
        ${arg file} ${arg (builtins.toJSON names)} "$(sha256sum < ${arg file} | cut -d ' ' -f 1)" >> adapted-files.json
      comma=,
    ''
  ) renamed
  + lib.optionalString adapts ''
    printf '],"format":"adk-tools-pdk-adapted-files/v1","parent_rev":"%s"}\n' ${statement.parent.rev} >> adapted-files.json
  ''
  + ''
    [ -z "$(find . -type l)" ] || fail "a link is left: $(find . -type l | head -n 3)"
    [ -z "$(find . -type d -empty)" ] || fail "an empty folder is left: $(find . -type d -empty | head -n 3)"
    # The placeholder in the text below becomes this derivation's $out.
    printf '%s\n' ${arg source.json} > ${source.file}
    chmod a-w ${source.file}${lib.optionalString adapts " adapted-files.json"}
  ''
)
