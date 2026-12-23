using System;
using System.Collections.Generic;
using System.Linq;

namespace BeamNG.Cad.Preparation
{
    internal static class CoiloverHelixMeasurement
    {
        private const double FullTurn = 2 * Math.PI;
        private const double MinimumToleranceM = 0.00005;
        private const double WireToleranceFraction = 0.01;
        private const double MaximumPhaseStep = Math.PI / 2;

        internal static CoiloverHelixSpec Fit(IReadOnlyList<double[]> centerline, double[] firstEnd, double[] secondEnd, double wireDiameterM)
        {
            if (centerline == null || centerline.Count < 8 || !IsFinite(wireDiameterM) || wireDiameterM <= 0 ||
                !IsPoint(firstEnd) || !IsPoint(secondEnd) || centerline.Any(point => !IsPoint(point)))
                return null;

            // Work in local wire-diameter units to keep even small coils well-conditioned.
            var origin = new Vector(firstEnd);
            var points = centerline.Select(point => (new Vector(point) - origin) / wireDiameterM).ToArray();
            var end = (new Vector(secondEnd) - origin) / wireDiameterM;
            var tolerance = Math.Max(MinimumToleranceM / wireDiameterM, WireToleranceFraction);
            if (end.Dot(end) <= 4 * tolerance * tolerance) return null;
            var mean = points.Aggregate(end, (sum, point) => sum + point) / (points.Length + 2);
            for (var i = 0; i < points.Length; i++) points[i] -= mean;
            var first = -mean;
            var second = end - mean;
            var samples = points.Concat(new[] { first, second }).ToArray();

            Measurement best = null;
            // The full sample cloud helps with short coils, and a whole-turn coil has its axis along the endpoint chord.
            foreach (var axis in PrincipalDirections(samples).Concat(new[] { end.Unit }))
            {
                var circle = RefineAxis(samples, axis);
                if (circle == null || circle.Error > tolerance * tolerance / 4) continue;
                var candidate = Validate(points, first, second, circle, tolerance);
                if (candidate == null) continue;
                if (best != null && (Math.Abs(best.Circle.Axis.Dot(circle.Axis)) < Math.Cos(Math.PI / 180) ||
                    Math.Abs(best.Circle.Radius - circle.Radius) > tolerance ||
                    Math.Abs(best.SignedTurns - candidate.SignedTurns) > .01))
                    return null;
                if (best == null || circle.Error < best.Circle.Error) best = candidate;
            }

            if (best == null) return null;
            var result = new CoiloverHelixSpec
            {
                MeanDiameterM = 2 * best.Circle.Radius * wireDiameterM,
                WireDiameterM = wireDiameterM,
                Turns = Math.Max(1, Math.Min(100, Math.Abs(best.SignedTurns))),
                Winding = best.SignedTurns > 0 ? "right" : "left"
            };
            CoiloverFitSpring.From(result, "Measured spring");
            return result;
        }

