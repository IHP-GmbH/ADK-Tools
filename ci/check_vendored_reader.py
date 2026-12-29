#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""Every vendored chiplet_format_io the image holds is the staged reader, byte for byte.

The image installs one chiplet_format_io, editable off the staged chiplet-spec, and
a staged tree may carry a copy of it under a private name: the system description
does, in description/src/chiplet_system_description/_vendor/chiplet_format_io. Each tool decides which reader it
imports, so a copy is not redundant; what it must not be is different. A
copy that lags the reference reads the same document with another release's
rules, and nothing in the image would say so.

The rule compared by: a copy may leave out files the reference has, never add
one. Every regular file under a copy, at any depth, must be at the same relative
path under the reference with the same bytes. The description vendors
__init__.py alone, which is why this is a subset and not an equality of trees.
`__pycache__` directories are skipped on both sides (Python's bytecode cache,
not vendored source), and anything under a copy that is neither a regular file
nor a directory fails. The package wrapper above a copy
(chiplet_system_description/_vendor/__init__.py) is not part of the reader and is not
compared.

The spec's package build also copies its root schemas/ folder into the package
as schemas/, so a copy may carry schemas/<name> that reference/python lacks.
With --reference-schemas naming that folder, such a file is compared with the
folder's <name>, byte for byte; without it, it is a file the reference does not
have.

The declared list is checked for completeness too: every directory named
chiplet_format_io that holds an __init__.py anywhere under the staging root, or
under a --root, must be the reference or a declared copy, so a copy added to a
tree later fails here until it is declared. Copies outside staging are declared
by absolute path and must lie under a --root. The C++ reader's include
directory has no __init__.py and is not a Python copy.

A package that is deliberately not the reference, such as a frozen older
reader a test runs from a fixture, is declared with --exempt PATH=REASON, by
its exact path. It is left out of the completeness scan and not compared. An
exemption fails when it has no reason, is named twice or is also a --copy,
lies outside the scanned trees, names no chiplet_format_io package (missing,
renamed or mistyped), or would now pass as a copy (it is stale then: declare
it a --copy or drop it).

ci/vendored-readers.args holds the arguments for the staged trees, one a line, and is
given as @FILE. build.sh runs the check with it before it builds, and the image's
verify stage on the trees the image carries; each adds gds_to_kicad where it stands.

Usage:
    check_vendored_reader.py STAGING @ci/vendored-readers.args [--root DIR --copy DIR/...]
    check_vendored_reader.py STAGING --reference chiplet-spec/reference/python/chiplet_format_io \\
        --copy chiplet-spec/description/src/chiplet_system_description/_vendor/chiplet_format_io \\
        [--root /opt/adk-tools/gds_to_kicad \\
         --copy /opt/adk-tools/gds_to_kicad/_vendor/chiplet_format_io] \\
        [--exempt PATH=REASON] [--reference-schemas chiplet-spec/schemas]
    check_vendored_reader.py --self-test
