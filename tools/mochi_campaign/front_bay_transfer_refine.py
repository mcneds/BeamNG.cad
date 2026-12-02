"""Refine free-frame CAD transfer while retaining all original-fixture passes."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import eigh, null_space, orth, qr
from scipy.sparse.linalg import splu

from distributed_rail_fit import (
    archive_part, damping_control, fixtures, largest, project_box_halfspaces, read_cad_scores,
    response, spring_columns, step_matrix,
)
from fit_cross_section_vehicle import axial_rates, grouped_pairs, write_axial_rate
from frame_harness.build import node_table
from frame_harness.member_stiffness import rigid_map
from frame_port_compare import cad_frame, relative
from front_bay_cad_spectrum import cad_spectrum
from front_bay_corridor import source_spans
from front_bay_modal_routes import reconstruct
from front_bay_paths import closest_span
from front_bay_port_compliance import attachment_work
from rail_cross_sections import matrix
from rail_span_screen import DT, PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION, STEP_LIMIT, score
from rail_step_bound import frame_budget
from run import checksum


def elastic_forces(group, xyz, names):
    indices=np.array([names.index(n) for n in group])
    p=np.array([xyz[n] for n in group])
    local=null_space(rigid_map(p-p.mean(axis=0)).T)
    rows=(3*indices[:,None]+np.arange(3)).ravel()
    forces=np.zeros((3*len(names),local.shape[1]))
    forces[rows]=local
    return forces


def section_loads(group_nodes, xyz, names):
    # Distribute generalized resultants over actual section points without
    # exciting force pairs between nearly coincident points of one section.
    slots=[]
    for nodes in group_nodes:
        p=np.array([xyz[n] for n in nodes])
        basis=orth(rigid_map(p-p.mean(axis=0)))
        F=np.zeros((3*len(names),basis.shape[1]))
        index=np.array([names.index(n) for n in nodes])
        F[(3*index[:,None]+np.arange(3)).ravel()]=basis
        slots.append(F)
    R=rigid_map(np.array([xyz[n] for n in names]))
    combined=np.column_stack(slots)
    return combined@null_space(R.T@combined)


def elastic_coordinates(nodes,names):
    xyz=np.array([nodes[n] for n in names])
    rigid=rigid_map(xyz-xyz.mean(axis=0))
    _,_,pivot=qr(rigid.T,pivoting=True,mode='economic')
    free=np.setdiff1d(np.arange(len(rigid)),pivot[:6])
    return rigid,free


def select_transfer_loads(K, nodes, names, dual, compliance, groups, smooth=None, cross=False,
                          modes_per_group=5):
    rigid,free=elastic_coordinates(nodes,names)
    inverse=splu(K[free][:,free].tocsc())
    loads=[]
    labels=[]
    observed={}
    templates={tag:elastic_forces(group,nodes,names) for tag,group in groups.items()}
    if smooth:
        templates.update({tag:section_loads(sections,nodes,names) for tag,sections in smooth.items()})
    for tag,F in templates.items():
        if np.max(abs(rigid.T@F))>1.e-9:
            raise ValueError('Independent transfer load does not balance global force and moment')
        source=dual.T@F
        C=source.T@(compliance[:,None]*source)
        actual=F[free].T@inverse.solve(F[free])
        v,Q=eigh(.5*(actual+actual.T),.5*(C+C.T))
        # Target the underrepresented motions within each geometric group.
        # Bound the sample count so large contact groups do not dominate.
        count=min(modes_per_group,len(v)) if modes_per_group else len(v)
        pick=np.argsort(-np.abs(np.log(v)),kind='stable')[:count]
        F=F@Q[:,pick]
        loads.append(F)
        labels.extend(f'{tag}:{i+1}' for i in range(len(pick)))
        observed[tag]=v[pick].tolist()
    joined=np.column_stack(loads)
    if cross:
        to_source=dual.T@joined
        exact=to_source.T@(compliance[:,None]*to_source)
        value,vector=eigh(.5*(exact+exact.T))
        keep=value>1.e-8*value[-1]
        joined=joined@(vector[:,keep]/np.sqrt(value[keep]))
    return free,joined[free],labels,observed


def measured_interface(path, K, nodes, names, archive, fixture, seed, relative_compliance, preserve_order=False,
                       active_names=None):
    """Whiten measured CAD port work in the retained, balanced interface space."""
    with np.load(path,allow_pickle=False) as data:
        if (data['archive_sha256'].item()!=archive or data['original_fixture_sha256'].item()!=fixture
                or data['native_fit_sha256'].item()!=seed or data['names'].tolist()!=names):
            raise ValueError('The CAD interface basis differs from the frozen original specimen')
        F=data['loads']
        C=data['cad_compliance']
        fit_compliance=data['target_compliance'] if 'target_compliance' in data else C
    if active_names is not None:
        keep=np.repeat(np.isin(names,active_names),3)
        if F.ndim!=2 or F.shape[0]!=len(keep) or np.any(abs(F[~keep])>1.e-12):
            raise ValueError('A condensed coordinate carries measured CAD load')
        F=F[keep]
        names=active_names
    rigid,free=elastic_coordinates(nodes,names)
    if (F.ndim!=2 or F.shape[0]!=len(rigid) or not F.shape[1] or C.shape!=(F.shape[1],F.shape[1])
            or not np.all(np.isfinite(F)) or not np.all(np.isfinite(C))
            or fit_compliance.shape!=C.shape or not np.all(np.isfinite(fit_compliance))
            or np.max(abs(rigid.T@F))>1.e-8
            or np.max(abs(C-C.T))>1.e-7*np.max(abs(C))
            or np.max(abs(fit_compliance-fit_compliance.T))>1.e-7*np.max(abs(fit_compliance))):
        raise ValueError('The measured interface loses force balance or reciprocal compliance')
    w,V=eigh(.5*(fit_compliance+fit_compliance.T))
    if w[0]<=0. or np.linalg.eigvalsh(.5*(C+C.T))[0]<=0.:
        raise ValueError('The measured interface must store positive CAD elastic work')
    keep=w>=relative_compliance*w[-1]
    if preserve_order:
        if not np.all(keep):
            raise ValueError('A partitioned CAD basis must retain all of its input coordinates')
        T=(F@((V/np.sqrt(w))@V.T))[free]
    else:
        T=(F@(V[:,keep]/np.sqrt(w[keep])))[free]
    C0=T.T@splu(K[free][:,free].tocsc()).solve(T)
    initial=np.linalg.eigvalsh(.5*(C0+C0.T))
    labels=[f'cad_interface:{i+1}' for i in range(T.shape[1])]
    return free,T,labels,{'cad_interface':initial.tolist()}


def interface_force_target(full, frame, nodes, names, free, loads):
    """Return a force-closed CAD shape using the admissible elastic spectrum."""
    rigid, _ = elastic_coordinates(nodes, names)
    fixed = np.setdiff1d(np.arange(len(rigid)), free)
    force = np.zeros((len(rigid), loads.shape[1]))
    force[free] = loads
    force[fixed] = np.linalg.solve(rigid[fixed].T, -rigid[free].T @ loads)
    upper, ordered, _, _ = frame_budget(full, set(nodes), retain_frame_damping=True)
    upper *= .9999
    value, _, dual = cad_spectrum(upper, {n: nodes[n] for n in ordered}, frame)
    order = {n: i for i, n in enumerate(ordered)}
    dual = dual[[3 * order[n] + j for n in names for j in range(3)]]
    target = dual @ (np.maximum(1., value)[:, None] * (dual.T @ force))
    target -= rigid @ np.linalg.solve(rigid[fixed], target[fixed])
    native = node_table(full)
    inv_mass = np.repeat([1. / native[n]['options']['nodeWeight'] for n in names], 3)
    return target, force, inv_mass


class TransferFit:
    def __init__(self,K, B, H, step, group, delta, lower, train, desired, limits, work, free, loads, cross=False,
                 force_target=None, force_weight=0., primary_modes=0, primary_weight=.90, training_work_tolerance=.10,
                 section_transfer=None, section_weight=0., attachment_basis=None, attachment_weight=0.,
                 rack_transfer=None, rack_weight=0., support_transfer=None, support_weight=0.,
                 support_impedance=None, impedance_weight=0.):
        self.K=K
        self.B=B
        self.H=H
        self.step=step
        self.group=group
        self.delta=delta
        self.lower=lower
        self.free=free
        self.load=loads
        self.cross=cross
        self.force_target = force_target
        self.force_weight = force_weight
        self.primary_modes = primary_modes
        self.primary_weight = primary_weight
        self.training_work_tolerance=training_work_tolerance
        self.section_transfer = section_transfer
        self.section_weight = section_weight
        self.attachment_basis = attachment_basis
        self.attachment_weight = attachment_weight
        self.rack_transfer = rack_transfer
        self.rack_weight = rack_weight
        self.support_transfer = support_transfer
        self.support_weight = support_weight
        self.support_impedance = support_impedance
        self.impedance_weight = impedance_weight
        if force_target is not None:
            shape, force, weights = force_target
            self.target_strain = B.T @ shape
            self.force_normalization = np.sum(force**2 * weights[:, None])
        self.train=train
        self.desired=desired
        self.limits=limits
        self.work=work
        self.cuts=[]
        self.ceilings=[]
        self.cap=STEP_LIMIT-.001

    def viable(self,x):
        S=self.step+self.H.multiply(x[self.group])@self.H.T
        values,modes=largest(S,6)
        for e,p in zip(values,modes.T):
            if e>self.cap:
                self.cuts.append(np.bincount(self.group,weights=(self.H.T@p)**2,minlength=len(x)))
                self.ceilings.append(float(self.cap-p@(self.step@p)))
        return float(values[-1])

    def changed(self,x):
        return (self.K+self.B.multiply(self.delta*x[self.group])@self.B.T).tocsc()

    def original(self,K):
        free,F,W,_=self.train
        U=splu(K[free][:,free].tocsc()).solve(F[free])
        relative_mm=1000*np.einsum('dca,dc->ca',W[free],U)
        movement=np.linalg.norm(relative_mm-self.desired,axis=1)/self.limits
        work_ratio=np.sum(F[free]*U,axis=0)/self.work
        return float(max(movement.max(),(abs(work_ratio-1.)/self.training_work_tolerance).max()))

    def original_jacobian(self,K,x):
        free,F,W,_=self.train
        factor=splu(K[free][:,free].tocsc())
        U=factor.solve(F[free])
        B=self.B[free]
        extension=B.T@U
        error=1000*np.einsum('dca,dc->ca',W[free],U)-self.desired
        length=np.linalg.norm(error,axis=1)
        magnitude=length/self.limits
        ratio=(np.sum(F[free]*U,axis=0)/self.work-1.)/self.training_work_tolerance
        vector=error/(self.limits*np.maximum(length,1.e-12))[:,None]
        dual=factor.solve(1000*np.einsum('dca,ca->dc',W[free],vector))
        derivative=np.column_stack((-(B.T@dual)*extension,-extension**2/(self.training_work_tolerance*self.work)))
        grouped=np.zeros((len(x),derivative.shape[1]))
        np.add.at(grouped,self.group,self.delta[:,None]*derivative)
        grad=grouped.T
        G=np.vstack((grad,-grad[len(ratio):]))
        value=np.r_[magnitude,ratio,-ratio]
        return value,G

    def original_cut(self,K,x):
        """Linearize the near-active original accuracy limits for the trial direction."""
        value,G=self.original_jacobian(K,x)
        keep=value>.78
        return G[keep],1.-1.e-7-value[keep]+G[keep]@x

    def transfer(self,K,x):
        U=splu(K[self.free][:,self.free].tocsc()).solve(self.load)
        strains=self.B[self.free].T@U
        if self.cross:
            C=self.load.T@U
            work,V=eigh(.5*(C+C.T))
            ratio=np.log(work)
            if self.primary_modes:
                loss,slope=self.partitioned_compliance(C,strains)
            else:
                loss=.5*np.mean(ratio**2)
                slope=-np.mean((strains@V)**2*(ratio/work)[None,:],axis=1)
        else:
            work=np.sum(U*self.load,axis=0)
            ratio=np.log(work)
            loss=.5*np.mean(ratio**2)
            slope=-np.mean(strains**2*(ratio/work)[None,:],axis=1)
        gradient=np.bincount(self.group,weights=self.delta*slope,minlength=len(x))
        if self.force_target is not None:
            shape, force, weights = self.force_target
            error = K @ shape - force
            weighted = (self.force_weight / self.force_normalization) * error * weights[:, None]
            loss += .5 * np.sum(error * weighted)
            change = np.sum((self.B.T @ weighted) * self.target_strain, axis=1)
            gradient += np.bincount(self.group, weights=self.delta * change, minlength=len(x))
        if (self.section_transfer is not None or self.attachment_basis is not None or self.rack_transfer is not None
                or self.support_transfer is not None or self.support_impedance is not None):
            free, applied, _, _ = self.train
            factor = splu(K[free][:, free].tocsc())
        if self.section_transfer is not None:
            error, slope = self.section_transfer.objective(factor, factor.solve(applied[free]), x)
            loss += self.section_weight * error
            gradient += self.section_weight * slope
        if self.attachment_basis is not None:
            error, slope, _ = attachment_work(factor, self.attachment_basis, self.B[free])
            loss += self.attachment_weight * error
            gradient += self.attachment_weight * np.bincount(self.group, weights=self.delta * slope,
                                                               minlength=len(x))
        if self.rack_transfer is not None:
            error, slope, _ = self.rack_transfer.evaluate(factor, self.B[free])
            loss += self.rack_weight * error
            gradient += self.rack_weight * np.bincount(self.group, weights=self.delta * slope, minlength=len(x))
        if self.support_transfer is not None:
            error, slope, _ = self.support_transfer.evaluate(K, factor, self.B)
            loss += self.support_weight * error
            gradient += self.support_weight * np.bincount(self.group, weights=self.delta * slope, minlength=len(x))
        if self.support_impedance is not None:
            error, slope, _ = self.support_impedance.evaluate(K, factor, self.B)
            loss += self.impedance_weight * error
            gradient += self.impedance_weight * np.bincount(self.group, weights=self.delta * slope, minlength=len(x))
        return loss,gradient,work

    def partitioned_compliance(self,C,strain):
        """Give the preceding CAD work subspace explicit weight in a deeper model."""
        i=self.primary_modes
        primary=self.primary_weight
        secondary=1.-primary
        loss=0.
        slope=np.zeros(strain.shape[0])
        for selection,weight in ((slice(0,i),primary),(slice(i,None),secondary)):
            block=C[selection,selection]
            w,V=eigh(.5*(block+block.T))
            error=np.log(w)
            loss+=weight*.5*np.mean(error**2)
            slope-=weight*np.mean((strain[:,selection]@V)**2*(error/w)[None,:],axis=1)
        coupled=.5*(C[:i,i:]+C[i:,:i].T)
        loss+=secondary*.5*np.mean(coupled**2)
        slope-=secondary*np.sum((strain[:,:i]@coupled)*strain[:,i:],axis=1)/coupled.size
        return loss,slope

    def restore_seed(self):
        """Find a feasible original-fixture seed after an offline graph change."""
        x=project_box_halfspaces(np.zeros(len(self.lower)),self.lower,self.cuts,self.ceilings)
        peak=self.viable(x)
        for iteration in range(30):
            value,G=self.original_jacobian(self.changed(x),x)
            margin=float(value.max())
            if margin<=1. and peak<=STEP_LIMIT:
                return x
            active=value>.65
            target=1.-2.e-5-value[active]+G[active]@x
            direction=project_box_halfspaces(x,self.lower,[*self.cuts,*G[active]],
                                             [*self.ceilings,*target])-x
            for fraction in (1.,.5,.25,.125,.0625,.03125):
                trial=x+fraction*direction
                step=self.viable(trial)
                if step>STEP_LIMIT:
                    continue
                next_margin=self.original(self.changed(trial))
                if next_margin<margin-1.e-9 or next_margin<=1.:
                    x,peak=trial,step
                    print(f'Restored {iteration} original {next_margin:.6f} step {peak:.7f}',flush=True)
                    if next_margin<=1.:
                        return x
                    break
            else:
                if not self.cuts:
                    break
        raise ValueError(f'Could not restore original fixture after the graph change ({margin:.6f})')

    def search(self, steps, unconstrained_direction, restore_original, start=None):
        x=np.zeros(len(self.lower)) if start is None else start.copy()
        K=self.changed(x) if start is not None else self.K
        original=self.original(K)
        peak=self.viable(x)
        if original>1.+1.e-8 or peak>STEP_LIMIT:
            raise ValueError('Transfer refinement requires an original-fit accepted seed')
        value,grad,ratios=self.transfer(K,x)
        history=[dict(step=peak,original_margin=original,loss=float(value),transfer_work_ratios=ratios.tolist())]
        length=.1/max(float(np.linalg.norm(grad,np.inf)),1.e-4)
        for i in range(steps):
            if unconstrained_direction:
                score_cuts,score_limits=[],[]
            else:
                score_cuts,score_limits=self.original_cut(self.changed(x),x)
            accepted=False
            for _ in range(10):
                local_cuts=list(score_cuts)
                local_limits=list(score_limits)
                step_target=x-length*grad
                for _ in range(6):
                    proposal=project_box_halfspaces(step_target,self.lower,
                                                     [*self.cuts,*local_cuts],[*self.ceilings,*local_limits])
                    peak=self.viable(proposal)
                    if peak<=STEP_LIMIT:
                        candidate=self.changed(proposal)
                        margin=self.original(candidate)
                        if margin<=1. or not restore_original:
                            break
                        extra,limits=self.original_cut(candidate,proposal)
                        local_cuts.extend(extra)
                        local_limits.extend(limits)
                if peak<=STEP_LIMIT and margin<=1.:
                    score_,slope,ratios=self.transfer(candidate,proposal)
                    if score_<value-1.e-10:
                        x,value,grad=proposal,score_,slope
                        history.append(dict(iteration=i,step=peak,original_margin=margin,
                                            loss=float(value),transfer_work_ratios=ratios.tolist()))
                        print(f'Accepted {i} transfer loss {value:.6f} step {peak:.7f} original {margin:.5f}',
                              flush=True)
                        length*=1.25
                        accepted=True
                        break
                length*=.5
            if not accepted:
                break
        return x,history

    def penalty_search(self,steps):
        """Explore rates with an original-case penalty, then verify a feasible final candidate."""
        x=np.zeros(len(self.lower))
        peak=self.viable(x)
        margin=self.original(self.K)
        if peak>STEP_LIMIT or margin>1.+1.e-8:
            raise ValueError('Penalty search requires an accepted original seed')
        value,_,ratios=self.transfer(self.K,x)
        accepted=[(value,x.copy(),dict(step=peak,original_margin=margin,loss=float(value),
                                       transfer_work_ratios=ratios.tolist()))]
        original_trials=[]

        def penalized(p,K,weight):
            value,grad,work=self.transfer(K,p)
            margin,G=self.original_jacobian(K,p)
            excess=np.maximum(margin-1.,0.)
            total=value+.5*weight*(excess@excess)
            return total,grad+weight*G.T@excess,value,work,float(margin.max())

        for phase,weight in enumerate((.10,1.,10.,100.)):
            value,grad,_,_,_=penalized(x,self.changed(x),weight)
            length=.075/max(float(np.linalg.norm(grad,np.inf)),1.e-4)
            for iteration in range(max(1,steps//4)):
                found=False
                for _ in range(8):
                    target=x-length*grad
                    for _ in range(8):
                        proposal=project_box_halfspaces(target,self.lower,self.cuts,self.ceilings)
                        step=self.viable(proposal)
                        if step<=STEP_LIMIT:
                            break
                    if step<=STEP_LIMIT:
                        objective,g,loss,work,margin=penalized(proposal,self.changed(proposal),weight)
                        if objective<value-1.e-9:
                            x,value,grad=proposal,objective,g
                            row=dict(phase=phase,iteration=iteration,step=step,original_margin=margin,loss=float(loss),
                                     transfer_work_ratios=work.tolist())
                            original_trials.append(row)
                            if margin<=1.:
                                accepted.append((loss,x.copy(),row))
                            length*=1.25
                            found=True
                            break
                    length*=.5
                if not found:
                    break
            print(f'Penalty phase {phase} weight {weight:.1f} objective {value:.6f}',flush=True)
        best=min(accepted,key=lambda row:row[0])
        # Dynamic stiffness is affine along this segment. Original static
        # limits are checked explicitly at every restoration point.
        low,high=0.,1.
        for _ in range(32):
            t=(low+high)/2.
            p=best[1]+t*(x-best[1])
            if self.original(self.changed(p))<=1.:
                low=t
            else:
                high=t
        p=best[1]+low*(x-best[1])
        step=self.viable(p)
        K=self.changed(p)
        margin=self.original(K)
        value,_,work=self.transfer(K,p)
        if step<=STEP_LIMIT and margin<=1. and value<best[0]:
            best=(value,p,dict(step=step,original_margin=margin,loss=float(value),transfer_work_ratios=work.tolist()))
        return best[1],[accepted[0][2],best[2]],original_trials


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','alternate','archive','audit','calibration','manifest','recipe','seed','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--steps',type=int,default=70)
    cli.add_argument('--training-only',action='store_true',help='Do not read or score the moved supports')
    cli.add_argument('--unconstrained-direction',action='store_true',
                     help='Use only the exact original acceptance check during line search')
    cli.add_argument('--section-loads',action='store_true',help='Prefer continuous rail section force fields')
    cli.add_argument('--cross-compliance',action='store_true',help='Fit reciprocal transfer as well as the individual works')
    cli.add_argument('--route-basis',type=Path,help='Export the independent CAD transfer sensitivity for routing')
    cli.add_argument('--restore-original',action='store_true',help='Restore original accuracy during the projected search')
    cli.add_argument('--modes-per-group',type=int,default=5,help='Use zero to retain the complete transfer subspace')
    cli.add_argument('--full-bay-sections',action='store_true',help='Include both upper and lower CAD member stations')
    cli.add_argument('--pointwise-bay',action='store_true',help='Excite independent motions of the physical lower-bay points')
    cli.add_argument('--weld-transfer',action='store_true',
                     help='Calibrate balanced transfer between CAD weld stations and the original attachment sites')
    cli.add_argument('--cad-interface',type=Path,help='Use a frozen original-only balanced CAD section basis')
    cli.add_argument('--interface-compliance-fraction',type=float,default=.01,
                     help='Retain interface modes with at least this fraction of the highest CAD compliance')
    cli.add_argument('--force-closure-weight',type=float,default=0.,
                     help='Also fit force closure along the admissible CAD deformations')
    cli.add_argument('--primary-interface-modes',type=int,default=0,
                     help='Weight an initial set of ordered CAD interface coordinates separately')
    cli.add_argument('--primary-interface-weight',type=float,default=.90)
    cli.add_argument('--rate-scope',type=Path,help='Freeze rates outside a verified list of eligible rows')
    cli.add_argument('--training-work-tolerance',type=float,default=.10,
                     help='Leave extra original-fixture work margin while keeping the scored limits unchanged')
    cli.add_argument('--aft-sections',action='store_true',help='Include the measured aft load path in the CAD sections')
    cli.add_argument('--penalty-search',action='store_true',help='Restore exact original acceptance after a staged search')
    cli.add_argument('--repair-original-seed',action='store_true',
                     help='Restore the exact original fixture screen before fitting an altered graph')
    cli.add_argument('--minimum-weld-step-share',type=float,default=0.,
                     help='Diagnostic lower rate bound as a fraction of each new row\'s isolated timestep cap')
    a=cli.parse_args()
    if a.full_bay_sections and not a.section_loads:
        cli.error('--full-bay-sections requires --section-loads')
    if a.aft_sections and not a.section_loads:
        cli.error('--aft-sections requires --section-loads')
    if a.pointwise_bay and a.section_loads:
        cli.error('Select section loads or pointwise loads')
    if a.weld_transfer and (a.pointwise_bay or a.section_loads):
        cli.error('Select the weld, section or pointwise transfer loads')
    if a.cad_interface and (a.section_loads or a.pointwise_bay or a.weld_transfer or not a.cross_compliance):
        cli.error('The measured CAD interface replaces the load selection and requires --cross-compliance')
    if not 0.<a.interface_compliance_fraction<=1.:
        cli.error('The CAD interface compliance fraction must be in (0, 1]')
    if not np.isfinite(a.force_closure_weight) or a.force_closure_weight < 0. or (a.force_closure_weight and not a.cad_interface):
        cli.error('Force closure requires a finite positive weight and a measured CAD interface')
    if a.primary_interface_modes<0 or (a.primary_interface_modes and not a.cad_interface) or not 0.<a.primary_interface_weight<=1.:
        cli.error('A primary interface partition requires measured modes and a weight in (0, 1]')
    if not 0.<a.training_work_tolerance<=.10:
        cli.error('The original training work tolerance must be in (0, 0.1]')
    if a.repair_original_seed and a.penalty_search:
        cli.error('Select the graph seed repair or the staged search')
    if not 0.<=a.minimum_weld_step_share<=.1 or a.minimum_weld_step_share and not a.repair_original_seed:
        cli.error('A minimum weld step share up to 0.1 requires the original seed repair')
    if a.modes_per_group<0:
        cli.error('--modes-per-group must be nonnegative')
    load=lambda p:json.loads(p.read_bytes())
    spec=load(a.original/'reference.json')
    recipe,seed=load(a.recipe),load(a.seed)
    source=checksum(a.archive)
    if (not spec['archive_sha256']==recipe['archive_sha256']==seed['archive_sha256']==source
            or checksum(a.recipe)!=seed['prototype_sha256'] or checksum(a.audit)!=recipe['audit_sha256']
            or checksum(a.manifest)!=spec['manifest_sha256']):
        raise ValueError('Transfer inputs differ from the frozen assembly')
    if seed['mass_floor_crossings'] or seed.get('frame_damping_changes'):
        raise ValueError('Transfer refinement requires the verified assembly mass and damping policy')
    raw=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    base,damping=damping_control(archive_part(a.archive,'mochi_pickup_test'))
    if damping!=seed['damping_control']:
        raise ValueError('Transfer damping controls differ from the seed')
    part,_=reconstruct(raw,recipe,seed)
    full,_=reconstruct(base,recipe,seed)
    K,names=matrix(part)
    frame=cad_frame(a.audit,a.calibration,spec['welded_components'])
    nodes={n:np.array(v['position']) for n,v in node_table(part).items()}
    bay={n:p for n,p in nodes.items() if '__sh' in n or '__mount_' in n}
    match=closest_span(bay,frame,source_spans(frame,full_depth=a.full_bay_sections,aft_return=a.aft_sections))
    manifest=load(a.manifest)
    contract=manifest['fixed_attachment_contract'][manifest['steering_contract']['component']]
    rack={n.replace(manifest['model']+'__','mochi_pickup_test__',1)
          for row in contract['constraints'] for n in row['selected_parents']}
    groups=dict(rack=sorted(rack),
                lower_rails=sorted(n for n in match if .36<=nodes[n][1]<=1.45),
                full_lower_bay=sorted(match))
    smooth=None
    if a.pointwise_bay:
        pivot_points={n for t in spec['test_cases'] if not t['id'].startswith('rack_') for n in t['sites']}
        groups=dict(lower_bay_points=sorted(set(match)|rack|pivot_points|set(recipe['points'])))
    if a.weld_transfer:
        if not recipe.get('weld_replacement') or not recipe['points']:
            raise ValueError('Weld transfer requires the measured weld-station recipe')
        pivots={n for t in spec['test_cases'] if not t['id'].startswith('rack_') for n in t['sites']}
        positions=np.array(list(recipe['points'].values()))
        partners={n for tripods in recipe['weld_replacement']['axial_tripods'].values()
                  for row in tripods['selected_tripod'] for n in row}
        nearby={n for n in match if np.linalg.norm(positions-nodes[n],axis=1).min()<=.12}
        groups=dict(weld_to_pickups=sorted(partners|nearby|pivots|rack|set(recipe['points'])))
    if a.section_loads:
        bands=np.array([.12,.36,.60,.85,1.20,1.55,1.85,2.15] if a.aft_sections else [.12,.36,.60,.85,1.20])
        bins={i:[] for i in range(len(bands)+1)}
        for n in sorted(match):
            if n not in rack:
                bins[int(np.digitize(nodes[n][1],bands))].append(n)
        sections=[v for v in bins.values() if len(v)>=2]
        smooth=dict(rail_sections=sections,rack_to_rails=[sorted(rack),*sections])
        groups={}
    if a.cad_interface:
        groups={}
        interface_fit=checksum(a.seed)
        if 'cad_interface_reference_fit_sha256' in seed:
            if (seed['cad_interface_reference_fit_sha256']!=recipe.get('connected_block',{}).get('source_fit_sha256')
                    or checksum(a.cad_interface)!=recipe['connected_block']['interface_sha256']):
                raise ValueError('The connected block must use its frozen CAD interface')
            interface_fit=seed['cad_interface_reference_fit_sha256']
        free,loads,labels,ratios=measured_interface(a.cad_interface,K,nodes,names,source,
                                                    checksum(a.original/'reference.json'),interface_fit,
                                                    a.interface_compliance_fraction,bool(a.primary_interface_modes))
    else:
        upper,order,_,_=frame_budget(full,set(nodes),retain_frame_damping=True)
        upper*=.9999
        eigen,_,Q=cad_spectrum(upper,{n:nodes[n] for n in order},frame)
        index={n:i for i,n in enumerate(order)}
        Q=Q[[3*index[n]+k for n in names for k in range(3)]]
        free,loads,labels,ratios=select_transfer_loads(K,nodes,names,Q,np.maximum(1.,eigen),groups,smooth,
                                                     a.cross_compliance,a.modes_per_group)
    step,full_order=step_matrix(full)
    physical=node_table(full)
    positions={n:np.array(v['position']) for n,v in physical.items()}
    seed_rates={(r['kind'],tuple(r['nodes'])):r['rate'] for r in seed['rates']}
    if len(seed_rates)!=len(seed['rates']):
        raise ValueError('The frozen seed repeats an eligible rate row')
    keys=list(seed_rates)
    if a.rate_scope:
        scope=load(a.rate_scope)
        enabled={(kind,tuple(row)) for kind,row in scope['rates']}
        if (scope['archive_sha256']!=source or scope['prototype_sha256']!=checksum(a.recipe)
                or scope['original_fixture_sha256']!=checksum(a.original/'reference.json')
                or scope['seed_sha256']!=checksum(a.seed) or not enabled or not enabled<=set(keys)):
            raise ValueError('The adjustable rate list differs from the frozen seed or enabling graph')
        keys=[key for key in keys if key in enabled]
    before=np.array([seed_rates[key] for key in keys])
    G=spring_columns(keys,positions,full_order).multiply(
        np.repeat([physical[n]['options']['nodeWeight']**-.5 for n in full_order],3)[:,None])
    capacities=1/(DT**2*np.asarray(G.power(2).sum(axis=0)).ravel())
    group=grouped_pairs(keys,positions)
    lower=np.zeros(int(group.max())+1)
    individual_capacities=capacities.copy()
    for g in range(len(lower)):
        use=np.flatnonzero(group==g)
        scale=min(capacities[use]/before[use])
        capacities[use]=before[use]*scale
        lower[g]=-.98/scale
    if a.minimum_weld_step_share:
        weld=[i for i,(_,ends) in enumerate(keys) if set(ends).intersection(recipe['points'])]
        if not weld:
            raise ValueError('The candidate has no measured weld rows')
        rate_floor=a.minimum_weld_step_share*STEP_LIMIT*individual_capacities[weld]
        np.maximum.at(lower,group[weld],(rate_floor-before[weld])/capacities[weld])
        if np.any(lower>1.):
            raise ValueError('A shared spring group cannot realize the requested weld rate')
    H=G.multiply(DT*np.sqrt(capacities))
    B=spring_columns(keys,positions,names)
    expected=read_cad_scores(a.original,spec,a.audit,a.calibration)
    original=spec|{'levels':[r for r in spec['levels'] if r['id'].endswith('+1')]}
    train=fixtures(original,names)
    tests={t['id']:t for t in spec['test_cases']}
    sites=tests['rack_lateral']['sites']
    pivots=sorted({n for k,v in tests.items() if not k.startswith('rack_') for n in v['sites']})
    desired=np.array([relative(expected[s['id']],tests[s['id'].rsplit('_',1)[0]],sites,pivots) for s in train[-1]])
    limits=np.maximum(PORT_ERROR_FLOOR_MM,PORT_ERROR_FRACTION*np.linalg.norm(desired,axis=1))
    work=np.array([sum(np.dot(f,expected[s['id']][n]) for n,f in s['forces'].items())/1000 for s in train[-1]])
    force_target=interface_force_target(full,frame,nodes,names,free,loads) if a.force_closure_weight else None
    if a.primary_interface_modes>=loads.shape[1]:
        raise ValueError('The primary partition must leave one or more measured depth modes')
    solver=TransferFit(K,B,H,step,group,capacities,lower,train,desired,limits,work,free,loads,a.cross_compliance,
                       force_target,a.force_closure_weight,a.primary_interface_modes,a.primary_interface_weight,
                       a.training_work_tolerance)
    trials=None
    repaired=solver.restore_seed() if a.repair_original_seed else None
    if a.penalty_search:
        x,history,trials=solver.penalty_search(a.steps)
    else:
        x,history=solver.search(a.steps,a.unconstrained_direction,a.restore_original,repaired)
    if a.route_basis:
        selected=solver.changed(x)
        U=splu(selected[free][:,free]).solve(loads)
        if a.cross_compliance:
            C=loads.T@U
            r,V=eigh(.5*(C+C.T))
            U=U@V
        else:
            r=np.sum(loads*U,axis=0)
        coeff=np.log(r)/(r*len(r))
        fields=np.zeros((len(names)*3,len(r)))
        fields[free]=U*np.sqrt(abs(coeff))
        S=step+H.multiply(x[group])@H.T
        _,V=largest(S,8)
        mass_root=np.repeat([physical[n]['options']['nodeWeight']**-.5 for n in full_order],3)
        np.savez_compressed(a.route_basis,native_names=names,assembled_names=full_order,transfer_basis=fields,
                            direction=np.sign(coeff),step_basis=DT*V*mass_root[:,None],
                            recipe_sha256=checksum(a.recipe),seed_sha256=checksum(a.seed),archive_sha256=source,
                            original_setup_sha256=checksum(a.original/'reference.json'),audit_sha256=checksum(a.audit))
    rates=before+capacities*x[group]
    if np.any(rates<=0.):
        raise ValueError('Transfer refinement did not preserve positive rates')
    for model in (full,part):
        axial=axial_rates(model,set(nodes),True)
        bars={tuple(row[:4]):row[-1] for row in model['torsionbars'][1:] if isinstance(row,list)}
        for (kind,ends),rate in zip(keys,rates):
            if kind=='axial':
                write_axial_rate(axial[kind,ends],float(rate),True)
            else:
                bars[ends]['spring']=float(rate)
    assembled,order=step_matrix(full)
    expected_step=step+H.multiply(x[group])@H.T
    difference=assembled-expected_step
    assembly_error=float(np.max(abs(difference.data),initial=0.))
    if order!=full_order or assembly_error>1.e-9:
        raise ValueError(f'Assembled operator changed during replay ({assembly_error:.3e})')
    # Use the same multi-mode solve as the line search, with a separate
    # highest-mode check on the rebuilt assembly.
    new_step=float(largest(assembled,6)[0][-1])
    if max(new_step,float(largest(assembled)[0][-1]))>STEP_LIMIT:
        raise ValueError('Replayed assembly exceeds the timestep limit')
    seed_rates.update(zip(keys,map(float,rates)))
    result=dict(seed,seed_fit_sha256=checksum(a.seed),attachment_manifest_sha256=checksum(a.manifest),
                assembled_step=new_step,training_groups=groups,transfer_modes=labels,
                initial_transfer_work_ratios=ratios,transfer_history=history,
                smooth_sections=smooth,uses_cross_compliance=a.cross_compliance,
                modes_per_group=a.modes_per_group,uses_full_bay_sections=a.full_bay_sections,
                uses_pointwise_bay=a.pointwise_bay,uses_aft_sections=a.aft_sections,
                uses_weld_transfer=a.weld_transfer,
                measured_cad_interface_sha256=checksum(a.cad_interface) if a.cad_interface else None,
                interface_compliance_fraction=a.interface_compliance_fraction if a.cad_interface else None,
                force_closure_weight=a.force_closure_weight,
                primary_interface_modes=a.primary_interface_modes,
                primary_interface_weight=a.primary_interface_weight if a.primary_interface_modes else None,
                rate_scope_sha256=checksum(a.rate_scope) if a.rate_scope else None,
                adjustable_rate_count=len(keys),
                training_work_tolerance=a.training_work_tolerance,
                effective_transfer_modes=loads.shape[1],
                uses_linearized_original_limits=not a.unconstrained_direction,
                restores_original_limits=a.restore_original,
                repaired_original_seed=a.repair_original_seed,
                minimum_weld_step_share=a.minimum_weld_step_share,
                penalty_search_trials=trials,
                assembled_replay_operator_error=assembly_error,
                rates=[dict(kind=k,nodes=ends,rate=v) for (k,ends),v in seed_rates.items()])
    result.pop('results',None)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    K,order=matrix(part)
    scores={}
    layouts=[('original',a.original)]
    if not a.training_only:
        layouts.append(('alternate',a.alternate))
    for key,root in layouts:
        s=load(root/'reference.json')
        if s['archive_sha256']!=source:
            raise ValueError('Scored fixture differs from the sealed assembly')
        scores[key]=score(s,response(K,fixtures(s,order),order),read_cad_scores(root,s,a.audit,a.calibration))
    result['results']=scores
    result['archive_unchanged']=source==checksum(a.archive)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
