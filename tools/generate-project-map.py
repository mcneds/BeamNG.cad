"""Generate PROJECT_MAP.md from the validated canonical project map."""

import argparse

from project_map import ROOT, ProjectMapError, load_project_map, render_markdown


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail for a missing or stale view without writing it.")
    args = parser.parse_args()
    output = ROOT / "PROJECT_MAP.md"
    try:
        expected = render_markdown(load_project_map(ROOT)).encode("utf-8")
        if args.check:
            if not output.is_file() or output.read_bytes() != expected:
                parser.exit(1, "PROJECT_MAP.md is missing or stale; run python tools/generate-project-map.py.\n")
        else:
            output.write_bytes(expected)
    except (ProjectMapError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print("PROJECT_MAP.md is current." if args.check else "Generated PROJECT_MAP.md.")


if __name__ == "__main__":
    main()
