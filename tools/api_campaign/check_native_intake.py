"""Compare exact native/UI captures after resolving portable bindings and native solver roundoff."""
import argparse
import json
import math
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"beamng.cad/FramePipeline"))
from capture_manifest import verify


def check(left,right):
    roots=(left,right)
    pins=[verify(root/"capture.json")["snapshot"] for root in roots]
    manifests=[json.loads((root/"capture.json").read_bytes()) for root in roots]
    a,b=manifests
    files=lambda m:{row["path"]:(row["id"],row["kind"]) for row in m["files"]}
    if files(a)!=files(b) or (a["projectId"],a["configuration"])!=(b["projectId"],b["configuration"]):
        raise ValueError("Artifact inventory or CAD context differs")
    bindings=[m["vehicleBindings"]["geometry"] for m in manifests]
    if set(bindings[0].values())!=set(bindings[1].values()) or a["vehicleBindings"]["external"]!=b["vehicleBindings"]["external"]:
        raise ValueError("Capture bindings differ")
    project=json.loads((left/"project.json").read_bytes())
    pieces={bindings[0][piece["GeometryDirectory"]]+"/geometry.json" for c in project["Components"]
            for piece in (c.get("AppearanceCoilover") or {}).get("Pieces",[]) if piece.get("GeometryDirectory")}
    def equal(x,y,where,path):
        if x==y:return
        if where==("Assignment","Id") and path in pieces and all(re.fullmatch("[a-f0-9]{32}",v) for v in (x,y)):
            return
        if path=="project.json" and isinstance(x,str) and x in bindings[0] and bindings[0][x]==bindings[1].get(y):
            return
        if type(x) in (float,int) and type(y) in (float,int) and math.isclose(x,y,rel_tol=1e-10,abs_tol=1e-12):
            return
        if isinstance(x,dict) and isinstance(y,dict) and x.keys()==y.keys():
            for key in x:equal(x[key],y[key],where+(key,),path)
        elif isinstance(x,list) and isinstance(y,list) and len(x)==len(y):
            for i,(l,r) in enumerate(zip(x,y)):equal(l,r,where+(str(i),),path)
        else:raise ValueError("Different capture value at "+path+" / "+"/".join(where))
    hashes=[{r["path"]:r["sha256"] for r in m["files"]} for m in manifests]
    count=0
    for name in hashes[0]:
        if hashes[0][name]==hashes[1][name]:continue
        if not name.endswith(".json"):raise ValueError("Different asset bytes in "+name)
        equal(*(json.loads((root/name).read_bytes()) for root in roots),(),name)
        count+=1
    return dict(pins=pins,artifacts=len(hashes[0]),byteIdentical=len(hashes[0])-count,
                equivalentJson=count,project=a["projectId"],configuration=a["configuration"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("automation",type=Path)
    parser.add_argument("ui",type=Path)
    args=parser.parse_args()
    print(json.dumps(check(args.automation,args.ui)))
