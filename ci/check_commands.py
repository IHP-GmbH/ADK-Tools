#!/usr/bin/env python3
"""Every command of ours works in the image by the name our pages tell a user to type.

The venv holds the console scripts, but it is not on PATH: a command is there
only when bin/, which the image copies to /usr/local/bin, holds a wrapper of
that name. build.sh runs this before it builds, once staging/ is filled.

Usage:
    check_commands.py [--staging DIR] [--tools DIR]
    check_commands.py --self-test

It holds two things:

  1. Each console script a project the image installs declares (its
     [project.scripts]) has a wrapper, and bin/adk-tools lists it as a command.
  2. Each command of ours a Markdown page of the staged trees or the submodules
     tells a user to type has a wrapper. Read is the first word of a line in a
     code block, or of a code span, when it has the form of our names (NAME) and
     an option, a <placeholder> or a subcommand follows.

Not covered: a program that is not ours (python, nix, librelane); a command
followed by nothing, or by a file or a variable; the messages the code prints,
whose commands are mostly declared scripts (1); and this repository's own pages.
"""
import argparse
import importlib.machinery
import importlib.util
import os
import re
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci"))
from check_overlay import PROJECTS  # noqa: E402

SUBMODULES = ("adk", "chiplet_kicad_plugin", "gds_to_kicad")
NAME = (r"(?:adk|assembly|chiplet|gds|hyp|interposer|packaging)(?:[-_][a-z0-9]+)+")
# After a prompt and any VAR=value.
TYPED = re.compile(r"^\s*(?:\$ )?(?:[A-Z_]+=\S* )*(%s) (?:--?[a-z]|<|[a-z]+(?:-[a-z]+)*(?: |$))"
                   % NAME, re.M)
FENCE = re.compile(r"^[ \t]*```[^\n`]*\n(.*?)^[ \t]*```", re.S | re.M)
SPAN = re.compile(r"(?<!`)``?([^`\n]+)``?(?!`)")
SKIP = {"tests", "vendor", "_vendor", "node_modules", ".git", ".venv"}

# (name, page): why a page may hold a name that is no command here. By page, so
# the same name on another page still fails.
KNOWN = {
    ("chiplet-flow", "packaging-flow/examples/two_die_echo_gf180/README.md"):
        "the die flow's earlier name, in the account of how the die was built",
    ("chiplet-flow", "packaging-flow/examples/two_die_sigma_delta_gf180/README.md"):
        "the die flow's earlier name, in the account of how the die was built",
    ("hyp_to_gds", "chiplet-spec/docs/coord_frame_contract.md"):
        "a wrong text: the command is hyp-to-gds",
    ("hyp_to_gds", "chiplet-spec/reference/python/README.md"):
        "a wrong text: the command is hyp-to-gds",
    ("interposer_pnr", "packaging-flow/docs/stage-guide.md"):
        "a wrong text: the command is interposer-pnr",
}


def declared(staging, projects=None):
    """{console script: the project that declares it}"""
    found = {}
    for tree, folders in (PROJECTS if projects is None else projects).items():
        for folder in folders:
            path = staging / tree / folder / "pyproject.toml"
            table = tomllib.loads(path.read_text()).get("project", {}).get("scripts", {})
            found.update((name, os.path.relpath(path, staging)) for name in table)
    return found


def typed(text):
    """The commands of ours one page tells a user to type."""
    blocks = FENCE.findall(text)
    return set(TYPED.findall("\n".join(blocks + SPAN.findall(FENCE.sub("", text)))))


def pages(trees):
    """{(command, page)}, the page named from its tree's folder on"""
    found = set()
    for tree in trees:
        for path in sorted(tree.rglob("*.md")):
            if path.is_file() and not SKIP & set(path.relative_to(tree).parts):
                page = str(Path(tree.name) / path.relative_to(tree))
                found |= {(name, page) for name in typed(path.read_text(errors="replace"))}
    return found


