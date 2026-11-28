"""Line-delimited progress protocol; ordinary log lines remain supported."""
import json
import time

def emit(phase, *, completed=None, total=None, detail=None, **values):
    print('CAD_PROGRESS '+json.dumps(dict(phase=phase,completed=completed,total=total,
          detail=detail,monotonic=time.monotonic(),**values),allow_nan=False),flush=True)


class StageProgress:
    """Report completed work at a bounded rate and show stage boundaries immediately."""

    def __init__(self, phase, total, *, indeterminate=False):
        self.phase = phase
        self.total = total
        self.indeterminate = indeterminate
        self.last = -float('inf')

    def update(self, completed, detail, *, boundary=False, checkpoint=False):
        now = time.monotonic()
        if not boundary and now-self.last < 3.:
            return
        self.last = now
        flags = {key: True for key, enabled in (('indeterminate', self.indeterminate),
                                                ('checkpoint', checkpoint or not boundary)) if enabled}
        emit(self.phase, completed=completed, total=self.total, detail=detail, **flags)
