#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The LVS rules of every PDK below the given roots are rules whose result counts.

A die's build record states the sha256 of the folder its LVS rules lie in, and
an LVS result counts only when chiplet-spec's table LVS_DECK_TREES
(chiplet_format_io.ready_die_names) lists that folder for the PDK. Netlists can
match with rules the table does not list, and the die is still not finished.
So every PDK folder below each root, asked for or not, has to hold:

  listed  a row of the table names its LVS folder's digest, taken by the die
          flow's own deck_tree, and a script in it;
  read    the die flow knows which cells those rules pick by name
          (LVS_NAME_RULES of chiplet_die_flow.die_checks).

Rules that compare no port labels also need their digest in PORTS_NOT_CHECKED
of the same chiplet-spec module. This check cannot see that: only a run of the
rules shows it.

Usage: check_lvs_decks.py ROOT [ROOT ...]   (a PDK root: it holds <pdk>/libs.tech)
       check_lvs_decks.py --self-test
Exit 0 when all hold, 1 when one does not, 2 on usage.
"""
import argparse
import sys
from pathlib import Path

LVS = "libs.tech/klayout/tech/lvs"


def check(roots, listed, name_rules, deck_tree):
    """The failures, one line each: LISTED is chiplet-spec's table, NAME_RULES
    the die flow's, DECK_TREE its function."""
    failures = []
    for root in roots:
        folders = sorted(Path(root).glob(f"*/{LVS}"))
        if not folders:
            failures.append(f"no PDK below {root} has a folder {LVS}. A PDK root is the folder "
                            "that holds <pdk>/libs.tech")
        for folder in folders:
            pdk = folder.relative_to(root).parts[0]
            rows = listed.get(pdk, ())
            scripts = [name for name in dict.fromkeys(name for _, name in rows)
                       if (folder / name).is_file()]
            if not scripts:
                failures.append(
                    f"{pdk}: chiplet-spec's LVS_DECK_TREES names no script that is in {folder}, so "
                    "no LVS result with these rules counts. Add the PDK's row there, or take the "
                    "PDK out of this root")
            for name in scripts:
                tree = deck_tree(str(folder / name))
                digest = tree["tree_sha256"]
                if digest is None:
                    failures.append(
                        f"{pdk}: {folder} has no digest: {tree['cause']}. Its LVS results cannot "
                        "count without one")
                    continue
                print(f"lvs decks: {pdk}: {folder / name}, sha256 {digest}")
                if not tree["script_in_own_dir"]:
                    failures.append(
                        f"{pdk}: {folder / name} is a link into another folder, so the hash of "
                        "this folder does not cover the rules it reads. Ship the script in its "
                        "own folder")
                if (digest, tree["script"]) not in rows:
                    failures.append(
                        f"{pdk}: chiplet-spec's LVS_DECK_TREES does not list {folder / name}, "
                        f"sha256 of the folder {digest}, so no LVS result with these rules counts. "
                        "Add the row there, and the digest to PORTS_NOT_CHECKED if the rules "
                        "compare no port labels, or ship a folder it lists")
                if digest not in name_rules:
                    failures.append(
                        f"{pdk}: LVS_NAME_RULES in the die flow's die_checks.py has no row for "
                        f"{folder}, sha256 {digest}. Without it the flow cannot tell which cells "
                        "these rules pick by name. Add the row")
    return failures


