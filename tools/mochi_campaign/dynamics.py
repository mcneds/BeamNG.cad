"""Reduced body, CAD linkages, four wheel-hop and spin coordinates on a rigid road.

All coordinates use forward, left, up. Positive pitch raises the nose. The tire
parameters are hypotheses unless supplied from an independently dated tire test.
"""
import math
import numpy as np
from numba import njit

CHANNELS=['t','forward_m','lateral_m','speed_m_s','yaw_rad','yaw_rate_deg_s','roll_deg','pitch_deg',
          'heave_m','throttle','brake','steer','rpm','ratio']
for field in ('wheel_travel_mm','normal_load_N','omega_rad_s','slip_ratio','slip_angle_rad','steer_rad'):
    CHANNELS.extend(f'{c}_{field}' for c in ('FL','FR','RL','RR'))


@njit
def clip(x,lo,hi):
    return min(hi,max(x,lo))


@njit
def geometry(table,i,height,rack):
    # Height and rack are in metres. Table spacing comes from prepare.py.
    h=clip((height+.12)/.01,0.,24.)
    r=clip((rack+.022)/.0055,0.,8.)
    j=min(23,int(h)); k=min(7,int(r))
    u=h-j;v=r-k
    a=(1-v)*table[i,j,k]+v*table[i,j,k+1]
    b=(1-v)*table[i,j+1,k]+v*table[i,j+1,k+1]
    return a+(b-a)*u,(a[4]-b[4])/.01


@njit
def tire_force(k,a,normal,params):
    # Isotropic combined-slip saturation, separately parameterized small-slip slopes.
    mu,kx,ky=params[:3]
    sx=k*kx/mu;sy=-a*ky/mu
    magnitude=math.hypot(sx,sy)
    if magnitude<1e-9:return 0.,0.
    shape=1.45
    force=normal*mu*math.sin(min(math.pi/2,shape*math.atan(magnitude/shape)))/magnitude
    return force*sx,force*sy


@njit
def table_forces(table,axle,speed,n,k,angle):
    # Pure axes use measured magnitudes. The assumed combined-slip weighting
    # is checked separately on unused mixed conditions and at the unused speed.
    speed_weight=clip((speed-3)/3,0.,1.)
    load_weight=clip((n-650)/350,0.,1.)
    fx=0.;fy=0.
    for s in range(2):
        for l in range(2):
            weight=(speed_weight if s else 1-speed_weight)*(load_weight if l else 1-load_weight)
            b=table[axle,s,l]
            fx+=weight*np.interp(abs(k),b[0],b[1])
            fy+=weight*np.interp(abs(angle),b[2],b[3])
    fx=math.copysign(n*fx,k)/math.sqrt(1+(13.*angle)**2)
    fy=-math.copysign(n*fy,angle)/math.sqrt(1+(22.*k)**2)
    return fx,fy


@njit
def road_position(x,y,road):
    if road==0 or x<=4 or x>=10:return 0.
    center=0. if road==3 else (.95 if road==1 else -.95)
    if abs(y-center)>(3. if road==3 else .7):return 0.
    # The actual collision surface is a mesh with 24 longitudinal segments per crest.
    u=(x-4)*8; k=int(u); d=u-k
    return .06*(1-(1-d)*math.cos(k*math.pi/12)-d*math.cos((k+1)*math.pi/12))


