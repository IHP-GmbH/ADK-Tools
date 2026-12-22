#!/usr/bin/env python3
"""Every command of ours is on PATH under the name our texts tell a user to type.

Usage:
    check_commands.py TREE...       # in the image: the trees whose texts and
                                    # console scripts are read
    check_commands.py --names TREE...   # only print what is read, look nothing up
    check_commands.py --self-test

Two sources of names, both read from the trees given:

  1. The [project.scripts] table of each pyproject.toml. The venv holds these
     scripts, but the venv is not on PATH, so each needs a wrapper in bin/.
  2. The texts: a word with one of our names' first parts (OURS), joined by - or
     _, that starts a line or span and is followed by an argument, in a
     backticked span or shell block of a Markdown page or in a string of the
     code that is not a docstring. A
     Python module's name has the same form, so SAID_NOT_TYPED lists the words
     that are not commands to type, each with its reason; one that no text
     holds any more is printed as a note.

Not covered: a program that is not ours (python, nix, librelane), since no rule
tells its name from an ordinary word.
"""
import ast
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

OURS = "adk|assembly|chiplet|gds|hyp|interposer|packaging"
NAME = r"(?:%s)(?:[-_][a-z0-9]+)+" % OURS
# The name first on its line, after any VAR=value, then an option, a <placeholder>
# or a word that is a subcommand.
TYPED = re.compile(r"^\s*(?:\$ )?(?:[A-Z_]+=\S* )*(%s) (?:--?[a-z]|<|[a-z]+(?:-[a-z]+)*(?: |$))"
                   % NAME, re.M)
SPAN = re.compile(r"(?<!`)``?([^`\n]+)``?(?!`)")
FENCE = re.compile(r"^```(?:sh|bash|shell|console)\n(.*?)^```", re.S | re.M)
# In a code string a command also stands bare, after one of these.
BARE = re.compile(r"(?:\b[Rr]un|\b[Tt]ype|\bnext:|^usage:) (%s) " % NAME, re.M)
SKIP = {"tests", "test", "vendor", "_vendor", "node_modules", ".git", ".venv"}

SAID_NOT_TYPED = {
    "chiplet-flow": "the die flow's name before chiplet-die-flow, in accounts of how a shipped "
                    "die was built",
    "hyp_to_gds": "the converter's Python name; the command to type is hyp-to-gds",
    "interposer_pnr": "the package's name, typed as python3 -m interposer_pnr",
}


def scripts(tree):
    """The console scripts the pyproject.toml files at the tree's root and one level down declare."""
    names = set()
    for path in [tree / "pyproject.toml", *sorted(tree.glob("*/pyproject.toml"))]:
        if path.is_file():
            names |= set(tomllib.loads(path.read_text()).get("project", {}).get("scripts", {}))
    return names


