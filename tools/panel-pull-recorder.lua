-- Installed only into the owned diagnostic profile by probe-panel-pull.py.
local baseStart, baseFinish, baseStep = start, finish, onPhysicsStep
local pullFile, elapsed, step, target, frame, face, direction, initial, previous, previousTime
local internal, cadLengths, groups, samples
local traceFile, traceIds
local shapeFile, surfaceIds
local localAxis

local function finite(x) return x == x and math.abs(x) < math.huge end
local function world(n) return position(byName[n].cid) end
local function frameCoordinates()
  local a,b,c = world(frame[1]),world(frame[2]),world(frame[3])
  assert((b-a):cross(c-a):length()>1e-10,'Degenerate chassis reference frame')
  local x = (b-a):normalized()
  local z = x:cross(c-a):normalized()
  local y = z:cross(x)
  local q = position(target)-a
  return vec3(q:dot(x),q:dot(y),q:dot(z)),x,y,z
end
local function edgeKey(a,b) return math.min(a,b)..'/'..math.max(a,b) end

-- Temporary actuator for native solver grip diagnostics. Never included in a vehicle export.
local nativeGrip, gripTelemetry
local function disableNativeGrip()
  if nativeGrip and nativeGrip.active then
    for _,axis in ipairs(nativeGrip.axes) do obj:setBeamSpringDamp(axis.cid,0,0,-1,-1) end
    nativeGrip.active=false
  end