@njit
def simulate(properties,corners,grid,engine,tire,events,target,maintain,road,duration,dt,matched,flex,surface,datum,
             measured_time=None, measured_speed=None, measured_rack=None, measured_steer=None,
             entry_band=.25, entry_hold=.35, measured_normal_load=None, lateral_relaxation_scale=None):
    mass=properties[0];cg=properties[1:4];inertia=properties[4:].reshape(3,3)
    kin=corners[:,13].copy() if matched else corners[:,12].copy()
    grav=corners[:,13].copy() if matched else corners[:,11].copy()
    spin=corners[:,15].copy() if matched else corners[:,14].copy()
    x=cg[1]-corners[:,1]; y=corners[:,0]-cg[0]
    sprung=mass-sum(grav)
    xs=-np.dot(grav,x)/sprung;ys=-np.dot(grav,y)/sprung
    # Body reference at sprung CG, total planar CG for yaw. Subtract point-mass
    # moments for the four independent wheel-hop coordinates.
    lx=x-xs;ly=y-ys
    ir=inertia[1,1]-np.dot(grav,y*y)-sprung*ys*ys
    ip=inertia[0,0]-np.dot(grav,x*x)-sprung*xs*xs
    iz=inertia[2,2]
    radius=.28
    cg_height=radius+cg[2]-np.mean(corners[:,2])
    body_height=(mass*cg_height-sum(grav)*radius)/sprung
    posx=.893695004-cg[1];posy=cg[0]+.258109814
    yaw=0.;u=0.;v=0.;r=0.;pitch=0.;roll=0.;z=0.;pd=0.;rd=0.;zd=0.
    zw=np.full(4,radius);vw=np.zeros(4);omega=np.zeros(4);kappa=np.zeros(4);alpha=np.zeros(4)
    normal=np.zeros(4);travel=np.zeros(4);angles=np.zeros(4);old_ground=np.zeros(4)
    rack=0.;integral=0.;stable=0.;epoch=-1.;startx=0.;starty=0.;startyaw=0.
    motor=1800./9.5492966;ratio=3.9;target_av=2300./9.5492966;rear_twist=0.;center_twist=0.
    count=0;period=max(1,int(round(.04/dt)));startz=0.
    datum_x=cg[1]-datum[1];datum_y=datum[0]-cg[0]
    output=np.zeros((int(duration/.04)+3,38));highest_travel=0.
    crossings=np.zeros((4,3),dtype=np.int64)
    warp=0.;warp_v=0.;warp_shape=flex[2:6]
    comp=flex[6::2];freq=flex[7::2];modes=np.zeros(len(comp));mode_rates=np.zeros(len(comp))
    damp=.03*freq;wd=freq*math.sqrt(1-.03**2);decay=np.exp(-dt*damp)
    co=np.cos(wd*dt);si=np.sin(wd*dt)/wd
    for step in range(int((duration+90)/dt)):
        t=step*dt
        gas=0.;brake=1.;steer=0.
        if t>=2:
            if epoch<0 and (target==0 or stable>=entry_hold):
                epoch=t;startyaw=yaw
                startx=posx+datum_x*math.cos(yaw)-datum_y*math.sin(yaw)
                starty=posy+datum_x*math.sin(yaw)+datum_y*math.cos(yaw)
                startz=z+(datum_x-xs)*pitch+(datum_y-ys)*roll
            if epoch<0 or maintain:
                e=target-u
                ni=clip(integral+dt*.25*e,-1.,1.)
                cmd=.6*e+ni
                if abs(cmd)<=1 or cmd*e<0:integral=ni
                cmd=clip(.6*e+integral,-1.,1.)
                gas=max(cmd,0.);brake=max(-cmd,0.)*.5
                if abs(e)<entry_band:stable+=dt
                else:stable=0.
            if epoch>=0:
                for row in events:
                    if t-epoch+1e-9>=row[0]:
                        steer=row[1]
                        if not maintain:gas=row[2];brake=row[3]
        rack+=clip(-steer*.022-rack,-.035*dt,.035*dt)
        if measured_time is not None and epoch>=0:
            if measured_speed is not None:
                u=np.interp(t-epoch,measured_time,measured_speed)+r*datum_y
            if measured_rack is not None:
                rack=np.interp(t-epoch,measured_time,measured_rack)
        # Open front differential, stiff rear spool and compliant center coupling.
        # Shaft torque is expressed at the road wheels.
        wf=(omega[0]+omega[1])/2;wr=(omega[2]+omega[3])/2
        front_final=2.944444444*.666666667*3.8;rear_final=2.944444444*2.578947368
        driven=.5*(front_final*wf+rear_final*wr)
        rpm=motor*9.5492966
        # Authored CVT aggression uses engine speed feedback, with a 60 Hz
        # gain convention and a filtered target. Direct division by shaft
        # speed bypasses the variator controller and its change in stored energy.
        target_av+=dt*((2300+1300*gas)/9.5492966-target_av)
        desired=clip(ratio+.2*(target_av-motor)/60,.9,3.9)
        if abs(driven)<=10:ratio=3.9
        else:ratio+=dt*(3. if desired<ratio else 1.)*(desired-ratio)
        clutch_capacity=79.577*clip((rpm-1600)/700,0.,1.)
        clutch=clip(1.5*(motor-driven*ratio),-clutch_capacity,clutch_capacity)
        demand=max(gas,clip(.012*(1800-rpm),0.,1.))
        torque=demand*np.interp(rpm,engine[:,0],engine[:,1])*clip((3800-rpm)/75,0.,1.)
        motor=max(0.,motor+dt*(torque-1.5-.005*motor-clutch)/.15)
        rear_twist+=dt*(omega[2]-omega[3]);center_twist+=dt*(front_final*wf-rear_final*wr)
        rearlock=clip(60073.*rear_twist+32*(omega[2]-omega[3]),-981.,981.)
        transfer=clip(11.43*center_twist+1.1*(front_final*wf-rear_final*wr),-981.,981.)
        front_t=(.5*clutch*ratio-transfer)*front_final
        rear_t=(.5*clutch*ratio+transfer)*rear_final
        drive=np.array([front_t/2,front_t/2,rear_t/2-rearlock,rear_t/2+rearlock])
        fx_total=0.;fy_total=0.;moment=0.;fr=0.;fp=0.;vertical=-sprung*9.81;warp_load=0.
        for i in range(4):
            w=tire[i//2]
            travel[i]=zw[i]-radius-z-roll*ly[i]-pitch*lx[i]-warp_shape[i]*warp
            travel_v=vw[i]-zd-rd*ly[i]-pd*lx[i]-warp_shape[i]*warp_v
            pose,mr=geometry(grid,i,travel[i],rack)
            # Displacements from original CAD wheel path relative to the rest pose.
            orig=grid[i,12,4]
            xi=x[i]-(pose[1]-orig[1]); yi=y[i]+pose[0]-orig[0]
            ang=pose[2]
            if measured_time is not None and measured_steer is not None and epoch>=0:
                ang=np.interp(t-epoch,measured_time,measured_steer[:,i])
            angles[i]=ang
            gx=posx+math.cos(yaw)*xi-math.sin(yaw)*yi
            gy=posy+math.sin(yaw)*xi+math.cos(yaw)*yi
            ground=road_position(gx,gy,road)
            if road and epoch>=0:
                if 4<=gx<=10:
                    center=0. if road==3 else (.95 if road==1 else -.95)
                    on=abs(gy-center)<=(3. if road==3 else .7)
                    crossings[i,0]+=1;crossings[i,1]+=int(on)
                if gx>10:crossings[i,2]=1
            ground_v=(ground-old_ground[i])/dt;old_ground[i]=ground
            penetration=w[8]+ground-zw[i]
            n=max(0.,w[3]*penetration+w[4]*(ground_v-vw[i])) if penetration>=0 else 0.
            normal[i]=n
            compression=corners[i,7]-pose[4]
            spring=corners[i,6]+corners[i,4]*compression+corners[i,5]*mr*travel_v
            if compression>corners[i,8]:spring+=150000*(compression-corners[i,8])+250*mr*travel_v
            if -compression>corners[i,9]:spring+=150000*(compression+corners[i,9])+250*mr*travel_v
            f=spring*mr
            vertical+=f;fr+=ly[i]*f;fp+=lx[i]*f;warp_load+=warp_shape[i]*f
            vw[i]+=dt*(n-f-grav[i]*9.81)/kin[i];zw[i]+=dt*vw[i]
            vx=u-r*yi;vy=v+r*xi
            cs=math.cos(ang);sn=math.sin(ang)
            vxw=cs*vx+sn*vy;vyw=-sn*vx+cs*vy
            re=w[7]
            if surface.size>1:
                speed_mix=clip((abs(vxw)-3)/3,0.,1.);load_mix=clip((n-650)/350,0.,1.)
                radii=surface[i//2,:,:,4,0]
                re=(1-speed_mix)*((1-load_mix)*radii[0,0]+load_mix*radii[0,1])+speed_mix*((1-load_mix)*radii[1,0]+load_mix*radii[1,1])
            if n>0:
                kappa[i]+=dt*(re*omega[i]-vxw-abs(vxw)*kappa[i])/w[5]
                lateral_length=w[5]
                if lateral_relaxation_scale is not None:
                    lateral_length*=lateral_relaxation_scale[i//2]
                alpha[i]+=dt*(vyw-abs(vxw)*alpha[i])/lateral_length
            else:
                kappa[i]=0.;alpha[i]=0.
            # Load replay constrains only the force-law input. The vertical
            # response still follows the independently integrated suspension.
            tire_load=n
            if measured_time is not None and measured_normal_load is not None and epoch>=0:
                tire_load=max(0.,np.interp(t-epoch,measured_time,measured_normal_load[:,i]))
            fx,fy=tire_force(kappa[i],math.atan(alpha[i]),tire_load,w)
            if surface.size>1:
                fx,fy=table_forces(surface,i//2,abs(vxw),tire_load,kappa[i],math.atan(alpha[i]))
            demand_tau=drive[i]-fx*re-w[6]*n*re*math.tanh(omega[i]/.2)
            brake_tau=clip(demand_tau+omega[i]*spin[i]/dt,-brake*corners[i,10],brake*corners[i,10])
            omega[i]+=dt*(demand_tau-brake_tau)/spin[i]
            bx=cs*fx-sn*fy;by=sn*fx+cs*fy
            fx_total+=bx;fy_total+=by;moment+=xi*by-yi*bx
        if len(comp):
            # Exact damped modal step under piecewise-constant generalized load.
            warp=0.;warp_v=0.
            for j in range(len(comp)):
                equilibrium=comp[j]*warp_load;d=modes[j]-equilibrium;velocity=mode_rates[j]
                modes[j]=equilibrium+decay[j]*((co[j]+damp[j]*si[j])*d+si[j]*velocity)
                mode_rates[j]=decay[j]*(-freq[j]**2*si[j]*d+(co[j]-damp[j]*si[j])*velocity)
                warp+=modes[j];warp_v+=mode_rates[j]
        # Rigid-road longitudinal and lateral force balance and suspension moments.
        # Unsprung direct load transfer at hub height is omitted in this reduction.
        du=fx_total/mass+r*v;dv=fy_total/mass-r*u
        u+=dt*du;v+=dt*dv;r+=dt*moment/iz;yaw+=dt*r
        posx+=dt*(u*math.cos(yaw)-v*math.sin(yaw));posy+=dt*(u*math.sin(yaw)+v*math.cos(yaw))
        zd+=dt*vertical/sprung;z+=dt*zd
        rd+=dt*(fr+fy_total*body_height)/ir;roll+=dt*rd
        pd+=dt*(fp+fx_total*body_height)/ip;pitch+=dt*pd
        if epoch>=0:
            highest_travel=max(highest_travel,np.max(np.abs(travel)))
            if int(round((t-epoch)/dt))%period==0:
                row=output[count];row[0]=t-epoch
                dx=posx+datum_x*math.cos(yaw)-datum_y*math.sin(yaw)-startx
                dy=posy+datum_x*math.sin(yaw)+datum_y*math.cos(yaw)-starty
                row[1]=dx*math.cos(startyaw)+dy*math.sin(startyaw);row[2]=-dx*math.sin(startyaw)+dy*math.cos(startyaw)
                row[3]=u-r*datum_y;row[4]=yaw-startyaw;row[5]=math.degrees(r);row[6]=math.degrees(roll);row[7]=math.degrees(pitch)
                row[8]=z+(datum_x-xs)*pitch+(datum_y-ys)*roll-startz;row[9:14]=np.array([gas,brake,steer,rpm,ratio])
                row[14:18]=1000*travel;row[18:22]=normal;row[22:26]=omega;row[26:30]=kappa;row[30:34]=np.arctan(alpha);row[34:38]=angles
                count+=1
            if t-epoch>=duration-1e-9:break
    return output[:count],highest_travel,crossings
