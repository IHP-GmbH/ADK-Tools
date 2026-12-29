#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The image carries every chiplet-spec commit that IHP-Open-ADK's tests read.

IHP-Open-ADK holds copies of chiplet-spec files and names the commit each was
taken from. In the verify stage its tests compare the copies with those
commits, read from the staged chiplet-spec, which holds only the pinned commit
and the ones STAGE_CHIPLET_SPEC_EXTRA_REFS lists. A commit missing there shows
after an hour of build; here it shows before.

Reads ci/pin-set.json and the submodule's checkout. Exit 0 when every commit
is there, 1 when one is missing or a file no longer names its commit.

Usage:
    check_spec_commits.py [--root DIR]
    check_spec_commits.py --self-test
"""

import argparse
import json
import re
import sys
from pathlib import Path

ADK = "tools/adk"
# The file, the line that names the commit, and what was taken from it.
NAMED = (
    ("vendor/README.md", re.compile(r"\bat `([0-9a-f]{7,40})`"),
     "the .chiplet reader was taken"),
    ("tests/test_chiplet2dbx.py", re.compile(r'^MOUNT_PLANE_PIN = "([0-9a-f]{7,40})"', re.M),
     "the mount-plane test cases were taken"),
    ("tests/fixtures/assembly_rules.PROVENANCE.txt",
     re.compile(r"^Pinned commit: +([0-9a-f]{40})$", re.M),
     "the reader of an interposer's assembly rules was taken"),
)


def check(entry, read):
    """The failures: entry is chiplet-spec's in the pin set, read(path) the
    text of a file of IHP-Open-ADK."""
    carried = [entry["sha"], *entry["extra"]]
    failures = []
    for path, pattern, what in NAMED:
        try:
            text = read(path)
        except OSError:
            failures.append(
                f"{ADK}/{path}: cannot read this file. If {ADK} is empty, run git submodule update "
                f"--init {ADK}. If IHP-Open-ADK moved the file, change its path in "
                "ci/check_spec_commits.py.")
            continue
        named = pattern.findall(text)
        if len(named) != 1:
            failures.append(
                f"{ADK}/{path}: expected one line that names the chiplet-spec commit {what} "
                f"from, found {len(named)}. If the line was written in another way, change the "
                "pattern in ci/check_spec_commits.py.")
        elif not any(sha.startswith(named[0]) for sha in carried):
            failures.append(
                f"{ADK}/{path}: {what} from chiplet-spec commit {named[0]}, but the image would "
                "not carry that commit. Add its full id (git rev-parse in a chiplet-spec clone "
                "prints it) to STAGE_CHIPLET_SPEC_EXTRA_REFS in staging.pin, then run "
                "python3 ci/pin_set.py.")
    return failures


def self_test():
    # A build that stopped in the verify stage: its pins, and what the
    # IHP-Open-ADK it pinned names.
    pinned = "0fe9fb2476902d0b871def2147e9a3197c7e0362"
    cases_commit = "6236891bbcd894c3690096f2f95848b0bd38c783"
    reader_commit = "73e474996071cfaf58be1be532cac3554cb3c115"
    rules_commit = "14686c1b1cd6c7601aee0af25441778645144164"
    files = {"vendor/README.md": "The reader is a copy of chiplet-spec's,\nat `73e4749` (sha256 `a5`).\n",
             "tests/test_chiplet2dbx.py": f'X = 1\nMOUNT_PLANE_PIN = "{cases_commit}"\n',
             "tests/fixtures/assembly_rules.PROVENANCE.txt":
                 f"Copies.\n\nPinned commit:  {rules_commit}\n\nMove it.\n"}

    readme, test, rules = files

    def run(changed={}, sha=pinned, extra=(cases_commit, reader_commit, rules_commit)):
        return check({"sha": sha, "extra": list(extra)}, {**files, **changed}.__getitem__)

    def gone(path):
        raise FileNotFoundError(path)

    missing = run(extra=[cases_commit, rules_commit])
    twice = run({readme: files[readme] * 2})
    none = run({test: "X = 1\n"})
    unread = check({"sha": pinned, "extra": []}, gone)
    cases = [
        ("all commits among the extra ones pass", run() == []),
        ("the commit missing in that build is named, alone", missing == [
            "tools/adk/vendor/README.md: the .chiplet reader was taken from chiplet-spec commit "
            "73e4749, but the image would not carry that commit. Add its full id (git rev-parse in "
            "a chiplet-spec clone prints it) to STAGE_CHIPLET_SPEC_EXTRA_REFS in staging.pin, "
            "then run python3 ci/pin_set.py."]),
        ("the pinned commit itself counts", run(sha=reader_commit, extra=[cases_commit, rules_commit]) == []),
        ("with no extra commit all are named",
         [line.split(":")[0] for line in run(extra=[])] == [f"{ADK}/{path}" for path in files]),
        ("the commit may stand anywhere in its line",
         run({readme: "The reader is a copy at `73e4749`.\n"}) == []),
        ("a file that names none fails", len(none) == 1
         and f"{test}: expected one line" in none[0] and "found 0." in none[0]),
        ("files that are not there are named, each once",
         [line.split(":")[0] for line in unread] == [f"{ADK}/{path}" for path in (readme, test, rules)]
         and all("cannot read this file" in line for line in unread)),
        ("a file that names two fails", len(twice) == 1 and "found 2." in twice[0]),
    ]
    for name, ok in cases:
        print("%s: %s" % ("ok" if ok else "FAIL", name))
    failed = [name for name, ok in cases if not ok]
    print("%d/%d self-test cases passed" % (len(cases) - len(failed), len(cases)))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    entry = json.loads((args.root / "ci/pin-set.json").read_text())["repos"]["chiplet-spec"]
    failures = check(entry, lambda path: (args.root / ADK / path).read_text())
    for line in failures:
        print(line, file=sys.stderr)
    if not failures:
        print(f"chiplet-spec commits: all {len(NAMED)} that IHP-Open-ADK names are in the pin set")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
