-- Fixed axial fixture. Drive the free 20 kg pins equally about their midpoint.
-- Record the measured span and reaction at B before applying this tick's forces.
local M={}
local step
function M.onPhysicsStep(dt) if step then step(dt) end end
function M.start(job)
  local ids,beams,start={},{},{}
  for _,n in pairs(v.data.nodes) do
    ids[n.name]=n.cid
    start[n.name]=obj:getAbsNodePosition(n.cid)
  end
  for _,b in pairs(v.data.beams) do if b.name then beams[b.name]=b.cid end end
  local f=assert(io.open(job.output..'/telemetry.csv','w'))
  f:write('tick,time,case,target,span,velocity,stress,damp,pull,broken\n')
  local t,tick=0,0
  local function target(x)
    if x<1 then return .4-.1*x end
    if x<2 then return .30 end
    if x<4 then return .30+.085*(x-2) end
    if x<5 then return .47 end
    if x<6 then return .47-.08*(x-5) end
    if x<7 then return .39 end
    if x<8 then return .39+.1*(x-7) end
    if x<9 then return .49 end
    return math.max(.35,.49-.14*(x-9))
  end
  step=function(dt)
    if not f then return end
    tick=tick+1;t=t+dt
    local goal=target(t)
    for _,c in ipairs(job.cases) do
      local a,b=ids[c.a],ids[c.b]
      local initial=start[c.b]-start[c.a]
      local axis=initial:normalized()
      local separation=obj:getAbsNodePosition(b)-obj:getAbsNodePosition(a)
      local velocity=(obj:getNodeVelocityVector(b)-obj:getNodeVelocityVector(a)):dot(axis)
      for _,key in ipairs({c.a,c.b}) do
        local id=ids[key]
        local delta=start[key]+axis*((id==a and -.5 or .5)*(goal-initial:length()))-obj:getAbsNodePosition(id)
        local force=delta*400000-obj:getNodeVelocityVector(id)*5500
        if id==b then
          local beam=assert(beams[c.name])
          f:write(string.format('%d,%.8f,%s,%.8f,%.9f,%.9f,%.7f,%.7f,%.7f,%s\n',tick,t,c.case,goal,separation:length(),velocity,obj:getBeamStress(beam),obj:getBeamStressDamp(beam),force:dot(axis),tostring(obj:beamIsBroken(beam))))
        end
        obj:applyForceVector(id,force)
      end
    end
    if tick%1000==0 then jsonWriteFile(job.output..'/progress.json',{job_id=job.id,session_id=job.session_id,simulated_seconds=t},false) end
    if t>=job.duration then
      f:close();f=nil
      jsonWriteFile(job.output..'/completion.json',{job_id=job.id,session_id=job.session_id,status='completed',simulated_seconds=t},true)
      obj:queueGameEngineLua(string.format('vehicleharness_bridge.completed(%q,%q,%q)','completed','',job.id))
    end
  end

  enablePhysicsStepHook();obj:setSleepingEnabled(false)
end
return M
