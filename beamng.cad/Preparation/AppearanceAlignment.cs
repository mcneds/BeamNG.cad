using System;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    public sealed class AppearanceAlignmentReceipt
    {
        public int Version => 1;
        public string Operation => "component.alignAppearance";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string ComponentId { get; internal set; }
        public double[] OffsetMm { get; internal set; }
        public double[] RotationDegrees { get; internal set; }
        public double[] Transform { get; internal set; }
        public string PackageState { get; internal set; }
    }

    public static class AppearanceAlignment
    {
        public static AppearanceAlignmentReceipt Apply(string projectPath, string expectedProjectSha256,
            string componentId, double[] offsetMm, double[] rotationDegrees, CancellationToken token)
        {
            token.ThrowIfCancellationRequested();
            var path = Path.GetFullPath(projectPath);
            var offset = ReadAxes(offsetMm, nameof(offsetMm));
            var rotation = ReadAxes(rotationDegrees, nameof(rotationDegrees));
            return VehicleProject.WithProjectLock(path, () =>
            {
                if (ModPackage.Hash(path) != expectedProjectSha256)
                    throw new InvalidOperationException("stale_project: reload the saved project and review the alignment.");
                var project = VehicleProject.Load(path);
                var component = project.Components.SingleOrDefault(c => c.Id == componentId && !string.IsNullOrEmpty(componentId)) ??
                    throw new InvalidOperationException("missing_component: reload the project and select the component to align.");
                if (!CoiloverAppearance.Active(component) && !(component.AppearanceSelections?.Count > 0))
                    throw new InvalidOperationException("missing_appearance: save the group's visual assignment before aligning it.");
                component.AppearanceTransform = Transform(offset, rotation);
                component.AppearancePackageState = "pending";
                component.AppearancePackageError = null;
                token.ThrowIfCancellationRequested();
                project.Save();
                return new AppearanceAlignmentReceipt {
                    ProjectId=project.Identity.Id, InputProjectSha256=expectedProjectSha256, SavedProjectSha256=ModPackage.Hash(path),
                    ComponentId=component.Id, OffsetMm=offset, RotationDegrees=rotation,
                    Transform=component.AppearanceTransform, PackageState=component.AppearancePackageState
                };
            });
        }

        private static double[] ReadAxes(double[] values, string name)
        {
            if (values?.Length != 3)
                throw new ArgumentException("invalid_alignment: supply X, Y and Z for " + name + ".", name);
            var axes = (double[])values.Clone();
            if (axes.Any(v => double.IsNaN(v) || Math.Abs(v) > 100000))
                throw new ArgumentException("invalid_alignment: each axis must be finite and between -100000 and 100000.", name);
            return axes;
        }

        private static double[] Transform(double[] offset, double[] degrees)
        {
            var x = degrees[0] * Math.PI / 180;
            var y = degrees[1] * Math.PI / 180;
            var z = degrees[2] * Math.PI / 180;
            var cx=Math.Cos(x); var sx=Math.Sin(x);
            var cy=Math.Cos(y); var sy=Math.Sin(y);
            var cz=Math.Cos(z); var sz=Math.Sin(z);
            // Row-major T * Rz * Ry * Rx, with translation in BeamNG metres.
            return new[] {
                cz*cy, cz*sy*sx-sz*cx, cz*sy*cx+sz*sx, offset[0]/1000,
                sz*cy, sz*sy*sx+cz*cx, sz*sy*cx-cz*sx, offset[1]/1000,
                -sy,   cy*sx,          cy*cx,          offset[2]/1000,
                0,     0,              0,              1
            };
        }
    }
}
