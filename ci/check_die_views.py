#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""Checks a directory of die view records against the listing that pins them.

The image carries the EDA views of built dies, their gate-level netlists and
simulation models among them, emitted outside this repository: one directory
per die, named by the layout sha256 its contract binds, holding the record
(eda-views.json) and every file the record names.
The bytes are not in git. die-views.sha256 is: every file of every record, as
sha256sum prints it, under the paths the emitter wrote
(records/<layout sha256>/<file>), sorted by path. staging.pin pins that
listing by its own sha256, so the recipe commit names every byte.

This checks a ROOT that holds the <layout sha256> directories:

  - the listing has that shape, ends in a newline, names each path once and is
    sorted, and with --expect-sha256 hashes to the pin;
  - each listed directory has an eda-views.json line;
  - ROOT holds exactly the listed files and the directories above them, no
    more and no fewer, each with the listed bytes, and nothing in it is a
    symlink: a link makes the bytes depend on whatever it points at, which the
    listing does not name;
  - each directory's eda-views.json names that directory in
    bound_to.layout_sha256, so a record cannot sit under another die's key;
  - with --manifest, the manifest's die_views entry names this listing's
    sha256 and these directories;
  - with --shipped, given once per tree of examples: each die contract the
    tree ships, found by its folder form inputs/dies/<die>/die-contract.json at
    any depth, whose die.layout_sha256 names a record directory holds that
    record's bound_to.build_record_sha256 to the sha256 of the
    build-record.json beside the contract. A record is checked here only once
    ROOT's checks above have passed it. Dies whose layout has no record are
    counted in the summary, not refused.

With no --root only the listing is checked: CI holds no records.

Usage:
    check_die_views.py --listing FILE [--root DIR] [--expect-sha256 HEX] [--manifest FILE]
                       [--shipped DIR]...
    check_die_views.py --self-test
