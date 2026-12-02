-- Integrate carriage and rim servo forces. External road reaction follows from
-- whole-rig impulse balance, including changes in momentum during the window.
local M={}
local job, anchors, offset, rim, all, mass, forward, left, target, elapsed, step, stage
local samples, windows, window, freeRadius, spinIntegral
local transients,previousMomentum,forceImpulse,interval
local up=vec3(0,0,1)
local function point(i) return obj:getPosition()+obj:getNodePosition(i) end
local function velocity(i) return obj:getNodeVelocityVector(i) end
local function momentum()
  local p=vec3()
  for _,n in ipairs(all) do p:setAdd(velocity(n.id)*n.mass) end
  return p
end
function M.checkSpawn(j)
  job=j;anchors={};offset={};rim={};all={};mass=0;elapsed=0;step=0;stage=0
  samples={};windows={};window=nil;freeRadius=nil;spinIntegral=0
  transients={};previousMomentum=nil;forceImpulse=vec3();interval=0
  local ids={}
  for _,n in pairs(v.data.nodes) do
    local m=obj:getNodeMass(n.cid)
    all[#all+1]={id=n.cid,mass=m};mass=mass+m
    if n.name then ids[n.name]=n.cid end
  end
  for _,name in ipairs({'out','in','back','up','guideL','guideR'}) do anchors[#anchors+1]=assert(ids[name]) end
  target=vec3()
  for _,i in ipairs(anchors) do target:setAdd(point(i)/#anchors) end
  for _,i in ipairs(anchors) do offset[i]=point(i)-target end
  local center=(point(anchors[1])+point(anchors[2]))*.5
  forward=(center-point(anchors[3]));forward.z=0;forward=forward:normalized()
  left=up:cross(forward):normalized()
  for _,n in ipairs(all) do
    if offset[n.id]==nil then
      local d=point(n.id)-center
      if (d-left*d:dot(left)):length()<.22 then rim[#rim+1]=n.id end
    end
  end
  assert(#rim>=8,'Missing rim for spin servo')
  obj:setSleepingEnabled(false);enablePhysicsStepHook()
end
local function finish()
  jsonWriteFile(job.output..'/tire.json',{mass=mass,rim_nodes=#rim,windows=windows,samples=samples,transients=transients},false)
  jsonWriteFile(job.output..'/completion.json',{job_id=job.id,session_id=job.session_id,status='completed',reason=''},false)
  obj:queueGameEngineLua(string.format("vehicleharness_bridge.completed('completed','',%q)",job.id));job=nil
end
function M.onPhysicsStep(dt)
  if not job then return end
  elapsed=elapsed+dt;step=step+1
  local index=math.floor(elapsed/4)+1
  if index>#job.conditions then finish();return end
  local c=job.conditions[index];local phase=elapsed%4
  if index~=stage then stage=index;window=nil;spinIntegral=0 end
  local command=forward*job.speed+left*(job.speed*math.tan(math.rad(c.alpha)))
  if index==1 then command=command*math.min(1,elapsed/1.2) end
  target:setAdd(command*dt)
  local center=(point(anchors[1])+point(anchors[2]))*.5
  local hubVel=(velocity(anchors[1])+velocity(anchors[2]))*.5
  local meanZ=0;local meanVz=0
  for _,i in ipairs(anchors) do
    meanZ=meanZ+(point(i).z-offset[i].z)/#anchors;meanVz=meanVz+velocity(i).z/#anchors
  end
  local sumForce=vec3()
  for _,i in ipairs(anchors) do
    local p=point(i);local v=velocity(i)
    local f=(target+offset[i]-p)*65000+(command-v)*1400
    f.z=(meanZ+offset[i].z-p.z)*65000+(meanVz-v.z)*1400+(mass*9.81-c.load)/#anchors
    obj:applyForceVector(i,f);sumForce:setAdd(f)
  end
  local rc=vec3();local rv=vec3()
  for _,i in ipairs(rim) do rc:setAdd(point(i));rv:setAdd(velocity(i)) end
  rc=rc/#rim;rv=rv/#rim
  local inertia,spin=0,0
  for _,i in ipairs(rim) do
    local tangent=left:cross(point(i)-rc)
    inertia=inertia+tangent:squaredLength();spin=spin+(velocity(i)-rv):dot(tangent)
  end
  local omega=spin/inertia
  if c.kappa~=0 or (c.traction and c.traction~=0) then
    local error=job.speed*(1+c.kappa)/freeRadius-omega
    spinIntegral=math.max(-550,math.min(550,spinIntegral+140*dt*error))
    local torque=math.max(-650,math.min(650,30*error+spinIntegral))
    if c.traction then torque=c.traction*c.load*.28 end
    for _,i in ipairs(rim) do
      local f=left:cross(point(i)-rc)*(torque/inertia)
      obj:applyForceVector(i,f);sumForce:setAdd(f)
    end
  end
  if job.transients then
    if not previousMomentum then previousMomentum=momentum() end
    if interval>=.02 then
      local now=momentum()
      local force=(now-previousMomentum-forceImpulse)/interval+up*(mass*9.81)
      transients[#transients+1]={elapsed,index,hubVel:dot(forward),hubVel:dot(left),omega,center.z,
        force:dot(forward),force:dot(left),force.z}
      previousMomentum=now;forceImpulse=vec3();interval=0
    end
    forceImpulse:setAdd(sumForce*dt);interval=interval+dt
  end
  -- Use a closed momentum interval. Forces for the current step take effect
  -- after this callback; the end momentum is sampled before adding that force.
  if phase>=2 and phase<3.96 then
    if not window then window={p=momentum(),impulse=vec3(),t=0,speed=0,vy=0,omega=0,z=0,camber=0,heading=0} end
    local axle=(point(anchors[1])-point(anchors[2])):normalized()
    if axle:dot(left)<0 then axle=-axle end
    window.camber=window.camber+math.asin(axle.z)*dt
    window.heading=window.heading+math.atan2(-axle:dot(forward),axle:dot(left))*dt
    window.impulse:setAdd(sumForce*dt);window.t=window.t+dt
    window.speed=window.speed+hubVel:dot(forward)*dt;window.vy=window.vy+hubVel:dot(left)*dt
    window.omega=window.omega+omega*dt;window.z=window.z+center.z*dt
  elseif phase>=3.96 and window then
    local t=window.t;local force=(momentum()-window.p-window.impulse)/t+up*(mass*9.81)
    local vx=window.speed/t;local vy=window.vy/t;local w=window.omega/t
    if c.kind=='free' then freeRadius=vx/w end
    windows[#windows+1]={condition=c,fx=force:dot(forward),fy=force:dot(left),fz=force.z,
      speed=vx,alpha=math.deg(math.atan2(vy,vx)),omega=w,kappa=w*freeRadius/vx-1,
      rolling_radius=freeRadius,hub_height=window.z/t,camber_deg=math.deg(window.camber/t),
      heading_error_deg=math.deg(window.heading/t),seconds=t}
    window=nil
  end
  if step%200==0 then samples[#samples+1]={elapsed,index,hubVel:dot(forward),hubVel:dot(left),omega,center.z} end
  if step%1000==0 then jsonWriteFile(job.output..'/progress.json',{job_id=job.id,session_id=job.session_id,simulated_seconds=elapsed},false) end
end
return M
