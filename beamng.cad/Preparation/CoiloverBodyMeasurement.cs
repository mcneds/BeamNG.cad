using System;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal static class CoiloverBodyMeasurement
    {
        private const int SampleBudget = 2048;
        private const int MaxSideFaces = 64;
        private const int MaxGroundEdges = 64;

        internal static CoiloverMeasuredGeometry Measure(Body2 body, Func<double[], double[]> toAssembly, double scale)
        {
            var ends = new List<(double[] Center, double Radius)>(2);
            var trimFaces = new List<(Face2 Face, double[] Point, double[] Normal)>();
            var sides = new List<(Face2 Face, Surface Surface)>();
            for (var face = body.GetFirstFace() as Face2; face != null; face = face.GetNextFace() as Face2)
            {
                if (!(face.GetSurface() is Surface surface)) return null;
                if (surface.IsPlane())
                {
                    if (TryCircularEnd(face, out var end))
                    {
                        if (ends.Count == 2) return null;
                        ends.Add(end);
                    }
                    else
                    {
                        if (trimFaces.Count == MaxSideFaces || !(surface.PlaneParams is double[] plane) || plane.Length != 6)
                            return null;
                        var point = plane.Skip(3).ToArray();
                        var normal = Scale(plane, face.FaceInSurfaceSense() ? -1 : 1);
                        if (!IsPoint(point) || !IsPoint(normal) || !CoiloverSeatGeometry.Positive(LengthSquared(normal)))
                            return null;
                        trimFaces.Add((face, point, normal));
                    }
                }
                else
                {
                    if (sides.Count == MaxSideFaces) return null;
                    sides.Add((face, surface));
                }
            }

            if (sides.Count == 0 || (trimFaces.Count == 0 && ends.Count != 2)) return null;
            if (ends.Count == 2 && Math.Abs(ends[0].Radius - ends[1].Radius) > CircleTolerance(ends.Average(end => end.Radius)))
                return null;
            var hasTrimFaces = trimFaces.Count > 0;
            var samples = SampleWire(body, sides, hasTrimFaces);
            if (samples == null) return null;
            var radius = ends.Count > 0 ? ends.Average(end => end.Radius) : WireRadiusFromCurvature(samples);
            if (!CoiloverSeatGeometry.Positive(radius)) return null;

            var wireDiameter = 2 * radius * scale;
            var capCenters = ends.Select(end => toAssembly(end.Center)).ToArray();
            var planarTrims = SamplePlanarTrims(trimFaces, samples, toAssembly);
            var points = samples.Select(sample => toAssembly(Subtract(sample.Point, Scale(sample.OutwardNormal, radius)))).ToArray();
            CoiloverHelixSpec FitExact() => CoiloverHelixMeasurement.Fit(points, capCenters[0], capCenters[1], wireDiameter);
            if (!hasTrimFaces && FitExact() is CoiloverHelixSpec exact)
                return new CoiloverMeasuredGeometry(exact, false);

            var fit = CoiloverHelixMeasurement.FitGround(points, wireDiameter, planarTrims, capCenters, out var variablePitch);
            if (fit == null) return null;
            if (hasTrimFaces && capCenters.Length == 2 && !variablePitch && FitExact() is CoiloverHelixSpec complete)
                return new CoiloverMeasuredGeometry(complete, false);
            return new CoiloverMeasuredGeometry(fit, fit.Turns > 0, variablePitch);
        }

        private static bool TryCircularEnd(Face2 face, out (double[] Center, double Radius) end)
        {
            end = default;
            if (face.GetLoopCount() != 1 || !(face.GetEdges() is object[] edges) || edges.Length == 0 || edges.Length > 32)
                return false;

            // Imported solid edges can be split or represented by a spline. Check the
            // trimmed boundary and its enclosed area instead of relying on feature types.
            const int subdivisions = 16;
            var boundary = new List<double[]>(edges.Length * (subdivisions + 1));
            foreach (var value in edges)
            {
                var points = SampleEdge(value as Edge, subdivisions);
                if (points == null) return false;
                boundary.AddRange(points);
            }

            var first = boundary[0];
            var chord = boundary.Select(point => Subtract(point, first)).OrderByDescending(LengthSquared).First();
            var span = boundary.Select(point => Subtract(point, first))
                .OrderByDescending(point => LengthSquared(Cross(chord, point))).First();
            var normal = Cross(chord, span);
            var denominator = 2 * LengthSquared(normal);
            if (!CoiloverSeatGeometry.Positive(denominator)) return false;
            // Circumcenter of the three widely separated points, translated back to part space.
            var center = Add(first, Add(Scale(Cross(normal, chord), LengthSquared(span) / denominator),
                Scale(Cross(span, normal), LengthSquared(chord) / denominator)));
            var radius = Math.Sqrt(LengthSquared(Subtract(center, first)));
            if (!CoiloverSeatGeometry.Positive(radius) ||
                boundary.Any(point => Math.Abs(Math.Sqrt(LengthSquared(Subtract(point, center))) - radius) > CircleTolerance(radius)))
                return false;

            var expectedArea = Math.PI * radius * radius;
            var area = face.GetArea();
            if (!CoiloverSeatGeometry.Positive(area) || Math.Abs(area - expectedArea) > .01 * expectedArea) return false;
            end = (center, radius);
            return true;
        }

        private static double[][] SampleEdge(Edge edge, int subdivisions)
        {
            if (!(edge?.GetCurve() is Curve curve)) return null;
            var bounds = edge.GetCurveParams3();
            if (bounds == null) return null;
            var start = bounds.UMinValue;
            var range = bounds.UMaxValue - start;
            if (!CoiloverSeatGeometry.Positive(range)) return null;
            var points = new double[subdivisions + 1][];
            for (var sample = 0; sample <= subdivisions; sample++)
            {
                var point = curve.Evaluate2(start + range * sample / subdivisions, 0) as double[];
                if (!IsPoint(point)) return null;
                points[sample] = point;
            }
            return points;
        }

        private static List<WireSample> SampleWire(Body2 body, List<(Face2 Face, Surface Surface)> sides, bool hasGroundEnds)
        {
            if (!(body.GetTessellation(null) is Tessellation tessellation)) return null;
            tessellation.NeedFaceFacetMap = true;
            tessellation.ImprovedQuality = true;
            tessellation.MatchType = (int)swTesselationMatchType_e.swTesselationMatchFacetTopology;
            tessellation.SurfacePlaneAngleTolerance = Math.PI / 18;
            tessellation.CurveChordAngleTolerance = Math.PI / 18;
            if (!tessellation.Tessellate()) return null;

            var sideFacets = sides.Select(side => (Face: side.Face, Surface: side.Surface,
                Facets: tessellation.GetFaceFacets(side.Face) as int[])).ToArray();
            if (sideFacets.Any(side => side.Facets == null || side.Facets.Length == 0)) return null;

            var total = sideFacets.Sum(side => (double)side.Facets.Length);
            var samples = new List<WireSample>(SampleBudget);
            foreach (var side in sideFacets)
            {
                var sense = side.Face.FaceInSurfaceSense() ? -1 : 1;
                var vertices = new HashSet<int>();
                var firstSample = samples.Count;
                var count = Math.Min(side.Facets.Length, Math.Max(8, (int)(SampleBudget * side.Facets.Length / total)));
                for (var sample = 0; sample < count; sample++)
                {
                    var facet = side.Facets[(int)((long)sample * side.Facets.Length / count)];
                    if (!(tessellation.GetFacetFins(facet) is int[] fins) || fins.Length == 0 ||
                        !(tessellation.GetFinVertices(fins[0]) is int[] ids)) return null;
                    foreach (var vertex in ids)
                    {
                        if (!vertices.Add(vertex)) continue;
                        var point = tessellation.GetVertexPoint(vertex) as double[];
                        var wireSample = ReadWireSample(side.Surface, point, sense);
                        if (wireSample.HasValue) samples.Add(wireSample.Value);
                        else if (!hasGroundEnds) return null;
                    }
                }
                // Trimmed spline edges can have vertices with no exact surface evaluation.
                // Preserve coverage of each curved face before testing the centerline fit.
                if (vertices.Count == 0 || samples.Count - firstSample < .8 * vertices.Count) return null;
            }
            return samples;
        }

        private static List<(double[] Point, double[] Normal, IReadOnlyList<double[]> Boundary)> SamplePlanarTrims(
            List<(Face2 Face, double[] Point, double[] Normal)> trimFaces, List<WireSample> samples,
            Func<double[], double[]> toAssembly)
        {
            var observations = new List<(double[] Point, double[] Normal, IReadOnlyList<double[]> Boundary)>(trimFaces.Count);
            var remainingEdges = MaxGroundEdges;
            var origin = toAssembly(new double[3]);
            // The largest face provides the fitter with an axis seed. The fitted axis classifies every trim.
            foreach (var trim in trimFaces.OrderByDescending(trim => trim.Face.GetArea()))
            {
                var edges = trim.Face.GetEdges() as object[] ?? Array.Empty<object>();
                var completeBoundary = edges.Length > 0 && edges.Length <= remainingEdges;
                var boundary = new List<double[]>();
                foreach (var value in edges.Take(remainingEdges))
                {
                    remainingEdges--;
                    var edge = value as Edge;
                    var points = SampleEdge(edge, 16);
                    if (points == null)
                    {
                        completeBoundary = false;
                        continue;
                    }
                    boundary.AddRange(points.Select(toAssembly));
                    var adjacent = edge.GetTwoAdjacentFaces2() as object[] ?? Array.Empty<object>();
                    foreach (var face in adjacent.OfType<Face2>())
                    {
                        if (!(face.GetSurface() is Surface surface) || surface.IsPlane()) continue;
                        var sense = face.FaceInSurfaceSense() ? -1 : 1;
                        foreach (var point in points)
                        {
                            var sample = ReadWireSample(surface, point, sense);
                            if (sample.HasValue) samples.Add(sample.Value);
                        }
                    }
                }
                // Only complete trim outlines can establish that a transverse face lies at a wire tip.
                observations.Add((toAssembly(trim.Point), Subtract(toAssembly(trim.Normal), origin),
                    completeBoundary ? (IReadOnlyList<double[]>)boundary : Array.Empty<double[]>()));
            }
            return observations;
        }

        private static WireSample? ReadWireSample(Surface surface, double[] point, int sense)
        {
            if (!IsPoint(point)) return null;
            // Evaluate the exact surface at a tessellation vertex or trim edge point.
            var data = surface.EvaluateAtPoint(point[0], point[1], point[2]) as double[];
            if (!IsPoint(data)) return null;
            var length = Math.Sqrt(LengthSquared(data));
            if (length < .9 || length > 1.1) return null;
            var radius1 = data.Length >= 11 ? PrincipalRadius(data[9]) : double.PositiveInfinity;
            var radius2 = data.Length >= 11 ? PrincipalRadius(data[10]) : double.PositiveInfinity;
            return new WireSample(point, Scale(data, sense / length), radius1, radius2);
        }

        private static double PrincipalRadius(double curvature) => CoiloverSeatGeometry.Positive(Math.Abs(curvature))
            ? 1 / Math.Abs(curvature) : double.PositiveInfinity;

        private static double WireRadiusFromCurvature(List<WireSample> samples)
        {
            // On a tube, the curvature around the wire section is constant along the coil.
            // Seed with the smaller principal radius at each point and require agreement
            // with either principal radius across the sampled side surface.
            var candidates = samples.Select(sample => Math.Min(sample.Radius1, sample.Radius2))
                .Where(CoiloverSeatGeometry.Positive).OrderBy(radius => radius).ToArray();
            if (candidates.Length < 16) return 0;
            var median = candidates[candidates.Length / 2];
            var tolerance = .02 * median;
            var matching = samples.Select(sample => Math.Abs(sample.Radius1 - median) < Math.Abs(sample.Radius2 - median)
                    ? sample.Radius1 : sample.Radius2)
                .Where(radius => Math.Abs(radius - median) <= tolerance).OrderBy(radius => radius).ToArray();
            return matching.Length >= .8 * samples.Count ? matching[matching.Length / 2] : 0;
        }

        private readonly struct WireSample
        {
            internal readonly double[] Point, OutwardNormal;
            internal readonly double Radius1, Radius2;

            internal WireSample(double[] point, double[] outwardNormal, double radius1, double radius2)
            {
                Point = point;
                OutwardNormal = outwardNormal;
                Radius1 = radius1;
                Radius2 = radius2;
            }
        }

        private static double CircleTolerance(double radius) => Math.Max(.000001, radius * .001);
        private static bool IsPoint(double[] p) => p != null && p.Length >= 3 &&
            !double.IsNaN(p[0]) && !double.IsInfinity(p[0]) && !double.IsNaN(p[1]) && !double.IsInfinity(p[1]) &&
            !double.IsNaN(p[2]) && !double.IsInfinity(p[2]);

        private static double[] Add(double[] a, double[] b) => new[] { a[0] + b[0], a[1] + b[1], a[2] + b[2] };
        private static double[] Subtract(double[] a, double[] b) => new[] { a[0] - b[0], a[1] - b[1], a[2] - b[2] };
        private static double[] Scale(double[] p, double scale) => new[] { p[0] * scale, p[1] * scale, p[2] * scale };
        private static double LengthSquared(double[] p) => p[0] * p[0] + p[1] * p[1] + p[2] * p[2];
        private static double[] Cross(double[] a, double[] b) => new[] {
            a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]
        };
    }
}