"""

import argparse
import collections
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile

SEGMENT = r"[-+_0-9A-Za-z][-.+_0-9A-Za-z]*"
LINE = re.compile(r"^([0-9a-f]{64})  records/([0-9a-f]{64})/((?:%s/)*%s)$" % (SEGMENT, SEGMENT))
SHA256 = re.compile(r"^[0-9a-f]{64}$")
RECORD = "eda-views.json"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_listing(path, expect=None):
    """(digest, {<layout>/<file>: sha256}, failures)."""
    failures = []
    data = pathlib.Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expect is not None and digest != expect:
        failures.append("%s hashes to %s, not the pinned %s" % (path, digest, expect))
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        failures.append("%s is not ASCII" % path)
        return digest, {}, failures
    if text and not text.endswith("\n"):
        failures.append("%s does not end in a newline" % path)
    entries, order = {}, []
    for n, line in enumerate(text.splitlines(), 1):
        m = LINE.match(line)
        if not m:
            failures.append("%s:%d is not '<sha256>  records/<layout sha256>/<file>'" % (path, n))
            continue
        rel = "%s/%s" % (m.group(2), m.group(3))
        if rel in entries:
            failures.append("%s:%d names records/%s a second time" % (path, n, rel))
        entries[rel] = m.group(1)
        order.append(rel)
    if not entries and not failures:
        failures.append("%s names no file" % path)
    if order != sorted(order):
        failures.append("%s is not sorted by path" % path)
    for layout in sorted({rel.split("/", 1)[0] for rel in entries}):
        if "%s/%s" % (layout, RECORD) not in entries:
            failures.append("%s lists no %s for records/%s" % (path, RECORD, layout))
    return digest, entries, failures


def walk(root):
    """({rel: path} of regular files, {rel} of directories, failures) under root."""
    root = pathlib.Path(root)
    files, dirs, failures = {}, set(), []
    if root.is_symlink():
        return files, dirs, ["%s is a symlink" % root]
    if not root.is_dir():
        return files, dirs, ["%s is not a directory" % root]
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in sorted(dirnames + filenames):
            p = pathlib.Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                failures.append("%s/%s is a symlink" % (root, rel))
            elif name in dirnames:
                dirs.add(rel)
            elif p.is_file():
                files[rel] = p
            else:
                failures.append("%s/%s is not a regular file" % (root, rel))
    return files, dirs, failures


def check_root(root, entries):
    """(failures, records) of ROOT against the listing's entries. records maps
    each layout whose eda-views.json has the listed bytes and names its own
    directory to that record, parsed; nothing else reads the records."""
    files, dirs, failures = walk(root)
    records = {}
    if failures and not files and not dirs:
        return failures, records
    wanted_dirs = set()
    for rel in entries:
        parts = rel.split("/")
        wanted_dirs.update("/".join(parts[:i]) for i in range(1, len(parts)))
    for rel in sorted(set(entries) - set(files)):
        failures.append("%s/%s is listed and missing" % (root, rel))
    for rel in sorted(set(files) - set(entries)):
        failures.append("%s/%s is not listed" % (root, rel))
    for rel in sorted(dirs - wanted_dirs):
        failures.append("%s/%s/ holds no listed file" % (root, rel))
    for rel in sorted(set(entries) & set(files)):
        got = sha256_file(files[rel])
        if got != entries[rel]:
            failures.append("%s/%s is %s, the listing says %s" % (root, rel, got, entries[rel]))
    for layout in sorted({rel.split("/", 1)[0] for rel in entries}):
        record = "%s/%s" % (layout, RECORD)
        if record not in files or sha256_file(files[record]) != entries.get(record):
            continue
        try:
            document = json.loads(files[record].read_text())
            bound = document["bound_to"]["layout_sha256"]
        except (ValueError, KeyError, TypeError) as e:
            failures.append("%s/%s has no bound_to.layout_sha256 (%s)" % (root, record, e))
            continue
        if bound != layout:
            failures.append("%s/%s/ holds a record bound to %s, not to its own name"
                            % (root, layout, bound))
            continue
        records[layout] = document
    return failures, records


def check_manifest(manifest, digest, layouts):
    try:
        entry = json.loads(pathlib.Path(manifest).read_text())["die_views"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        return ["%s has no die_views entry (%s)" % (manifest, e)]
    failures = []
    if entry.get("listing_sha256") != digest:
        failures.append("%s says die_views.listing_sha256 %s, the listing is %s"
                        % (manifest, entry.get("listing_sha256"), digest))
    if entry.get("layouts") != layouts:
        failures.append("%s says die_views.layouts %s, the listing names %s"
                        % (manifest, entry.get("layouts"), layouts))
    return failures


CONTRACT = "die-contract.json"
SHIPPED_CLAUSE = (", %d of them held to the build records %s ships, %d of its dies have no "
                  "record here")
BUILD_RECORD = "build-record.json"


def die_contracts(tree):
    """Every die contract under TREE in the folder form inputs/dies/<die>/,
    at any depth, so a tree with examples at its top and one with them under
    examples/ read alike. .git is not entered and linked folders are not
    followed; a contract that is itself a link is refused where it is read."""
    found = []
    for folder, subdirs, names in os.walk(tree):
        subdirs[:] = sorted(d for d in subdirs if d != ".git")
        here = pathlib.Path(folder)
        if (CONTRACT in names and here.parent.name == "dies"
                and here.parent.parent.name == "inputs"):
            found.append(here / CONTRACT)
    return sorted(found)


def shipped_dies(tree):
    """({layout sha256: [die folder]}, failures) of the die contracts TREE ships."""
    tree = pathlib.Path(tree)
    contracts = die_contracts(tree)
    if not contracts:
        return {}, ["%s holds no %s in an inputs/dies/<die>/ folder at any depth, so it ships "
                    "no die the records could be held to. --shipped takes a tree of examples, "
                    "such as the staged packaging-flow checkout."
                    % (tree, CONTRACT)]
    dies, failures = {}, []
    for contract in contracts:
        if contract.is_symlink():
            failures.append("%s/%s is a link. A shipped die contract must be the file itself, "
                            "so the check reads what the example ships"
                            % (tree, contract.relative_to(tree).as_posix()))
            continue
        try:
            layout = json.loads(contract.read_text())["die"]["layout_sha256"]
            if not isinstance(layout, str):
                raise TypeError("die.layout_sha256 is %r, not a string" % (layout,))
        except (OSError, ValueError, KeyError, TypeError) as e:
            failures.append("%s/%s does not read as a die contract (%s)"
                            % (tree, contract.relative_to(tree).as_posix(), e))
            continue
        dies.setdefault(layout, []).append(contract.parent)
    return dies, failures


def check_shipped(records, tree, root):
    """(failures, records held, shipped dies with no record) of RECORDS against
    the die contracts TREE ships. A shipped die whose layout has no record is
    counted, not refused: nothing in a tree says which dies a page co-simulates.
    A tree that ships dies but holds none of the records is refused, since then
    no record was held to anything."""
    dies, failures = shipped_dies(tree)
    held = 0
    unmatched = sum(len(folders) for layout, folders in dies.items() if layout not in records)
    for layout in sorted(set(dies) & set(records)):
        bound = records[layout].get("bound_to", {}).get("build_record_sha256")
        if not isinstance(bound, str) or not SHA256.match(bound):
            failures.append("%s/%s/%s does not state the build record it is bound to "
                            "(bound_to.build_record_sha256: %r), so it cannot be compared "
                            "with the one %s ships" % (root, layout, RECORD, bound, tree))
            continue
        held += 1
        for folder in dies[layout]:
            rel = folder.relative_to(tree).as_posix()
            build_record = folder / BUILD_RECORD
            if build_record.is_symlink():
                failures.append("%s/%s/%s is a link. A shipped build record must be the file "
                                "itself, so the check reads what the example ships"
                                % (tree, rel, BUILD_RECORD))
                continue
            if not build_record.is_file():
                failures.append("%s/%s ships the layout of records/%s but has no %s beside its "
                                "%s, so the record cannot be held to the build record that "
                                "die ships" % (tree, rel, layout, BUILD_RECORD, CONTRACT))
                continue
            build = sha256_file(build_record)
            if bound != build:
                failures.append(
                    "%s/%s/%s (design %s) is bound to build record %s, and %s/%s ships that "
                    "layout with build record %s. Co-simulation from that example would "
                    "refuse this record, because its views were made from another build of "
                    "the die. Emit the die's views again from that example's build, then pin "
                    "the new listing in die-views.sha256 and staging.pin."
                    % (root, layout, RECORD, records[layout].get("design") or "not named",
                       bound, tree, rel, build))
    if dies and not held and not failures:
        failures.append("%s ships %d dies and holds none of the records in %s, so no record "
                        "was held to a build record. The records and the examples have moved "
                        "apart: emit the die views again from the examples' builds."
                        % (tree, sum(len(f) for f in dies.values()), root))
    return failures, held, unmatched


def check(listing, root=None, expect=None, manifest=None, shipped=()):
    """(failures, summary). SHIPPED: the trees of examples the records are held to."""
    if shipped and root is None:
        raise ValueError("shipped trees need root: the records are read from it")
    if expect is not None and not SHA256.match(expect):
        return ["--expect-sha256 %r is not 64 lowercase hex" % expect], None
    digest, entries, failures = read_listing(listing, expect)
    layouts = sorted({rel.split("/", 1)[0] for rel in entries})
    if failures:
        return failures, None
    records = {}
    if root is not None:
        more, records = check_root(root, entries)
        failures += more
    if manifest is not None:
        failures += check_manifest(manifest, digest, layouts)
    where = "the listing" if root is None else str(root)
    summary = ("die views: %s holds %d files in %d records (%s), the bytes listing %s names"
               % (where, len(entries), len(layouts),
                  ", ".join(l[:8] for l in layouts), digest[:12]))
    for tree in shipped:
        more, held, unmatched = check_shipped(records, tree, root)
        failures += more
        summary += SHIPPED_CLAUSE % (held, tree, unmatched)
    return failures, summary


# --------------------------------------------------------------------------
# Self-test: a two-record tree, then each named mutation.
# --------------------------------------------------------------------------

def _tree(base, layouts=("a" * 64, "b" * 64)):
    root = base / "records"
    for layout in layouts:
        d = root / layout
        (d / "netlist").mkdir(parents=True)
        (d / RECORD).write_text(json.dumps({"design": "D" + layout[0], "bound_to": {
            "layout_sha256": layout,
            "build_record_sha256": hashlib.sha256(_build_bytes(layout)).hexdigest()}}))
        (d / "netlist" / "core.nl.v").write_text("module core; endmodule // %s\n" % layout[:4])
    return root


def _build_bytes(layout):
    return ("build record of %s\n" % layout[:4]).encode()


def _die(base, die, tree="pf"):
    """A shipped die folder. Tree "pf" keeps its examples under examples/;
    tree "ex" keeps them at its top."""
    top = base / tree / ("examples/ex" if tree == "pf" else "ex")
    return top / "inputs" / "dies" / die


def _shipped(base, tree="pf", layouts=("a" * 64, "b" * 64)):
    """A tree whose one example ships one die per layout, each with the build
    record the record of that layout is bound to."""
    for layout in layouts:
        d = _die(base, "D" + layout[0], tree)
        d.mkdir(parents=True)
        (d / BUILD_RECORD).write_bytes(_build_bytes(layout))
        (d / CONTRACT).write_text(json.dumps({"die": {"layout_sha256": layout}}))
    return base / tree


def _relist(root, listing, layout):
    """The listing with LAYOUT's record line set to the record's bytes now."""
    lines = []
    for line in listing.read_text().splitlines():
        sha, path = line.split("  ", 1)
        if path == "records/%s/%s" % (layout, RECORD):
            sha = sha256_file(root / layout / RECORD)
        lines.append("%s  %s\n" % (sha, path))
    listing.write_text("".join(lines))


def _listing(base, root):
    lines = []
    for p in sorted(q for q in root.rglob("*") if q.is_file()):
        lines.append("%s  records/%s" % (sha256_file(p), p.relative_to(root).as_posix()))
    lines.sort(key=lambda l: l.split("  ", 1)[1])
    path = base / "die-views.sha256"
    path.write_text("".join(l + "\n" for l in lines))
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


Case = collections.namedtuple("Case", "name mutate expect_fail pin use_root manifest shipped "
                                      "held not_said")


def self_test():
    a, b = "a" * 64, "b" * 64
    cases = []

    # pin: the --expect-sha256 given. "after" is the listing as mutated, so a
    # case that edits the listing is held to its own rule and not to the pin;
    # "before" is the listing as written, the pin a stager holds.
    # shipped: the trees built beside the records, in the order given to the
    # check ("pf", "ex"). summary: a piece the summary of a passing case says.
    # not_said: a piece no failure may say. held: (held, without a record) per
    # tree, in the order of shipped; the summary must say each with its tree.
    def case(name, mutate, expect_fail, pin="after", use_root=True, manifest=None,
             shipped=(), held=None, not_said=None):
        cases.append(Case(name, mutate, expect_fail, pin, use_root, manifest, shipped, held,
                          not_said))

    def nothing(base, root, listing):
        pass

    def extra_file(base, root, listing):
        (root / a / "netlist" / "stray.v").write_text("x\n")

    def extra_dir(base, root, listing):
        (root / a / "empty").mkdir()

    def missing_file(base, root, listing):
        (root / b / "netlist" / "core.nl.v").unlink()

    def listing_byte_off(base, root, listing):
        text = listing.read_text()
        listing.write_text(("0" if text[0] != "0" else "1") + text[1:])

    def file_byte_off(base, root, listing):
        p = root / a / "netlist" / "core.nl.v"
        p.write_text(p.read_text().replace("module", "madule"))

    def wrong_binding(base, root, listing):
        # b's record moved under a's name: the bytes are listed there, so only
        # the binding can tell.
        (root / a / RECORD).write_text((root / b / RECORD).read_text())
        _relist(root, listing, a)

    def file_symlink(base, root, listing):
        p = root / a / "netlist" / "core.nl.v"
        keep = base / "outside.v"
        keep.write_bytes(p.read_bytes())
        p.unlink()
        p.symlink_to(keep)

    def dir_symlink(base, root, listing):
        (base / "elsewhere").mkdir()
        (root / a / "link").symlink_to(base / "elsewhere")

    def root_symlink(base, root, listing):
        real = base / "real-records"
        root.rename(real)
        root.symlink_to(real)

    def unsorted(base, root, listing):
        lines = listing.read_text().splitlines(True)
        listing.write_text("".join([lines[1], lines[0]] + lines[2:]))

    def duplicate(base, root, listing):
        lines = listing.read_text().splitlines(True)
        listing.write_text("".join(lines[:1] + lines))

    def dotdot(base, root, listing):
        lines = listing.read_text().splitlines(True)
        lines[0] = lines[0].replace("records/%s/" % a, "records/%s/../" % a)
        listing.write_text("".join(lines))

    def no_newline(base, root, listing):
        listing.write_text(listing.read_text().rstrip("\n"))

    def no_record(base, root, listing):
        (root / b / RECORD).unlink()
        listing.write_text("".join(l for l in listing.read_text().splitlines(True)
                                   if not l.rstrip().endswith("%s/%s" % (b, RECORD))))

    def empty_listing(base, root, listing):
        listing.write_text("")

    case("the tree as listed passes", nothing, None)
    case("the listing alone passes", nothing, None, use_root=False)
    case("one extra file", extra_file, "is not listed")
    case("one extra directory", extra_dir, "holds no listed file")
    case("one missing file", missing_file, "is listed and missing")
    case("a listing one byte off", listing_byte_off, "not the pinned", pin="before")
    case("a listing one byte off, unpinned", listing_byte_off, "the listing says", pin=None)
    case("a file one byte off", file_byte_off, "the listing says")
    case("a directory name that differs from its bound_to.layout_sha256", wrong_binding,
         "holds a record bound to")
    case("a file that is a symlink", file_symlink, "is a symlink")
    case("a directory that is a symlink", dir_symlink, "is a symlink")
    case("a root that is a symlink", root_symlink, "is a symlink")
    case("an unsorted listing", unsorted, "is not sorted")
    case("a path listed twice", duplicate, "a second time")
    case("a path with ..", dotdot, "is not '<sha256>")
    case("a listing with no final newline", no_newline, "does not end in a newline")
    case("a record directory with no eda-views.json", no_record, "lists no eda-views.json")
    case("an empty listing", empty_listing, "names no file")
    def good(entry):
        return {"die_views": entry}

    def other_digest(entry):
        return {"die_views": dict(entry, listing_sha256="c" * 64)}

    def other_layouts(entry):
        return {"die_views": dict(entry, layouts=[a])}

    def no_entry(entry):
        return {}

    case("a manifest that agrees", nothing, None, manifest=good)
    case("a manifest naming another listing", nothing, "die_views.listing_sha256",
         manifest=other_digest)
    case("a manifest naming other directories", nothing, "die_views.layouts",
         manifest=other_layouts)
    case("a manifest with no die_views", nothing, "has no die_views entry", manifest=no_entry)

    def shipped_moved(base, root, listing):
        # the example emitted b's build record again; the record still binds the old one
        (_die(base, "Db") / BUILD_RECORD).write_text("build record of b, emitted again\n")

    def shipped_die_without_record(base, root, listing):
        d = _die(base, "Dc")
        d.mkdir()
        (d / BUILD_RECORD).write_text("x\n")
        (d / CONTRACT).write_text(json.dumps({"die": {"layout_sha256": "c" * 64}}))

    def shipped_bad_contract(base, root, listing):
        (_die(base, "Da") / CONTRACT).write_text("{")

    def shipped_empty(base, root, listing):
        shutil.rmtree(base / "pf" / "examples")

    def shipped_contract_outside_the_form(base, root, listing):
        # a contract not in an inputs/dies/<die>/ folder is not a shipped die
        shutil.rmtree(base / "pf" / "examples")
        d = base / "pf" / "examples" / "ex" / "dies" / "Da"
        d.mkdir(parents=True)
        (d / CONTRACT).write_text(json.dumps({"die": {"layout_sha256": a}}))

    def shipped_contract_under_git(base, root, listing):
        shutil.rmtree(base / "pf" / "examples")
        d = base / "pf" / ".git" / "inputs" / "dies" / "Da"
        d.mkdir(parents=True)
        (d / CONTRACT).write_text(json.dumps({"die": {"layout_sha256": a}}))

    def shipped_layout_not_a_string(base, root, listing):
        (_die(base, "Da") / CONTRACT).write_text(json.dumps({"die": {"layout_sha256": [a]}}))

    def shipped_no_build_record(base, root, listing):
        (_die(base, "Da") / BUILD_RECORD).unlink()

    def record_without_build(base, root, listing):
        (root / a / RECORD).write_text(json.dumps({"bound_to": {"layout_sha256": a}}))
        _relist(root, listing, a)

    def record_with_null_build(base, root, listing):
        (root / a / RECORD).write_text(json.dumps(
            {"bound_to": {"layout_sha256": a, "build_record_sha256": None}}))
        _relist(root, listing, a)

    def record_bytes_off(base, root, listing):
        # the listing is not rewritten: the record is refused on its bytes, and
        # the shipped check does not read it a second time
        (root / a / RECORD).write_text(json.dumps(
            {"bound_to": {"layout_sha256": a, "build_record_sha256": "f" * 64}}))

    def second_tree_moved(base, root, listing):
        (_die(base, "Db", "ex") / BUILD_RECORD).write_text("another build record of b\n")

    def shipped_none_held(base, root, listing):
        for layout, other in ((a, "c" * 64), (b, "d" * 64)):
            (_die(base, "D" + layout[0]) / CONTRACT).write_text(
                json.dumps({"die": {"layout_sha256": other}}))

    def shipped_contract_link(base, root, listing):
        contract = _die(base, "Da") / CONTRACT
        (base / "elsewhere.json").write_text(contract.read_text())
        contract.unlink()
        contract.symlink_to(base / "elsewhere.json")

    def shipped_build_record_link(base, root, listing):
        build = _die(base, "Da") / BUILD_RECORD
        (base / "elsewhere").write_bytes(build.read_bytes())
        build.unlink()
        build.symlink_to(base / "elsewhere")

    case("records bound to the build records the examples ship", nothing, None,
         shipped=("pf",), held=[(2, 0)])
    case("an example that ships another build record for a record's layout", shipped_moved,
         "is bound to build record", shipped=("pf",))
    case("a shipped die whose layout has no record is counted, not refused",
         shipped_die_without_record, None, shipped=("pf",), held=[(2, 1)])
    case("an example die contract that does not read", shipped_bad_contract,
         "does not read as a die contract", shipped=("pf",))
    case("an example die contract whose layout is not a string", shipped_layout_not_a_string,
         "does not read as a die contract", shipped=("pf",))
    case("a shipped tree with no example die", shipped_empty,
         "in an inputs/dies/<die>/ folder at any depth", shipped=("pf",))
    case("a contract outside the inputs/dies/<die>/ form", shipped_contract_outside_the_form,
         "in an inputs/dies/<die>/ folder at any depth", shipped=("pf",))
    case("a contract under .git", shipped_contract_under_git,
         "in an inputs/dies/<die>/ folder at any depth", shipped=("pf",))
    case("a shipped die at a record's layout with no build record beside it",
         shipped_no_build_record, "has no build-record.json beside", shipped=("pf",))
    case("a record with no bound build record, held to a shipped die", record_without_build,
         "does not state the build record it is bound to", shipped=("pf",))
    case("a record bound to a null build record", record_with_null_build,
         "(bound_to.build_record_sha256: None)", shipped=("pf",))
    case("a record off its listed bytes is refused once, on its bytes", record_bytes_off,
         "the listing says", shipped=("pf",), not_said="build record")
    case("a shipped tree that holds none of the records", shipped_none_held,
         "holds none of the records", shipped=("pf",))
    case("a die contract that is a link", shipped_contract_link, "is a link", shipped=("pf",))
    case("a build record that is a link", shipped_build_record_link, "is a link",
         shipped=("pf",))
    case("examples at the top of the tree", nothing, None, shipped=("ex",), held=[(2, 0)])
    case("two trees that agree, each in the summary", nothing, None, shipped=("pf", "ex"),
         held=[(2, 0), (2, 0)])
    case("the second of two trees ships another build record", second_tree_moved,
         "is bound to build record", shipped=("pf", "ex"))

    failed = []
    for c in cases:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = _tree(base)
            trees = [_shipped(base, tree) for tree in c.shipped]
            listing, digest = _listing(base, root)
            c.mutate(base, root, listing)
            mpath = None
            if c.manifest is not None:
                entry = {"listing_sha256": hashlib.sha256(listing.read_bytes()).hexdigest(),
                         "layouts": [a, b]}
                mpath = base / "manifest.json"
                mpath.write_text(json.dumps(c.manifest(entry)))
            after = hashlib.sha256(listing.read_bytes()).hexdigest()
            pin = {"after": after, "before": digest, None: None}[c.pin]
            failures, said = check(listing, root if c.use_root else None, pin, mpath, trees)
            joined = "\n".join(failures)
            if c.expect_fail is None:
                ok = not failures
            else:
                ok = c.expect_fail in joined
            if ok and c.not_said is not None and c.not_said in joined:
                ok = False
            if not ok:
                failed.append("%s: expected %s%s, got %s" % (
                    c.name, "a pass" if c.expect_fail is None else repr(c.expect_fail),
                    "" if c.not_said is None else " and no %r" % c.not_said,
                    failures or "a pass"))
                continue
            for tree, (n, m) in zip(trees, c.held or ()):
                want = SHIPPED_CLAUSE % (n, tree, m)
                if want not in said:
                    failed.append("%s: expected the summary to say %r, got %r"
                                  % (c.name, want, said))
    for f in failed:
        print("FAIL: %s" % f)
    print("%d/%d self-test cases passed" % (len(cases) - len(failed), len(cases)))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--listing")
    ap.add_argument("--root")
    ap.add_argument("--expect-sha256")
    ap.add_argument("--manifest")
    ap.add_argument("--shipped", action="append", default=[],
                    help="a tree of examples whose die contracts the records are held to; "
                         "may be given more than once (needs --root)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.listing:
        ap.error("missing --listing (unless --self-test)")
    if args.shipped and not args.root:
        ap.error("--shipped needs --root: it reads the records")
    failures, summary = check(args.listing, args.root, args.expect_sha256, args.manifest,
                              args.shipped)
    for f in failures:
        print("FAIL: %s" % f, file=sys.stderr)
    if failures:
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
