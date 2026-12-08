-- Exercise the UI's public GE commands against a real spawned vehicle.
local M = {}
local phase, elapsed, tick = "startup", 0, 0
local dir = "/settings/cad-variants/"
local plan, child, phaseStart
local api

local function move(nextPhase)
  phase = nextPhase
  phaseStart = elapsed
  jsonWriteFile(dir .. "probe-status.json",{phase=phase,seconds=elapsed},true)
end

function M.onExtensionLoaded()
  setExtensionUnloadMode(M,"manual")
  plan=jsonReadFile(dir .. "probe-plan.json")
end

local function update(dt)
  elapsed=elapsed+dt
  tick=tick+dt
  if tick < 1 then return end
  tick=0
  if api then
    local state=api.state()
    jsonWriteFile(dir .. "probe-status.json",{phase=phase,seconds=elapsed,message=state.message,loaded=state.loaded},true)
    if elapsed-phaseStart > (phase=="save" and 420 or 75) then error("Timed out during "..phase..": "..tostring(state.message)) end
  end
  if phase=="startup" and elapsed>2 then core_modmanager.enableModsAfterUpdate(); move("mods")
  elseif phase=="mods" and core_modmanager.isReady() then
    move("world"); freeroam_freeroam.startFreeroam("/levels/smallgrid/main.level.json",nil,nil,false)
  elseif phase=="world" and worldReadyState==2 then
    extensions.load("cadVariant")
    api=assert(extensions.cadVariant,"CAD variant extension failed to load")
    core_environment.setGravity(0)
    core_vehicles.spawnNewVehicle(plan.model,{config="/vehicles/"..plan.model.."/"..plan.config,
      pos=vec3(0,0,2),autoEnterVehicle=true,cling=false,safeSpawn=false,canSpawnAnotherVehicleCheck=false})
    move("parent")
  elseif phase=="parent" then
    local state=api.state()
    if state.loaded and state.loaded.revision==plan.parent then
      jsonWriteFile(dir .. "observed-parent.json",state.loaded,true)
      api.tune(plan.ratio)
      move("preview")
    else api.inspect() end
  elseif phase=="preview" then
    local state=api.state()
    if state.loaded and state.loaded.revision==plan.parent and math.abs(state.loaded.effectiveRatio)==plan.ratio then
      jsonWriteFile(dir .. "observed-preview.json",state.loaded,true)
      api.save(); move("save")
    end
  elseif phase=="save" then
    local state=api.state()
    if state.built then
      assert(state.built.parent==plan.parent)
      child=state.built.revision; api.activate(); move("activate")
    end
  elseif phase=="activate" then
    local state=api.state()
    if state.loaded and state.loaded.revision==child and not state.expected then
      jsonWriteFile(dir .. "observed-child.json",state.loaded,true)
      move("complete"); shutdown(0)
    end
  end
end
function M.onUpdate(dt)
  local ok,reason=pcall(update,dt)
  if not ok then
    jsonWriteFile(dir .. "probe-status.json",{phase="failed",step=phase,reason=tostring(reason)},true)
    shutdown(1)
  end
end
return M
