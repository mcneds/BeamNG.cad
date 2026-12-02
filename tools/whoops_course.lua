-- Runs once in the probe's private Small Grid session, before vehicle spawn.
local function buildWhoops(start, period, count, height, halfWidth, ground)
  local segments = 24
  local mesh = {verts = {}, uvs = {}, normals = {}, faces = {}, material = 'track_editor_A_border'}
  local function triangle(a, b, c)
    for _, i in ipairs({a, b, c}) do table.insert(mesh.faces, {v = i, u = i, n = i}) end
  end
  for i = 0, count * segments do
    local phase = 2 * math.pi * i / segments
    local y = start + period * i / segments
    local z = height * 0.5 * (1 - math.cos(phase))
    local gradient = height * math.pi / period * math.sin(phase)
    local norm = math.sqrt(1 + gradient * gradient)
    for _, x in ipairs({-halfWidth, halfWidth}) do
      table.insert(mesh.verts, {x = x, y = y, z = z})
      table.insert(mesh.uvs, {u = x / 4, v = y / 4})
      table.insert(mesh.normals, {x = 0, y = -gradient / norm, z = 1 / norm})
    end
    if i > 0 then
      local a = 2 * i - 2
      triangle(a, a + 2, a + 3)
      triangle(a, a + 3, a + 1)
    end
  end
  local road = createObject('ProceduralMesh')
  road.canSave = false
  road:registerObject('cadDiagnosticWhoops')
  scenetree.MissionGroup:add(road.obj)
  road:createMesh({{mesh}})
  road:setPosition(vec3(0, 0, ground))
  be:reloadCollision()
end

local function prepareWhoops(job)
  local start = job.whoops_start_y
  local period, count, height, halfWidth = 3, 8, job.flat_control and 0 or 0.12, 30
  local function groundHeight(y)
    return 3 - castRayStatic(vec3(0, y, 3), vec3(0, 0, -1), 8)
  end
  local ground = groundHeight(start + period / 2)
  if not job.flat_control then buildWhoops(start, period, count, height, halfWidth, ground) end
  local ray = {}
  for _, dy in ipairs({0, period / 4, period / 2, 3 * period / 4, period}) do
    table.insert(ray, groundHeight(start + dy) - ground)
  end
  FS:directoryCreate(job.output, true)
  jsonWriteFile(job.output .. '/course.json', {course=job.flat_control and 'flat' or 'whoops', start_y=start, period_m=period,
    count=count, height_m=height, half_width_m=halfWidth, ray_heights=ray}, true)
end