end
local function initNativeGrip()
  nativeGrip={axes={},active=false,released=false,peak=0,observations=0,releasedObservations=0,releaseTime=0}
  local targetRest = vec3(v.data.nodes[target].pos)
  local directions = {}
  for _,name in ipairs(job.excitation.native_anchors) do
    local anchor=assert(byName[name],'Missing diagnostic grip anchor '..name)
    assert(anchor.fixed and anchor.collision==false and anchor.selfCollision~=true and anchor.staticCollision==false,'Grip anchor is not fixed and noncolliding')
    local found=nil
    for _,b in pairs(v.data.beams) do
      if b.id1==anchor.cid or b.id2==anchor.cid then
        assert(not found and (b.id1==target or b.id2==target),'Unexpected diagnostic grip connection')
        assert(b.beamSpring==0 and b.beamDamp==0 and not obj:beamIsBroken(b.cid),'Grip must compile inactive')
        found=b
      end
    end
    assert(found,'Missing native grip beam')
    local offset = vec3(anchor.pos)-targetRest
    for _,other in ipairs(directions) do
      assert(math.abs(offset:normalized():dot(other))<1e-5,'Native grip axes must be perpendicular at rest')
    end
    directions[#directions+1] = offset:normalized()
    local length=obj:getBeamRefLength(found.cid)
    assert(math.abs(length-job.excitation.helper_distance_m)<.00005,'Compiled grip length differs')
    nativeGrip.axes[#nativeGrip.axes+1]={cid=found.cid,anchor=anchor.cid,name=name,origin=position(anchor.cid)}
  end
  assert(#nativeGrip.axes==3,'Grip needs three native axes')
  gripTelemetry=assert(io.open(job.output..'/native-grip.csv','w'))
  gripTelemetry:write('time_s,active,cursor_m,net_native_n,fx_n,fy_n,fz_n,wx_m,wy_m,wz_m,cursor_x_m,cursor_y_m,cursor_z_m,force_x_axis_n,force_y_axis_n,force_z_axis_n,spring_n_m,damp_ns_m\n')
  jsonWriteFile(job.output..'/native-grip-identity.json',{job_id=job.id,session_id=job.session_id,target=target,anchors=job.excitation.native_anchors,beam_cids={nativeGrip.axes[1].cid,nativeGrip.axes[2].cid,nativeGrip.axes[3].cid},inactive_at_spawn=true},true)
end

local function moveNativeGrip(e,t,dt)
  local g=nativeGrip
  local _,x,y,z=frameCoordinates()
  localAxis=localAxis or vec3(direction:dot(x),direction:dot(y),direction:dot(z))
  local u=math.max(0,math.min(1,t/e.ramp_s))
  local travel=e.drag_m*u*u*(3-2*u)
  local cursorLocal=initial+localAxis*travel
  local cursor=world(frame[1])+x*cursorLocal.x+y*cursorLocal.y+z*cursorLocal.z
  local pos=position(target)
  local mass=obj:getNodeMass(target)
  -- Three independent axes, conservatively reserve a full per-axis share for any orientation.
  local k=math.min(e.grip_spring_n_m,.8*e.force_n/math.abs(e.drag_m),.2*mass/(3*dt*dt))
  local c=math.max(0,math.min(.3*math.sqrt(k*mass),(.4*mass/3-k*dt*dt)/(2*dt)))
  local force=vec3(0,0,0)
  local loads={}
  -- Observe the forces already integrated by the native solver; never feed them back as actuator forces.
  for i,axis in ipairs(g.axes) do
    local a=position(axis.anchor)
    assert((a-axis.origin):length()<.0001,'Diagnostic fixed anchor moved')
    local springForce,dampingForce=obj:getBeamStressDamp(axis.cid)
    loads[i]=springForce+(dampingForce or 0)
    force=force+(a-pos):normalized()*loads[i]
  end
  local measured=force:length()
  if not finite(measured) then disableNativeGrip();finish('failed','Nonfinite native grip load');return 0,0 end
  g.peak=math.max(g.peak,measured)
  local exceeded=measured>e.force_n
  if exceeded then
    disableNativeGrip()
  elseif t<e.duration_s then
    local enable=not g.active
    g.active=true -- Finalization can disarm every axis even if an API call fails partway.
    for _,axis in ipairs(g.axes) do
      local length=(position(axis.anchor)-cursor):length()
      assert(length>.5*e.helper_distance_m and length<2*e.helper_distance_m,'Grip left its supported geometry')
      obj:setBeamLength(axis.cid,length)
      if enable then obj:setBeamSpringDamp(axis.cid,k,c,-1,-1) end
    end
    g.observations=g.observations+1
  else
    if g.active then disableNativeGrip();g.released=true end
    travel=0
    cursor=pos
    if t>e.duration_s+.01 then
      g.releasedObservations=g.releasedObservations+1
      if measured>.05 then finish('failed','Released native grip retained load');return 0,0 end
      g.releaseTime=g.releaseTime+dt
    end
  end
  gripTelemetry:write(string.format('%.9g,%d,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g\n',elapsed,g.active and 1 or 0,travel,measured,force.x,force.y,force.z,pos.x,pos.y,pos.z,cursor.x,cursor.y,cursor.z,loads[1],loads[2],loads[3],k,c))
  if step%100==0 then gripTelemetry:flush() end
  if exceeded then finish('failed','Native grip force ceiling exceeded') end
  return measured,travel
end

local function fastenerCount(group,t)
  if group.point then return vehicleharness_mountCouplers.count(group.point,t) end
  local broken=0
  for _,cid in ipairs(group.beams) do if obj:beamIsBroken(cid) then broken=broken+1 end end
  return broken
end
local function fastenerState(group)
  if group.point then return vehicleharness_mountCouplers.state(group.point) end
  return {broken=fastenerCount(group),total=#group.beams}
end
start = function(value)
  baseStart(value)
  if not running then return end
  local e=job.excitation
  elapsed,step,samples=0,0,0
  direction,initial,previous,previousTime=nil,nil,nil,nil
  localAxis=nil
  target=assert(byName[e.node]).cid
  frame,face=e.frame,e.face
  local members,byEdge={},{}
  for _,n in ipairs(e.members) do members[assert(byName[n]).cid]=true end
  internal,cadLengths,groups={},{},{}
  local couplers
  for _,mount in ipairs(e.fasteners) do
    local group={id=mount.id,name=mount.name,beams={},expected=#mount.edges}
    if mount.representation=='point_coupler' then
      if not couplers then
        extensions.load('vehicleharness/mountCouplers')
        couplers=vehicleharness_mountCouplers
        couplers.reset()
      end
      group.point=couplers.bind(mount,byName)
    else
      assert(group.expected>0,'Panel fastener has no physical connectors: '..mount.name)
    end
    groups[#groups+1]=group
    for _,edge in ipairs(mount.edges) do
      local key=edgeKey(byName[edge[1]].cid,byName[edge[2]].cid)
      assert(not byEdge[key],'Duplicated panel fastener edge')
      byEdge[key]=group
    end
  end
  for _,beam in pairs(v.data.beams) do
    local group=byEdge[edgeKey(beam.id1,beam.id2)]
    if group then group.beams[#group.beams+1]=beam.cid end
    if members[beam.id1] and members[beam.id2] then
      internal[#internal+1]=beam.cid
      cadLengths[beam.cid]=(vec3(v.data.nodes[beam.id1].pos)-vec3(v.data.nodes[beam.id2].pos)):length()
      assert(cadLengths[beam.cid]>0,'Coincident panel beam endpoints')
    end
  end
  for _,group in ipairs(groups) do
    assert(#group.beams==group.expected,'Native bolt inventory differs for '..group.name)
  end
  if e.drag_m then initNativeGrip() end
  assert(#internal>0,'Panel has no internal beams')
  pullFile=assert(io.open(job.output..'/panel-pull.csv','w'))
  pullFile:write('time_s,force_n,target_displacement_m,target_relative_speed_m_s,max_panel_beam_engineering_strain,broken_panel_beams,broken_mount_beams,commanded_travel_m,max_beam_strain_from_cad\n')
  surfaceIds={}
  for _,name in ipairs(e.surface) do surfaceIds[#surfaceIds+1]=assert(byName[name]).cid end
  shapeFile=assert(io.open(job.output..'/panel-shape.csv','w'))
  shapeFile:write('time_s,node_index,x_m,y_m,z_m\n')
  if e.trace then
    traceIds={}
    for _,name in ipairs(e.trace.nodes) do traceIds[#traceIds+1]=assert(byName[name]).cid end
    traceFile=assert(io.open(job.output..'/panel-trace.csv','w'))
    traceFile:write('time_s,node_index,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s\n')
  end
end

finish = function(state,reason)
  disableNativeGrip()
  if nativeGrip then
    jsonWriteFile(job.output..'/native-grip-release.json',{job_id=job.id,session_id=job.session_id,
      released=nativeGrip.released,peak_n=nativeGrip.peak,active_steps=nativeGrip.observations,
      zero_load_release_steps=nativeGrip.releasedObservations,verified_release_s=nativeGrip.releaseTime},true)
    nativeGrip=nil
  end
  if gripTelemetry then gripTelemetry:close();gripTelemetry=nil end

  if shapeFile then shapeFile:close();shapeFile=nil end
  if traceFile then traceFile:flush();traceFile:close();traceFile=nil end
  if pullFile then
    pullFile:flush()
    pullFile:close()
    pullFile=nil
    local results={}
    for _,group in ipairs(groups) do
      local observation=fastenerState(group)
      observation.id=group.id;observation.name=group.name;observation.first_observed_s=group.first
      results[#results+1]=observation
    end
    jsonWriteFile(job.output..'/panel-fasteners.json',{
      job_id=job.id,session_id=job.session_id,status=state,samples=samples,fasteners=results,
      applied_axis_world=direction and {direction.x,direction.y,direction.z} or nil
    },true)
  end
  baseFinish(state,reason)
end

onPhysicsStep = function(dt)
  if running and traceFile then
    local t=elapsed+dt
    local limits=job.excitation.trace.window
    if t>=limits[1] and t<=limits[2] then
      for index,cid in ipairs(traceIds) do
        local p=position(cid)
        local v=obj:getNodeVelocityVector(cid)
        traceFile:write(string.format('%.10g,%d,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g\n',
          t,index-1,p.x,p.y,p.z,v.x,v.y,v.z))
      end
      if step%100==0 then traceFile:flush() end
    end
  end
  baseStep(dt)
  if not running then return end
  elapsed,step=elapsed+dt,step+1
  if step%100==0 then
    for index,cid in ipairs(surfaceIds) do
      local p=position(cid)
      shapeFile:write(string.format('%.10g,%d,%.12g,%.12g,%.12g\n',elapsed,index-1,p.x,p.y,p.z))
    end
  end
  local e=job.excitation
  local t=elapsed-e.start_s
  if t<0 then return end
  if not direction then
    local normal=(world(face[2])-world(face[1])):cross(world(face[3])-world(face[1]))
    assert(finite(normal:length()) and normal:length()>1e-12,'Collapsed panel face at start of pull')
    direction=normal:normalized()*e.sign
    initial=frameCoordinates()
    previous,previousTime=initial,elapsed
  end
  local force,travel=0,0
  if e.drag_m then
    force,travel=moveNativeGrip(e,t,dt)
    if not running then return end
  else
    local ramp=math.max(0,math.min(1,t/e.ramp_s,(e.duration_s-t)/e.ramp_s))
    force=e.force_n*ramp*ramp*(3-2*ramp)
    if force~=0 then obj:applyForceVector(target,direction*force) end
  end
  if step%10~=0 or elapsed<=previousTime then return end
  local q=frameCoordinates()
  local speed=(q-previous):length()/(elapsed-previousTime)
  local displacement=(q-initial):length()
  local strain,cadStrain,brokenPanel,brokenMount=0,0,0,0
  for _,cid in ipairs(internal) do
    if obj:beamIsBroken(cid) then
      brokenPanel=brokenPanel+1
    else
      local rest=obj:getBeamRestLength(cid)
      local length=obj:getBeamLength(cid)
      if not finite(rest) or rest<=0 or not finite(length) then
        finish('failed','Invalid internal panel beam length')
        return
      end
      strain=math.max(strain,math.abs(length/rest-1))
      cadStrain=math.max(cadStrain,math.abs(length/cadLengths[cid]-1))
    end
  end
  for _,group in ipairs(groups) do
    local count=fastenerCount(group,elapsed)
    brokenMount=brokenMount+count
    if count>0 then group.first=group.first or elapsed end
  end
  if not finite(speed) or not finite(displacement) or not finite(strain) then
    finish('failed','Nonfinite panel pull response')
    return
  end
  pullFile:write(string.format('%.9g,%.9g,%.9g,%.9g,%.9g,%d,%d,%.9g,%.9g\n',elapsed,force,displacement,speed,strain,brokenPanel,brokenMount,travel,cadStrain))
  samples=samples+1
  previous,previousTime=q,elapsed
  if step%100==0 then pullFile:flush() end
  if speed>100 then finish('failed','Panel target relative speed exceeded 100 m/s') end
end
