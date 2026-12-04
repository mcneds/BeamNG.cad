"""Extract reviewed handbook figures from the expo film's shot manifest and clean picture clips."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

# Coordinates are pixels in the reviewed 1280 x 720 shots. Captions are HTML on the website.
# Each tuple gives the shot title, time in seconds, and crop (width, height, left, top).
STILLS = {
    'frame-owner': ('Tag the CAD bodies', 1.4, (792, 486, 448, 166)),
    'arm-owner': ('Tag the CAD bodies', 5.9, (792, 486, 448, 166)),
    'wheel-owner': ('Tag the CAD bodies', 9.6, (792, 486, 448, 166)),
    'wrap-shell': ('Build the JBeam frame', 7.6, (820, 504, 424, 140)),
    'frame-graph': ('Build the JBeam frame', 12.5, (820, 504, 424, 140)),
    'initial-torsion': ('Tune the frame', 1.8, (820, 504, 424, 140)),
    'fitted-torsion': ('Tune the frame', 12.1, (820, 504, 424, 140)),
    'linkage': ('Fit the wishbone', 6.1, (818, 486, 418, 150)),
    'assembled': ('Compile the assembly', 5.4, (820, 480, 270, 147)),
    'whoops': ('Two full-width whoops', 6.4, (1240, 574, 20, 124)),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(manifest, dest):
    spec = json.loads(manifest.read_bytes())
    shots = {shot['title']: manifest.parent / shot['clip'] for shot in spec['shots']}
    dest.mkdir(parents=True, exist_ok=True)
    records = {}
    for name, (shot, time, crop) in STILLS.items():
        clip = shots[shot]
        output = dest / (name + '.webp')
        region = 'crop=' + ':'.join(str(n) for n in crop)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(clip), '-ss', str(time),
                        '-frames:v', '1', '-vf', region, '-q:v', '83', str(output)], check=True)
        records[name] = dict(shot=shot, seconds=time, crop=crop, sourceSha256=digest(clip), sha256=digest(output))
    for name, shot, start, duration, crop in [
        ('wishbone-travel', 'Fit the wishbone', 5.3, 5.1, '818:486:418:150'),
        ('wheel-travel', 'Two full-width whoops', 0, 12.7, '1240:574:20:124'),
    ]:
        clip = shots[shot]
        output = dest / (name + '.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(start), '-i', str(clip),
                        '-t', str(duration), '-an', '-vf', 'crop=' + crop, '-c:v', 'libx264', '-crf', '25',
                        '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(output)], check=True)
        records[name] = dict(shot=shot, start=start, duration=duration, crop=crop, sourceSha256=digest(clip), sha256=digest(output))
    (dest / 'manifest.json').write_bytes((json.dumps(records, indent=2)+'\n').encode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    export(args.manifest, args.destination)
