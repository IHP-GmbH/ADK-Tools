#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""Checks a design kit's files against a list that names each one by its sha256.

The list is what sha256sum prints, `<sha256>  <path below the root>`, sorted by
path, '#' lines skipped. The tree has to hold exactly the listed files: a file
that is missing, changed or not listed, and anything that is neither a regular
file nor a folder (a link, wherever it leads), is named and the check fails.
The kit's PDK repository keeps many rule files as links into another kit; here
each is a file, so a rule file that is gone cannot pass as a link nobody reads.

Usage: check_kit_files.py --root DIR --list FILE
       check_kit_files.py --root DIR --write FILE
       check_kit_files.py --self-test
"""
import argparse
import hashlib
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

ROW = re.compile(r"([0-9a-f]{64})  (\S.*)")


def rows_in(text, path):
    """{path below the root: sha256} of a list's text; ValueError, which names
    the list by path, on another shape."""
    rows, last = {}, ""
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("#"):
            continue
        row = ROW.fullmatch(line)
        if not row:
            raise ValueError(f"{path}:{n}: not '<sha256>  <path>'")
        digest, name = row.groups()
        if name.startswith("/") or ".." in name.split("/"):
            raise ValueError(f"{path}:{n}: {name} is not a path below the root")
        if name <= last:
            raise ValueError(f"{path}:{n}: {name} is not in order, or is listed twice")
        rows[name], last = digest, name
    if not rows:
        raise ValueError(f"{path}: names no file")
    return rows


def rows_of(path):
    return rows_in(Path(path).read_text(encoding="utf-8"), path)


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def tree_of(root):
    """({path: sha256} of the regular files, [path] of what is no file and no folder)."""
    files, odd = {}, []

    def stop(error):
        raise error

    for folder, folders, names in os.walk(root, onerror=stop):
        for name in folders + names:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, root)
            mode = os.lstat(path).st_mode
            if stat.S_ISREG(mode):
                files[rel] = sha256(path)
            elif not stat.S_ISDIR(mode):
                odd.append(rel)
    return files, sorted(odd)


def check(root, listed):
    """The failures, one line each."""
    if not os.path.isdir(root):
        return [f"{root} is not a folder"]
    files, odd = tree_of(root)
    failures = [f"{name}: a link or a special file, not a file" for name in odd]
    failures += [f"{name}: missing" for name in sorted(set(listed) - set(files) - set(odd))]
    failures += [f"{name}: not in the list" for name in sorted(set(files) - set(listed))]
    failures += [f"{name}: sha256 {files[name]}, the list says {listed[name]}"
                 for name in sorted(set(files) & set(listed)) if files[name] != listed[name]]
    return failures


def text_of(root):
    files, odd = tree_of(root)
    if odd:
        raise ValueError(f"{root}: links or special files: {', '.join(odd[:5])}")
    return "".join(f"{files[name]}  {name}\n" for name in sorted(files))


def self_test():
    cases = 0
    with tempfile.TemporaryDirectory() as tmp:
        root, listing = Path(tmp, "kit"), Path(tmp, "kit.sha256")
        (root / "decks").mkdir(parents=True)
        (root / "decks" / "a.drc").write_text("rule a\n")
        (root / "decks" / "b.drc").write_text("rule b\n")
        (root / "sheet").write_text("layers\n")
        listing.write_text("# the kit\n" + text_of(root))
        listed = rows_of(listing)
        rule = root / "decks" / "b.drc"

        def red(what, *words):
            nonlocal cases
            got = check(root, listed)
            assert len(got) == 1 and all(w in got[0] for w in words), (what, got)
            cases += 1

        assert check(root, listed) == [], "the listed tree passes"
        cases += 1
        rule.write_text("rule B\n")
        red("a changed rule file", "decks/b.drc", "the list says")
        rule.unlink()
        red("a missing rule file", "decks/b.drc: missing")
        rule.symlink_to("a.drc")
        red("a link in its place", "decks/b.drc: a link")
        rule.unlink()
        rule.symlink_to("gone.drc")
        red("a link that leads nowhere", "decks/b.drc: a link")
        rule.unlink()
        rule.write_text("rule b\n")
        (root / "decks" / "c.drc").write_text("rule c\n")
        red("a file nobody listed", "decks/c.drc: not in the list")
        (root / "decks" / "c.drc").unlink()
        (root / "more").symlink_to("decks")
        red("a linked folder", "more: a link")
        (root / "more").unlink()
        assert check(root / "none", listed) == [f"{root / 'none'} is not a folder"]
        cases += 1
        body = listing.read_text().splitlines()[1:]
        for bad in ("", body[1] + "\n" + body[0], body[0] + "\n" + body[0],
                    "0" * 64 + "  ../x", "0" * 64 + "  /x", "0" * 63 + "  x"):
            listing.write_text(bad + "\n" if bad else "")
            try:
                rows_of(listing)
            except ValueError:
                cases += 1
            else:
                raise AssertionError(f"the list {bad!r} was taken")
    print(f"check_kit_files self-test: {cases} cases OK")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list")
    mode.add_argument("--write")
    mode.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.root:
        parser.error("--root is required")
    try:
        if args.write:
            Path(args.write).write_text(text_of(args.root), encoding="utf-8")
            return 0
        listed = rows_of(args.list)
        failures = check(args.root, listed)
    except (OSError, ValueError) as exc:
        print(f"kit files: {exc}", file=sys.stderr)
        return 1
    for line in failures:
        print(f"kit files: {line}", file=sys.stderr)
    if failures:
        return 1
    print(f"kit files: {args.root} holds exactly the {len(listed)} files {args.list} names")
    return 0


if __name__ == "__main__":
    sys.exit(main())
