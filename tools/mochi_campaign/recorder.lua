local M={}
local job,elapsed,steps,epoch,stable,integral,nodes,rows,inputNow
local function xyz(v) return {v.x,v.y,v.z} end
local function damage()
  local b,k=0,0
  for _,r in pairs(v.data.beams) do if obj:beamIsBroken(r.cid) then b=b+1 end end
  for _,r in pairs(v.data.torsionbars or {}) do if obj:torsionbarIsBroken(r.cid) then k=k+1 end end
  return {beams=b,bars=k}
end
local function finish(state,reason)
  jsonWriteFile(job.output..'/drive.json',{id=job.id,session=job.session_id,epoch=epoch,rows=rows},false)
  jsonWriteFile(job.output..'/completion.json',{job_id=job.id,session_id=job.session_id,status=state,reason=reason,t=elapsed,damage=damage()},false)
  obj:queueGameEngineLua(string.format("vehicleharness_bridge.completed(%q,%q,%q)",state,reason,job.id))
  job=nil
end
function M.checkSpawn(j)
  job=j;elapsed=0;steps=0;stable=0;integral=0;epoch=nil;nodes={};rows={};inputNow={0,0,1}
  local names={}
  for _,n in pairs(v.data.nodes) do if n.name then names[n.name]=n.cid end end
  for _,n in ipairs(j.names) do nodes[n]=assert(names[n],n) end
  for _,n in ipairs({'throttle','steering','brake','parkingbrake'}) do input.allowedInputSources[n]={cadHarness=true} end
  controller.mainController.setGearboxMode('realistic');controller.mainController.shiftToGearIndex(2);electrics.setIgnitionLevel(3)
  obj:setSleepingEnabled(false);enablePhysicsStepHook()
end
local function trim(speed,dt)
  local e=job.case.speed-speed
  local nextI=math.max(-1,math.min(1,integral+.25*e*dt))
  local u=.6*e+nextI
  if math.abs(u)<=1 or u*e<0 then integral=nextI end
  u=math.max(-1,math.min(1,.6*e+integral))
  return math.max(0,u),math.max(0,-u)*.5
end
function M.updateGFX(dt)
  if not job then return end
  local speed=obj:getVelocity():dot(obj:getDirectionVector())
  local steer,gas,brake=0,0,1
  if elapsed>1 and elapsed<1.3 then electrics.setIgnitionLevel(2) end
  if elapsed>=2 then
    if not epoch then
      if job.case.speed==0 then epoch=elapsed
      else
        gas,brake=trim(speed,dt)
        stable=math.abs(speed-job.case.speed)<(job.case.entry_band_m_s or .25) and stable+dt or 0
        if stable>=(job.case.entry_hold_s or .35) then epoch=elapsed end
      end
    end
    if epoch then
      for _,p in ipairs(job.case.inputs) do
        if elapsed-epoch>=p[1] then steer,gas,brake=p[2],p[3],p[4] end
      end
      if job.case.maintain then gas,brake=trim(speed,dt) end
    end
  end
  inputNow={steer,gas,brake}
  for k,value in pairs({steering=steer,throttle=gas,brake=brake,parkingbrake=0}) do input.event(k,value,'FILTER_AI',nil,nil,nil,'cadHarness') end
end
function M.onPhysicsStep(dt)
  if not job then return end
  elapsed=elapsed+dt;steps=steps+1
  if steps%80==1 then
    local pts,w={},{}
    local origin=obj:getPosition()
    -- Preserve the origin-relative coordinates at the current physics tick.
    for n,id in pairs(nodes) do pts[n]=xyz(obj:getAbsNodePosition(id)-origin) end
    for _,wd in pairs(wheels.wheels) do
      w[wd.name]={normal=wd.downForceRaw,omega=wd.angularVelocity*wd.wheelDir,slip=wd.lastSlip,sideSlip=wd.lastSideSlip,
        torque=wd.propulsionTorque*wd.wheelDir,brake=wd.brakingTorque,material=wd.contactMaterialID1,otherMaterial=wd.contactMaterialID2}
    end
    local eng=powertrain.getDevice('mainEngine');local cvt=powertrain.getDevice('gearbox')
    rows[#rows+1]={t=elapsed,p=pts,origin=xyz(origin),velocity=xyz(obj:getVelocity()),forward=xyz(obj:getDirectionVector()),up=xyz(obj:getDirectionVectorUp()),
      wheels=w,input=inputNow,applied={electrics.values.steering_input,electrics.values.throttle,electrics.values.brake},
      damage=damage(),rpm=eng.outputAV1*9.5492966,ratio=cvt.gearRatio}
  end
  if steps%1000==0 then jsonWriteFile(job.output..'/progress.json',{job_id=job.id,session_id=job.session_id,simulated_seconds=elapsed},false) end
  if epoch and elapsed-epoch>=job.case.duration then finish('completed','');return end
  if elapsed>=job.duration then finish('failed','Entry condition not reached') end
end
return M