        internal static CoiloverHelixSpec FitGround(IReadOnlyList<double[]> centerline, double wireDiameterM,
            IReadOnlyList<(double[] Point, double[] Normal, IReadOnlyList<double[]> Boundary)> groundFaces,
            IReadOnlyList<double[]> capCenters, out bool variablePitch)
        {
            variablePitch = false;
            if (centerline == null || centerline.Count < 8 || !IsFinite(wireDiameterM) || wireDiameterM <= 0 ||
                groundFaces == null || capCenters == null || (groundFaces.Count == 0 && capCenters.Count != 2) ||
                centerline.Any(point => !IsPoint(point)) || capCenters.Any(point => !IsPoint(point)) ||
                groundFaces.Any(face => !IsPoint(face.Point) || !IsPoint(face.Normal) ||
                    new Vector(face.Normal).Dot(new Vector(face.Normal)) < .25 ||
                    face.Boundary == null || face.Boundary.Any(point => !IsPoint(point))))
                return null;

            var origin = new Vector(centerline[0]);
            Vector Relative(double[] point) => (new Vector(point) - origin) / wireDiameterM;
            var points = centerline.Concat(capCenters).Select(Relative).ToArray();
            var mean = points.Aggregate((a, b) => a + b) / points.Length;
            for (var i = 0; i < points.Length; i++) points[i] -= mean;
            var ground = groundFaces.Select(face => (Point: Relative(face.Point) - mean, Normal: new Vector(face.Normal).Unit,
                Boundary: face.Boundary.Select(point => Relative(point) - mean).ToArray())).ToArray();
            var caps = capCenters.Select(point => Relative(point) - mean).ToArray();
            var tolerance = Math.Max(MinimumToleranceM / wireDiameterM, WireToleranceFraction);

            var candidates = new List<(Circle Circle, int Winding, double Turns, bool VariablePitch)>();
            var directions = PrincipalDirections(points).Concat(ground.Take(1).Select(face => face.Normal));
            if (caps.Length == 2)
            {
                var chord = caps[1] - caps[0];
                if (chord.Dot(chord) > tolerance * tolerance) directions = directions.Concat(new[] { chord.Unit });
            }
            foreach (var direction in directions)
            {
                var circle = RefineAxis(points, direction);
                if (circle == null || circle.Error > tolerance * tolerance / 4) continue;
                var candidate = ValidateGround(points, ground, caps, circle, tolerance);
                if (candidate.Winding != 0)
                    candidates.Add((circle, candidate.Winding, candidate.Turns, candidate.VariablePitch));
            }

            if (candidates.Count == 0) return null;
            var best = candidates.OrderBy(candidate => candidate.VariablePitch).ThenBy(candidate => candidate.Circle.Error).First();
            var comparable = candidates.Where(candidate => candidate.VariablePitch == best.VariablePitch);
            if (comparable.Any(candidate => Math.Abs(best.Circle.Axis.Dot(candidate.Circle.Axis)) < Math.Cos(Math.PI / 180) ||
                Math.Abs(best.Circle.Radius - candidate.Circle.Radius) > tolerance || best.Winding != candidate.Winding))
                return null;
            variablePitch = best.VariablePitch;
            return new CoiloverHelixSpec
            {
                MeanDiameterM = 2 * best.Circle.Radius * wireDiameterM,
                WireDiameterM = wireDiameterM,
                Turns = comparable.Any(candidate => Math.Abs(best.Turns - candidate.Turns) > .01) ? 0 : best.Turns,
                Winding = best.Winding > 0 ? "right" : "left"
            };
        }

