"""Eight rounded obstacles for an unassisted, speed-controlled Small Grid drive."""
import csv
import json
import math
from pathlib import Path

from steady_speed_control import LUA, settings


def controller(speed):
    if speed not in (6., 9.):
        raise ValueError('Whoops reference speeds are 6 and 9 m/s')
    return settings(speed) | {'ramp_m_s2': 1.5}


def stage(session_root):
    lua = session_root / 'mods/unpacked/vehicle_harness/lua'
    bridge = lua / 'ge/extensions/session_bridge.lua'
    recorder = lua / 'vehicle/extensions/vehicleharness/recorder.lua'
    prep = Path(__file__).with_suffix('.lua').read_text(encoding='utf-8')
    changes = {
        bridge: [
            ('  local function retire()', prep + '\n  local function retire()'),
            ('be:setEnabled(true);be:setSimulationTimeScale(1)', 'prepareWhoops(job);be:setEnabled(true);be:setSimulationTimeScale(1)'),
        ],
        recorder: [
            ('local function updateGFX(dt)', LUA + '''
local whoopsCoasting = false
local function whoopsPedals(dt)
  if job.whoops_coast and not whoopsCoasting and obj:getPosition().y >= job.whoops_start_y - 3 then
    controller.mainController.shiftToGearIndex(0)
    whoopsCoasting = true
  end
  if whoopsCoasting then return 0, 0 end
  if job.whoops_throttle ~= nil and obj:getPosition().y >= job.whoops_start_y - 3 then
    return job.whoops_throttle, 0
  end
  return steadyControl(obj:getVelocity():dot(forward),dt)
end
local function updateGFX(dt)'''),
            ("elseif job.scenario=='acceleration' then throttle=1",
             "elseif job.scenario=='acceleration' then throttle,brake=whoopsPedals(dt)"),
            ('local function finish(', 'local roadTrace\nlocal function finish('),
            ('running=false;if file then', 'running=false;if roadTrace then roadTrace:close();roadTrace=nil end;if file then'),
            ("file=io.open(job.output..'/vehicle.csv','w')",
             "roadTrace=assert(io.open(job.output..'/road.csv','w'));roadTrace:write('t,x,y,vz\\n');file=io.open(job.output..'/vehicle.csv','w')"),
            ('local delta=pos-origin;', "roadTrace:write(string.format('%.7f,%.7f,%.7f,%.7f\\n',t,pos.x,pos.y,vel.z));local delta=pos-origin;"),
        ],
    }
    for file, edits in changes.items():
        source = file.read_text(encoding='utf-8')
        for old, new in edits:
            if source.count(old) != 1:
                raise ValueError(f'Whoops probe hook changed in {file.name}: {old}')
            source = source.replace(old, new)
        file.write_text(source, encoding='utf-8')


def summarize(output, coast=False, throttle=None, flat=False):
    course = json.loads((output / 'course.json').read_bytes())
    height = 0. if flat else .12
    ray = course['ray_heights']
    if (not math.isclose(course['height_m'], height, abs_tol=1e-6) or len(ray) != 5
            or any(not math.isclose(a, b, abs_tol=.006) for a, b in zip(ray, (0, height/2, height, height/2, 0)))):
        raise ValueError('Native collision ray did not find the requested road profile')
    with (output / 'road.csv').open() as trace, (output / 'vehicle.csv').open() as telemetry:
        road, vehicle = list(csv.DictReader(trace)), list(csv.DictReader(telemetry))
    if len(road) != len(vehicle) or not road:
        raise ValueError('Incomplete whoops motion recording')
    start = course['start_y']
    end = start + course['period_m'] * course['count']
    over, recovery, crests = [], [], set()
    previous_t = -math.inf
    for r, v in zip(road, vehicle):
        t, x, y, vz = (float(r[k]) for k in ('t', 'x', 'y', 'vz'))
        if (not all(map(math.isfinite, (t, x, y, vz, float(v['speed']), float(v['up_z']), float(v['broken']))))
                or t <= previous_t or not math.isclose(t,float(v['t']),abs_tol=1e-5)):
            raise ValueError('Whoops motion and vehicle samples disagree')
        previous_t = t
        if (coast or throttle is not None) and start <= y < end+12:
            expected = 0. if coast else throttle
            if not math.isclose(float(v['throttle']), expected, abs_tol=.001) or not math.isclose(float(v['brake']),0.,abs_tol=.001):
                raise ValueError('Pedal inputs changed during the constant-pedal comparison')
        if start <= y < end:
            if abs(x) + 1 >= course['half_width_m']:
                raise ValueError('Vehicle left the obstacle course')
            over.append(v)
            crests.add(int((y-start)/course['period_m']))
        if end + 2 <= y < end + 12:
            recovery.append(vz)
    if (float(road[0]['y']) >= start or float(road[-1]['y']) < end + 12
            or len(crests) != course['count'] or len(over) < 20 or len(recovery) < 5):
        raise ValueError('Vehicle did not complete the eight whoops and recovery section')
    if coast or throttle is not None:
        motion = json.loads((output/'motion_diagnostics.json').read_bytes())['samples']
        last_t = max(float(r['t']) for r in road if start <= float(r['y']) < end+12)
        course_samples = [s for s in motion if float(over[0]['t']) <= s['t'] <= last_t]
        gear = 'N' if coast else 'D'
        if len(course_samples) < 20 or any(s.get('gear') != gear for s in course_samples):
            raise ValueError('The transmission did not stay in '+('neutral' if coast else 'drive')+' over the course')
    return dict(whoops=0 if flat else course['count'], measured_crest_m=ray[2], entry_kmh=float(over[0]['speed'])*3.6,
                exit_kmh=float(over[-1]['speed'])*3.6, broken_beams=max(int(float(v['broken'])) for v in vehicle),
                peak_tilt_deg=math.degrees(math.acos(max(-1., min(1., min(float(v['up_z']) for v in over))))),
                post_course_vertical_rms_m_s=math.sqrt(sum(v*v for v in recovery)/len(recovery)))
