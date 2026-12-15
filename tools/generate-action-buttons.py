"""Compile reviewed command placements and operation contracts into typed WinForms factories."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "tools/campaigns/areas/architecture/commands.json"
IDENTIFIER = r"[A-Za-z_][A-Za-z_0-9]*"


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate registration: {key}")
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def index(rows):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Expected an array of catalog entries")
    return unique((row["id"], row) for row in rows)


def validate(buttons, operations, inventory):
    public = set()
    names = set()
    for key, row in buttons.items():
        if (not re.fullmatch("[a-z0-9]+(?:-[a-z0-9]+)*", key)
                or not row["label"].strip() or not row["description"].strip()):
            raise ValueError(f"{key}: supply a handbook anchor, label and description")
        name = row.get("name")
        if name and name in names:
            raise ValueError(f"{key}: repeated control name {name}")
        if name:
            names.add(name)
        ids = row.get("operations", [])
        if ((row["coverage"] == "public") != bool(ids) or len(set(ids)) != len(ids)
                or not set(ids) <= operations.keys()):
            raise ValueError(f"{key}: expected distinct catalogued operations for public controls only")
        if ids:
            public.add(key)
        if row.get("handler") != ("CaptureMountPoints" if key == "capture" else None):
            raise ValueError(f"{key}: unexpected capture handler")
    routes = inventory["routes"]
    covered = set()
    controls = set()
    alternates = unique((s["alternateFor"], s["id"]) for s in inventory["routes"].values()
                        if "alternateFor" in s)
    used = set()
    for factory, spec in routes.items():
        key = spec["id"]
        view = spec["view"]
        if not all(re.fullmatch(IDENTIFIER, value) for value in (factory, view)):
            raise ValueError(f"{key}: invalid C# identifier")
        if key not in buttons or buttons[key].get("operations", []) != spec["operations"]:
            raise ValueError(f"{factory}: wrong operation binding for {key}")
        if buttons[key].get("name") and buttons[key]["name"] != routes[spec.get("alternateFor", factory)].get("name"):
            raise ValueError(f"{factory}: wrong control name")
        name = spec.get("name")
        if name:
            allowed = {buttons[key].get("name"), buttons.get(alternates.get(factory), {}).get("name")}
            if name in controls or (name in names and name not in allowed):
                raise ValueError(f"{factory}: repeated or reserved control name {name}")
            controls.add(name)
        if "alternateFor" in spec:
            if key in public or routes[spec["alternateFor"]]["view"] != view:
                raise ValueError(f"{factory}: invalid navigation state")
            continue
        if key not in public or type(spec.get("count", 1)) is not int or spec.get("count", 1) < 1:
            raise ValueError(f"{factory}: expected a placed public command")
        if "variantOf" in spec:
            canonical = routes[spec["variantOf"]]
            if canonical["id"] != key or "variantOf" in canonical:
                raise ValueError(f"{factory}: invalid variant")
        else:
            if key in covered:
                raise ValueError(f"{factory}: duplicate registration for {key}")
            covered.add(key)
        used.update(spec["operations"])
    for member, operation in inventory.get("barOperations", {}).items():
        if member not in inventory["bar"]:
            raise ValueError(f"{member}: missing command bar member")
        key = inventory["bar"][member][1]
        if key in covered or buttons[key].get("operations") != [operation]:
            raise ValueError(f"{member}: wrong operation binding for {key}")
        covered.add(key)
        used.add(operation)
    if covered != public:
        raise ValueError(f"Missing registered commands: {sorted(public - covered)}")
    if used != inventory["operations"].keys():
        raise ValueError("The operation inventory must match the registered commands")
    for key, expected in inventory["operations"].items():
        op = operations[key]
        if [op["host"], op["entryPoint"]] != expected:
            raise ValueError(f"{key}: unexpected operation owner or host")


# Ignore commented-out placements and string contents. Only public actions are
# reserved; ordinary controls, including named caption collisions, stay legal.
TOKENS = re.compile(r'//[^\n]*|/\*.*?\*/|@"(?:""|[^"])*"|"(?:\\.|[^"\\])*"|' + r"'(?:\\.|[^'\\])*'", re.S)
RAW = re.compile(
    r'\bnew\s+(?:[\w.]+\.)?(?:Button|ToolStrip(?:Button|MenuItem))\s*(?:\(\s*\))?\s*\{[^{}]*?\bText\s*=\s*'
    r'|\b(?:ActionButton|Button|ToolStripButton|ToolStripMenuItem|(?:DropDown)?Items\.Add)\s*\(\s*'
    r'|\b(?:AddButton|Button|Action|EditAttachmentFields|MakeButton|AddAction)\s*\([^,;\n]+,\s*')


def adapters(routes, sources):
    # The inventory is a review contract, never executable C# from JSON.
    # Match adapter declarations separately from factory placements so swapping
    # handlers with identical signatures cannot silently swap engineering edits.
    source = sources["RegisteredButton"]
    code = TOKENS.sub(lambda m: ' ' * len(m[0]), source)
    for factory, spec in routes.items():
        view = spec["view"]
        if "listener" in spec:
            # An event adapter still needs exactly one production subscriber.
            file, event, target = spec["listener"]
            listener = TOKENS.sub(" ", sources[file])
            matches = re.findall(re.escape(event) + r"\s*\+=\s*([^;]+);", listener)
            if [re.sub(r"\s+", "", m) for m in matches] != [target]:
                raise ValueError(f"{factory}: expected one {event} subscription to {target}")
        if view == "Dialog" or factory == "CaptureMountPoints":
            continue
        method = re.search(rf"\bvoid\s+I{view}Commands\s*\.\s*{factory}\s*\(\s*\)\s*=>", code)
        target = spec.get("target")
        if not method or not target:
            raise ValueError(f"{factory}: expected a typed {view} adapter and dispatch target")
        body = source[method.end():code.index(";", method.end())]
        body = re.sub(r"\s+", "", body)
        if not re.search(r"(?<!\w)" + re.escape(re.sub(r"\s+", "", target)) + r"(?!\w)", body):
            raise ValueError(f"{factory}: expected dispatch to {target}")


def placements(buttons, routes, sources):
    expected = Counter()
    for factory, spec in routes.items():
        if "alternateFor" not in spec:
            expected[spec.get("file", spec["view"]), factory] = spec.get("count", 1)
    found = Counter()
    labels = {b["label"] for b in buttons.values() if b["coverage"] == "public"}
    ordinary = {b["name"]: b["label"] for b in buttons.values()
                if b["coverage"] != "public" and b.get("name")}
    # Check direct wiring even if a duplicate command uses a different caption.
    workflow = [s["target"].split("(")[0] for s in routes.values()
                if s["view"] == "ComponentWorkflow" and "target" in s]
    direct = re.compile(r"\bRun\s*\(\s*(?:\(\s*\)\s*=>\s*)?(?:" +
                        "|".join(map(re.escape, workflow + ["CaptureMountPoints"])) + r")\b")
    for file, source in sources.items():
        code = TOKENS.sub(lambda m: ' ' * len(m[0]), source)
        if file.startswith("ComponentWorkflow") and direct.search(code):
            raise ValueError(f"{file}: route engineering callbacks through their typed adapter")
        assigned = re.findall(r"\b(\w+)\s*=\s*RegisteredButton\s*\.\s*\w+\s*\(", code)
        if any(re.search(rf"\b{name}\s*\.\s*Click\s*\+=", code) for name in assigned):
            raise ValueError(f"{file}: do not subscribe a second handler to a registered command")
        if re.search(r"\bRegisteredButton\s*\.\s*\w+\([^)]*\)\s*\.\s*Click\s*\+=", code):
            raise ValueError(f"{file}: registered commands already own their click callback")
        found.update((file, name) for name in re.findall(r"\bRegisteredButton\s*\.\s*(\w+)\s*\(", code))
        if re.search(r"\bnew\s+(?:[\w.]+\.)?RegisteredButton\b", code):
            raise ValueError(f"{file}: use the generated command factory")
        if file == "ComponentWorkflow.RegisteredActions" and re.search(r"\b(?:new\s+(?:[\w.]+\.)?Button\b|Button\s*\()", code):
            raise ValueError(f"{file}: unexpected button constructor in capture adapter")
        for token in TOKENS.finditer(source):
            if not token[0].startswith('"'):
                continue
            caption = token[0][1:-1].replace("&", "")
            if caption not in labels:
                continue
            prefix = code[max(0, token.start()-240):token.start()]
            if not re.search(f"(?:{RAW.pattern})$", prefix):
                continue
            statement = source[source.rfind(';', 0, token.start())+1:source.find(';', token.end())]
            if not any(label == caption and f'"{name}"' in statement for name, label in ordinary.items()):
                raise ValueError(f"{file}: use a registered factory for {caption!r}")
    if found != expected:
        raise ValueError(f"Incorrect placements: missing {expected-found}, extra {found-expected}")


def command_bar(buttons, bar, source, bindings):
    # Bar members have fixed SolidWorks command numbers, separate from form factories.
    code = re.sub(r"\s+", "", TOKENS.sub(" ", source))
    if bindings != {"FrameCommands.Show": "frame.showSaved"} or (
            code.count("if(cmd==FrameCommands.Show){ShowSavedFrame(Application.Sw,model);}") != 1 or
            code.count("returnSavedFrame.Show(app,selection.Document,selection.Configuration,model.GetUpdateStamp(),") != 1):
        raise ValueError("FrameCommands.Show must dispatch through SavedFrame.Show")
    members = defaultdict(list)
    titles = re.findall(r'\[Title\("([^"]+)"\)\]\s*\[Description\("([^"]+)"\)\]\s*'
                        r'\[CommandItemInfo[^\]]+\]\s*(\w+)\s*=\s*(\d+)', source)
    if len(titles) != len(bar) or len(bar) != source.count("[CommandItemInfo"):
        raise ValueError("Inventory each SolidWorks command bar member")
    for member, (number, key) in bar.items():
        group, name = member.split(".")
        row = buttons[key]
        if (row["label"], row["description"], name, str(number)) not in titles or bool(row.get("operations")) != (member in bindings):
            raise ValueError(f"{member}: check stable command number, hover and handbook registration")
        members[group].append(f'            {member} => UI.ButtonHandbook.ById("{key}"),')
    methods = []
    for group, cases in members.items():
        methods.append(f"""        private static UI.ButtonHandbook.Entry HelpFor({group} value) => value switch
        {{
{chr(10).join(cases)}
            _ => throw new System.ArgumentOutOfRangeException(nameof(value))
        }};""")
    return "\n".join(methods)


def generate(routes, capture):
    interfaces = defaultdict(list)
    alternates = unique((s["alternateFor"], (k, s["id"])) for k, s in routes.items() if "alternateFor" in s)
    cases, factories, kinds = [], [], []
    for factory, spec in routes.items():
        view = spec["view"]
        dialog = view == "Dialog"
        if not dialog:
            interfaces[view].append(f"        void {factory}();")
        if "alternateFor" in spec:
            continue
        kinds.append(factory)
        condition = "owner == null" if dialog else f"owner is I{view}Commands view"
        lines = [f"                case Route.{factory} when {condition}:",
                 f'                    primary = ButtonHandbook.ById("{spec["id"]}");']
        if dialog:
            lines.append("                    DialogResult = DialogResult.OK;")
        else:
            lines.append(f"                    execute = view.{factory};")
        if factory in alternates:
            other, target = alternates[factory]
            lines.extend([f'                    alternate = ButtonHandbook.ById("{target}");',
                          f"                    navigate = view.{other};"])
        if "name" in spec:
            lines.append(f'                    Name = {json.dumps(spec["name"])};')
        if factory == "ConfirmCapture":
            lines.append('                    caption = "Capture";')
        cases.extend(lines + ["                    break;"])
        parameter = "" if dialog else f"{view} view"
        argument = "null" if dialog else "view ?? throw new ArgumentNullException(nameof(view))"
        factories.append(f"        internal static RegisteredButton {factory}({parameter}) =>\n"
                         f"            new RegisteredButton(Route.{factory}, {argument});")
    types = []
    for view, methods in interfaces.items():
        types.append(f"""    internal interface I{view}Commands
    {{
{chr(10).join(methods)}
    }}

    internal sealed partial class {view} : I{view}Commands {{ }}""")
    return f"""{chr(10).join(types)}

    internal sealed partial class ComponentWorkflow
    {{
        void IComponentWorkflowCommands.CaptureMountPoints() => Run(() =>
        {{
            CaptureMountPoints(global::{capture});
            return System.Threading.Tasks.Task.CompletedTask;
        }});
    }}

    internal sealed partial class RegisteredButton
    {{
        private enum Route {{ {', '.join(kinds)} }}

        private RegisteredButton(Route route, object owner)
        {{
            this.route = route;
            string caption = null;
            switch (route)
            {{
{chr(10).join(cases)}
                default: throw new ArgumentException("Wrong command owner or unknown route.");
            }}
            Text = caption ?? primary.label;
            AutoSize = route != Route.ChooseProjectLocation && route != Route.BuildCapturedVariant;
        }}

{chr(10).join(factories)}
    }}"""


def render(buttons, operations, inventory, sources):
    buttons, operations = index(buttons), index(operations)
    validate(buttons, operations, inventory)
    adapters(inventory["routes"], sources)
    placements(buttons, inventory["routes"], sources)
    bar = command_bar(buttons, inventory["bar"], sources["MainSwAddIn"], inventory["barOperations"])
    body = generate(inventory["routes"], operations["component.captureMountPoints"]["entryPoint"])
    return f"""// Generated by tools/generate-action-buttons.py
using System;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{{
{body}
}}

namespace BeamNG.Cad
{{
    public partial class MainSwAddIn
    {{
{bar}
    }}
}}
"""


def inputs():
    project = ROOT / "beamng.cad"
    ui = project / "UI"
    sources = {p.relative_to(ui).with_suffix("").as_posix(): p.read_text(encoding="utf-8-sig")
               for p in ui.rglob("*.cs")}
    sources["MainSwAddIn"] = (project / "MainSwAddIn.cs").read_text(encoding="utf-8-sig")
    return (load(ui / "button_help.json"), load(project / "FramePipeline/api_operations.json")["operations"],
            load(INVENTORY), sources)


if __name__ == "__main__":
    code = render(*inputs())
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    if not output.exists() or output.read_text(encoding="utf-8") != code:
        output.write_text(code, encoding="utf-8")
