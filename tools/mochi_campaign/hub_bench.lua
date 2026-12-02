local M={}
local job,t,step,ids,rows,beams,plateaus,bars
function M.checkSpawn(j)
  job=j;t=0;step=0;ids={};rows={};beams={};plateaus={};bars={}
  local named={}
  for _,n in pairs(v.data.nodes) do if n.name then named[n.name]=n.cid end end
  for _,n in ipairs(j.names) do ids[n]=assert(named[n]) end
  for _,beam in pairs(v.data.beams) do
    local first=v.data.nodes[beam.id1].name
    local second=v.data.nodes[beam.id2].name
    if first and second then
      beams[#beams+1]={id=beam.cid,first=first,second=second,type=beam.beamType,
                       spring=beam.beamSpring,precompression=beam.beamPrecompression}
    end
  end
  for _,bar in pairs(v.data.torsionbars or {}) do
    local names={}
    for _,id in ipairs({bar.id1,bar.id2,bar.id3,bar.id4}) do
      names[#names+1]=v.data.nodes[id].name
    end
    bars[#bars+1]={id=bar.cid,names=names,spring=bar.spring}
  end
  controller.mainController.setGearboxMode('realistic')
  controller.mainController.shiftToGearIndex(0)
  electrics.setIgnitionLevel(0)
  for _,name in ipairs({'throttle','brake','parkingbrake'}) do
    input.allowedInputSources[name]={cadHarness=true}
  end
  obj:setSleepingEnabled(false);enablePhysicsStepHook()
end

function M.updateGFX()
  if not job then return end
  for _,name in ipairs({'throttle','brake','parkingbrake'}) do
    input.event(name,0,'FILTER_AI',nil,nil,nil,'cadHarness')
  end
end
function M.onPhysicsStep(dt)
  if not job then return end
  t=t+dt;step=step+1
  local level=math.floor(t/4)+1
  if level>#job.loads then
    jsonWriteFile(job.output..'/hubs.json',{rows=rows,beams=beams,plateaus=plateaus,bars=bars},false)
    jsonWriteFile(job.output..'/completion.json',{job_id=job.id,session_id=job.session_id,status='completed',reason=''},false)
    obj:queueGameEngineLua(string.format("vehicleharness_bridge.completed('completed','',%q)",job.id));job=nil;return
  end
  local up=obj:getDirectionVectorUp();local reactions={}
  for k=1,#job.stations do reactions[k]=0 end
  local blend=math.min(1,(t%4)/.5)
  for i,load in ipairs(job.loads[level]) do
    local previous=level>1 and job.loads[level-1][i] or load
    local force=previous+(load-previous)*blend
    for _,n in ipairs(job.axes[i]) do obj:applyForceVector(ids[n],up*(force*.5)) end
    for k,w in ipairs(job.weights[i]) do reactions[k]=reactions[k]-force*w end
  end
  for k,n in ipairs(job.stations) do
    obj:applyForceVector(ids[n],up*reactions[k]-obj:getNodeVelocityVector(ids[n])*30)
  end
  if step%80==1 then
    local p={};local contact=0;local broken=false
    for n,id in pairs(ids) do local a=obj:getNodePosition(id);p[n]={a.x,a.y,a.z} end
    for _,w in pairs(wheels.wheels) do contact=contact+(w.downForceRaw or 0) end
    for _,b in pairs(v.data.beams) do if obj:beamIsBroken(b.cid) then broken=true;break end end
    for _,b in pairs(v.data.torsionbars or {}) do if obj:torsionbarIsBroken(b.cid) then broken=true;break end end
    rows[#rows+1]={level=level,t=t,p=p,contact=contact,broken=broken,altitude=obj:getPosition().z}
    if t%4>=3.7 and not plateaus[level] then
      local stresses={}
      for i,beam in ipairs(beams) do
        stresses[i]={obj:getBeamStressDamp(beam.id),obj:getBeamLength(beam.id),obj:getBeamRefLength(beam.id)}
      end
      local angles={}
      for i,bar in ipairs(bars) do angles[i]=obj:getTorsionbarAngle(bar.id) end
      local drive={}
      for _,w in pairs(wheels.wheels) do
        drive[w.name]={w.propulsionTorque,w.brakingTorque,w.angularVelocity}
      end
      local gearbox=powertrain.getDevice('gearbox')
      plateaus[level]={t=t,stresses=stresses,angles=angles,drive=drive,gearbox=gearbox.mode}
    end
  end
  if step%1000==0 then jsonWriteFile(job.output..'/progress.json',{job_id=job.id,session_id=job.session_id,simulated_seconds=t},false) end
end
return M
