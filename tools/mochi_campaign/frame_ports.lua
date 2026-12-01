local M={}
local job,steps,t,nodes,rows,x,y,z,damping
local function xyz(v) return {v.x,v.y,v.z} end

function M.checkSpawn(value)
  job=value;steps=0;t=0;nodes={};rows={};damping={}
  local named={}
  local fixed={}
  for _,name in ipairs(job.supports) do fixed[name]=true end
  for _,n in pairs(v.data.nodes) do
    named[n.name]=n.cid
    if job.relaxation_rate>0 and not fixed[n.name] then
      damping[n.cid] = job.relaxation_rate*obj:getNodeMass(n.cid)
    end
  end
  for _,n in ipairs(job.names) do nodes[n]=assert(named[n],n) end
  local p={}
  for i,n in ipairs(job.supports) do p[i]=obj:getNodePosition(nodes[n]) end
  x=(p[1]-p[2]):normalized()
  z=vec3(0,0,1)
  assert(math.abs(x:dot(z))<.0001,'Front pin pair must start level')
  y=z:cross(x):normalized()
  assert((p[3]+p[4]-p[1]-p[2]):dot(y)>0,'Frame fixture axes are reflected')
  obj:setSleepingEnabled(false);enablePhysicsStepHook()
end

function M.onPhysicsStep(dt)
  if not job then return end
  t=t+dt;steps=steps+1
  local stage=math.floor(t/job.block_seconds)+1
  if stage>#job.levels then
    jsonWriteFile(job.output..'/frame-load.json',{rows=rows,basis={xyz(x),xyz(y),xyz(z)}},false)
    jsonWriteFile(job.output..'/completion.json',{job_id=job.id,session_id=job.session_id,status='completed',reason=''},false)
    obj:queueGameEngineLua(string.format("vehicleharness_bridge.completed('completed','',%q)",job.id));job=nil;return
  end
  local phase=t%job.block_seconds
  local u=math.min(phase/job.rise_seconds,1)
  local envelope=u*u*(3-2*u)
  local forces=job.levels[stage].forces
  local previous=stage>1 and job.levels[stage-1].forces or {}
  for n,id in pairs(nodes) do
    local before=previous[n] or {0,0,0}
    local after=forces[n] or {0,0,0}
    local f1=x*before[1]+y*before[2]+z*before[3]
    local f2=x*after[1]+y*after[2]+z*after[3]
    obj:applyForceVector(id,f1+(f2-f1)*envelope)
  end
  local record=steps%50==1 and phase>=job.block_seconds-1
  local relaxationForce=0
  for id,coefficient in pairs(damping) do
    local force=obj:getNodeVelocityVector(id)*(-coefficient)
    obj:applyForceVector(id,force)
    if record then relaxationForce=relaxationForce+force:length() end
  end
  if record then
    local points={};local broken=false
    for n,id in pairs(nodes) do points[n]=xyz(obj:getNodePosition(id)) end
    for _,b in pairs(v.data.beams) do if obj:beamIsBroken(b.cid) then broken=true;break end end
    for _,b in pairs(v.data.torsionbars or {}) do if obj:torsionbarIsBroken(b.cid) then broken=true;break end end
    rows[#rows+1]={stage=stage,t=t,p=points,broken=broken,relaxation_force_N=relaxationForce}
  end
  if steps%1000==0 then jsonWriteFile(job.output..'/progress.json',{job_id=job.id,session_id=job.session_id,simulated_seconds=t},false) end
end
return M
