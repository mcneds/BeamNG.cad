"""Check architecture coverage and find the owner and refusal case for a workflow."""
import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

AREA = Path(__file__).resolve().parent
ROOT = AREA.parents[3]
PIPELINE = ROOT / "beamng.cad/FramePipeline"
PREFIX = "BeamNG.Cad."
VARIANTS = {
    "Preparation.SavedProjectOpening.Resume": "Preparation.SavedProjectOpening.Open",
    "FramePipeline.PackageDeliveryInspection.Latest": "FramePipeline.PackageDeliveryInspection.Open",
}
REVIEW_LOADER = PREFIX + "UI.GenerationReview.Load"
INSTANCE_HELPERS = {PREFIX + name for name in (
    "UI.GenerationReview.Save", "MainSwAddIn.OnConnect", "MainSwAddIn.OnDisconnect")}


def read_registry(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"{path.name}: duplicate registration key {key}")
            result[key] = value
        return result

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def indexed(rows, key, label):
    result = {}
    for row in rows:
        value = row[key]
        if value in result:
            raise ValueError(f"Duplicate {label}: {value}")
        result[value] = row
    return result


def same_inventory(required, declared, label):
    required, declared = set(required), set(declared)
    missing = sorted(required - declared)
    stale = sorted(declared - required)
    if missing or stale:
        raise ValueError(f"{label}: register {missing}; remove or correct {stale} in scenarios.json")


def owners(families, kind):
    result = {}
    for family in families:
        for name in family.get(kind, []):
            if name in result:
                raise ValueError(f"{name} belongs to both {result[name]} and {family['id']}")
            result[name] = family["id"]
    return result


def mapped_scenarios(guide):
    _, header, table = guide.partition("| Task | Start here | Follow the boundary |")
    if not header:
        raise ValueError("Missing engineering workflow table in ARCHITECTURE.md")
    routes = []
    for line in table.splitlines()[2:]:
        if not line.startswith("|"):
            break
        match = re.search(r"<!-- contracts: ([a-z0-9 -]+) -->", line)
        if not match:
            raise ValueError(f"Assign a contract scenario to {line.split('|')[1].strip()} in ARCHITECTURE.md")
        routes.append(match[1].split())
    return routes


def check_job_store_access(tree, path, directory):
    if path == directory / "harness_jobs.py":
        for statement in tree.body:
            if isinstance(statement, ast.FunctionDef) and statement.name in ("submit_vehicle", "submit_prepared_job"):
                continue
            if any(isinstance(n, ast.Name) and n.id == "_persist" for n in ast.walk(statement)):
                raise ValueError(f"{path.name}:{statement.lineno}: submit through the verified job owner")
        return
    aliases = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            aliases.update(a.asname or a.name for a in node.names if a.name == "harness_jobs")
        if isinstance(node, ast.ImportFrom) and node.module == "harness_jobs" and any(a.name == "_persist" for a in node.names):
            raise ValueError(f"{path.name}:{node.lineno}: submit through the verified job owner")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "_persist" and isinstance(node.value, ast.Name) and node.value.id in aliases:
            raise ValueError(f"{path.name}:{node.lineno}: submit through the verified job owner")


