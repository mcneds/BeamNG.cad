"""Generate the migrated WinForms factories from the shipped handbook and API catalogs."""
import json
from pathlib import Path
import re
import sys


def render(buttons, operations, surface, layout):
    if not isinstance(buttons, list) or not all(isinstance(row, dict) for row in buttons):
        raise ValueError("Expected the button catalog to be an array of action entries")
    ids = [row["id"] for row in buttons]
    if len(set(ids)) != len(ids):
        raise ValueError("Handbook button IDs must be unique")
    entry_points = {op["id"]: op for op in operations}
    factories = []
    handlers = set()
    if re.search(r"\b(?:new\s+(?:[\w.]+\.)?(?:Button|RegisteredButton)\b|Button\s*\()", surface):
        raise ValueError("Create buttons in the registered action surface through their catalog factory")
    for row in buttons:
        if "handler" not in row:
            continue
        handler = row["handler"]
        button_id = row["id"]
        if not re.fullmatch(r"[A-Za-z_]\w*", handler, re.ASCII) or handler in handlers:
            raise ValueError(f"{button_id}: expected a unique C# handler name")
        handlers.add(handler)
        if (row.get("coverage") != "public" or not row.get("label", "").strip()
                or not row.get("description", "").strip() or len(row.get("operations", [])) != 1):
            raise ValueError(f"{button_id}: supply a public operation, caption and hover description")
        operation = entry_points.get(row["operations"][0], {})
        owner = operation.get("entryPoint", "")
        if operation.get("host") != "solidworks" or not re.fullmatch(r"BeamNG\.Cad(?:\.[A-Za-z_]\w*)+", owner):
            raise ValueError(f"{button_id}: select a registered native entry point")
        factory = f"RegisteredButton.{handler}"
        if not re.search(rf"\b{re.escape(factory)}\s*\(", layout):
            raise ValueError(f"{button_id}: place its registered {factory} in the workspace")
        factories.append(f"""            internal static RegisteredButton {handler}(ComponentWorkflow view)
            {{
                if (view == null) throw new System.ArgumentNullException(nameof(view));
                return new RegisteredButton({json.dumps(button_id)}, () => view.Run(() =>
                {{
                    view.{handler}(global::{owner});
                    return System.Threading.Tasks.Task.CompletedTask;
                }}));
            }}""")
    return """namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        internal sealed partial class RegisteredButton
        {
""" + "\n".join(factories) + """
        }
    }
}
"""


if __name__ == "__main__":
    project = Path(__file__).resolve().parents[1] / "beamng.cad"
    ui = project / "UI"
    code = render(json.loads((ui / "button_help.json").read_bytes()),
                  json.loads((project / "FramePipeline/api_operations.json").read_bytes())["operations"],
                  (ui / "ComponentWorkflow.RegisteredActions.cs").read_text(encoding="utf-8-sig"),
                  (ui / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig"))
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    if not output.exists() or output.read_text(encoding="utf-8") != code:
        output.write_text(code, encoding="utf-8")
