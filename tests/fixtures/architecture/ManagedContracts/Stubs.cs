// Managed adapters for the source-linked owners. They do not model SolidWorks physics or COM.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.Json;

// The native IDispatch wrapper cannot run on Linux. Only its argument container is
// replaced here; the production owner still performs selection scope and identity checks.
namespace System.Runtime.InteropServices
{
    public sealed class DispatchWrapper
    {
        public object WrappedObject { get; }
        public DispatchWrapper(object value) { WrappedObject=value; }
    }
}

namespace SolidWorks.Interop.swconst
{
    public enum swObjectEquality { swObjectSame = 1 }
    public enum swSelectType_e { Fixture = 0 }
}

namespace SolidWorks.Interop.sldworks
{
    public interface ISldWorks { object GetMathUtility(); int IsSame(object a, object b); }
    public sealed class FixtureApp : ISldWorks
    {
        public object GetMathUtility() => new MathUtility();
        public int IsSame(object a, object b) => ReferenceEquals(a,b) ? 1 : 0;
    }
    public class NativeItem { public Component2 Owner; }
    public class Entity : NativeItem { public object GetComponent() => Owner; }
    public class Body2 { public string Name; }
    public class Component2
    {
        public MathTransform Transform2;
        public Body2[] Bodies = Array.Empty<Body2>();
        public bool Suppressed;
        public bool IsSuppressed() => Suppressed;
        public object GetBodies3(int kind,out object info) { info=null;return Bodies.Cast<object>().ToArray(); }
    }
    public class Vertex : Entity
    {
        public double[] Coordinates;
        public Edge[] Edges = Array.Empty<Edge>();
        public object GetPoint() => Coordinates;
        public object GetEdges() => Edges.Cast<object>().ToArray();
    }
    public class Edge : Entity
    {
        public Body2 Body;
        public Curve Curve;
        public Body2 GetBody() => Body;
        public object GetCurve() => Curve;
    }
    public class Face2 : Entity
    {
        public Body2 Body;
        public Surface Surface;
        public Loop2[] Loops = Array.Empty<Loop2>();
        public object GetBody() => Body;
        public Surface GetSurface() => Surface;
        public object GetLoops() => Loops.Cast<object>().ToArray();
    }
    public class Surface
    {
        public bool Cylinder, Plane;
        public object CylinderParams;
        public bool IsCylinder() => Cylinder;
        public bool IsPlane() => Plane;
    }
    public class Loop2
    {
        public bool Outer;
        public Edge[] Edges = Array.Empty<Edge>();
        public bool IsOuter() => Outer;
        public object GetEdges() => Edges.Cast<object>().ToArray();
    }
    public class Curve
    {
        public bool Circle;
        public object CircleParams;
        public bool IsCircle() => Circle;
    }
    public class Feature : NativeItem
    {
        public object Specific;
        public object GetSpecificFeature2() => Specific;
    }
    public class RefPoint : NativeItem
    {
        public double[] Coordinates;
        public object GetRefPoint() => new MathPoint(Coordinates);
    }
    public class SketchPoint : NativeItem
    {
        public double X,Y,Z;
        public Sketch Sketch = new Sketch();
        public Sketch GetSketch() => Sketch;
    }
    public class SketchArc
    {
        public SketchPoint Center;
        public int IsCircle() => 1;
        public SketchPoint GetCenterPoint2() => Center;
    }
    public class Sketch
    {
        public bool ThreeDimensional = true;
        public MathTransform ModelToSketchTransform;
        public bool Is3D() => ThreeDimensional;
    }
    public class MathTransform
    {
        public double[] Translation = new double[3];
        public MathTransform Inverse() => new MathTransform { Translation=Translation.Select(x=>-x).ToArray() };
    }
    public class MathPoint
    {
        public object ArrayData;
        public MathPoint(double[] xyz) { ArrayData=xyz.ToArray(); }
        public object MultiplyTransform(MathTransform transform) =>
            new MathPoint(((double[])ArrayData).Zip(transform.Translation,(a,b)=>a+b).ToArray());
    }
    public class MathVector
    {
        public object ArrayData;
        public object MultiplyTransform(MathTransform transform) => this;
    }
    public class MathUtility
    {
        public object CreatePoint(double[] xyz) => new MathPoint(xyz);
        public object CreateVector(double[] xyz) => new MathVector { ArrayData=xyz.ToArray() };
    }
    public sealed class SelectionMgr
    {
        public List<object> Picks = new List<object>();
        public readonly Stack<List<object>> Suspended = new Stack<List<object>>();
        public int SuspendCount, ResumeCount;
        public void SuspendSelectionList() { SuspendCount++;Suspended.Push(Picks);Picks=new List<object>(); }
        public void ResumeSelectionList2(bool merge) { ResumeCount++;Picks=Suspended.Pop(); }
        public int GetSelectedObjectCount2(int mark) => Picks.Count;
        public object GetSelectedObject6(int index,int mark) => Picks[index-1];
        public object GetSelectedObjectsComponent4(int index,int mark) => (Picks[index-1] as NativeItem)?.Owner;
        public int GetSelectedObjectType3(int index,int mark) => 0;
    }
    public sealed class ModelDoc2
    {
        public readonly SelectionMgr SelectionManager = new SelectionMgr();
        public readonly ModelDocExtension Extension;
        public ModelDoc2() { Extension=new ModelDocExtension(this); }
    }
    public sealed class ModelDocExtension
    {
        private readonly ModelDoc2 model;
        private readonly Dictionary<string,object> objects = new Dictionary<string,object>();
        public bool RefuseSelection, ThrowSelection;
        public ModelDocExtension(ModelDoc2 model) { this.model=model; }
        public object GetPersistReference3(object value)
        {
            var pair=objects.FirstOrDefault(p=>ReferenceEquals(p.Value,value));
            if(pair.Key!=null)return Convert.FromBase64String(pair.Key);
            var bytes=BitConverter.GetBytes(objects.Count+1);
            objects.Add(Convert.ToBase64String(bytes),value);return bytes;
        }
        public object GetObjectByPersistReference3(byte[] bytes,out int status)
        {
            var found=objects.TryGetValue(Convert.ToBase64String(bytes),out var value);
            status=found?0:1;return value;
        }
        public int MultiSelect2(object selected,bool append,object data)
        {
            if(ThrowSelection)throw new InvalidOperationException("Fixture selection failed.");
            if(RefuseSelection)return 0;
            var items=((DispatchWrapper[])selected).Select(w=>w.WrappedObject).ToList();
            if(!append)model.SelectionManager.Picks.Clear();
            model.SelectionManager.Picks.AddRange(items);return items.Count;
        }
    }
}

