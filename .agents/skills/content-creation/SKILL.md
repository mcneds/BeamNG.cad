---
name: content-creation
description: Produce or revise BeamNG.cad engineering videos with CAD animations, synchronized test footage, timed voiceover, captions, narrated exports and thumbnails composed from project assets.
---

Use the repository’s [content production tools](../../../tools/content_creation/README.md). Run `python tools/find-tool.py "teleprompter"` or search for the specific shot, such as “exploded assembly” or “camera telemetry”. Reusable production code lives in `tools/content_creation/`. Keep recordings, drafts, renders and campaign-specific inputs in the development run.

- **Plan or revise a cut.** Use a shot manifest as the source for picture timing, wording, captions and the word guide. Anchor a measured event to simulation time before adjusting speaking pace. Leave room for the speaker to breathe. When the request is for a plan, deliver the plan.
- **Make a thumbnail.** Use [thumbnail.py](../../../tools/content_creation/thumbnail.py) to compose a CAD render, an actual frame from the film, a short headline and an optional supplied logo. For this project's thumbnails, use existing assets or draw the layout directly unless the owner explicitly requests image generation. Check the finished image at feed size and put the upload copy beside the video.
- **Illustrate the engineering.** Render from the saved CAD snapshot, linkage solver, CGAL stages or calibration fields. Introduce the comparator before showing a residual. Label schematic motion and blends between saved solver states. Use the actual camera clock when matching a simulation graph to footage.
- **Record and finish.** Build a recording kit for the approved picture and pace. Keep recorded takes separate from generated output. Measure a returned take before mixing. Spot-check the opener, a visible event and the closing words against the recording. Use the export gain for overall level and time-bounded gain edits for individual breaths. Deliver the narrated MP4 and an accessible preview for the requested revision.