        private static (int Winding, double Turns, bool VariablePitch) ValidateGround(Vector[] points,
            (Vector Point, Vector Normal, Vector[] Boundary)[] ground, Vector[] caps, Circle circle, double tolerance)
        {
            var ordered = points.OrderBy(point => point.Dot(circle.Axis)).ToArray();
            var projected = ordered.Select(circle.Project).ToArray();
            if (projected.Any(point => Math.Abs(point.Radius - circle.Radius) > tolerance)) return default;
            var start = projected[0].Axial;
            var end = projected[projected.Length - 1].Axial;
            var rise = end - start;
            if (rise <= 2 * tolerance) return default;

            var groundAtStart = false;
            var groundAtEnd = false;
            var startCovered = false;
            var endCovered = false;
            foreach (var face in ground)
            {
                var normal = face.Normal.Dot(circle.Axis);
                if (Math.Abs(normal) < Math.Cos(5 * Math.PI / 180))
                {
                    // A transverse cut can be the retained wire tip. Its boundary, rather
                    // than an arbitrary point on its plane, must lie at a single coil end.
                    var tipBand = 1 + 4 * tolerance;
                    var atLowTip = face.Boundary.Length >= 3 &&
                        face.Boundary.All(point => Math.Abs(point.Dot(circle.Axis) - start) <= tipBand);
                    var atHighTip = face.Boundary.Length >= 3 &&
                        face.Boundary.All(point => Math.Abs(point.Dot(circle.Axis) - end) <= tipBand);
                    if (atLowTip == atHighTip) return default;
                    groundAtStart |= atLowTip;
                    groundAtEnd |= atHighTip;
                    startCovered |= atLowTip;
                    endCovered |= atHighTip;
                    continue;
                }
                var atStart = normal < 0;
                var distance = Math.Abs(face.Point.Dot(circle.Axis) - (atStart ? start : end));
                // A trimmed wire may retain a sliver whose centerline is beyond the seat plane by a wire radius.
                var coverageTolerance = .5 + 4 * tolerance;
                if (distance > Math.Max(coverageTolerance, Math.Min(1.5, .3 * rise))) return default;
                groundAtStart |= atStart;
                groundAtEnd |= !atStart;
                startCovered |= atStart && distance <= coverageTolerance;
                endCovered |= !atStart && distance <= coverageTolerance;
            }

            foreach (var cap in caps)
            {
                var axial = cap.Dot(circle.Axis);
                var atStart = Math.Abs(start - axial) <= 4 * tolerance;
                var atEnd = Math.Abs(end - axial) <= 4 * tolerance;
                if (!atStart && !atEnd) return default;
                startCovered |= atStart;
                endCovered |= atEnd;
            }

            var active = FitActiveCoil(ordered, circle, tolerance, groundAtStart, groundAtEnd);
            if (active.Winding == 0)
            {
                var measured = FitVariableCoil(projected, tolerance);
                return (measured.Winding, startCovered && endCovered ? measured.Turns : 0, measured.Winding != 0);
            }
            if (!startCovered || !endCovered) return (active.Winding, 0, false);

            // Count the visible angular span. The seat planes only establish end coverage.
            var sweep = 0.0;
            var furthest = 0.0;
            for (var i = 1; i < projected.Length; i++)
            {
                var step = AngleDifference(projected[i].Angle, projected[i - 1].Angle) * active.Winding;
                var gap = projected[i].Axial - projected[i - 1].Axial;
                if (Math.Abs(step) > MaximumPhaseStep || gap > active.Pitch / 4 + tolerance) return (active.Winding, 0, false);
                sweep += step;
                furthest = Math.Max(furthest, sweep);
                if (furthest - sweep > Math.PI / 24) return (active.Winding, 0, false);
            }
            var turns = sweep / FullTurn;
            return (active.Winding, ValidTurnEstimate(turns), false);
        }

        private static (int Winding, double Turns) FitVariableCoil((double Axial, double Radius, double Angle)[] samples,
            double tolerance)
        {
            var steps = new double[samples.Length];
            for (var i = 1; i < samples.Length; i++)
                steps[i] = AngleDifference(samples[i].Angle, samples[i - 1].Angle);
            var winding = Math.Sign(steps.Where(step => Math.Abs(step) <= MaximumPhaseStep).Sum());
            if (winding == 0) return default;

            var phase = new double[samples.Length];
            var quarterRises = new List<double>();
            var quarterStart = 0;
            var furthest = 0.0;
            for (var i = 1; i < samples.Length; i++)
            {
                phase[i] = phase[i - 1];
                if (Math.Abs(steps[i]) > MaximumPhaseStep)
                {
                    quarterStart = i;
                    furthest = phase[i];
                    continue;
                }
                phase[i] += winding * steps[i];
                furthest = Math.Max(furthest, phase[i]);
                if (furthest - phase[i] > Math.PI / 24) return default;

                // Verify sustained axial advance over appreciable angular travel. Neighboring
                // samples can be almost coincident, and pitch may change between these spans.
                var travel = phase[i] - phase[quarterStart];
                if (travel < MaximumPhaseStep) continue;
                var lift = samples[i].Axial - samples[quarterStart].Axial;
                if (lift <= 2 * tolerance) return default;
                quarterRises.Add(lift * MaximumPhaseStep / travel);
                quarterStart = i;
            }
            if (quarterRises.Count == 0) return default;

            quarterRises.Sort();
            // Unwrap cannot see a missing whole turn. Use the typical sampled quarter-turn rise
            // to flag axial jumps even when angles on the two sides of a gap almost agree.
            var axialGapLimit = 2 * quarterRises[quarterRises.Count / 2] + 4 * tolerance;
            var contiguousStart = 0;
            var longest = 0.0;
            for (var i = 1; i < samples.Length; i++)
            {
                if (Math.Abs(steps[i]) <= MaximumPhaseStep && samples[i].Axial - samples[i - 1].Axial <= axialGapLimit)
                    continue;
                longest = Math.Max(longest, phase[i - 1] - phase[contiguousStart]);
                contiguousStart = i;
            }

            longest = Math.Max(longest, phase[phase.Length - 1] - phase[contiguousStart]);
            if (longest < .9995 * FullTurn) return default;
            // A continuous fragment establishes winding. A gap leaves the total turn count open.
            return (winding, contiguousStart == 0 ? ValidTurnEstimate(phase[phase.Length - 1] / FullTurn) : 0);
        }

