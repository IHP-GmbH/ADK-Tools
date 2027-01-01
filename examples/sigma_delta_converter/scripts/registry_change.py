"""registry_change.py <IHP-Interconnect-IntM4TM2>: what the copy in inputs/registry/interconnect_pdk changes.

Every file of the copy is compared with the public one of the same path, a JSON
file by its content. Exit code 0 if the added method is the only change.
"""
import json
import sys
from pathlib import Path

ADDED = "manifest/interconnect_methods.json: methods/gf180mcu_flow_demo_pillar added"


def changes(old, new, path):
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(set(old) | set(new)):
            name = f"{path}/{key}" if path else key
            if key not in new:
                yield f"{name} removed"
            elif key not in old:
                yield f"{name} added"
            else:
                yield from changes(old[key], new[key], name)
    elif old != new:
        yield f"{path} changed"


public = Path(sys.argv[1])
copy = Path(__file__).resolve().parents[1] / "inputs/registry/interconnect_pdk"
files = sorted(p for p in copy.rglob("*") if p.is_file())
found = []
for file in files:
    name = file.relative_to(copy).as_posix()
    other = public / name
    if not other.is_file():
        found.append(f"{name}: not in the public repository")
    elif file.read_bytes() == other.read_bytes():
        continue
    elif file.suffix == ".json":
        found += [f"{name}: {c}" for c in changes(json.loads(other.read_text()), json.loads(file.read_text()), "")]
    else:
        found.append(f"{name}: changed")
print(f"{len(files)} files compared")
print("\n".join(found))
sys.exit(found != [ADDED])