def code_strings(source):
    """The strings of a module that are not docstrings; the parts of an f-string one by one."""
    tree = ast.parse(source)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.body and isinstance(node.body[0], ast.Expr):
            docs.add(id(node.body[0].value))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def typed_in(path):
    """The command names one Markdown page or Python module tells a user to type."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".md":
        parts = FENCE.findall(text)
        spans = SPAN.findall(FENCE.sub("", text))
        return set(TYPED.findall("\n".join(parts + spans)))
    names = set()
    for value in code_strings(text):
        names |= set(TYPED.findall("\n".join(SPAN.findall(value)))) | set(BARE.findall(value))
    return names


def said(tree):
    """{name: the first file that tells a user to type it}"""
    found = {}
    for path in sorted(tree.rglob("*")):
        if path.suffix in (".md", ".py") and path.is_file() \
                and not SKIP & set(path.relative_to(tree).parts):
            for name in typed_in(path):
                found.setdefault(name, path)
    return found


def check(trees, which=shutil.which, not_typed=None):
    """(problems, notes, {name: where it comes from})"""
    not_typed = SAID_NOT_TYPED if not_typed is None else not_typed
    names, problems = {}, []
    for tree in trees:
        if not tree.is_dir():
            problems.append("%s: no such folder" % tree)
            continue
        for name in sorted(scripts(tree)):
            names.setdefault(name, "a console script of %s" % tree)
        for name, path in sorted(said(tree).items()):
            names.setdefault(name, "named in %s" % path)
    if not names and not problems:
        problems.append("no command read from %s" % ", ".join(map(str, trees)))
    notes = ["%s: in SAID_NOT_TYPED, but no text holds it any more" % name
             for name in sorted(set(not_typed) - set(names))]
    names = {n: w for n, w in names.items() if n not in not_typed}
    problems += ["%s: not on PATH, %s" % (n, w) for n, w in sorted(names.items()) if not which(n)]
    return problems, notes, names


def self_test():
    """Each source of names is read, and a name that is not on PATH fails."""
    page = ("Run `chiplet-one do-it <x>` or `ADK=1 adk-two --help`; `chiplet-three` alone and\n"
            "an assembly-wide check are no commands, nor is `the packaging-four --x`.\n"
            "```sh\n$ interposer-five route a.yaml\n```\n"
            "```yaml\nhyp-six: none\ngds-seven of-it x\n```\n")
    code = ('"""`chiplet-doc --string` is not shown."""\n'
            "def f(a):\n    'run gds-eight --now'\n"
            "    print(f'next: packaging-nine edit {a}')\n"
            "    return 'use `assembly-ten verify <x>` or an assembly-stage check'\n")
    want = {"chiplet-one", "adk-two", "interposer-five", "packaging-nine", "assembly-ten",
            "chiplet-script"}
    failures = []

    def expect(what, got, wanted):
        if got != wanted:
            failures.append("%s: got %r, expected %r" % (what, got, wanted))

    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp, "tree")
        for folder in ("sub", "tests"):
            (tree / folder).mkdir(parents=True)
        (tree / "README.md").write_text(page)
        (tree / "code.py").write_text(code)
        (tree / "tests" / "test_x.py").write_text("X = '`chiplet-in-a-test --x`'\n")
        (tree / "sub" / "pyproject.toml").write_text(
            '[project.scripts]\nchiplet-script = "a:b"\n')
        problems, notes, names = check([tree], which=lambda n: n, not_typed={})
        expect("names read", (problems, notes, set(names)), ([], [], want))
        for missing in sorted(want):
            problems, _, _ = check([tree], which=lambda n: n != missing, not_typed={})
            expect("%s off PATH" % missing,
                   [p.split(":")[0] for p in problems], [missing])
        problems, notes, names = check([tree], which=lambda n: n != "adk-two",
                                       not_typed={"adk-two": "r", "adk-gone": "r"})
        expect("a listed word", (problems, len(notes), "adk-two" in names), ([], 1, False))
        Path(tmp, "empty").mkdir()
        expect("no name read", len(check([Path(tmp, "empty")], not_typed={})[0]), 1)
        expect("no such folder", len(check([Path(tmp, "none")], not_typed={})[0]), 1)
    for failure in failures:
        print("self-test: %s" % failure, file=sys.stderr)
    print("self-test: %s" % ("FAILED" if failures else "passed"))
    return 1 if failures else 0


def main(argv):
    only_names = argv[:1] == ["--names"]
    if argv == ["--self-test"]:
        return self_test()
    trees = [Path(a) for a in argv[only_names:]]
    if not trees:
        print(__doc__, file=sys.stderr)
        return 2
    problems, notes, names = check(trees, which=(lambda n: n) if only_names else shutil.which)
    if only_names:
        for name, where in sorted(names.items()):
            print("%s: %s" % (name, where))
    for note in notes:
        print("commands: note: %s" % note)
    for problem in problems:
        print("commands: %s" % problem, file=sys.stderr)
    if problems:
        return 1
    print("commands: %d names, each on PATH" % len(names) if not only_names
          else "commands: %d names read" % len(names))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
