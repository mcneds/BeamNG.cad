"""Independently join the UI and offline receipts to both saved project/profile pairs."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root):
    native = read(root / "open-native.json")
    offline = read(root / "open-offline.json")
    observations = {"ui": native["observations"], "api": offline["observations"]}
    expected = {
        "ui": {"explicitA": "A", "detachedB": "B", "resumeB": "B", "resumeA": "A", "standaloneA": "A"},
        "api": {"explicitA": "A", "explicitB": "B", "resumeA": "A", "resumeB": "B"},
    }
    fixtures = {}
    for label in ("A", "B"):
        project_path = root / (label + ".json")
        profile_path = root / (label + ".json.profile.json")
        project, profile = read(project_path), read(profile_path)
        document = (root / ("assembly-" + label + ".SLDASM")).resolve(strict=True)
        if Path(project["SourceDocument"]).resolve() != document:
            raise ValueError(f"{label} fixture associated with wrong assembly")
        fixtures[label] = dict(projectId=project["Identity"]["id"], projectSha256=digest(project_path),
                               profileSha256=digest(profile_path), documentSha256=digest(document),
                               document=document.name, profile=profile_path.name, project=project_path.name)
        for client, routes in expected.items():
            if observations[client].keys() != routes.keys():
                raise ValueError(f"Unexpected {client} routes")
            for route, selected in routes.items():
                if selected != label:
                    continue
                row = observations[client][route]
                wanted = dict(Version=1, Operation="project.openSaved",
                              Selection="assembly" if route.startswith("resume") else "explicit",
                              ProjectId=project["Identity"]["id"], VehicleNamespace=project["Identity"]["namespace"],
                              ProjectSha256=digest(project_path), ProfileSha256=digest(profile_path),
                              ProfileSource="saved", ProfileName=profile["Name"],
                              ProfileConfiguration=profile["Configuration"])
                if any(row[key] != value for key, value in wanted.items()):
                    raise ValueError(f"{client} {route} disagrees with saved identity or profile bytes")
                for key, path in (("SourceDocument", document), ("ProjectPath", project_path), ("ProfilePath", profile_path)):
                    if Path(row[key]).resolve(strict=True) != path:
                        raise ValueError(f"{client} {route} disagrees with {key}")
    if fixtures["A"]["projectId"] == fixtures["B"]["projectId"]:
        raise ValueError("Both projects have the same identity")
    # Keep portable receipt fields and the observed source binding for each route.
    public = {client: {route: dict(projectId=row["ProjectId"], projectSha256=row["ProjectSha256"],
                                   profileSha256=row["ProfileSha256"], document=Path(row["SourceDocument"]).name,
                                   selection=row["Selection"]) for route, row in records.items()}
              for client, records in observations.items()}
    host = re.search(r"SolidWorks process (\d+); STA; branch assembly (.+)",
                     (root / "capture-host.log").read_text(encoding="utf-8-sig"))
    if not host or int(host[1]) == offline["process"]:
        raise ValueError("Expected a native SolidWorks STA and a separate automation client")
    return dict(version=1, operation="project.openSaved", run=root.name, runtime=native["runtime"],
                nativePid=int(host[1]), clientPid=offline["process"], addInSha256=digest(Path(host[2].strip())),
                fixtures=fixtures, observations=public, uiGuards=native["checks"], apiGuards=offline["guards"],
                legacyAssociation=offline["legacyAssociation"], defaultProfile=offline["defaultProfile"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.run.resolve()), indent=2))
