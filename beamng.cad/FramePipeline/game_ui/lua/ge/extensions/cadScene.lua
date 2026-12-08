local M = {}
local folder = "/settings/cad-scene/"
local request, phase, timer, simTime, reply
local owned, instances, samples = {}, {}, {}
local function xyz(p) return {p.x,p.y,p.z} end
local function notify()
  guihooks.trigger("CadSceneState", {state=phase, reason=reply.reason, map=reply.map, vehicles=reply.vehicles})
end
local function finish(state, reason)
  phase=state
  reply.state,reply.reason=state,reason
  local filename=request.owned and "reply.json" or ("scene-"..request.sessionId:gsub("%W","")..".json")
  jsonWriteFile(folder..filename, reply, true)
  notify()
end
local function clearOwned()
  for id,session in pairs(owned) do
    local object=scenetree.findObjectById(id)
    if object and object:getDynDataFieldbyName("cadSceneOwner",0)==session then object:delete() end
  end
  owned,instances,samples={},{},{}
end
local function claim(object)
  object:setDynDataFieldbyName("cadSceneOwner",0,request.sessionId)
  owned[object:getID()]=request.sessionId
end
local function vector(v,n)
  if type(v)~="table" or #v~=n then return false end
  for _,x in ipairs(v) do if type(x)~="number" or x~=x or math.abs(x)==math.huge then return false end end
  return true
end
local function validate(plan)
  assert(plan.version==1 and type(plan.map)=="string" and plan.map:match("^[%w_%-]+$"),"Invalid map")
  assert(type(plan.vehicles)=="table" and #plan.vehicles>0,"Select a vehicle")
  assert(type(plan.seconds)=="number" and plan.seconds>0 and plan.seconds<math.huge,"Invalid recording duration")
  for _,v in ipairs(plan.vehicles) do
    assert(type(v.model)=="string" and v.model:match("^[%w_%-]+$") and vector(v.position,3),"Invalid vehicle")
    assert(type(v.revision)=="string" and #v.revision==64 and v.revision:match("^[a-f0-9]+$"),"Missing revision")
  end
  for _,p in ipairs(plan.primitives or {}) do
    assert(p.kind=="box" and vector(p.position,3) and vector(p.size,3),"Invalid box")
    for _,x in ipairs(p.size) do assert(x>0,"Invalid box size") end
  end
end
local function begin(plan,ownedSession)
  validate(plan)
  clearOwned()
  request=plan
  request.owned=ownedSession
  if not ownedSession then request.sessionId=Engine.generateUUID() end
  phase,timer,simTime="loading",0,0
  reply={version=1,sessionId=request.sessionId,vehicles={},primitives={}}
  if getCurrentLevelIdentifier()~=plan.map or worldReadyState~=2 then
    freeroam_freeroam.startFreeroam("/levels/"..plan.map.."/main.level.json",nil,nil,false)
  end
end
function M.setup(plan)
  local ok,err=pcall(begin,plan,false)
  if not ok then guihooks.trigger("CadSceneState",{state="failed",reason=tostring(err)}) end
end
function M.onExtensionLoaded() setExtensionUnloadMode(M,"manual") end
local function spawn()
  reply.map=getCurrentLevelIdentifier()
  reply.physicsHz=be:getPhysicsFrequency()
  reply.renderer=Engine.Render.getAdapterType()
  local primitives=require("util/trackBuilder/proceduralPrimitives")
  for index,box in ipairs(request.primitives or {}) do
    local mesh=createObject("ProceduralMesh")
    mesh:registerObject("cadBox_"..request.sessionId:gsub("%W","").."_"..index)
    claim(mesh)
    scenetree.MissionGroup:add(mesh.obj)
    mesh:createMesh({{primitives.createCube(vec3(box.size),"track_editor_A_border")}})
    mesh:setPosition(vec3(box.position))
    table.insert(reply.primitives,{id=mesh:getID(),kind="box",position=xyz(mesh:getPosition()),size=box.size})
  end
  if #(request.primitives or {})>0 then be:reloadCollision() end
  for index,v in ipairs(request.vehicles) do
    local car=core_vehicles.spawnNewVehicle(v.model,{config="/vehicles/"..v.model.."/base.pc",
      pos=vec3(v.position),rot=quat(0,0,0,1),autoEnterVehicle=false,cling=false,safeSpawn=false,canSpawnAnotherVehicleCheck=false})
    assert(car,"Vehicle spawn failed")
    local id=car:getID()
    claim(car)
    instances[index]=id
    car:queueLuaCommand("extensions.load('cadTune');extensions.cadTune.sceneObserve("..
        serialize(request.sessionId)..","..tostring(index)..")")
  end
  phase,timer="attesting",0
end
function M.observe(session,index,observed)
  if not request or session~=request.sessionId or not instances[index] then return end
  local expected=request.vehicles[index]
  if not observed or observed.vehicleId~=instances[index] or observed.revision~=expected.revision then
    finish("failed","Spawned vehicle identity differs from requested revision")
    return
  end
  observed.vehicleSessionId=session.."/"..observed.vehicleId
  observed.model=be:getObjectByID(observed.vehicleId).JBeam
  reply.vehicles[index]=observed
end
local function update(dt,dtSim)
  if not request and core_modmanager.isReady() and FS:fileExists(folder.."request.json") then
    begin(jsonReadFile(folder.."request.json"),true)
  elseif request and request.owned and FS:fileExists("/settings/vehicle_harness/control.json") then
    local control=jsonReadFile("/settings/vehicle_harness/control.json")
    if control and control.session_id==request.sessionId and control.action=="quit" then shutdown(0);return end
  end
  if not request or phase=="completed" or phase=="failed" then return end
  timer=timer+dt
  if phase=="loading" then
    if worldReadyState==2 and getCurrentLevelIdentifier()==request.map then spawn() end
  elseif phase=="attesting" then
    for i=1,#request.vehicles do if not reply.vehicles[i] then
      if timer>45 then finish("failed","Vehicle did not acknowledge the request") end
      return
    end end
    phase,timer="recording",0
  elseif phase=="recording" and dtSim>0 then
    simTime=simTime+dtSim
    for i,id in ipairs(instances) do
      local car=be:getObjectByID(id)
      assert(car and car:getDynDataFieldbyName("cadSceneOwner",0)==request.sessionId,"Recorded vehicle was retired")
      samples[i]=samples[i] or {}
      table.insert(samples[i],{t=simTime,position=xyz(car:getPosition()),velocity=xyz(car:getVelocity())})
    end
    if simTime>=request.seconds then
      reply.samples=samples
      finish("completed")
    end
  end
end
function M.onUpdate(dtReal,dtSim)
  local ok,err=pcall(update,dtReal,dtSim)
  if not ok and request and phase~="failed" then finish("failed",tostring(err)) end
end
function M.onExtensionUnloaded() clearOwned() end
return M
