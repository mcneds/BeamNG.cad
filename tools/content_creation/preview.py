"""Serve a recording desk or a single finished video in the browser over loopback, including seekable MP4 ranges."""
import argparse
from pathlib import Path

from flask import Flask, abort, redirect, send_from_directory


def serve(entry, port, include=()):
    entry = entry.resolve(strict=True)
    names = {entry.name}
    for path in include:
        path = path.resolve(strict=True)
        if path.parent != entry.parent or not path.is_file():
            raise ValueError(f"Additional preview files must be siblings of the entry: {path}")
        names.add(path.name)
    if entry.name == "Teleprompter.html":
        names.update({"Picture.mp4", "Script-and-shot-list.md", "Voiceover-guide.srt"})
    app = Flask(__name__, static_folder=None)

    @app.get("/")
    def home():
        return redirect("/" + entry.name)

    @app.get("/<name>")
    def fetch(name):
        if name not in names:
            abort(404)
        mime = "text/plain" if name.endswith((".md", ".srt")) else None
        response = send_from_directory(entry.parent, name, conditional=True, mimetype=mime)
        response.cache_control.no_store = True
        return response

    app.run(host="127.0.0.1", port=port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    parser.add_argument("--port", type=int, default=18744)
    parser.add_argument("--include", type=Path, action="append", default=[],
                        help="Also serve this sibling file, e.g. a before-and-after clip")
    args = parser.parse_args()
    serve(args.entry, args.port, args.include)

