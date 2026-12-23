-- CAD patches interpolate on four frame nodes. Check their local load paths
-- when a beam breaks. Other parts of the vehicle cannot bridge a frame cut.
local M = {type = 'auxiliary'}
local regions, byBeam, hidden, dirty, breakEvents, visibilityResults

local function visibility(mesh, alpha)
  local response=string.format('controller.getController("cadSkin").visibilityResult(%q,',mesh)
  obj:queueGameEngineLua(string.format(
    'local v=be:getObjectByID(%d); if v then local ok=v:setMeshAlpha(%g,%q,false); v:queueLuaCommand(%q..tostring(ok==true)..")") end',
    obj:getId(), alpha, mesh,response))
end

local function init(data)
  regions = data.regions or {}
  byBeam, hidden, dirty, breakEvents,visibilityResults = {}, {}, {}, 0,{}
  local names = {}
  -- Pressure wheels add anonymous nodes. Only authored nodes can be locators.
  for cid,node in pairs(v.data.nodes) do if node.name then names[node.name] = cid end end
  local frame,incident = {},{}
  for _,region in ipairs(regions) do
    region.terminals = {}
    for _,name in ipairs(region.nodes) do
      local id = assert(names[name],'Missing CAD skin locator '..tostring(name))
      frame[id] = true
      incident[id] = incident[id] or {}
      region.terminals[#region.terminals+1] = id
    end
  end
  for cid,beam in pairs(v.data.beams) do
    local structure = beam.beamType==0 or beam.cadFrameTear==true
    if frame[beam.id1] and frame[beam.id2] and structure and beam.beamSpring>0 then
      incident[beam.id1][cid] = beam.id2
      incident[beam.id2][cid] = beam.id1
    end
  end
  for index,region in ipairs(regions) do
    local terminals, center = {},vec3(0,0,0)
    for _,id in ipairs(region.terminals) do
      terminals[id] = true
      center = center + v.data.nodes[id].pos
    end
    center = center / #region.terminals
    local radius = 0
    for _,id in ipairs(region.terminals) do
      radius = math.max(radius,(v.data.nodes[id].pos-center):length())
    end
    -- Admit a two-beam detour only through another render locator within the
    -- original cell's extent. Two intermediate nodes cannot chain detours.
    region.edges = {}
    for _,id in ipairs(region.terminals) do
      for cid,other in pairs(incident[id]) do
        if (terminals[other] and id<other) or
            (not terminals[other] and (v.data.nodes[other].pos-center):length()<=radius) then
          region.edges[#region.edges+1] = {cid=cid,a=id,b=other}
          byBeam[cid] = byBeam[cid] or {}
          byBeam[cid][#byBeam[cid]+1] = index
        end
      end
    end
  end
end

local function beamBroke(cid)
  breakEvents=breakEvents+1
  for _,index in ipairs(byBeam[cid] or {}) do dirty[index] = true end
end

local function updateGFX()
  for index in pairs(dirty) do
    if not hidden[index] then
      local region = regions[index]
      local reached = {[region.terminals[1]]=true}
      local changed
      repeat
        changed = false
        for _,edge in ipairs(region.edges) do
          if reached[edge.a]~=reached[edge.b] and not obj:beamIsBroken(edge.cid) then
            reached[edge.a],reached[edge.b] = true,true
            changed = true
          end
        end
      until not changed
      for _,id in ipairs(region.terminals) do
        if not reached[id] then
          hidden[index]=true
          visibility(region.mesh,0)
          break
        end
      end
    end
  end
  dirty = {}
end

local function reset()
  for index in pairs(hidden) do visibility(regions[index].mesh,1) end
  hidden,dirty,breakEvents = {},{},0
end

M.init=init
M.reset=reset
M.beamBroken=beamBroke
M.updateGFX=updateGFX
M.visibilityResult=function(mesh,success) visibilityResults[mesh]=success end
M.getState=function()
  local mappings,removed=0,{}
  for _ in pairs(byBeam or {}) do mappings=mappings+1 end
  for index in pairs(hidden or {}) do removed[#removed+1]=regions[index].mesh end
  return {region_count=#(regions or {}),mapped_beams=mappings,break_events=breakEvents,removed=removed,visibility_results=visibilityResults}
end
return M
