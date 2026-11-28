using System;
using System.Globalization;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal sealed class CoiloverNativeSpring
    {
        internal string Role;
        internal double[] StartM, Axis, Radial, TranslationM;
        internal double RiseM, MeanDiameterM, WireDiameterM, Turns;
        internal bool Clockwise;
        internal SelectionReference OriginalBody, FinishBody;
        internal string TargetComponentReference;

        internal static Body2 CreateSolid(ModelDoc2 scratch, CoiloverNativeSpring spring)
        {
            if (!(scratch is PartDoc part) || (part.GetBodies2((int)swBodyType_e.swAllBodies, false) as Array)?.Length > 0)
                throw new InvalidOperationException("An empty SolidWorks part template is required for spring generation.");

            var axis = spring.Axis;
            var radial = spring.Radial;
            var tangent = new[] {
                axis[1]*radial[2]-axis[2]*radial[1],
                axis[2]*radial[0]-axis[0]*radial[2],
                axis[0]*radial[1]-axis[1]*radial[0]
            };
            var radius = spring.MeanDiameterM / 2;
            // Equation-driven sketches interpret their coordinates in the part's display units.
            var units = scratch.IGetUserUnit((int)swUserUnitsType_e.swLengthUnit);
            var displayUnitsPerMetre = units?.GetConversionFactor()??0;
            if (displayUnitsPerMetre<=0 || double.IsNaN(displayUnitsPerMetre) || double.IsInfinity(displayUnitsPerMetre))
                throw new InvalidOperationException("Could not read the SolidWorks part length units for the spring helix.");
            string Length(double value)=>Number(value*displayUnitsPerMetre);
            var signedAngle = (spring.Clockwise ? 1 : -1) * 2 * Math.PI * spring.Turns;
            string Coordinate(int index) => Length(spring.StartM[index]) + "+(" + Length(axis[index] * spring.RiseM) +
                ")*t+(" + Length(radius * radial[index]) + ")*cos((" + Number(signedAngle) + ")*t)+(" +
                Length(radius * tangent[index]) + ")*sin((" + Number(signedAngle) + ")*t)";

            var sketchManager = scratch.SketchManager;
            scratch.ClearSelection2(true);
            sketchManager.Insert3DSketch(true);
            SketchSpline helix;
            try
            {
                helix = sketchManager.CreateEquationSpline2(Coordinate(0), Coordinate(1), Coordinate(2),
                    "0", "1", false, 0, 0, 0, true, true);
                if (helix == null)
                    throw new InvalidOperationException("SolidWorks could not create the " + spring.Role + " spring helix.");
            }
            finally { if (sketchManager.ActiveSketch != null) sketchManager.Insert3DSketch(true); }

            scratch.ClearSelection2(true);
            var manager = (SelectionMgr)scratch.SelectionManager;
            var pathSelection = manager.CreateSelectData();
            pathSelection.Mark = 4;
            if (!(helix is SketchSegment path) || !path.Select4(false,pathSelection))
                throw new InvalidOperationException("SolidWorks could not select the spring sweep path.");
            var sweep = scratch.FeatureManager.CreateDefinition((int)swFeatureNameID_e.swFmSweep) as SweepFeatureData;
            if (sweep == null) throw new InvalidOperationException("SolidWorks could not initialize a solid spring sweep.");
            sweep.CircularProfile = true;
            sweep.CircularProfileDiameter = spring.WireDiameterM;
            sweep.Merge = false;
            var feature = scratch.FeatureManager.CreateFeature(sweep) as Feature;
            if (feature == null)
                throw new InvalidOperationException("SolidWorks could not sweep the " + spring.Role + " spring. Check wire size and coil spacing.");
            scratch.ForceRebuild3(false);
            if (feature.GetErrorCode2(out var warning) != 0 && !warning)
                throw new InvalidOperationException("The " + spring.Role + " spring sweep did not rebuild.");
            var bodies = (part.GetBodies2((int)swBodyType_e.swSolidBody, false) as Array)?.Cast<Body2>().ToArray();
            if (bodies?.Length != 1 || bodies[0].Check3?.Count > 0 || !(bodies[0].GetMassProperties(1) is double[] mass) ||
                mass.Length < 4 || mass[3] <= 0 || double.IsNaN(mass[3]) || double.IsInfinity(mass[3]))
                throw new InvalidOperationException("The " + spring.Role + " spring did not form one valid solid.");
            var advancePerRadian=spring.RiseM/Math.Abs(signedAngle);
            var axialWireRadius=spring.WireDiameterM/2*radius/Math.Sqrt(radius*radius+advancePerRadian*advancePerRadian);
            var projectedStart=spring.StartM.Zip(axis,(a,b)=>a*b).Sum();
            double Projection(double sign)
            {
                if (!bodies[0].GetExtremePoint(sign*axis[0],sign*axis[1],sign*axis[2],out var x,out var y,out var z))
                    throw new InvalidOperationException("Could not measure the generated spring seating envelope.");
                return x*axis[0]+y*axis[1]+z*axis[2];
            }
            const double seatToleranceM=.0001;
            if (Math.Abs(Projection(-1)-(projectedStart-axialWireRadius))>seatToleranceM||
                Math.Abs(Projection(1)-(projectedStart+spring.RiseM+axialWireRadius))>seatToleranceM)
                throw new InvalidOperationException("The generated "+spring.Role+" spring does not meet its specified seat planes.");
            return bodies[0];
        }

        private static string Number(double value)=>value.ToString("0.#################", CultureInfo.InvariantCulture);
    }
}