namespace BeamNG.Cad.Preparation
{
    internal sealed class SelectionReference { public string Kind,Reference,ComponentReference,Name; }
    internal sealed class FrameAssignment
    {
        public string Configuration;
        public List<SelectionReference> Selections = new List<SelectionReference>();
    }
    internal sealed class CoiloverNativeSpringState { }
    internal static class VehicleConfiguration
    {
        internal static string State(object value) => value==null ? null :
            JsonSerializer.Serialize(value,new JsonSerializerOptions { IncludeFields=true });
    }
    internal sealed class VehicleProject
    {
        internal List<ComponentDefinition> Components=new List<ComponentDefinition>();
        internal List<MountAnchor> Anchors=new List<MountAnchor>();
        internal List<LimitStrap> LimitStraps;
        internal object SaveAttempt=new object();
        internal void Save()
        {
            try { LimitStrap.ValidateSave(this,null); }
            finally { SaveAttempt=new object(); }
        }
    }
    internal sealed class ComponentDefinition
    {
        public string Representation="physical";
        public string Id="owner",Name="fixture",MvpRole="fl_spring_damper",CadSourceDocument,Configuration;
        public string GeometryDirectory,AppearancePackageState="ready",AppearancePackageError="old diagnostic";
        public List<SelectionReference> Selections = new List<SelectionReference>();
        public List<string> BodyIds = new List<string>();
        public CoiloverAppearance AppearanceCoilover;
        public CoiloverSpring CoiloverSpring;
    }
    internal sealed class JointWorkspace { public List<MovingMember> Members = new List<MovingMember>(); }
    internal sealed class MovingMember { public string ComponentId,Kind;public List<string> BodyIds; }
    internal sealed class GeometryPackage
    {
        public string Format,SourceDocument,Configuration;
        public int Version;
        public FrameAssignment Assignment;
        public List<Mesh> Meshes;
    }
    internal sealed class Mesh { public string Id,ComponentReference; }
    internal static class JsonFile
    {
        public static T Read<T>(string path) => JsonSerializer.Deserialize<T>(System.IO.File.ReadAllText(path),
            new JsonSerializerOptions { IncludeFields=true });
    }
    internal static class ComponentAssignments
    {
        public static bool SameDocument(string a,string b) => string.Equals(a,b,StringComparison.OrdinalIgnoreCase);
    }
    internal static class CompanionAssemblyLink
    {
        public static string Serialized(object value,Type type) => JsonSerializer.Serialize(value,type,
            new JsonSerializerOptions { IncludeFields=true });
    }
}
