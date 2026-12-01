local M={}
local job,elapsed,steps,beams,impact,firstSet,firstBreak,rows,last
function M.checkSpawn(j)
  job=j;elapsed=0;steps=0;beams={};impact=nil;firstSet=nil;firstBreak=nil;rows={};last=nil
  local allowed={}
  for _,n in ipairs(j.names) do allowed[n]=true end
  for _,b in pairs(v.data.beams) do
    local n=v.data.nodes[b.id1].name;local m=v.data.nodes[b.id2].name
    if n and m and allowed[n] and allowed[m] then
      beams[#beams+1]={id=b.cid,pair=n..'/'..m,initial=obj:getBeamDebugDeformation(b.cid)}
    end
  end
  assert(#beams>0,'No structural witness beams')
  obj:setSleepingEnabled(false);enablePhysicsStepHook()
end
function M.onPhysicsStep(dt)
  if not job then return end
  elapsed=elapsed+dt;steps=steps+1
  local load=0
  for _,w in pairs(wheels.wheels) do load=load+(w.downForceRaw or 0) end
  local vz=obj:getVelocity().z
  if not impact and load>100 then impact={t=elapsed,speed_down=-(last or vz)} end
  last=vz
  if steps%40==0 then
    local peak,broken,id,bid=0,0,'',''
    for _,b in ipairs(beams) do
      if obj:beamIsBroken(b.id) then broken=broken+1;bid=b.pair
      else
        local delta=math.abs(obj:getBeamDebugDeformation(b.id)-b.initial)
        if delta>peak then peak=delta;id=b.pair end
      end
    end
    local bars=0
    for _,b in pairs(v.data.torsionbars or {}) do if obj:torsionbarIsBroken(b.cid) then bars=bars+1 end end
    if broken+bars>0 and not firstBreak then firstBreak={t=elapsed,node_pair=bid,beams=broken,bars=bars} end
    if peak>=.002 and not firstSet then firstSet={t=elapsed,node_pair=id,relative_change=peak} end
    rows[#rows+1]={t=elapsed,vz=vz,load=load,set=peak,pair=id,broken=broken,bars=bars}
  end
  if steps%1000==0 then jsonWriteFile(job.output..'/progress.json',{job_id=job.id,session_id=job.session_id,simulated_seconds=elapsed},false) end
  if elapsed>=5 then
    jsonWriteFile(job.output..'/landing.json',{witnesses=#beams,first_set=firstSet,first_break=firstBreak,impact=impact,rows=rows},false)
    jsonWriteFile(job.output..'/completion.json',{job_id=job.id,session_id=job.session_id,status='completed',reason=''},false)
    obj:queueGameEngineLua(string.format("vehicleharness_bridge.completed('completed','',%q)",job.id));job=nil
  end
end
return M