def module_code(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
        return
    yield node
    for child in ast.iter_child_nodes(node):
        yield from module_code(child)


def main_guard(test):
    if isinstance(test, ast.BoolOp):
        return any(main_guard(term) for term in test.values)
    if not isinstance(test, ast.Compare) or len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
        return False
    pair = (test.left, test.comparators[0])
    return (any(isinstance(n, ast.Name) and n.id == "__name__" for n in pair)
            and any(isinstance(n, ast.Constant) and n.value == "__main__" for n in pair))


def launches_worker(tree):
    systems = {"sys"}
    arguments = set()
    for node in module_code(tree):
        if isinstance(node, ast.Import):
            systems.update(a.asname or a.name for a in node.names if a.name == "sys")
        elif isinstance(node, ast.ImportFrom) and node.module == "sys":
            arguments.update(a.asname or a.name for a in node.names if a.name == "argv")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in arguments:
            return True
        elif isinstance(node, ast.Attribute) and node.attr == "argv" and isinstance(node.value, ast.Name):
            if node.value.id in systems:
                return True
        elif isinstance(node, ast.If) and main_guard(node.test):
            return True
        elif isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
            target = node.func.id if isinstance(node.func, ast.Name) else node.func.attr
            if target in {"main", "cli", "parse_args", "parse_known_args"}:
                return True
    return False


def executable_workers(directory):
    workers = set()
    for path in directory.rglob("*.py"):
        source = path.read_bytes()
        tree = ast.parse(source, filename=str(path))
        if b"_persist" in source:
            check_job_store_access(tree, path, directory)
        if path.name == "__main__.py" or launches_worker(tree):
            workers.add(path.relative_to(directory).as_posix())
    return workers


def check_entry_point(op, workers, runtime, root):
    target = op["entryPoint"]
    if re.fullmatch(r"BeamNG\.Cad\.(?:\w+\.)+\w+", target):
        return
    tokens = target.split()
    script = tokens[0]
    if not script.endswith((".py", ".lua")) or len(tokens) > 2:
        raise ValueError(f"{op['id']}: expected a direct script target or a managed method")
    if op.get("location") == "repository":
        ref = Path(script)
        if ref.is_absolute() or ".." in ref.parts or not (root / ref).is_file():
            raise ValueError(f"{op['id']}: missing repository script {script}")
        return
    if script.endswith(".py") and script not in workers:
        raise ValueError(f"{op['id']}: unregistered worker {script}")
    if f"FramePipeline/{script}" not in runtime or not (root / "beamng.cad/FramePipeline" / script).is_file():
        raise ValueError(f"{op['id']}: missing runtime script {script}")


def session_actions(factory, value):
    if value is None:
        return ()
    names = value if isinstance(value, list) else [value]
    if not names or any(not isinstance(name, str) or not name.isidentifier() for name in names):
        raise ValueError(f"{factory}: specify the session action, a nonempty list of actions or null for a read-only result")
    if len(set(names)) != len(names):
        raise ValueError(f"{factory}: duplicate session action")
    return tuple(names)


def check_sources(families, catalog, guide, root):
    indexed(families, "id", "scenario")
    operations = indexed(catalog["operations"], "id", "public operation")
    operation_owners = owners(families, "operations")
    same_inventory(operations, operation_owners, "Public API operations")
    workers = owners(families, "workers")
    same_inventory(executable_workers(root / "beamng.cad/FramePipeline"), workers, "Executable Python workers")
    records = owners(families, "records")
    factories = {}
    routes = mapped_scenarios(guide)
    same_inventory((s for route in routes for s in route), (r["id"] for r in families), "Architecture map routes")
    for row in families:
        if not isinstance(row["operations"], dict) or not isinstance(row.get("factories", {}), dict):
            raise ValueError(f"{row['id']}: map operations to entry points and factories to actions")
        if row.get("managed", {}).keys() - row["operations"].keys():
            raise ValueError(f"{row['id']}: managed entry points must belong to the same scenario")
        for operation, target in row["operations"].items():
            declared = operations[operation]
            if (target != declared["entryPoint"]
                    or row.get("managed", {}).get(operation) != declared.get("managedEntryPoint")):
                raise ValueError(f"{operation}: entryPoint or managedEntryPoint differs from {row['id']} dispatch")
        for factory, action in row.get("factories", {}).items():
            if factory in factories:
                raise ValueError(f"{factory}: register a factory in only one scenario")
            session_actions(factory, action)
            factories[factory] = action
            if PREFIX + VARIANTS.get(factory, factory) not in row["operations"].values():
                raise ValueError(f"{factory}: register the factory with its owning operation in {row['id']}")
        for key in ("rule", "loophole", "counterexample"):
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ValueError(f"{row['id']}: describe {key}")
        for key in ("owner", "fixture"):
            ref = Path(row[key])
            if ref.is_absolute() or ".." in ref.parts or not (root / ref).is_file():
                raise ValueError(f"{row['id']}: cannot resolve {key} {ref}")
    props = ET.parse(root / "beamng.cad/RuntimeFiles.props")
    runtime = {node.attrib["Include"].replace("\\", "/") for node in props.iter("CadRuntimeFile")}
    for op in operations.values():
        for key in ("host", "entryPoint"):
            if not isinstance(op.get(key), str) or not op[key].strip():
                raise ValueError(f"{op['id']}: missing {key}")
        check_entry_point(op, workers, runtime, root)
        for key in ("dependencies", "liveContext", "inputs", "outputs", "acceptedProvenance"):
            values = op.get(key)
            if (not isinstance(values, list) or not all(isinstance(s, str) and s.strip() for s in values)
                    or (key not in ("dependencies", "liveContext") and not values)):
                raise ValueError(f"{op['id']}: describe {key} in api_operations.json")
        direction = op.get("direction")
        if not isinstance(direction, dict) or not all(isinstance(direction.get(k), str) and direction[k].strip()
                                                      for k in ("handledBy", "reply")):
            raise ValueError(f"{op['id']}: declare the responsible host and reply in direction")
        sources = direction.get("requestFrom")
        if not isinstance(sources, list) or not sources or not all(isinstance(v, str) and v.strip() for v in sources):
            raise ValueError(f"{op['id']}: identify the callers in direction.requestFrom")
    return routes, operations, records, factories, workers


def check_assembly(assembly, operations, records, factories):
    # New namespaces outside the existing prefix must also appear in the inventory.
    same_inventory((name.removeprefix(PREFIX) for name in assembly["records"]), records, "Compiled DataContract types")
    managed = {entry for op in operations.values() for entry in (op["entryPoint"], op.get("managedEntryPoint", ""))
               if entry.startswith(PREFIX)}
    missing = managed - set(assembly["methods"])
    if missing:
        raise ValueError(f"Public operations reference missing compiled methods: {sorted(missing)}")
    compiled = [item for item in assembly["factories"] if item["entry"] != REVIEW_LOADER]
    same_inventory((item["entry"].removeprefix(PREFIX) for item in compiled), factories, "Operation factories")
    expected = Counter(managed | {PREFIX + name for name in factories})
    capture = PREFIX + "Preparation.SolidWorksCaptureApi.PublishAsync"
    if capture in managed:
        expected[capture] += 1
    if REVIEW_LOADER in assembly["methods"]:
        expected[REVIEW_LOADER] = 1
    observed = Counter(assembly["methods"])
    if observed != expected:
        raise ValueError(f"Public static method or overload mismatch: unexpected {dict(observed - expected)}, "
                         f"missing {dict(expected - observed)}")
    observed = Counter(assembly["instanceMethods"])
    expected = Counter(INSTANCE_HELPERS.intersection(observed))
    for item in compiled:
        if not item["sealed"] or any(item[key] for key in ("openConstructors", "writableFields", "writableProperties")):
            raise ValueError(f"{item['entry']}: issue a sealed session through the owner; make constructors private and prevent writable members outside the owner")
        owner = item["issued"]
        if owner != item["entry"].rsplit(".", 1)[0]:
            raise ValueError(f"{item['entry']}: expected the declaring owner's session, received {owner}")
        if item["unregisteredMembers"]:
            raise ValueError(f"{owner}: unregistered session members {item['unregisteredMembers']}")
        factory = item["entry"].removeprefix(PREFIX)
        for action in session_actions(factory, factories[factory]):
            expected[f"{owner}.{action}"] = 1
    if observed != expected:
        raise ValueError(f"Public method or overload mismatch: unexpected {dict(observed - expected)}, "
                         f"missing {dict(expected - observed)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--report", action="store_true", help="Print the complete workflow audit as Markdown")
    view.add_argument("--list", action="store_true", help="List every audited scenario and its production owner")
    parser.add_argument("--assembly", type=Path, help="Inspect the compiled add-in on Windows")
    view.add_argument("--lookup", help="Scenario ID, operation ID, saved type, worker filename or session factory")
    args = parser.parse_args()
    families = read_registry(AREA / "scenarios.json")
    catalog = read_registry(PIPELINE / "api_operations.json")
    guide = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8-sig")
    routes, operations, records, factories, workers = check_sources(families, catalog, guide, ROOT)
    if args.assembly:
        raw = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                       "-File", str(AREA / "inspect-assembly.ps1"), "-AssemblyPath", str(args.assembly.resolve())])
        check_assembly(json.loads(raw), operations, records, factories)
    if args.lookup:
        name = args.lookup.removeprefix("BeamNG.Cad.")
        matches = []
        for family in families:
            records = family["records"]
            keys = {family["id"], *records, *family["operations"], *family.get("workers", []), *family.get("factories", [])}
            if name in keys or any(name == r.rsplit(".", 1)[-1] for r in records):
                matches.append(family)
        if not matches:
            parser.exit(1, f"No registered scenario for {name}. Inspect the owner's architecture map row.\n")
        if len(matches) > 1:
            parser.exit(1, "Qualify the lookup using a scenario ID: " + ", ".join(f["id"] for f in matches) + "\n")
        print(json.dumps(matches[0], indent=2))
    elif args.report:
        print("# Engineering workflow audit")
        for family in families:
            print(f"\n## {family['id']}\n")
            for key, title in (("rule", "Required fact"), ("loophole", "Current boundary"), ("counterexample", "Refusal case")):
                print(f"**{title}**  {family[key]}\n")
            for key, title in (("owner", "Owner"), ("fixture", "Verification fixture")):
                print(f"**{title}**  `{family[key]}`\n")
            for key in ("operations", "managed", "workers", "records", "factories"):
                if family.get(key):
                    values = family[key]
                    if isinstance(values, dict):
                        values = [f"{name} -> {target}" if target else name for name, target in values.items()]
                    print(f"**{key.title()}**  " + ", ".join(f"`{item}`" for item in values))
    elif args.list:
        for family in families:
            print(f"{family['id']:24} {family['owner']}")
    else:
        status = "verified against DLL" if args.assembly else "declared; use --assembly to verify DLL"
        print(f"{len(routes)} workflow routes | {len(families)} scenarios | {len(operations)} operations | {len(workers)} Python workers | "
              f"{len(records)} saved types | {len(factories)} operation factories ({status})")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Architecture contract check failed: {exc}")