        private static double ValidTurnEstimate(double turns) =>
            turns >= .9995 && turns <= 100.0005 ? Math.Max(1, Math.Min(100, turns)) : 0;

        private static (int Winding, double Pitch) FitActiveCoil(Vector[] ordered, Circle circle, double tolerance,
            bool groundAtStart, bool groundAtEnd)
        {
            var last = ordered.Length - 1;
            var start = ordered[0].Dot(circle.Axis);
            var end = ordered[last].Dot(circle.Axis);
            (int Winding, double Pitch) ValidateRange(int firstIndex, int lastIndex)
            {
                if (lastIndex - firstIndex < 8) return default;
                var first = ordered[firstIndex];
                var final = ordered[lastIndex];
                var inner = new Vector[lastIndex - firstIndex - 1];
                Array.Copy(ordered, firstIndex + 1, inner, 0, inner.Length);
                var fit = Validate(inner, first, final, circle, tolerance);
                if (fit == null) return default;
                var low = first.Dot(circle.Axis);
                var high = final.Dot(circle.Axis);
                var pitch = (high - low) / Math.Abs(fit.SignedTurns);
                // Allow a ground tip to depart from the active pitch over at most one turn at either end.
                if (low - start > pitch + tolerance || end - high > pitch + tolerance) return default;
                return (Math.Sign(fit.SignedTurns), pitch);
            }

            var full = ValidateRange(0, last);
            if (full.Winding != 0) return full;
            foreach (var width in new[] { .5, 1, 2 })
            {
                var trim = Math.Min(width, (end - start) / 4);
                var first = groundAtStart ? Array.FindIndex(ordered, point => point.Dot(circle.Axis) >= start + trim) : 0;
                var final = groundAtEnd ? Array.FindLastIndex(ordered, point => point.Dot(circle.Axis) <= end - trim) : last;
                var low = ValidateRange(first, last);
                if (low.Winding != 0) return low;
                var high = ValidateRange(0, final);
                if (high.Winding != 0) return high;
                var both = ValidateRange(first, final);
                if (both.Winding != 0) return both;
            }
            return default;
        }

        private static Measurement Validate(Vector[] points, Vector first, Vector second, Circle circle, double tolerance)
        {
            var start = circle.Project(first);
            var end = circle.Project(second);
            if (start.Axial > end.Axial) (start, end) = (end, start);
            var rise = end.Axial - start.Axial;
            if (rise <= 2 * tolerance || Math.Abs(start.Radius - circle.Radius) > tolerance ||
                Math.Abs(end.Radius - circle.Radius) > tolerance)
                return null;

            var samples = points.Select(circle.Project).OrderBy(point => point.Axial).ToArray();
            var phases = new double[samples.Length];
            var previous = start.Angle;
            var sweep = 0.0;
            for (var i = 0; i < samples.Length; i++)
            {
                var sample = samples[i];
                if (sample.Axial < start.Axial - tolerance || sample.Axial > end.Axial + tolerance)
                    return null;
                var step = AngleDifference(sample.Angle, previous);
                if (Math.Abs(step) > MaximumPhaseStep) return null;
                sweep += step;
                phases[i] = sweep;
                previous = sample.Angle;
            }
            var lastStep = AngleDifference(end.Angle, previous);
            if (Math.Abs(lastStep) > MaximumPhaseStep) return null;
            sweep += lastStep;
            var turns = sweep / FullTurn;
            // The editor retains three decimals of turns. Allow half its smallest increment at either bound.
            if (!IsFinite(turns) || Math.Abs(turns) < .9995 || Math.Abs(turns) > 100.0005) return null;

            var errorSquared = 0.0;
            for (var i = 0; i < samples.Length; i++)
            {
                var radialError = samples[i].Radius - circle.Radius;
                var axialError = samples[i].Axial - (start.Axial + rise * phases[i] / sweep);
                var sampleError = radialError * radialError + axialError * axialError;
                if (sampleError > tolerance * tolerance) return null;
                errorSquared += sampleError;
            }
            return errorSquared / samples.Length <= tolerance * tolerance / 4 ? new Measurement(circle, turns) : null;
        }

