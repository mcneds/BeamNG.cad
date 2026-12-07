-- Apply a temporary shaft adjustment on the specific player vehicle.
local M = {}

function M.sceneObserve(session,index)
  local ctrl=controller.getController("cadApiRevision")
  local observed=ctrl and ctrl.observe() or {}
  observed.vehicleId=obj:getID()
  observed.nodeCount=obj:getNodeCount()
  observed.beamCount=obj:getBeamCount()
  obj:queueGameEngineLua("extensions.cadScene.observe("..serialize(session)..","..tostring(index)..","..serialize(observed)..")")
end

function M.inspect(ticket, revision, ratio)
  local controllerInstance = controller.getController("cadApiRevision")
  local observation = controllerInstance and controllerInstance.observe()
  local problem
  if not observation then
    problem = "Load a revision-marked BeamNG.cad vehicle."
  elseif ratio then
    local shaft = powertrain.getDevice(observation.runtimeDevice)
    if revision ~= observation.revision or not shaft or shaft.type ~= "shaft" then
      problem = "The loaded revision or reduction device changed."
    elseif ratio ~= ratio or ratio <= 0 or ratio == math.huge then
      problem = "Supply a positive finite ratio."
    elseif math.abs(electrics.values.wheelspeed or 0) > 0.1 then
      problem = "Stop the vehicle before changing its reduction."
    else
      local sign = shaft.gearRatio < 0 and -1 or 1
      shaft.gearRatio = ratio * sign
      powertrain.calculateTreeInertia()
      observation = controllerInstance.observe()
    end
  end
  obj:queueGameEngineLua("extensions.cadVariant.receive(" .. serialize({
    ticket=ticket, observed=observation, error=problem, vehicleId=obj:getID()
  }) .. ")")
end

return M