def self_test():
    import contextlib
    import hashlib
    import io
    import os
    import tempfile

    def deck_tree(script):
        real = Path(os.path.realpath(script))
        body = b"".join(p.read_bytes() for p in sorted(real.parent.iterdir()))
        digest = None if b"unreadable" in body else hashlib.sha256(body).hexdigest()
        return {"tree_sha256": digest, "script": real.name, "cause": "a reason",
                "script_in_own_dir": Path(script).parent.resolve() == real.parent}

    cases = 0
    with tempfile.TemporaryDirectory() as tmp:
        roots, listed, rules = [Path(tmp, "a"), Path(tmp, "b")], {}, {}
        for root, pdk in zip(roots, ("one", "two")):
            folder = root / pdk / LVS
            folder.mkdir(parents=True)
            (folder / f"{pdk}.lvs").write_text(f"rules of {pdk}\n")
            digest = deck_tree(folder / f"{pdk}.lvs")["tree_sha256"]
            listed[pdk], rules[digest] = ((digest, f"{pdk}.lvs"),), ()
        one, two = (listed[pdk][0][0] for pdk in ("one", "two"))
        script = roots[1] / "two" / LVS / "two.lvs"

        def expect(what, *words, roots=roots, listed=listed, rules=rules):
            nonlocal cases
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                got = check(roots, listed, rules, deck_tree)
                rc = report(got)
            assert len(got) == len(words) and all(w in g for w, g in zip(words, got)), (what, got)
            assert rc == (1 if words else 0), (what, rc)
            cases += 1

        unlisted, unread = "two: chiplet-spec's LVS_DECK_TREES does not", "two: LVS_NAME_RULES"
        no_script = "two: chiplet-spec's LVS_DECK_TREES names no script"
        expect("both listed")
        expect("a row beside the right one, whose script is gone",
               listed={**listed, "two": (("0" * 64, "older.lvs"), (two, "two.lvs"))})
        expect("a row of a PDK that is not here", listed={**listed, "three": (("0" * 64, "x"),)})
        expect("another folder", unlisted, listed={**listed, "two": (("0" * 64, "two.lvs"),)})
        expect("another PDK's folder", unlisted, listed={**listed, "two": ((one, "two.lvs"),)})
        expect("the folder under another script's name", unlisted,
               listed={**listed, "two": ((two, "other.lvs"), ("0" * 64, "two.lvs"))})
        expect("only another script's name", no_script,
               listed={**listed, "two": ((two, "other.lvs"),)})
        expect("cells nobody has read", unread, rules={one: ()})
        expect("a PDK without a row", no_script, listed={"one": listed["one"]})
        expect("a root without a PDK", "no PDK below", roots=[*roots, Path(tmp)])
        second = roots[0] / "two" / LVS
        second.mkdir(parents=True)
        (second / "two.lvs").write_text("older rules\n")
        expect("a second copy of a PDK beside another", unlisted, unread)
        (second / "two.lvs").write_text("rules of two\n")
        expect("a second copy with the same rules")
        script.write_text("unreadable\n")
        expect("no digest", "has no digest: a reason")
        script.unlink()
        os.symlink(roots[0] / "one" / LVS / "one.lvs", script)
        expect("a link into another folder", "is a link into another folder", unlisted)
    for bad in ([], [""], ["--self-test", "x"]):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                main(bad)
            except SystemExit as stop:
                assert stop.code == 2, (bad, stop.code)
                cases += 1
            else:
                raise AssertionError(f"the arguments {bad} were taken")
    print(f"check_lvs_decks self-test: {cases} cases OK")
    return 0


def report(failures):
    for line in failures:
        print(f"lvs decks: {line}", file=sys.stderr)
    print(f"lvs decks: {'FAIL' if failures else 'PASS'}")
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("root", nargs="*", metavar="ROOT")
    args = parser.parse_args(argv)
    if args.self_test and not args.root:
        return self_test()
    if args.self_test or not args.root:
        parser.error("give the PDK roots, or --self-test alone")
    if not all(args.root):
        parser.error("a PDK root is empty; is the variable that names it set?")
    from chiplet_die_flow import die_checks
    from chiplet_format_io import ready_die_names
    return report(check(args.root, ready_die_names.LVS_DECK_TREES, die_checks.LVS_NAME_RULES,
                        die_checks.deck_tree))


if __name__ == "__main__":
    sys.exit(main())
