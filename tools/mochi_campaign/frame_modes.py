"""Free-free welded frame convergence and condensed four-mount warp compliance."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.linalg import null_space
from scipy.sparse import lil_matrix
from scipy.sparse.linalg import eigsh, spsolve
from scipy.spatial import cKDTree
from run import checksum
from frame_harness.reference import analytical_checks, build_frame, element_matrix, transfer
from frame_harness.membrane import add_panels
from frame_harness.materials import load_snapshot


def skew(d):
    x,y,z=d
    return np.array([[0,-z,y],[z,0,-x],[-y,x,0]])


def panel_mass_blocks(positions,panels,masses):
    tree=cKDTree(positions);blocks=np.zeros((len(positions),6,6))
    for p in panels:
        triangles=np.array(p['xyz'])[np.asarray(p['faces'])]
        areas=.5*np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]),axis=1)
        weights=masses[p['body']]*areas/areas.sum()
        centers=triangles.mean(axis=1);indices=tree.query(centers)[1]
        d=centers-positions[indices]
        B=np.zeros((len(d),3,6));B[:,:,:3]=np.eye(3)
        B[:,0,4]=d[:,2];B[:,0,5]=-d[:,1];B[:,1,3]=-d[:,2]
        B[:,1,5]=d[:,0];B[:,2,3]=d[:,1];B[:,2,4]=-d[:,0]
        local=triangles-centers[:,None,:]
        cov=np.einsum('nji,njk->nik',local,local)/12
        block=B.transpose(0,2,1)@B
        block[:,3:,3:]+=np.trace(cov,axis1=1,axis2=2)[:,None,None]*np.eye(3)-cov
        np.add.at(blocks,indices,weights[:,None,None]*block)
    return blocks


def calculate(frame,panel_delta,materials,sheet_mass,attachments,div,masses,target):
    originals=frame['positions'];n=len(originals)
    count=n+len(frame['elements'])*(div-1)
    K=lil_matrix((6*count,6*count));K[:6*n,:6*n]=panel_delta
    M=lil_matrix(K.shape);cursor=n
    xyz=np.zeros((count,3));xyz[:n]=originals
    volumes={}
    for e in frame['elements']:
        volume=e['section']['area_m2']*np.linalg.norm(originals[e['b']]-originals[e['a']])
        volumes[e['member']]=volumes.get(e['member'],0.)+volume
    for e in frame['elements']:
        s=e['section'];mat=materials[e['member']]
        length=np.linalg.norm(originals[e['b']]-originals[e['a']])/div
        m=masses[e['member']]*s['area_m2']*length/volumes[e['member']]
        local=element_matrix(length,s['area_m2'],s['Iy_m4'],s['Iz_m4'],s['J_m4'],mat['young_pa'],mat['poisson'],mat['shear_pa'])
        t=e['transform'];world=t.T@local@t
        nodes=[e['a'],*range(cursor,cursor+div-1),e['b']]
        xyz[cursor:cursor+div-1]=np.linspace(originals[e['a']],originals[e['b']],div+1)[1:-1]
        cursor+=div-1
        spatial=np.eye(6)
        spatial[3:,3:]=t[:3,:3].T@np.diag([s['J_m4'],s['Iy_m4'],s['Iz_m4']])@t[:3,:3]/s['area_m2']
        distributed=m/6*np.kron([[2.,1.],[1.,2.]],spatial)
        for i,j in zip(nodes,nodes[1:]):
            dofs=np.r_[6*i:6*i+6,6*j:6*j+6]
            K[np.ix_(dofs,dofs)]+=world
            M[np.ix_(dofs,dofs)]+=distributed
    for i,block in enumerate(sheet_mass):
        if block[0,0]>0:M[6*i:6*i+6,6*i:6*i+6]+=block
    K=K.tocsc();M=M.tocsc()
    rigid=np.zeros((6*count,6))
    for i,pos in enumerate(xyz):
        rigid[6*i:6*i+6]=np.eye(6);rigid[6*i:6*i+3,3:]=-skew(pos)
    physical=rigid.T@(M@rigid);mass=physical[0,0]
    cg=np.array([physical[1,5],physical[2,3],physical[0,4]])/mass
    inertia=physical[3:,3:]-mass*((cg@cg)*np.eye(3)-np.outer(cg,cg))
    vals,vec=eigsh(K,k=24,M=M,sigma=-10000.,which='LM',v0=np.linspace(.1,1,K.shape[0]))
    order=np.argsort(vals);vals=vals[order];vec=vec[:,order]
    if max(abs(vals[:6]))>1. or vals[6]<1.:raise ValueError(f'Unexpected free-free eigenvalues {vals[:9]}')
    balance=null_space(np.vstack([np.ones(4),attachments[:,:2].T]))[:,0]
    balance*=np.sign(balance[0])/sum(abs(balance))
    shapes=np.vstack([transfer(p,originals)[2] for p in attachments])
    B=np.zeros((4,6*count));B[:,:6*n]=shapes
    force=B.T@balance
    # Fix the six rigid coordinates at one retained station. Self-equilibrating
    # warp forces make the measured relative displacement independent of gauge.
    u=spsolve(K[6:,6:],force[6:]);compliance=float(force[6:]@u)
    amplitudes=(force@vec[:,6:])**2/vals[6:]
    idx=int(np.argmax(amplitudes))
    return dict(divisions=div,mass_kg=float(mass),cg_m=cg.tolist(),cg_error_m=float(np.linalg.norm(cg-target[1])),
                inertia_relative_error=float(np.linalg.norm(inertia-target[2])/np.linalg.norm(target[2])),
                first_hz=(np.sqrt(vals[6:12])/(2*np.pi)).tolist(),
                static_m_per_N=compliance,modal_fraction=float(sum(amplitudes)/compliance),
                modal_compliances=amplitudes.tolist(),modal_rad_s=np.sqrt(vals[6:]).tolist(),
                warp_omega=float(np.sqrt(vals[idx+6])),load_weights=balance.tolist(),
                shapes=(B@vec[:,6:12]).T.tolist())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('audit','calibration','manifest','output'):p.add_argument(key,type=Path)
    a=p.parse_args();audit=json.loads(a.audit.read_bytes());matfile=a.calibration/'material-snapshot.json'
    sheetfile=a.calibration/'welded-panels.json'
    mat=load_snapshot(matfile);panels=json.loads(sheetfile.read_bytes())['panels']
    points=json.loads(a.manifest.read_bytes())['template_definition']['hardpoints']
    attachments=np.array([points[c]['shock_top'] for c in ('FL','FR','RL','RR')])
    frame=build_frame(audit['sections'],materials=mat);tube=frame['matrix'].copy()
    add_panels(frame,panels,mat);delta=frame['matrix']-tube
    from prepare import total
    project=json.loads(a.manifest.with_name('project.snapshot.json').read_bytes())
    part=next(r for r in project['Components'] if r['MvpRole']=='frame')
    geom=json.loads((Path(part['GeometryDirectory'])/'geometry.json').read_bytes())
    masses={r['Id']:r['MassKg'] for r in geom['Meshes']}
    moments={r['id']:r for r in json.loads(a.output.with_name('moments.json').read_bytes())}
    for p in panels:masses[p['body']]=moments[p['id']]['mass']
    if set(masses)!={b['name'] for b in audit['bodies']}:raise ValueError('Frame and welded sheets differ from the CAD assembly')
    bodies=[moments[part['Id']],*[moments[p['id']] for p in panels]]
    target=total([(b['mass'],np.array(b['center']),np.array(b['inertia'])) for b in bodies])
    sheet_mass=panel_mass_blocks(frame['positions'],panels,masses)
    cases=[calculate(frame,delta,mat,sheet_mass,attachments,n,masses,target) for n in (1,2,4)]
    last=cases[-1]
    a.output.write_text(json.dumps(dict(cases=cases,warp=[last['static_m_per_N'],last['warp_omega']],
        analytical=analytical_checks(),sha256={p.name:checksum(p) for p in (a.audit,matfile,sheetfile,a.manifest)}),indent=2))
    print([(r['divisions'],r['first_hz'][0],r['static_m_per_N']) for r in cases])


if __name__=='__main__':
    main()
