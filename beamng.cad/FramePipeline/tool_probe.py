"""Report the BeamNG.cad worker roles supported by this Python executable."""
import sys


if sys.version_info >= (3, 10):
    print("basic")
if sys.version_info >= (3, 11):
    try:
        from calibration_worker import preflight
        preflight()
    except (ImportError, OSError, ValueError):
        pass
    else:
        print("calibration")
try:
    from CGAL.CGAL_Alpha_wrap_3 import alpha_wrap_3, Point_3_Vector, Polygon_Vector, Int_Vector
    from CGAL.CGAL_Polyhedron_3 import Polyhedron_3
    from CGAL.CGAL_Kernel import Point_3
except (ImportError, OSError):
    pass
else:
    print("cgal")
