local M = {}
local root = "/settings/cad-variants/"
local loaded, pending, answer, expected, mounted
local ticket, action, timer = 0, nil, 0

function M.onExtensionLoaded()
  setExtensionUnloadMode(M,"manual")
end

local message
function M.state()
  return {message=message, loaded=loaded, built=answer, expected=expected}
end

local function show(text)
  message = text
  guihooks.trigger("CadVariantState", M.state())
end

local function inspect(intent, ratio)
  local vehicle = be:getPlayerVehicle(0)
  if not vehicle then loaded=nil; show("Select a vehicle."); return end
  ticket = ticket + 1
  action = intent
  local revision = loaded and loaded.revision
  if intent == "tune" and (not revision or type(ratio) ~= "number" or ratio ~= ratio or ratio <= 0 or ratio == math.huge) then
    show("Inspect the revision and enter a positive finite ratio.")
    return
  end
  vehicle:queueLuaCommand("extensions.load('cadTune'); extensions.cadTune.inspect(" ..
    tostring(ticket) .. "," .. (revision and serialize(revision) or "nil") .. "," .. (ratio and tostring(ratio) or "nil") .. ")")
end

function M.receive(result)
  if result.ticket ~= ticket or result.vehicleId ~= be:getPlayerVehicleID(0) then return end
  local previous = loaded
  loaded = result.observed
  if loaded then loaded.model = be:getObjectByID(result.vehicleId).JBeam end
  if result.error then show(result.error); return end
  if action == "save" then
    if pending then show("A build is already pending."); return end
    if not previous or previous.revision ~= loaded.revision or previous.vehicleId ~= loaded.vehicleId
        or previous.effectiveRatio ~= loaded.effectiveRatio then
      show("The vehicle changed. Review the current value and save again."); return
    end
    pending = Engine.generateUUID():lower():gsub("[^a-z0-9-]", "")
    FS:directoryCreate(root)
    if not jsonWriteFile(root .. "request.json", {version=1,id=pending,observed=loaded}, true) then
      pending=nil; show("Could not write the variant request to this profile."); return
    end
    show("Requested a child of the loaded revision.")
  elseif expected and loaded.revision == expected and answer and loaded.effectiveRatio == answer.effectiveRatio then
    expected=nil; answer=nil; show("Child revision confirmed by the spawned vehicle.")
  elseif expected then
    show("Waiting for the spawned vehicle to confirm the child revision.")
  else show("Read from the spawned vehicle.") end
end

function M.onUpdate(dt)
  timer = timer + dt
  if timer < 1 then return end
  timer = 0
  if expected then inspect("verify") end
  if not pending then return end
  local file = root .. "reply-" .. pending .. ".json"
  if not FS:fileExists(file) then
    if FS:fileExists(root .. "progress-" .. pending .. ".json") then show("Building the requested variant.") end
    return
  end
  local result = jsonReadFile(file)
  if not result or result.id ~= pending then return end
  pending=nil
  if result.state ~= "built" then show(result.reason or "Build failed."); return end
  answer=result; show("Child revision ready to load.")
end

function M.activate()
  if not answer or not loaded or answer.parent ~= loaded.revision or loaded.vehicleId ~= be:getPlayerVehicleID(0) then
    show("Inspect the parent vehicle before loading its child."); return
  end
  if not (answer.revision and #answer.revision==64 and answer.revision:match("^[0-9a-f]+$")) then return end
  local package = root .. answer.revision .. ".zip"
  local previousMount=mounted
  if not FS:mountList({{srcPath=package}}) then show("Could not mount the child package."); return end
  if previousMount and previousMount ~= package then FS:unmount(previousMount) end
  mounted=package; expected=answer.revision
  core_vehicles.clearCache()
  local file = "/vehicles/" .. answer.model .. "/" .. answer.model .. ".jbeam"
  core_vehicle_manager.onFileChanged(file,"modified")
  core_vehicle_manager.onFilesChanged({{filename=file,type="modified"}})
  core_vehicles.replaceVehicle(answer.model,{config="/vehicles/" .. answer.model .. "/" .. answer.config})
  show("Loading the built revision.")
end

function M.inspect() inspect("inspect") end
function M.tune(ratio) inspect("tune",ratio) end
function M.save() inspect("save") end
return M
