using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal sealed class MountAnchors
    {
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly Dictionary<string,ILookup<string,Body2>> shaftBodies;
        public MountAnchors(ISldWorks app,ModelDoc2 model){this.app=app;this.model=model;}
        internal MountAnchors(ISldWorks app,ModelDoc2 model,bool inspectShaft)
        {
            this.app=app;this.model=model;
            if(inspectShaft)shaftBodies=new Dictionary<string,ILookup<string,Body2>>();
        }
        private string Reference(object item)
        {
            var bytes=model.Extension.GetPersistReference3(item) as byte[];
            if(bytes==null||bytes.Length==0)throw new InvalidOperationException("This geometry cannot supply a persistent mounting reference.");
            return Convert.ToBase64String(bytes);
        }
        private object Resolve(string reference)
        {
            int status;var item=model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out status);
            if(item==null||status!=0)throw new InvalidOperationException("Mount reference is missing or suppressed. Pick replacement geometry.");
            return item;
        }
        private static double[] CircleParameters(Edge edge)
        {
            var curve = (Curve)edge.GetCurve();
            if (!curve.IsCircle())
                throw new InvalidOperationException("Choose a circular edge to use its center.");
            return (double[])curve.CircleParams;
        }
        private double[] Point(object item)
        {
            if(item is Vertex vertex)return ((double[])vertex.GetPoint()).Take(3).ToArray();
            if(item is Edge edge)return CircleParameters(edge).Take(3).ToArray();
            if(item is Feature feature)item=feature.GetSpecificFeature2();
            if(item is RefPoint point)return ((double[])((MathPoint)point.GetRefPoint()).ArrayData).Take(3).ToArray();
            if(item is SketchPoint sketchPoint)
            {
                var xyz=new[]{sketchPoint.X,sketchPoint.Y,sketchPoint.Z};
                var sketch=sketchPoint.GetSketch();
                if(sketch==null)throw new InvalidOperationException("The sketch for this point is unavailable.");
                if(sketch.Is3D())return xyz;
                // Planar sketch coordinates are in the sketch's local frame.
                var transform=sketch.ModelToSketchTransform?.Inverse();
                if(transform==null)throw new InvalidOperationException("The sketch plane for this point is unavailable.");
                var math=(MathUtility)app.GetMathUtility();
                var local=(MathPoint)math.CreatePoint(xyz);
                return (double[])((MathPoint)local.MultiplyTransform(transform)).ArrayData;
            }
            throw new InvalidOperationException("Choose a vertex, reference point, sketch point, sketch circle or circular edge.");
        }
        private static bool Datum(object item)
        {
            if(item is Feature feature)item=feature.GetSpecificFeature2();
            return item is RefPoint||item is SketchPoint;
        }
        private static Body2 Body(object item)
        {
            if(item is Edge edge)return edge.GetBody();
            if(item is Face2 face)return face.GetBody() as Body2;
            if(item is Vertex vertex)return ((object[])vertex.GetEdges()).Cast<Edge>().First().GetBody();
            return null; // Datum points are intentionally component-level references.
        }

        internal double[] WeldStop(object item, Component2 component)
        {
            if (item is Edge) throw new InvalidOperationException("Choose a vertex, sketch point, or reference point as a weld stop.");
            return WeldPosition(Point(item), component);
        }

        internal double[] WeldPosition(double[] xyz, Component2 component)
        {
            var math = (MathUtility)app.GetMathUtility();
            var point = (MathPoint)math.CreatePoint(xyz.Take(3).ToArray());
            if (component?.Transform2 is MathTransform transform) point = (MathPoint)point.MultiplyTransform(transform);
            var cad = (double[])point.ArrayData;
            return AxisMapping.Matrix(AxisMapping.Standard).Select(row => row.Zip(cad, (a, b) => a*b).Sum()).ToArray();
        }
        private string BodyReference(Component2 component,object item)
        {
            var body=Body(item);if(body==null)return null;
            // Edge.GetBody can return the part-context body even for an
            // assembly-context vertex. GetBodies3 supplies instance bodies
            // matching FrameSelection's persistent body identities.
            var componentKey=shaftBodies==null?null:Reference(component);
            ILookup<string,Body2> candidates;
            if(shaftBodies==null||!shaftBodies.TryGetValue(componentKey,out candidates))
            {
                var bodies=component.GetBodies3(-1,out _) as object[]??Array.Empty<object>();
                candidates=bodies.OfType<Body2>().ToLookup(b=>b.Name);
                if(shaftBodies!=null)shaftBodies[componentKey]=candidates;
            }
            var instance=candidates[body.Name].SingleOrDefault();
            if(instance==null)throw new InvalidOperationException("Mount body is unavailable in this component instance.");
            return Reference(instance);
        }
        public MountAnchor Capture(ComponentDefinition owner,string name)
        {
            var manager=(SelectionMgr)model.SelectionManager;
            var count=manager.GetSelectedObjectCount2(-1);
            if(count<1||count>2)
                throw new InvalidOperationException("Select one mounting point, or two points on the same CAD component for a midpoint. SolidWorks has "+count+" selections.");
            var first=ReadPoint(owner,manager,1);
            var anchor=count==2?CreateMidpoint(first,ReadPoint(owner,manager,2)):first;
            if(count==1)Update(anchor);
            anchor.Name=name;
            return anchor;
        }
        internal MountAnchor CaptureShaftDatum(ComponentDefinition owner, string name, bool axis)
        {
            var manager=(SelectionMgr)model.SelectionManager;
            if(manager.GetSelectedObjectCount2(-1)!=1)
                throw new InvalidOperationException(axis ? "Select one cylindrical shaft face." : "Select one circular shaft cap face or edge.");
            var kind=axis ? "shaft_axis" : "shaft_cap";
            var anchor=ReadPoint(owner,manager,1,kind);
            anchor.Name=name;
            Update(anchor);
            return anchor;
        }

        private static double[] ShaftSurface(object item,string kind)
        {
            if(kind=="shaft_axis")
            {
                if(item is Face2 cylinder && cylinder.GetSurface() is Surface surface && surface.IsCylinder())
                    return (double[])surface.CylinderParams;
                throw new InvalidOperationException("Select the curved cylindrical face of the assigned shaft for its axis.");
            }
            if(item is Edge edge)return CircleParameters(edge);
            if(!(item is Face2 face) || !(face.GetSurface() is Surface plane) || !plane.IsPlane())
                throw new InvalidOperationException("Select a circular cap edge or the planar circular cap face of the assigned shaft.");
            var outer=(face.GetLoops() as object[]??Array.Empty<object>()).OfType<Loop2>().SingleOrDefault(l=>l.IsOuter());
            var curves=(outer?.GetEdges() as object[]??Array.Empty<object>()).OfType<Edge>().Select(e=>e.GetCurve() as Curve).ToArray();
            if(curves.Length==0||curves.Any(c=>c==null||!c.IsCircle()))
                throw new InvalidOperationException("Select a circular cap face or its circular edge.");
            var rings=curves
                .Select(c=>c.CircleParams as double[]).Where(p=>p?.Length>=6).ToArray();
            if(rings.Length==0||rings.Skip(1).Any(r=>r.Take(3).Zip(rings[0],(x,y)=>(x-y)*(x-y)).Sum()>1e-12))
                throw new InvalidOperationException("This cap face does not have one unambiguous circular centre. Select the intended circular edge instead.");
            return rings[0];
        }
        internal MountAnchor[] CapturePoints(ComponentDefinition owner)
        {
            var manager=(SelectionMgr)model.SelectionManager;
            var count=manager.GetSelectedObjectCount2(-1);
            if(count==0)
                throw new InvalidOperationException("No CAD points are selected. Pick one or more mounting locations in SolidWorks, then click Capture.");
            var points=Enumerable.Range(1,count).Select(i=>ReadPoint(owner,manager,i)).ToArray();
            foreach(var point in points)Update(point);
            return points;
        }
        internal MountAnchor[] CaptureSteeringAxisPoints(string componentId)
        {
            var manager=(SelectionMgr)model.SelectionManager;
            if(manager.GetSelectedObjectCount2(-1)!=2)
                throw new InvalidOperationException("Select two CAD points in order, starting at the steering wheel pivot.");
            return new[]{ReadReferencePoint(componentId,manager,1),ReadReferencePoint(componentId,manager,2)};
        }
        internal static bool CanCreateMidpoint(MountAnchor first,MountAnchor second)=>
            first.ComponentId==second.ComponentId&&first.ComponentReference==second.ComponentReference&&first.CoordinateSpace==second.CoordinateSpace;

        internal MountAnchor CreateMidpoint(MountAnchor first,MountAnchor second)
        {
            if(!CanCreateMidpoint(first,second))
                throw new InvalidOperationException("Midpoint references must belong to the same CAD component or both be assembly datums.");
            var midpoint=new MountAnchor {ComponentId=first.ComponentId,Kind="midpoint",CoordinateSpace=first.CoordinateSpace,
                ComponentReference=first.ComponentReference,References=first.References.Concat(second.References).ToList(),
                BodyReferences=first.BodyReferences.Concat(second.BodyReferences).ToList()};
            Update(midpoint);
            return midpoint;
        }
        private MountAnchor ReadPoint(ComponentDefinition owner,SelectionMgr manager,int index,string kind=null)
        {
            var anchor=ReadReferencePoint(owner.Id,manager,index,kind);
            ValidateOwner(owner,anchor);
            return anchor;
        }
        internal void ValidateOwner(ComponentDefinition owner, MountAnchor anchor) => ValidateSavedOwner(owner, anchor);

        internal static void ValidateSavedOwner(ComponentDefinition owner, MountAnchor anchor)
        {
            if(anchor.ComponentId!=owner.Id)throw new InvalidOperationException("Mount owner has changed.");
            if(anchor.CoordinateSpace=="assembly"&&owner.Selections.Count==0)
                throw new InvalidOperationException("Assign physical CAD to this group before giving it an assembly mounting point.");
            var reference=anchor.ComponentReference;
            foreach(var bodyReference in anchor.BodyReferences ?? new List<string>())
            if(bodyReference!=null)
            {
                string id;using(var hash=SHA256.Create())id="body_" + BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(reference+"|"+bodyReference))).Replace("-", "").ToLowerInvariant().Substring(0,24);
                if(!owner.BodyIds.Contains(id))throw new InvalidOperationException("Selected mounting geometry belongs to a body outside this component's assignment.");
            }
            if(reference!=null&&owner.Selections.All(s=>s.ComponentReference!=reference && s.Reference!=reference))
            {
                if(string.IsNullOrEmpty(owner.GeometryDirectory))throw new InvalidOperationException("Export the component geometry before choosing this nested mounting point.");
                var geometry=JsonFile.Read<GeometryPackage>(System.IO.Path.Combine(owner.GeometryDirectory,"geometry.json"));
                if(!geometry.Meshes.Any(m=>m.ComponentReference==reference))throw new InvalidOperationException("Selected mounting geometry belongs to a different component.");
            }
        }
        private MountAnchor ReadReferencePoint(string componentId,SelectionMgr manager,int index,string kind=null)
        {
            var selected=manager.GetSelectedObject6(index,-1);
            if(selected is SketchArc arc&&arc.IsCircle()!=0)selected=arc.GetCenterPoint2();
            try {if(kind==null)Point(selected);else ShaftSurface(selected,kind);}
            catch(InvalidOperationException error)
            {
                var type=(swSelectType_e)manager.GetSelectedObjectType3(index,-1);
                throw new InvalidOperationException("CAD selection "+index+" ("+type+"). "+error.Message,error);
            }
            var component=manager.GetSelectedObjectsComponent4(index,-1) as Component2;
            var space=component==null?"assembly":"component";
            if(component==null&&!Datum(selected))
                throw new InvalidOperationException("Choose component geometry or an assembly reference point or sketch point.");
            var reference=component==null?null:Reference(component);
            var anchor=new MountAnchor {ComponentId=componentId,CoordinateSpace=space,ComponentReference=reference};
            if(kind!=null)anchor.Kind=kind;
            anchor.References.Add(Reference(selected));
            anchor.BodyReferences.Add(component==null?null:BodyReference(component,selected));
            return anchor;
        }
        public void Update(MountAnchor anchor)
        {
            var candidate=anchor.CopyForResolution();
            if (candidate.Offset==null || candidate.Offset.Length!=3 ||
                candidate.Offset.Any(v=>double.IsNaN(v)||double.IsInfinity(v)))
                throw new InvalidOperationException("Mount offsets require three finite coordinates.");
            ResolveGeometry(candidate);
            if (candidate.GeneratedSource=="auto_connect" || candidate.GeneratedSource=="joint_inference") {
                anchor.Position=candidate.Position;
                anchor.CircleAxis=null;
            } else anchor.StoreResolvedGeometry(candidate);
        }

        private Component2 DatumOccurrence(object item)
        {
            // Datum references resolve through the assembly; ask the native selection owner.
            var manager=(SelectionMgr)model.SelectionManager;
            manager.SuspendSelectionList();
            try
            {
                var selected=new[]{new System.Runtime.InteropServices.DispatchWrapper(item)};
                if (model.Extension.MultiSelect2(selected,false,null)!=1)
                    throw new InvalidOperationException("Mount datum occurrence is unavailable. Repair the mount.");
                return manager.GetSelectedObjectsComponent4(1,-1) as Component2;
            }
            finally { manager.ResumeSelectionList2(false); }
        }

        private void ResolveGeometry(MountAnchor anchor)
        {
            anchor.CircleAxis = null;
            // Generated sites are validated against exported geometry hashes by
            // the worker. They do not pretend to be native selected vertices.
            if(anchor.GeneratedSource=="auto_connect"||anchor.GeneratedSource=="joint_inference")
            {
                if(anchor.LocalPosition==null||anchor.LocalPosition.Length!=3)throw new InvalidOperationException("Generated point is missing its source position. Preview again.");
                var generatedPosition=anchor.LocalPosition.Zip(anchor.Offset,(a,b)=>a+b).ToArray();
                if(generatedPosition.Any(v=>double.IsNaN(v)||double.IsInfinity(v)))throw new InvalidOperationException("Mount offsets must be finite.");
                anchor.Position=AxisMapping.Matrix(AxisMapping.Standard).Select(row=>row.Zip(generatedPosition,(a,b)=>a*b).Sum()).ToArray();return;
            }
            var root=anchor.CoordinateSpace=="assembly";
            var component=root?null:Resolve(anchor.ComponentReference) as Component2;
            if(!root&&(component==null||component.IsSuppressed()))throw new InvalidOperationException("Mount component is unavailable.");
            if(anchor.References.Count<1||anchor.References.Count>2)throw new InvalidOperationException("Invalid mounting point references.");
            var entities=anchor.References.Select(Resolve).ToArray();
            if(root&&entities.Any(e=>!Datum(e)))throw new InvalidOperationException("Assembly mounts require datum points.");
            if(anchor.BodyReferences?.Count>0 && anchor.BodyReferences.Count!=entities.Length)
                throw new InvalidOperationException("Mount body references do not match its selected points. Repair the mount.");
            var bodies=new List<string>();
            for(var i=0;i<entities.Length;i++) {
                var item=entities[i];
                var occurrence=Datum(item) ? DatumOccurrence(item) : ((Entity)item).GetComponent() as Component2;
                if (root ? occurrence!=null : occurrence==null ||
                    app.IsSame(occurrence,component)!=(int)swObjectEquality.swObjectSame)
                    throw new InvalidOperationException("Mount geometry belongs to another component occurrence. Repair the mount.");
                var current=root?null:BodyReference(component,item);
                var saved=anchor.BodyReferences?.Count>0?anchor.BodyReferences[i]:null;
                if(saved!=null && (current==null || app.IsSame(Resolve(current),Resolve(saved))!=(int)swObjectEquality.swObjectSame))
                    throw new InvalidOperationException("Mount geometry now belongs to another body. Repair its reference.");
                bodies.Add(current);
            }
            anchor.BodyReferences=bodies;
            var shaftDatum=anchor.Kind=="shaft_axis"||anchor.Kind=="shaft_cap";
            var circle = shaftDatum ? ShaftSurface(entities.Single(),anchor.Kind)
                : entities.Length == 1 && entities[0] is Edge edge ? CircleParameters(edge) : null;
            var points = circle == null ? entities.Select(Point).ToArray() : new[] { circle.Take(3).ToArray() };
            var center=Enumerable.Range(0,3).Select(i=>points.Average(p=>p[i])).ToArray();
            anchor.LocalPosition=center;
            var adjusted=center.Zip(anchor.Offset,(a,b)=>a+b).ToArray();
            if(adjusted.Any(v=>double.IsNaN(v)||double.IsInfinity(v)))throw new InvalidOperationException("Mount offsets must be finite.");
            var math=(MathUtility)app.GetMathUtility();var point=(MathPoint)math.CreatePoint(adjusted);
            var transform = component?.Transform2;
            if(transform!=null)point=(MathPoint)point.MultiplyTransform(transform);
            var cad=(double[])point.ArrayData;var mapping=AxisMapping.Matrix(AxisMapping.Standard);
            double[] Map(double[] values) => mapping.Select(row => row.Zip(values, (a, b) => a * b).Sum()).ToArray();
            anchor.Position = Map(cad);
            if (circle?.Length >= 6)
            {
                var axis = circle.Skip(3).Take(3).ToArray();
                if (axis.All(value => !double.IsNaN(value) && !double.IsInfinity(value)) && axis.Any(value => value != 0))
                {
                    var direction = (MathVector)math.CreateVector(axis);
                    if (transform != null)
                        direction = (MathVector)direction.MultiplyTransform(transform);
                    var mapped = Map((double[])direction.ArrayData);
                    var length = Math.Sqrt(mapped.Sum(value => value * value));
                    if (length > 1e-8 && !double.IsInfinity(length))
                        anchor.CircleAxis = mapped.Select(value => value / length).ToArray();
                }
            }
            anchor.Status="resolved";
        }
    }
}
