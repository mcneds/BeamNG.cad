"""Small, independent render fixture on an unchanged sealed vehicle package.

Does not open SolidWorks, change the user's project or regenerate physics.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'beamng.cad/FramePipeline'))
import vehicle_revisions as r
from prepare_frame import write_stl


def tube(path,radius,sides=12):
    path=np.asarray(path);rings=[]
    for i,p in enumerate(path):
        tangent=path[min(i+1,len(path)-1)]-path[max(i-1,0)];tangent/=np.linalg.norm(tangent)
        seed=np.eye(3)[np.argmin(abs(tangent))];u=np.cross(tangent,seed);u/=np.linalg.norm(u);v=np.cross(tangent,u)
        rings.append([p+radius*(np.cos(t)*u+np.sin(t)*v) for t in np.linspace(0,2*np.pi,sides,endpoint=False)])
    triangles=[]
    for i in range(len(rings)-1):
        for j in range(sides):
            a,b,c,d=rings[i][j],rings[i][(j+1)%sides],rings[i+1][j],rings[i+1][(j+1)%sides]
            triangles.extend([[a,c,b],[b,c,d]])
    return np.array(triangles)


def fitted_pieces(comp, mode, start, end, law):
    direction=end-start
    length=np.linalg.norm(direction)
    axis=direction/length
    wire=min(.007,length*.02)
    main=dict(mean_diameter_m=.075,wire_diameter_m=wire,turns=4,winding='right',
              appearance=dict(BaseColor=[1,.8,.05,1],Roughness=.35,Metallic=.4))
    fit=dict(mode=mode,housing_seat=(start+.13*direction).tolist(),shaft_seat=(start+.86*direction).tolist(),
             housing_seat_normal=axis.tolist(),shaft_seat_normal=(-axis).tolist(),main=main)
    comp['AppearanceCoilover']['Procedure']=dict(Enabled=True)
    if mode=='single':
        comp.pop('CoiloverSpring',None)
        return fit,[]
    crossover=law['crossover_compression_m']
    shift=min(.006,crossover/2)
    first=.45*length;last=.49*length
    fit.update(axis_point=start.tolist(),axis_direction=axis.tolist(),tender_side='housing',
               separator_housing_seat=(start+first*axis).tolist(),separator_shaft_seat=(start+last*axis).tolist(),
               housing_datum=(start+(first-crossover+shift)*axis).tolist(),separator_datum=(start+first*axis).tolist(),
               tender=main|dict(turns=3,winding='left',appearance=dict(BaseColor=[.15,.55,.9,1],Roughness=.35,Metallic=.4)))
    comp['CoiloverSpring']=dict(Mode='dual_rate',CrossoverCompressionM=crossover,
                              MainRateNPerM=law['main_rate_n_m'],TenderRateNPerM=law['tender_rate_n_m'])
    disc=tube([start+first*axis,start+last*axis],.045)
    return fit,[('separator',disc,[.2,.2,.22,1])]


def build(baseline,destination,procedural=False):
    destination=Path(destination)
    _,manifest,_,before=r.load_baseline(baseline)
    project=json.loads((Path(baseline).parent/'project.snapshot.json').read_text(encoding='utf-8-sig'))
    project['LastBuildReceipt']=str(Path(baseline).resolve());owners=[]
    laws={corner:wheel.get('coilover_spring') for corner,wheel in manifest.get('wheels',{}).items()}
    modes={}
    if procedural:
        dual=next((corner for corner,law in laws.items() if law),None)
        single=next((corner for corner,law in laws.items() if not law),None)
        if dual is None or single is None:
            raise ValueError('Choose a baseline with both a packaged two-stage corner and a single-stage corner')
        modes={dual:'dual',single:'single'}
    destination.mkdir(parents=True,exist_ok=False)
    for comp in project['Components']:
        # Use only the sealed package and the synthetic geometry created here.
        comp.pop('GeometryDirectory',None)
        comp.pop('AppearanceDirectory',None)
        role=comp.get('MvpRole','')
        if not role.endswith('_spring_damper'):continue
        owner=comp['Id'];owners.append(owner);corner=role[:2].upper()
        points=manifest['template_definition']['hardpoints'][corner]
        a=np.array(points['shock_top']);b=np.array(points['shock_bottom']);direction=b-a;length=np.linalg.norm(direction);axis=direction/length
        seed=np.eye(3)[np.argmin(abs(axis))];u=np.cross(axis,seed);u/=np.linalg.norm(u);v=np.cross(axis,u)
        inverted=modes.get(corner)=='dual' or (corner=='FR' and corner not in modes)
        housing='bottom' if inverted else 'top'
        start,end=(b,a) if inverted else (a,b)
        housing_mesh=tube([start,start+(end-start)*.60],.023)
        shaft_mesh=tube([end,end+(start-end)*.58],.010)
        comp['AppearanceCoilover']=dict(HousingMount=housing,Pieces=[]);fit=None
        comp.pop('AppearanceTransform',None)
        pieces=[('housing',housing_mesh,[.9,.12,.07,1]),('shaft',shaft_mesh,[.75,.8,.85,1])]
        if corner in modes:
            fit,extra=fitted_pieces(comp,modes[corner],start,end,laws[corner])
            pieces.extend(extra)
        else:
            phase=np.linspace(0,16*np.pi,257);fractions=np.linspace(.13,.86,len(phase))
            spring_path=a+fractions[:,None]*direction+.037*(np.cos(phase)[:,None]*u+np.sin(phase)[:,None]*v)
            pieces.append(('spring',tube(spring_path,.0035,8),[1,.8,.05,1]))
        grouped={}
        for kind,mesh,color in pieces:
            visual_kind='body' if fit is not None and kind in ('housing','shaft') else kind
            folder=destination/'cad'/owner/visual_kind;folder.mkdir(parents=True,exist_ok=True)
            body=owner+'_'+kind
            filename=kind+'.stl'
            write_stl(folder/filename,mesh[:,:,[0,2,1]]*[1,1,-1])
            grouped.setdefault(visual_kind,[]).append(dict(Id=body,File=filename,AppearanceGroups=[
                dict(StartTriangle=0,TriangleCount=len(mesh),Appearance=dict(BaseColor=color,Roughness=.35,Metallic=.4))]))
        for kind,records in grouped.items():
            folder=destination/'cad'/owner/kind
            (folder/'geometry.json').write_text(json.dumps(dict(Meshes=records)))
            comp['AppearanceCoilover']['Pieces'].append(dict(Kind=kind,BodyIds=[item['Id'] for item in records],GeometryDirectory=str(folder.resolve())))
        if fit is not None:
            fit_directory=destination/'cad'/owner/'fit';fit_directory.mkdir()
            (fit_directory/'spring-fit.json').write_text(json.dumps(fit))
            comp['AppearanceCoilover']['FitGeometryDirectory']=str(fit_directory.resolve())
    if len(owners)!=4:raise ValueError('Expected four coilover groups in the vehicle fixture')
    r.replace_appearance(project,owners,destination/'package')
    _,result,_,after=r.load_baseline(destination/'package/static_frame_build.json')
    if before!=after:raise ValueError('Coilover appearance changed the physical graph')
    (destination/'verification.json').write_text(json.dumps(dict(status='offline_passed',physics_identical=True,physics_sha256=before['sha256'],coilover_render=result['coilover_render']),indent=2))
    return destination/'package/manifest.json'


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--baseline',required=True)
    p.add_argument('--output',required=True)
    p.add_argument('--procedural',action='store_true',help='Fit a single and a two-stage spring on their packaged corners')
    p.add_argument('--live',action='store_true')
    a=p.parse_args()
    manifest=build(a.baseline,a.output,a.procedural);print(manifest,flush=True)
    if a.live:
        from frame_harness.vehicle import run_vehicle
        from frame_harness.models import HarnessProject
        result=run_vehicle(manifest,'articulation',project=HarnessProject(userpath=(Path(a.output)/'beamng-profile').resolve()))
        print(json.dumps(result,indent=2),flush=True)
        if result['status']!='passed':sys.exit(1)