def listed():
    """The commands bin/adk-tools lists."""
    loader = importlib.machinery.SourceFileLoader("adk_tools_list", str(ROOT / "bin/adk-tools"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return {row[0] for row in module.COMMANDS + module.STAGED_COMMANDS}


def problems(scripts, named, wrappers, tools_list, known):
    out = ["%s: %s declares it, but bin/ has no wrapper" % item
           for item in sorted(scripts.items()) if item[0] not in wrappers]
    out += ["%s: %s declares it, but bin/adk-tools does not list it" % item
            for item in sorted(scripts.items()) if item[0] not in tools_list]
    out += ["%s: %s tells a user to type it, but bin/ has no wrapper" % item
            for item in sorted(named) if item[0] not in wrappers and item not in known]
    out += ["%s: %s no longer holds it; take it out of KNOWN" % item
            for item in sorted(set(known) - named)]
    return out


def self_test():
    page = ("Run `chiplet-one do-it <x>` or `ADK=1 adk-two --help`; `chiplet-three` alone and an\n"
            "assembly-wide check are no commands, nor is `the packaging-four --x`.\n"
            "```sh\n$ interposer-five route a.yaml\n```\n"
            "1. a step\n\n   ```\n   gds-six --in x\n   ```\n")
    failures = []

    def expect(what, got, wanted):
        if got != wanted:
            failures.append("%s: got %r, expected %r" % (what, got, wanted))

    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp, "a-tree")
        for name in ("docs/p.md", "tests/p.md"):
            (tree / name).parent.mkdir(parents=True)
            (tree / name).write_text(page)
        (tree / "sub").mkdir()
        (tree / "sub/pyproject.toml").write_text('[project.scripts]\nchiplet-script = "a:b"\n')
        named, scripts = pages([tree]), declared(Path(tmp), {"a-tree": ("sub",)})
    expect("commands read", named, {(n, "a-tree/docs/p.md") for n in
                                    ("chiplet-one", "adk-two", "interposer-five", "gds-six")})
    expect("scripts read", scripts, {"chiplet-script": "a-tree/sub/pyproject.toml"})
    every = {n for n, _ in named} | set(scripts)
    expect("all there", problems(scripts, named, every, every, {}), [])
    for name in sorted(every):
        expect("no wrapper for " + name,
               [p.split(":")[0] for p in problems(scripts, named, every - {name}, every, {})], [name])
    expect("not listed", len(problems(scripts, named, every, set(), {})), 1)
    here, other = ("adk-two", "a-tree/docs/p.md"), ("adk-two", "a-tree/q.md")
    expect("known on its page", problems(scripts, named, every - {"adk-two"}, every, {here: ""}), [])
    expect("known on another page",
           len(problems(scripts, named, every - {"adk-two"}, every, {other: ""})), 2)
    expect("bin/adk-tools read", "packaging-flow" in listed(), True)
    for failure in failures:
        print("self-test: %s" % failure, file=sys.stderr)
    print("self-test: %s" % ("FAILED" if failures else "passed"))
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--staging", type=Path, default=ROOT / "staging")
    parser.add_argument("--tools", type=Path, default=ROOT / "tools")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    trees = [args.staging / t for t in PROJECTS] + [args.tools / t for t in SUBMODULES]
    missing = [str(t) for t in trees if not t.is_dir()]
    if missing:
        print("commands: no folder %s" % ", ".join(missing), file=sys.stderr)
        return 1
    scripts, named = declared(args.staging), pages(trees)
    wrappers = {p.name for p in (ROOT / "bin").iterdir() if os.access(p, os.X_OK)}
    found = problems(scripts, named, wrappers, listed(), KNOWN)
    for problem in found:
        print("commands: %s" % problem, file=sys.stderr)
    if not found:
        print("commands: %d declared, %d named in pages, each with a wrapper"
              % (len(scripts), len({n for n, _ in named} - {n for n, _ in KNOWN})))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
