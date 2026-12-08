# BeamNG.cad release notes

Copy this file to `installer/release-notes/vMAJOR.MINOR.PATCH.md` and complete every section before committing and pushing that tag. Remove these instructions and every `REPLACE BEFORE TAGGING` marker. Use explicit “unchanged,” “none” or “not run” statements where appropriate. The workflow appends the built commit, MSI SHA-256, CI run and generated change list.

## Highlights

- REPLACE BEFORE TAGGING: Describe the user-visible additions and their scope.

## Fixes

- REPLACE BEFORE TAGGING: Summarize corrected behaviour and link relevant issues.

## Compatibility and native evidence

- Historical boundary: SolidWorks 2023 is the only tested major; the exact tested service pack is not recorded. Other majors are untested. Change this boundary only with reviewed native evidence.
- REPLACE BEFORE TAGGING: Give this artifact's tested host/service-pack/build pairs, verification date, checks and sanitized evidence links or digests. Identify carried-forward results, skipped checks and untested or known-incompatible hosts explicitly. Successful MSI checks alone do not qualify a host.
- REPLACE BEFORE TAGGING: Separate offline numerical checks, simulator recordings and physical validation. State outstanding native or physical qualification and the affected workflows; successful compilation or packaging does not establish physical accuracy.

## Dependencies

- REPLACE BEFORE TAGGING: Record Windows architecture/.NET requirements, resolved xCAD/toolkit/interop versions, and Python/numerical, Blender/CGAL and BeamNG requirements or tested versions. Distinguish bundled components from separately installed tools and identify dependency changes.

## Migration and data contracts

- REPLACE BEFORE TAGGING: State project/preparation/companion schema versions read and written, migrations, backup/downgrade limits, and package/manifest/receipt changes, or explicitly confirm they are unchanged.

## Known limitations

- REPLACE BEFORE TAGGING: List remaining limitations, affected workflows/hosts, workarounds and issue links. Retain the current native compatibility boundary wherever coverage is incomplete.
