-- Instrument one game-engine Lua callback. dtReal is the rendered frame
-- interval in seconds. Use simulation time to select comparable motion.
local M = {}

function M.new(jobId, sessionId, caseName, startSeconds, endSeconds)
  assert(startSeconds < endSeconds, 'Empty profiling window')
  local timer = hptimer()
  local samples = {}
  local function measure(simSeconds, dtReal, update)
    timer:stopAndReset()
    update()
    local elapsedMs = timer:stop()
    if simSeconds >= startSeconds and simSeconds < endSeconds then
      samples[#samples + 1] = {simSeconds, dtReal * 1000, elapsedMs}
    end
  end
  local function result()
    return {
      format = 'beamng.cad.frame-profile/v1', id = jobId, session_id = sessionId,
      case = caseName, window_s = {startSeconds, endSeconds},
      columns = {'simulation_s', 'frame_ms', 'update_ms'}, samples = samples
    }
  end
  return {measure = measure, result = result}
end

return M