        private static Circle RefineAxis(Vector[] points, Vector seed)
        {
            var current = FitCircle(points, seed);
            if (current == null) return null;
            var step = .25;
            for (var iteration = 0; iteration < 160 && step > 1e-6; iteration++)
            {
                var best = current;
                // Test four directions and their diagonals on the tangent plane of the current axis.
                foreach (var (x, y) in AxisSearchDirections)
                {
                    var axis = (current.Axis + step * (x * current.U + y * current.V)).Unit;
                    var candidate = FitCircle(points, axis);
                    if (candidate != null && candidate.Error < best.Error) best = candidate;
                }
                if (best == current) step /= 2;
                current = best;
            }
            return current;
        }

        private static readonly (double X, double Y)[] AxisSearchDirections =
        {
            (1, 0), (-1, 0), (0, 1), (0, -1),
            (Math.Sqrt(.5), Math.Sqrt(.5)), (Math.Sqrt(.5), -Math.Sqrt(.5)),
            (-Math.Sqrt(.5), Math.Sqrt(.5)), (-Math.Sqrt(.5), -Math.Sqrt(.5))
        };

        private static Circle FitCircle(Vector[] points, Vector axis)
        {
            var seed = Math.Abs(axis.X) < .8 ? new Vector(1, 0, 0) : new Vector(0, 1, 0);
            var u = axis.Cross(seed).Unit;
            var v = axis.Cross(u);
            double xx = 0, xy = 0, yy = 0, xr = 0, yr = 0;
            foreach (var point in points)
            {
                var x = point.Dot(u);
                var y = point.Dot(v);
                var rSquared = x * x + y * y;
                xx += x * x;
                xy += x * y;
                yy += y * y;
                xr += x * rSquared;
                yr += y * rSquared;
            }

            // The 3D point cloud is centered, so the projected circle fit only needs two normal equations.
            var determinant = xx * yy - xy * xy;
            if (!IsFinite(determinant) || determinant <= 1e-12 * (xx + yy) * (xx + yy)) return null;
            var centerX = (yy * xr - xy * yr) / (2 * determinant);
            var centerY = (xx * yr - xy * xr) / (2 * determinant);
            var circle = new Circle(axis, u, v, centerX, centerY);
            double sum = 0, sumSquared = 0;
            foreach (var point in points)
            {
                var radius = circle.RadialDistance(point);
                sum += radius;
                sumSquared += radius * radius;
            }
            circle.Radius = sum / points.Length;
            if (!IsFinite(circle.Radius) || circle.Radius <= .5) return null;
            circle.Error = Math.Max(0, sumSquared / points.Length - circle.Radius * circle.Radius);
            return circle;
        }