"""

import argparse
import os
import pathlib
import sys
import tempfile

PACKAGE = "chiplet_format_io"
SKIP_DIRS = {".git", "__pycache__"}
# Where a copy carries the spec's schemas, as its package build stages them.
SCHEMAS_PREFIX = "schemas/"


def files_under(root):
    """({relative path: Path} of regular files, [relative paths that are neither])."""
    found, odd = {}, []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        base = pathlib.Path(dirpath)
        for d in dirnames:
            if (base / d).is_symlink():
                odd.append((base / d).relative_to(root).as_posix())
        dirnames[:] = [d for d in dirnames if not (base / d).is_symlink()]
        for name in sorted(filenames):
            path = base / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file():
                odd.append(rel)
            else:
                found[rel] = path
    return found, odd


def python_copies(staging):
    """Relative paths of every chiplet_format_io directory holding an __init__.py."""
    staging = pathlib.Path(staging)
    hits = []
    for dirpath, dirnames, _ in os.walk(staging):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        base = pathlib.Path(dirpath)
        if base.name == PACKAGE and (base / "__init__.py").is_file():
            hits.append(base.relative_to(staging).as_posix())
    return hits


def _absolute(path):
    """An absolute, normalized path; symlinks are kept as written."""
    return pathlib.Path(os.path.abspath(path))


def compare_copy(root, label, ref_files, reference, schema_files=None,
                 schema_reference=None):
    """([difference], number of files compared) of root against the reference.

    With schema_files, a file at schemas/<name> is compared with that folder's
    <name> instead (schema_reference names the folder in messages): the spec's package
    build copies its root schemas/ into the package there."""
    failures = []
    files, odd = files_under(root)
    for rel in odd:
        failures.append("%s/%s: not a regular file" % (label, rel))
    if "__init__.py" not in files:
        failures.append("%s: holds no __init__.py, so there is no copy to "
                        "compare" % label)
    for rel, path in sorted(files.items()):
        if schema_files is not None and rel.startswith(SCHEMAS_PREFIX):
            name = rel[len(SCHEMAS_PREFIX):]
            ref, place = schema_files.get(name), "%s/%s" % (schema_reference, name)
            missing = ("the reference schema folder %s has no such file"
                       % schema_reference)
        else:
            ref, place = ref_files.get(rel), "%s/%s" % (reference, rel)
            missing = "the reference %s has no such file" % reference
        if ref is None:
            failures.append("%s/%s: %s" % (label, rel, missing))
        elif path.read_bytes() != ref.read_bytes():
            failures.append("%s/%s: differs from %s" % (label, rel, place))
    return failures, len(files)


def check(staging, reference, copies, roots=(), exempt=(), schema_reference=None):
    """[failure] and [(copy, files compared)] for the declared layout.

    A copy is relative to staging, or absolute. Every path is made absolute and
    normalized before it is compared, so a '..' cannot carry a copy out of the
    trees the completeness scan walks; symlinks are not resolved, so paths are
    compared as written.

    exempt is [(path, reason)]: packages that are deliberately not the
    reference, neither compared nor reported as undeclared. Their paths
    resolve as a copy's do.
    """
    staging = _absolute(staging)
    failures, compared = [], []

    def show(path):
        return (path.relative_to(staging).as_posix()
                if path.is_relative_to(staging) else str(path))

    scanned = [staging]
    for root in map(_absolute, roots):
        if not root.is_dir():
            failures.append("%s: a --root that is not a directory" % root)
        elif not any(root.is_relative_to(base) for base in scanned):
            scanned.append(root)

    def is_scanned(root):
        return any(root.is_relative_to(base) for base in scanned)

    ref_root = _absolute(staging / reference)
    if not (ref_root / "__init__.py").is_file():
        return failures + ["the reference %s holds no __init__.py" % reference], compared
    ref_files, _ = files_under(ref_root)
    schema_files = None
    if schema_reference is not None:
        schema_root = _absolute(staging / schema_reference)
        if not schema_root.is_dir():
            return failures + ["the reference schema folder %s is not a directory"
                               % schema_reference], compared
        schema_files, _ = files_under(schema_root)

    declared = {ref_root}
    for copy in copies:
        root = _absolute(staging / copy)  # an absolute copy replaces staging
        declared.add(root)
        if not is_scanned(root):
            failures.append("%s: under neither %s nor a --root, so no scan would "
                            "find a copy beside it" % (copy, staging))
            continue
        if not root.is_dir():
            failures.append("%s: not a directory" % copy)
            continue
        differences, count = compare_copy(root, copy, ref_files, reference,
                                          schema_files, schema_reference)
        failures.extend(differences)
        compared.append((copy, count))

    exempted = set()
    for path, reason in exempt:
        root = _absolute(staging / path)
        if not reason.strip():
            failures.append("%s: an exemption without a reason" % path)
        if root in exempted:
            failures.append("%s: exempted twice" % path)
        elif root == ref_root:
            failures.append("%s: the reference cannot be exempted" % path)
        elif root in declared:
            failures.append("%s: both a --copy and an exemption" % path)
        elif not is_scanned(root):
            failures.append("%s: an exemption under neither %s nor a --root"
                            % (path, staging))
        elif root.name != PACKAGE or not (root / "__init__.py").is_file():
            failures.append("%s: an exemption that names no %s package (missing, "
                            "renamed or mistyped)" % (path, PACKAGE))
        else:
            differences, _ = compare_copy(root, path, ref_files, reference,
                                          schema_files, schema_reference)
            if not differences:
                failures.append("%s: an exemption that would pass as a copy of the "
                                "reference, so it is stale: declare it a --copy"
                                % path)
        exempted.add(root)
    declared |= exempted

    for base in scanned:
        for hit in python_copies(base):
            if base / hit not in declared:
                failures.append("%s: a chiplet_format_io package this check was not "
                                "told about, so it would not be compared" % show(base / hit))
    return failures, compared


def self_test():
    cases = []

    def expect(name, ok):
        cases.append((name, ok))

    def tree(root, files):
        for rel, data in files.items():
            path = pathlib.Path(root) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    # Staging is <tmp>/staging; <tmp>/outside is a tree beside it, not under it.
    ref = "spec/reference/python/chiplet_format_io"
    full = "tool/vendor/chiplet_format_io"
    init_only = "dsl/_vendor/chiplet_format_io"
    outside = "outside/_vendor/chiplet_format_io"
    reader = {"__init__.py": b"__version__ = '1.10.0'\n", "pins.py": b"PINS = 1\n"}
    # The spec's schema folder, which its package build copies in as schemas/.
    schema_dir = "spec/schemas"
    schema_data = {"die.schema.json": b"{}\n"}

    def run(extra=None, copies=(full, init_only), roots=(), outside_copy=False,
            exempt=(), with_schemas=False):
        """check() on a fresh tree; <top> in a copy, root or message is the temp dir."""
        with tempfile.TemporaryDirectory() as tmp:
            top = pathlib.Path(tmp)
            stg = top / "staging"
            tree(stg, {"%s/%s" % (ref, k): v for k, v in reader.items()})
            tree(stg, {"%s/%s" % (full, k): v for k, v in reader.items()})
            tree(stg, {"%s/__init__.py" % init_only: reader["__init__.py"]})
            tree(stg, {"spec/reference/cpp/include/chiplet_format_io/reader.hpp": b"//\n"})
            if outside_copy:
                tree(top, {"%s/__init__.py" % outside: reader["__init__.py"]})
            tree(stg, {"%s/%s" % (schema_dir, k): v for k, v in schema_data.items()})
            if extra:
                extra(top, stg)
            failures, compared = check(
                stg, ref, [c.replace("<top>", tmp) for c in copies],
                [r.replace("<top>", tmp) for r in roots],
                [(e.replace("<top>", tmp), why) for e, why in exempt],
                schema_reference=schema_dir if with_schemas else None)
            return [f.replace(tmp, "<top>") for f in failures], compared

    failures, compared = run()
    expect("identical copies pass, the C++ include dir is not a copy",
           not failures and compared == [(full, 2), (init_only, 1)])

    failures, _ = run(lambda t, s: (s / full / "pins.py").write_bytes(b"PINS = 2\n"))
    expect("a copy whose bytes lag the reference fails",
           any("pins.py: differs" in f for f in failures))

    failures, _ = run(lambda t, s: (s / full / "local.py").write_bytes(b"x = 1\n"))
    expect("a file the reference does not have fails",
           any("local.py: the reference" in f for f in failures))

    def pycache(t, s):
        (s / full / "__pycache__").mkdir()
        (s / full / "__pycache__" / "pins.cpython-312.pyc").write_bytes(b"\0")
    failures, _ = run(pycache)
    expect("a __pycache__ directory is not vendored source", not failures)

    failures, _ = run(copies=(full,))
    expect("an undeclared copy under the staging root fails",
           any(f.startswith(init_only) and "not told about" in f for f in failures))

    failures, _ = run(copies=(full, init_only, "gone/chiplet_format_io"))
    expect("a declared copy that is missing fails",
           any(f.startswith("gone/") for f in failures))

    def link(t, s):
        (s / full / "alias.py").symlink_to(s / ref / "pins.py")
    failures, _ = run(link)
    expect("a symlink under a copy fails", any("alias.py: not a regular" in f for f in failures))

    def no_init(t, s):
        (s / "empty/chiplet_format_io").mkdir(parents=True)
    failures, _ = run(no_init, copies=(full, init_only, "empty/chiplet_format_io"))
    expect("an empty copy fails rather than passing vacuously",
           any("empty/chiplet_format_io: holds no __init__.py" in f for f in failures))

    rooted = (full, init_only, "<top>/" + outside)
    failures, compared = run(copies=rooted, roots=("<top>/outside",), outside_copy=True)
    expect("a declared copy under a second root passes",
           not failures and len(compared) == 3 and compared[-1][1] == 1)

    failures, _ = run(lambda t, s: (t / outside / "pins.py").write_bytes(b"PINS = 2\n"),
                      copies=rooted, roots=("<top>/outside",), outside_copy=True)
    expect("a copy under a second root that lags the reference fails",
           any("pins.py: differs" in f for f in failures))

    failures, _ = run(roots=("<top>/outside",), outside_copy=True)
    expect("an undeclared copy under a second root fails",
           any(f.startswith("<top>/" + outside) and "not told about" in f
               for f in failures))

    failures, _ = run(copies=rooted, outside_copy=True)
    expect("a declared copy outside staging and every root fails",
           any("under neither" in f for f in failures))

    failures, _ = run(copies=(full, init_only, "../" + outside), outside_copy=True)
    expect("a '..' does not carry a copy out of the scanned trees",
           any("under neither" in f for f in failures))

    failures, _ = run(roots=("<top>/missing",))
    expect("a --root that is not a directory fails",
           any("<top>/missing: a --root that is not" in f for f in failures))

    failures, _ = run(copies=(full,), roots=("<top>/staging/dsl",))
    expect("a root inside staging reports an undeclared copy once",
           sum("not told about" in f for f in failures) == 1)

    frozen = "dsl/tests/fixtures/reader_old/_vendor/chiplet_format_io"

    def old_reader(t, s):
        tree(s, {"%s/__init__.py" % frozen: b"__version__ = '1.2.0'\n",
                 "%s/legacy.py" % frozen: b"OLD = 1\n"})

    failures, _ = run(old_reader, exempt=((frozen, "a frozen older reader a test runs"),))
    expect("an exempted package that is not the reference passes", not failures)

    failures, _ = run(old_reader)
    expect("the same package without its exemption fails",
           any(f.startswith(frozen) and "not told about" in f for f in failures))

    failures, _ = run(old_reader, exempt=((frozen, "  "),))
    expect("an exemption without a reason fails",
           any("without a reason" in f for f in failures))

    failures, _ = run(old_reader, exempt=((frozen, "a"), (frozen, "b")))
    expect("an exemption named twice fails", any("exempted twice" in f for f in failures))

    failures, _ = run(exempt=((init_only, "a"),))
    expect("an exemption that is also a --copy fails",
           any("both a --copy and an exemption" in f for f in failures))

    failures, _ = run(exempt=(("gone/chiplet_format_io", "a"),))
    expect("an exemption whose package is gone fails",
           any("names no chiplet_format_io package" in f for f in failures))

    failures, _ = run(exempt=((ref, "a"),))
    expect("the reference cannot be exempted",
           any("reference cannot be exempted" in f for f in failures))

    def old_outside(t, s):
        tree(t, {"%s/__init__.py" % outside: b"__version__ = '1.2.0'\n"})
    failures, _ = run(old_outside, roots=("<top>/outside",),
                      exempt=(("<top>/" + outside, "a frozen reader under a second root"),))
    expect("an exemption under a second root passes", not failures)

    def faithful(t, s):
        tree(s, {"%s/__init__.py" % frozen: reader["__init__.py"]})
    failures, _ = run(faithful, exempt=((frozen, "a"),))
    expect("an exemption that would pass as a copy fails as stale",
           any("would pass as a copy" in f for f in failures))

    failures, _ = run(old_reader, exempt=(("../" + frozen, "a"),))
    expect("an exemption outside the scanned trees fails",
           any("an exemption under neither" in f for f in failures))

    def staged_schema(data):
        return lambda t, s: tree(s, {"%s/schemas/die.schema.json" % full: data})

    failures, compared = run(staged_schema(schema_data["die.schema.json"]), with_schemas=True)
    expect("a copy's schemas/ file equal to the schema folder's passes",
           not failures and compared == [(full, 3), (init_only, 1)])

    failures, _ = run(staged_schema(b"{\"x\": 1}\n"), with_schemas=True)
    expect("a copy's schemas/ file that differs from the schema folder's fails",
           any(f == "%s/schemas/die.schema.json: differs from %s/die.schema.json"
               % (full, schema_dir) for f in failures))

    failures, _ = run(lambda t, s: tree(s, {"%s/schemas/gone.schema.json" % full: b"{}\n"}),
                      with_schemas=True)
    expect("a copy's schemas/ file the schema folder lacks fails",
           any(f == "%s/schemas/gone.schema.json: the reference schema folder %s has no "
               "such file" % (full, schema_dir) for f in failures))

    failures, _ = run(staged_schema(schema_data["die.schema.json"]))
    expect("a copy's schemas/ file without --reference-schemas fails by name",
           any(f.startswith("%s/schemas/die.schema.json: the reference %s has no such file"
                            % (full, ref)) for f in failures))

    failures, _ = run(lambda t, s: (s / schema_dir / "die.schema.json").unlink()
                      or (s / schema_dir).rmdir(), with_schemas=True)
    expect("a --reference-schemas that is not a directory fails",
           failures == ["the reference schema folder %s is not a directory" % schema_dir])

    def faithful_with_schema(t, s):
        tree(s, {"%s/__init__.py" % frozen: reader["__init__.py"],
                 "%s/schemas/die.schema.json" % frozen: schema_data["die.schema.json"]})
    failures, _ = run(faithful_with_schema, exempt=((frozen, "a"),), with_schemas=True)
    expect("an exemption carrying the schema folder's files fails as stale",
           any("would pass as a copy" in f for f in failures))

    ok = True
    for name, passing in cases:
        print("%-66s %s" % (name, "ok" if passing else "FAILED"))
        ok = ok and passing
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 fromfile_prefix_chars="@")
    ap.add_argument("staging", nargs="?")
    ap.add_argument("--reference", metavar="PATH")
    ap.add_argument("--copy", action="append", default=[], metavar="PATH")
    ap.add_argument("--root", action="append", default=[], metavar="DIR",
                    help="another tree to scan for undeclared copies")
    ap.add_argument("--exempt", action="append", default=[], metavar="PATH=REASON",
                    help="a package that is deliberately not the reference")
    ap.add_argument("--reference-schemas", metavar="PATH",
                    help="the spec's schema folder; a copy's schemas/<name> is compared "
                         "with its <name>")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if not args.staging or not args.reference or not args.copy:
        ap.error("STAGING, --reference and at least one --copy are required "
                 "unless --self-test is given")

    exempt = []
    for spec in args.exempt:
        path, sep, reason = spec.partition("=")
        if not sep or not path:
            ap.error("--exempt takes PATH=REASON, not %r" % spec)
        exempt.append((path, reason))
    failures, compared = check(args.staging, args.reference, args.copy, args.root, exempt,
                               schema_reference=args.reference_schemas)
    for copy, count in compared:
        print("%s: %d file%s compared with %s" % (
            copy, count, "" if count == 1 else "s", args.reference))
    for f in failures:
        print("FAIL: %s" % f, file=sys.stderr)
    if failures:
        return 1
    for path, reason in exempt:
        print("%s: exempt, %s" % (path, reason))
    print("every declared %s copy is byte-equal to the reference%s" % (
        PACKAGE, "; %d exempt" % len(exempt) if exempt else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
