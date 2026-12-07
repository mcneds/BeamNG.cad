-- Instance-local observation for revision-linked vehicle recordings.
local M = {type = "auxiliary"}
local revision, deviceId, runtimeDevice

local function init(config)
  revision = config.revision
  deviceId = config.deviceId
  runtimeDevice = config.runtimeDevice
end

local function observe()
  local device = powertrain.getDevice(runtimeDevice)
  return {
    revision = revision, deviceId = deviceId, runtimeDevice = runtimeDevice,
    vehicleId = obj:getID(), effectiveRatio = device and device.gearRatio or nil
  }
end

M.init = init
M.observe = observe
return M
