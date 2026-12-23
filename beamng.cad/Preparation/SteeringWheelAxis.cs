using System;
using System.Linq;
using System.Runtime.Serialization;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class SteeringWheelAxisBinding
    {
        [DataMember] public string Document,Configuration;
        [DataMember(EmitDefaultValue=false)] public SelectionReference AxisReference;
        [DataMember(EmitDefaultValue=false)] public MountAnchor PivotPoint,DirectionPoint;
        [DataMember] public bool Reverse;

        internal string Description=>AxisReference==null?"Two CAD points":
            string.IsNullOrEmpty(AxisReference.Name)?"SolidWorks reference axis":AxisReference.Name;
    }

    internal sealed class SteeringWheelAxis
    {
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly ComponentDefinition owner;
        private readonly FrameSelection selection;
        private readonly MountAnchors anchors;
        private readonly bool loadComponents;

        private SteeringWheelAxis(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,bool loadComponents)
        {
            this.app=app;
            this.model=model;
            this.owner=owner;
            this.loadComponents=loadComponents;
            selection=new FrameSelection(app,model,true);
            selection.ValidateDocument();
            anchors=new MountAnchors(app,model);
        }

        internal static SteeringAppearance Capture(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,
            bool reverse,bool referenceAxis)=>new SteeringWheelAxis(app,model,owner,true).Capture(reverse,referenceAxis);

        internal static SteeringAppearance Resolve(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,
            SteeringAppearance appearance,bool? reverse=null,bool loadComponents=true)=>new SteeringWheelAxis(app,model,owner,loadComponents)
                .Resolve(appearance?.AxisBinding,reverse);

        private SteeringAppearance Capture(bool reverse,bool referenceAxis)
        {
            var binding=new SteeringWheelAxisBinding {Document=selection.Document,Configuration=selection.Configuration,Reverse=reverse};
            if(referenceAxis)binding.AxisReference=CaptureAxisReference();
            else
            {
                var points=anchors.CaptureSteeringAxisPoints(owner.Id);
                binding.PivotPoint=points[0];
                binding.DirectionPoint=points[1];
            }
            return Resolve(binding,null);
        }

        private SelectionReference CaptureAxisReference()
        {
            var manager=(SelectionMgr)model.SelectionManager;
            if(manager.GetSelectedObjectCount2(-1)!=1)
                throw new InvalidOperationException("Select one SolidWorks reference axis for the steering wheel.");
            var entity=manager.GetSelectedObject6(1,-1);
            if(AxisEntity(entity)==null)
                throw new InvalidOperationException("Select a SolidWorks reference axis for the steering wheel.");
            var component=manager.GetSelectedObjectsComponent4(1,-1) as Component2;
            return new SelectionReference {Kind="axis",Name=(entity as Feature)?.Name,Reference=Reference(entity),
                ComponentReference=component==null?null:Reference(component)};
        }

        private SteeringAppearance Resolve(SteeringWheelAxisBinding saved,bool? reverse)
        {
            if(saved==null)throw new InvalidOperationException("Capture the steering wheel axis first.");
            if(!ComponentAssignments.SameDocument(selection.Document,saved.Document)||selection.Configuration!=saved.Configuration)
                throw new InvalidOperationException("Capture the steering wheel axis again in the active assembly and configuration.");
            var binding=new SteeringWheelAxisBinding {Document=saved.Document,Configuration=saved.Configuration,
                AxisReference=saved.AxisReference,Reverse=reverse??saved.Reverse};
            double[] pivot,end;
            if(saved.AxisReference!=null)
                (pivot,end)=AxisEndpoints(saved.AxisReference);
            else
            {
                binding.PivotPoint=ResolvePoint(saved.PivotPoint,"pivot");
                binding.DirectionPoint=ResolvePoint(saved.DirectionPoint,"direction");
                pivot=binding.PivotPoint.Position;
                end=binding.DirectionPoint.Position;
            }
            if(!FinitePoint(pivot)||!FinitePoint(end))
                throw new InvalidOperationException("The steering wheel axis must have finite CAD coordinates.");
            var direction=end.Zip(pivot,(b,a)=>b-a).ToArray();
            var length=Length(direction);
            if(double.IsInfinity(length)||length<1e-8)
                throw new InvalidOperationException("The steering wheel axis needs two distinct points.");
            var axis=direction.Select(v=>v/length*(binding.Reverse?-1:1)).ToArray();
            var upSeed=Math.Abs(axis[2])<.95?new[]{0d,0,1d}:new[]{1d,0,0d};
            var projection=Dot(upSeed,axis);
            var up=upSeed.Zip(axis,(u,a)=>u-projection*a).ToArray();
            var upLength=Length(up);
            return new SteeringAppearance {Enabled=true,AxisBinding=binding,Pivot=pivot,Axis=axis,
                Up=up.Select(v=>v/upLength).ToArray(),FitMethod="SolidWorks steering wheel axis"};
        }

        private MountAnchor ResolvePoint(MountAnchor saved,string label)
        {
            if(saved==null||saved.ComponentId!=owner.Id||saved.Kind!="point"||!string.IsNullOrEmpty(saved.GeneratedSource)||
                saved.References?.Count!=1||!ValidReference(saved.References[0])||saved.BodyReferences?.Count!=1||
                saved.CoordinateSpace!=(string.IsNullOrEmpty(saved.ComponentReference)?"assembly":"component")||
                (saved.CoordinateSpace=="assembly"&&!string.IsNullOrEmpty(saved.BodyReferences[0])))
                throw new InvalidOperationException("The steering wheel "+label+" point is missing or invalid. Pick both CAD points again.");
            var point=new MountAnchor {Id=saved.Id,ComponentId=owner.Id,Kind="point",CoordinateSpace=saved.CoordinateSpace,
                Name=saved.Name,ComponentReference=saved.ComponentReference,References=saved.References.ToList(),
                BodyReferences=saved.BodyReferences.ToList()};
            try
            {
                ResolveOccurrence(point.ComponentReference);
                anchors.Update(point);
                return point;
            }
            catch(InvalidOperationException error)
            {
                throw new InvalidOperationException("The steering wheel "+label+" point needs repair. "+error.Message,error);
            }
        }

        private (double[] Pivot,double[] End) AxisEndpoints(SelectionReference saved)
        {
            var occurrence=ResolveOccurrence(saved.ComponentReference);
            var item=ResolveReference(saved.Reference);
            if(occurrence!=null)
            {
                var part=occurrence.GetModelDoc2() as ModelDoc2;
                item=part?.Extension.GetCorresponding2(item);
            }
            var ends=saved.Kind=="axis"?AxisEntity(item)?.GetRefAxisParams() as double[]:null;
            if(ends?.Length!=6)
                throw new InvalidOperationException("The saved steering wheel reference is no longer an axis. Pick it again.");
            return (Map(occurrence,ends.Take(3).ToArray()),Map(occurrence,ends.Skip(3).ToArray()));
        }

        private static RefAxis AxisEntity(object entity)=>entity as RefAxis??(entity as Feature)?.GetSpecificFeature2() as RefAxis;

        private Component2 ResolveOccurrence(string occurrenceReference)
        {
            if(string.IsNullOrEmpty(occurrenceReference))return null;
            if(!(ResolveReference(occurrenceReference) is Component2 occurrence))
                throw new InvalidOperationException("The steering wheel axis component is unavailable. Pick its CAD reference again.");
            var normalizer=new SelectionNormalizer(model);
            try {return normalizer.Available(occurrence,false);}
            catch(LightweightComponentException) when(loadComponents)
            {
                using(var preserved=new SelectionSnapshot(model))return normalizer.Available(occurrence,true);
            }
        }

        private double[] Map(Component2 occurrence,double[] point)
        {
            var transform=occurrence?.Transform2;
            if(transform!=null)
            {
                var math=(MathUtility)app.GetMathUtility();
                var local=(MathPoint)math.CreatePoint(point);
                point=(double[])((MathPoint)local.MultiplyTransform(transform)).ArrayData;
            }
            return AxisMapping.Matrix(AxisMapping.Standard).Select(row=>Dot(row,point)).ToArray();
        }

        private string Reference(object item)
        {
            if(!(model.Extension.GetPersistReference3(item) is byte[] bytes)||bytes.Length==0)
                throw new InvalidOperationException("SolidWorks could not save this steering wheel axis reference. Pick it again.");
            return Convert.ToBase64String(bytes);
        }

        private object ResolveReference(string reference)
        {
            var bytes=ReferenceBytes(reference);
            if(bytes==null)throw new InvalidOperationException("A steering wheel axis reference is missing or invalid. Pick it again.");
            var item=model.Extension.GetObjectByPersistReference3(bytes,out var status);
            if(item==null||status!=0)throw new InvalidOperationException("A steering wheel axis reference is missing or suppressed. Pick it again.");
            return item;
        }

        private static byte[] ReferenceBytes(string value)
        {
            if(string.IsNullOrWhiteSpace(value))return null;
            try {return Convert.FromBase64String(value);}
            catch(FormatException){return null;}
        }

        private static bool ValidReference(string value)=>ReferenceBytes(value)?.Length>0;
        private static bool FinitePoint(double[] point)=>point?.Length==3&&point.All(v=>!double.IsNaN(v)&&!double.IsInfinity(v));
        private static double Dot(double[] first,double[] second)=>first.Zip(second,(a,b)=>a*b).Sum();
        private static double Length(double[] vector)=>Math.Sqrt(Dot(vector,vector));
    }
}
