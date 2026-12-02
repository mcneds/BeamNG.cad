-- Injected into the owned vehicle recorder. Forces use world coordinates.
local loadFile, loadTime, loadSteps, loadMarkers, lateral
local integrals, filteredVelocity, pinZ
local priorStart = start
start = function(value)
  priorStart(value)
  if not running then return end
  controller.mainController.shiftToGearIndex(0)
  local e = job.excitation
  loadTime, loadSteps, loadMarkers = 0, 0, {}
  integrals = {FL=0,FR=0,RL=0,RR=0}
  filteredVelocity = {FL=0,FR=0,RL=0,RR=0}
  pinZ = position(byName[e.supports[1]].cid).z
  local function mark(name) loadMarkers[name] = byName[name].cid end
  for _, name in ipairs(e.supports) do mark(name) end
  for _, corner in ipairs({'FL','FR'}) do
    local wheel = job.manifest.wheels[corner]
    mark(wheel.nodes.axis_in)
    mark(wheel.nodes.axis_out)
    for _, name in pairs(wheel.hardpoint_nodes) do mark(name) end
  end
  for _, name in ipairs(job.manifest.steering_contract.housing_nodes) do mark(name) end
  lateral = (position(byName[e.supports[1]].cid) - position(byName[e.supports[2]].cid)):normalized()
  assert(math.abs(lateral.z) < .001, 'Suspended fixture must start level')
  loadFile = assert(io.open(job.output..'/wheel-load.jsonl','w'))
  loadFile:write(jsonEncode({job_id=job.id, session_id=job.session_id})..'\n')
end
local priorFinish = finish
finish = function(state, reason)
  if loadFile then loadFile:close(); loadFile=nil end
  priorFinish(state, reason)
end
local function smooth(x)
  x = math.max(0, math.min(1, x))
  return x*x*(3-2*x)
end
local function xyz(v) return {v.x,v.y,v.z} end
local priorStep = onPhysicsStep
onPhysicsStep = function(dt)
  priorStep(dt)
  if not running then return end
  loadTime, loadSteps = loadTime+dt, loadSteps+1
  local e = job.excitation
  local elapsed = loadTime-e.settle_s
  local block = math.max(0, math.min(#e.levels, math.floor(elapsed/e.block_s)+1))
  local force, moment = 0, 0
  if block > 0 then
    local prev = e.levels[block-1] or {0,0}
    local ramp = e.ramp_by_block_s and e.ramp_by_block_s[block] or e.ramp_s
    local blend = smooth((elapsed-(block-1)*e.block_s)/ramp)
    force = prev[1]+blend*(e.levels[block][1]-prev[1])
    moment = prev[2]+blend*(e.levels[block][2]-prev[2])
  end
  local bias = e.bias_n*smooth(loadTime/3)
  local record
  local vertical, heightError = {}, {}
  for _, corner in ipairs({'FL','FR','RL','RR'}) do
    local pair = job.manifest.wheels[corner].nodes
    local a,b = byName[pair.axis_in].cid, byName[pair.axis_out].cid
    local weight = e.fractions[corner]
    local support = bias
    if e.travel_m then
      local hubZ = position(a).z*(1-weight)+position(b).z*weight
      local targetZ = pinZ+e.hub_z_above_support_m[corner]+e.travel_m[corner]*smooth(loadTime/3)
      local velZ = obj:getNodeVelocityVector(a).z*(1-weight)+obj:getNodeVelocityVector(b).z*weight
      -- A spindle controller acts on hub motion. Filter axial-node vibrations before velocity feedback.
      filteredVelocity[corner] = filteredVelocity[corner] + dt/(e.height_velocity_filter_s+dt)*(velZ-filteredVelocity[corner])
      local error = targetZ-hubZ
      local proposed = integrals[corner]+e.height_i_n_ms*error*dt
      local demand = bias+e.height_k_n_m*error-e.height_c_ns_m*filteredVelocity[corner]+proposed
      support = math.max(-e.vertical_limit_n, math.min(e.vertical_limit_n,demand))
      if math.abs(demand)<=e.vertical_limit_n or (demand-support)*error<=0 then
        integrals[corner]=proposed
      end
      heightError[corner]=error
    end
    vertical[corner]=support
    local total, couple = vec3(0,0,support), vec3(0,0,0)
    if corner == e.corner then
      local d = position(b)-position(a)
      local square = d.x*d.x+d.y*d.y
      assert(square>.0001,'Collapsed horizontal axle span')
      total = total+lateral*force
      couple = vec3(-d.y,d.x,0)*(moment/square)
    end
    local first, second = total*(1-weight)-couple, total*weight+couple
    obj:applyForceVector(a,first)
    obj:applyForceVector(b,second)
    local sampleSteps = e.sample_seconds and math.max(1,math.floor(e.sample_seconds/dt+.5)) or 40
    if loadSteps%sampleSteps==0 and corner==e.corner then
      record={t=loadTime, block=block, bias_n=support, lateral_n=force, yaw_nm=moment,
              force_in=xyz(first), force_out=xyz(second), points={}}
      for name,cid in pairs(loadMarkers) do record.points[name]=xyz(position(cid)) end
    end
  end
  if record then
    record.vertical_n=vertical
    record.height_error_m=heightError
    loadFile:write(jsonEncode(record)..'\n')
  end
end