        private static IEnumerable<Vector> PrincipalDirections(Vector[] points)
        {
            var matrix = new double[3, 3];
            foreach (var point in points)
            {
                matrix[0, 0] += point.X * point.X;
                matrix[0, 1] += point.X * point.Y;
                matrix[0, 2] += point.X * point.Z;
                matrix[1, 1] += point.Y * point.Y;
                matrix[1, 2] += point.Y * point.Z;
                matrix[2, 2] += point.Z * point.Z;
            }
            matrix[1, 0] = matrix[0, 1];
            matrix[2, 0] = matrix[0, 2];
            matrix[2, 1] = matrix[1, 2];
            var basis = new double[,] { { 1, 0, 0 }, { 0, 1, 0 }, { 0, 0, 1 } };
            var tolerance = 1e-12 * (matrix[0, 0] + matrix[1, 1] + matrix[2, 2]);
            // Jacobi rotations diagonalize the symmetric covariance matrix without choosing an axis by length.
            for (var i = 0; i < 32; i++)
            {
                var p = 0;
                var q = Math.Abs(matrix[0, 1]) >= Math.Abs(matrix[0, 2]) ? 1 : 2;
                if (Math.Abs(matrix[1, 2]) > Math.Abs(matrix[p, q])) (p, q) = (1, 2);
                var offDiagonal = matrix[p, q];
                if (Math.Abs(offDiagonal) <= tolerance) break;
                var a = matrix[p, p];
                var b = matrix[q, q];
                var angle = Math.Atan2(2 * offDiagonal, b - a) / 2;
                var c = Math.Cos(angle);
                var s = Math.Sin(angle);
                matrix[p, p] = c * c * a - 2 * s * c * offDiagonal + s * s * b;
                matrix[q, q] = s * s * a + 2 * s * c * offDiagonal + c * c * b;
                matrix[p, q] = matrix[q, p] = 0;
                for (var j = 0; j < 3; j++)
                {
                    var oldP = basis[j, p];
                    var oldQ = basis[j, q];
                    basis[j, p] = c * oldP - s * oldQ;
                    basis[j, q] = s * oldP + c * oldQ;
                    if (j == p || j == q) continue;
                    oldP = matrix[j, p];
                    oldQ = matrix[j, q];
                    matrix[j, p] = matrix[p, j] = c * oldP - s * oldQ;
                    matrix[j, q] = matrix[q, j] = s * oldP + c * oldQ;
                }
            }
            for (var j = 0; j < 3; j++) yield return new Vector(basis[0, j], basis[1, j], basis[2, j]);
        }

        private static double AngleDifference(double angle, double previous) => Math.IEEERemainder(angle - previous, FullTurn);

        private static bool IsPoint(double[] point) => point != null && point.Length == 3 && point.All(IsFinite);

        private static bool IsFinite(double value) => !double.IsNaN(value) && !double.IsInfinity(value);

        private sealed class Measurement
        {
            internal readonly Circle Circle;
            internal readonly double SignedTurns;

            internal Measurement(Circle circle, double signedTurns)
            {
                Circle = circle;
                SignedTurns = signedTurns;
            }
        }

        private sealed class Circle
        {
            internal readonly Vector Axis, U, V;
            private readonly double centerX, centerY;
            internal double Radius, Error;

            internal Circle(Vector axis, Vector u, Vector v, double centerX, double centerY)
            {
                Axis = axis;
                U = u;
                V = v;
                this.centerX = centerX;
                this.centerY = centerY;
            }

            internal double RadialDistance(Vector point)
            {
                var x = point.Dot(U) - centerX;
                var y = point.Dot(V) - centerY;
                return Math.Sqrt(x * x + y * y);
            }

            internal (double Axial, double Radius, double Angle) Project(Vector point)
            {
                var x = point.Dot(U) - centerX;
                var y = point.Dot(V) - centerY;
                return (point.Dot(Axis), Math.Sqrt(x * x + y * y), Math.Atan2(y, x));
            }
        }

        private readonly struct Vector
        {
            internal readonly double X, Y, Z;
            internal Vector(double x, double y, double z) { X = x; Y = y; Z = z; }
            internal Vector(double[] point) : this(point[0], point[1], point[2]) { }
            internal Vector Unit => this / Math.Sqrt(Dot(this));
            internal double Dot(Vector other) => X * other.X + Y * other.Y + Z * other.Z;
            internal Vector Cross(Vector other) => new Vector(Y * other.Z - Z * other.Y, Z * other.X - X * other.Z, X * other.Y - Y * other.X);
            public static Vector operator +(Vector a, Vector b) => new Vector(a.X + b.X, a.Y + b.Y, a.Z + b.Z);
            public static Vector operator -(Vector a, Vector b) => new Vector(a.X - b.X, a.Y - b.Y, a.Z - b.Z);
            public static Vector operator -(Vector a) => new Vector(-a.X, -a.Y, -a.Z);
            public static Vector operator *(double scalar, Vector a) => new Vector(scalar * a.X, scalar * a.Y, scalar * a.Z);
            public static Vector operator /(Vector a, double scalar) => new Vector(a.X / scalar, a.Y / scalar, a.Z / scalar);
        }
    }
}
