"""Independent equilibrium, linkage interpolation and flexible-frame checks."""
import argparse
import json
from pathlib import Path
import numpy as np
from run import HERE
from frame_harness.vehicle_motion import Predictor


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('manifest','plant','frame','output'):p.add_argument(name,type=Path)
    a=p.parse_args();cad=json.loads(a.manifest.read_bytes());solver=Predictor(cad)
    plant=np.load(a.plant);hs=plant['hs'];rs=plant['rs'];g=plant['grid'];maxima=np.zeros(5)
    for i,c in enumerate(('FL','FR','RL','RR')):
        for j in range(0,len(hs)-1,2):
            for k in (range(0,len(rs)-1,2) if i<2 else [3]):
                h=(hs[j]+hs[j+1])/2;r=(rs[k]+rs[k+1])/2 if i<2 else 0.
                pose=solver.solve(c,h,r)
                ax=pose['hub_axis']-pose['hub'];ax*=np.sign(ax[0])
                direct=np.r_[pose['hub'][:2],np.arctan2(ax[1],ax[0]),np.arctan2(ax[2],np.linalg.norm(ax[:2])),
                             np.linalg.norm(pose['shock_bottom']-pose['shock_top'])]
                fitted=g[i,j:j+2,k:k+2].mean(axis=(0,1))
                maxima=np.maximum(maxima,abs(fitted-direct))
    convergence=json.loads(a.frame.read_bytes())['cases'];old,new=convergence[-2:]
    f1=np.array(old['first_hz']);f2=np.array(new['first_hz'])
    A=np.array(old['shapes']);B=np.array(new['shapes'])
    mac=(A@B.T)**2/np.outer(np.sum(A*A,axis=1),np.sum(B*B,axis=1))
    circles={}
    # At walking speed a rigid body with unit forward speed has wheel velocities
    # (1-r*y, v+r*x). Solve the four no-side-slip constraints in least squares.
    datum=plant['matched'][1:4]
    for steer in (-.9,.9):
        lhs=[];rhs=[]
        for i,c in enumerate(('FL','FR','RL','RR')):
            pose=solver.solve(c,0.,-steer*.022 if i<2 else 0.)
            axis=pose['hub_axis']-pose['hub'];axis*=np.sign(axis[0])
            angle=np.arctan2(axis[1],axis[0]);x=datum[1]-pose['hub'][1];y=pose['hub'][0]-datum[0]
            lhs.append([np.cos(angle),x*np.cos(angle)+y*np.sin(angle)]);rhs.append(np.sin(angle))
        v,r=np.linalg.lstsq(lhs,rhs,rcond=None)[0]
        circles[str(steer)]=dict(datum_radius_m=np.hypot(1,v)/abs(r),curvature_per_m=r/np.hypot(1,v),
                                  wheel_scrub_m_s_at_1_m_s=(np.array(lhs)@[v,r]-rhs).tolist())
    if circles['-0.9']['curvature_per_m']<=0 or circles['0.9']['curvature_per_m']>=0:
        raise ValueError('CAD steer sign failed')
    (a.output).write_text(json.dumps(dict(max_midpoint_errors=dict(hub_xy_mm=(1000*maxima[:2]).tolist(),
        toe_deg=np.degrees(maxima[2]),camber_deg=np.degrees(maxima[3]),shock_length_mm=1000*maxima[4]),
        geometric_circle=circles,frame_refinement=dict(frequency_relative_change=(f2/f1-1).tolist(),four_mount_modal_assurance=mac.tolist(),
        warp_compliance_relative_change=new['static_m_per_N']/old['static_m_per_N']-1),
        scope='MAC uses four measured shock mount vertical coordinates. Other mode shape components are unobserved.'),indent=2))


if __name__=='__main__':
    main()
