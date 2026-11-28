-- Native coupler notifications contain both endpoint IDs. The engine sends one
-- notification per endpoint of a same-vehicle pair, including group releases.
local M={}
local endpoints={}

function M.reset()
  endpoints={}
end

local function linked(node,opposite)
  local binding=beamstate.attachedCouplers[node]
  return binding and binding.obj2id==obj:getId() and binding.obj2nodeId==opposite
end

local function identify(node,vehicle,other)
  local pair=endpoints[node]
  if vehicle==obj:getId() and pair and
      ((node==pair.child and other==pair.parent) or (node==pair.parent and other==pair.child)) then return pair end
end

local function singleGroup(value,group)
  return value==group or (type(value)=='table' and #value==1 and value[1]==group)
end

function M.onCouplerAttached(node,vehicle,other)
  local pair=identify(node,vehicle,other)
  if pair then
    pair.attached_once=true
    if pair.detached then pair.reattached=true end
  end
end

function M.onCouplerDetached(node,vehicle,other,force)
  local pair=identify(node,vehicle,other)
  if not pair or not pair.attached_once then return end
  pair.detached=true
  if type(force)=='number' and force==force and math.abs(force)<math.huge then
    pair.break_force_n=force
    pair.break_force_state='finite'
  elseif not pair.break_force_state then
    pair.break_force_state=(force==math.huge or force==-math.huge) and 'infinite' or 'unavailable'
  end
end

function M.bind(spec,byName)
  assert(type(spec.group)=='string' and spec.group~='' and #spec.edges==0 and #spec.coupler_nodes==2,
    'Invalid point coupler declaration for '..spec.id)
  local a=assert(byName[spec.coupler_nodes[1]],'Missing coupler parent for '..spec.id)
  local b=assert(byName[spec.coupler_nodes[2]],'Missing coupler child for '..spec.id)
  assert(a.cid~=b.cid and not endpoints[a.cid] and not endpoints[b.cid],'Repeated coupler endpoint for '..spec.id)
  assert(not a.fixed and not b.fixed,'Point fastener requires finite moving endpoints: '..spec.id)
  assert(singleGroup(a.breakGroup,spec.group) and singleGroup(b.breakGroup,spec.group),
    'Compiled point fastener release group differs for '..spec.id)
  assert(type(spec.coupler_tag)=='string' and spec.coupler_tag~='' and b.couplerWeld==true and
    a.tag==spec.coupler_tag and b.couplerTag==spec.coupler_tag,'Compiled welded coupler or tag differs for '..spec.id)
  local threshold=spec.native_coupler_strength_n
  assert(type(threshold)=='number' and threshold>0 and threshold<math.huge and
    type(b.couplerStrength)=='number' and math.abs(b.couplerStrength-threshold)<=math.max(.001,threshold*1e-5),
    'Compiled coupler strength differs for '..spec.id)
  local pair={parent=a.cid,child=b.cid,names=spec.coupler_nodes,attached_once=false,detached=false,id=spec.id,
    tag=spec.coupler_tag,group=spec.group,bolt_strength_n=spec.bolt_strength_n,native_strength_n=b.couplerStrength}
  endpoints[a.cid],endpoints[b.cid]=pair,pair
  -- The normal vehicle recorder can start after the spawn notification.
  if linked(pair.child,pair.parent) or linked(pair.parent,pair.child) then pair.attached_once=true end
  return pair
end

function M.count(pair,t)
  local active=linked(pair.child,pair.parent) or linked(pair.parent,pair.child)
  if active then
    pair.attached_once=true
    if pair.released_once then pair.reattached=true end
  end
  if t then
    assert(not pair.reattached,'Broken point fastener reattached: '..pair.id)
    assert(t<1 or pair.attached_once,'Native same-vehicle point fastener never attached: '..pair.id)
  end
  local broken=pair.attached_once and pair.detached and not active
  if broken then pair.released_once=true end
  return broken and 1 or 0,active==true
end

function M.state(pair,t)
  local count,active=M.count(pair,t)
  return {total=1,broken=count,attached_once=pair.attached_once,attached=active,
    detached=pair.detached,break_force_n=pair.break_force_n,break_force_state=pair.break_force_state,
    coupler_tag=pair.tag,coupler_nodes=pair.names,parent_cid=pair.parent,child_cid=pair.child,
    group=pair.group,bolt_strength_n=pair.bolt_strength_n,native_coupler_strength_n=pair.native_strength_n}
end

return M
