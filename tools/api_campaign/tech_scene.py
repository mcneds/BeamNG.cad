"""Development executor for a revision-pinned scene on the installed BeamNG.tech native API."""
import argparse
import json
from pathlib import Path
import socket
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"))
from calibration_worker import HARNESS
from frame_harness.models import HarnessProject
from frame_harness.session import DriveSession
from scene_runtime import run_scene


class TechProject(HarnessProject):
    @property
    def executable(self):
        return self.game / "Bin64/BeamNG.tech.x64.exe"


def main():
    from beamngpy import BeamNGpy
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("spec","game","profile","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--physics-hz",type=int,default=2000)
    parser.add_argument("--no-gpu",action="store_true")
    parser.add_argument("--no-ui",action="store_true")
    args=parser.parse_args()
    if args.physics_hz<=0:
        parser.error("Supply a positive physics frequency")
    project=TechProject(game=args.game.resolve(),userpath=args.profile.resolve(),runs=args.output.resolve(),
                        startup_timeout=300,test_timeout=120)
    if not project.executable.is_file():
        parser.error("Select the installed Tech distribution")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]

    class TechSceneSession(DriveSession):
        def launch_options(self):
            gfx=["-headless","-gfx","null"] if args.no_gpu else super().launch_options()
            return gfx+["-tcom","-tcom-listen-ip","127.0.0.1","-tport",str(port),"-physicsfps",str(args.physics_hz)]

        def extension_command(self):
            return "extensions.addModulePath('/mods/unpacked/vehicle_harness/lua/ge/extensions/');extensions.load('cadScene')"

    def inspect(session,reply):
        api=BeamNGpy("127.0.0.1",port,home=args.game,user=args.profile)
        try:
            api.open(launch=False)
            identity=api.control.queue_lua_command("return jsonReadFile('/settings/vehicle_harness/session.json').session_id",True)
            frequency=api.settings.get_physics_frequency()
            if identity!=session.id or frequency!=args.physics_hz or frequency!=reply["physicsHz"]:
                raise ValueError("Tech session or observed physics frequency differs from the request")
            if args.no_gpu and "null" not in reply["renderer"].lower():
                raise ValueError("Tech did not acknowledge a null renderer")
            return {"transport":"BeamNGpy loopback","sessionId":identity,"observedPhysicsHz":frequency}
        finally:
            api.disconnect()
    return run_scene(json.loads(args.spec.read_text(encoding="utf-8-sig")),project,args.output,TechSceneSession,
                     args.no_ui or args.no_gpu,inspect)

if __name__=="__main__":
    print(json.dumps(main()))
