using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Remoting.Messaging;
using System.Runtime.Remoting.Proxies;
using System.Runtime.CompilerServices;
using SolidWorks.Interop.sldworks;

public sealed class MaterialAssemblyFixture
{
    public interface FixturePart : ModelDoc2, PartDoc { }
    public interface FixtureEdge : Edge, Entity { }
    public interface FixtureFace : Face2, Entity { }
    public readonly object[] Datums = new object[9];
    public int[] PointSelection;
    public bool RejectSecondHighlight, GroundedHighlight;
    public Component2[] Occurrences;
    public Component2 Placement(object mapped)
    {
        return Stub<Component2>(call=>call.MethodName=="GetCorresponding" &&
            ReferenceEquals(call.Args[0],Datums[2]) ? mapped : null);
    }
    public readonly List<object> Highlighted = new List<object>();
    public double ShiftCap;
    public int ChangedDatum = -1;
    public double ShiftDatum;
    public bool MissingDatum, ForeignDatum;
    public bool SelectEdge, ForeignEdge;
    public bool SecondOccurrence;

    sealed class WithOutput
    {
        public object Value;
        public object Argument;
    }

    sealed class Proxy : RealProxy
    {
        readonly Func<IMethodCallMessage, object> read;
        readonly Type contract;
        public Proxy(Type type, Func<IMethodCallMessage,object> read) : base(type) { this.read = read; contract = type; }
        public override IMessage Invoke(IMessage message)
        {
            var call = (IMethodCallMessage)message;
            try
            {
                Type resultType = ((MethodInfo)call.MethodBase).ReturnType;
                object value;
                if (call.MethodName == "GetType" && resultType == typeof(Type)) value = contract;
                else if (call.MethodName == "GetHashCode") value = RuntimeHelpers.GetHashCode(this);
                else if (call.MethodName == "Equals") value = ReferenceEquals(call.Args[0], GetTransparentProxy());
                else value = read(call);
                var arguments = call.Args;
                var output = value as WithOutput;
                if (output != null)
                {
                    value = output.Value;
                    arguments[arguments.Length - 1] = output.Argument;
                }
                if (value == null && resultType.IsValueType && resultType != typeof(void))
                    value = Activator.CreateInstance(resultType);
                return new ReturnMessage(value, arguments, arguments.Length, call.LogicalCallContext, call);
            }
            catch(Exception error) { return new ReturnMessage(error, call); }
        }
    }

    static T Stub<T>(Func<IMethodCallMessage,object> read)
    {
        return (T)new Proxy(typeof(T), read).GetTransparentProxy();
    }

    public readonly ISldWorks App;
    public readonly string Document;
    public readonly string Database;
    public string Configuration = "Default";
    public int Stamp = 12;
    public Action ReadCamera;
    public bool FailBitmap, PanDuringCapture;
    public string LastBitmap;
    public double TranslationX;
    public int Zooms;
    public bool Sheet, MissingOwner;
    public bool RejectSelection, ForeignOccurrence, FailRestore;
    public bool Lightweight, FailHighlight, WrongHighlightOwner;
    public int Loads;
    public int SelectionMark;
    public int Writes;
    public bool AllowWrites, FailReadback;
    public readonly List<Body2> Selected = new List<Body2>();
    public readonly Body2[] Bodies = new Body2[3];
    public readonly string[] Materials = { "Steel", null, "Steel" };
    public string Inherited = "Aluminium";

    public MaterialAssemblyFixture(string folder, IntPtr window)
    {
        Document = Path.Combine(folder, "fixture.SLDASM");
        Database = Path.Combine(folder, "sample.sldmat");
        var partPath = Path.Combine(folder, "fixture.SLDPRT");
        var config = Stub<Configuration>(call => call.MethodName == "get_Name" ? Configuration : null);
        var manager = Stub<ConfigurationManager>(call => call.MethodName == "get_ActiveConfiguration" ? config : null);
        var features = Stub<FeatureManager>(call => null);
        Component2 component = null;
        bool editingPart = false;
        var partSelection = new List<Body2>();
        var otherOccurrence = Stub<Component2>(call => {
            if (call.MethodName=="GetSuppression2") return 3;
            if (call.MethodName=="get_Name2") return "Component-2";
            if (call.MethodName=="GetBodies3") return new WithOutput {Value=new object[]{Bodies[1]},Argument=null};
            return null;
        });
        var partBody = Stub<Body2>(call=>call.MethodName=="get_Name" ? (object)"Body 2" : null);
        var edge = Stub<FixtureEdge>(call=>{
            if (call.MethodName=="GetBody") return partBody;
            if (call.MethodName=="GetComponent") return ForeignEdge ? otherOccurrence : component;
            return null;
        });
        var selection = Stub<SelectionMgr>(call => {
            if(call.MethodName=="AddSelectionListObject")
            {
                if (RejectSecondHighlight && Highlighted.Count==1) return false;
                Highlighted.Add(call.Args[0]);SelectionMark=0;return true;
            }
            if(Highlighted.Count>0)
            {
                if(call.MethodName=="GetSelectedObjectCount2")return Highlighted.Count;
                if(call.MethodName=="GetSelectedObject6")return Highlighted[(int)call.Args[0]-1];
                if(call.MethodName=="GetSelectedObjectsComponent4")
                    return WrongHighlightOwner || ReferenceEquals(Highlighted[(int)call.Args[0]-1], Datums[3]) ? otherOccurrence :
                        GroundedHighlight ? null : component;
            }
            if (PointSelection!=null)
            {
                if (call.MethodName=="GetSelectedObjectCount2") return PointSelection.Length;
                if (call.MethodName=="GetSelectedObject6") return Datums[PointSelection[(int)call.Args[0]-1]];
            }
            switch (call.MethodName)
            {
                case "GetSelectedObjectCount2": return SelectEdge ? 1 : Selected.Count;
                case "GetSelectedObject6": return SelectEdge ? (object)edge : Selected[(int)call.Args[0] - 1];
                case "GetSelectedObjectMark": return SelectionMark;
                case "GetSelectedObjectsComponent4":
                    return MissingOwner ? null : WrongHighlightOwner ||
                        (SecondOccurrence && ReferenceEquals(Selected[(int)call.Args[0]-1],Bodies[1])) ? otherOccurrence : component;
                case "CreateSelectData":
                    int mark = 0;
                    return Stub<SelectData>(data => {
                        if (data.MethodName=="set_Mark") mark=(int)data.Args[0];
                        return data.MethodName=="get_Mark" ? (object)mark : null;
                    });
            }
            return null;
        });
        for (int index = 0; index < Bodies.Length; index++)
        {
            int slot = index;
            Bodies[slot] = Stub<Body2>(call => {
                switch (call.MethodName)
                {
                    case "get_Name": return "Body " + slot;
                    case "GetType": return Sheet && slot == 1 ? 1 : 0;
                    case "GetMaterialPropertyName": return new WithOutput {Value=Materials[slot],Argument=Database};
                    case "Select2":
                        if (FailHighlight && slot == 2) return false;
                        if (FailRestore && Writes>0 && !editingPart && (bool)call.Args[0]) return false;
                        if (RejectSelection && !(bool)call.Args[0]) return false;
                        var list = editingPart ? partSelection : Selected;
                        if (!editingPart) SelectionMark=call.Args[1] is SelectData ? ((SelectData)call.Args[1]).Mark : 0;
                        if (!(bool)call.Args[0]) list.Clear();
                        list.Add(Bodies[slot]);
                        return true;
                    case "SetMaterialProperty":
                        if (!AllowWrites || !editingPart || partSelection.Single()!=Bodies[slot] ||
                            (string)call.Args[0]!="Default" || (string)call.Args[1]!=Path.GetFileName(Database))
                            throw new Exception("Unexpected material write");
                        Writes++;
                        if (!FailReadback) Materials[slot]=(string)call.Args[2];
                        return 1;
                }
                return null;
            });
        }
        ModelDocExtension extension = null;
        var sourceSelection = Stub<SelectionMgr>(call => {
            if (call.MethodName=="GetSelectedObjectCount2") return partSelection.Count;
            if (call.MethodName=="GetSelectedObject6") return partSelection[(int)call.Args[0]-1];
            if (call.MethodName=="CreateSelectData") return Stub<SelectData>(data => null);
            return null;
        });
        var part = Stub<FixturePart>(call => {
            switch (call.MethodName)
            {
                case "GetTitle": return Path.GetFileName(partPath);
                case "get_Extension": return extension;
                case "get_SelectionManager": return sourceSelection;
                case "ClearSelection2": partSelection.Clear(); return null;
                case "get_FeatureManager": return features;
                case "GetPathName": return partPath;
                case "get_ConfigurationManager": return manager;
                case "GetBodies2": return Bodies.Cast<object>().ToArray();
                case "GetMaterialPropertyName2": return new WithOutput {Value=Inherited,Argument=Database};
                case "SetMaterialPropertyName2":
                    if (!AllowWrites || !editingPart || (string)call.Args[0]!="Default" ||
                        (string)call.Args[1]!=Database) throw new Exception("Unexpected part material write");
                    Writes++;
                    Inherited=(string)call.Args[2];
                    return null;
            }
            return null;
        });
        // A second occurrence can contain a solid with the very same name.
        var other = Stub<Body2>(call => call.MethodName == "get_Name" ? (object)"Body 2" : null);
        component = Stub<Component2>(call => {
            switch (call.MethodName)
            {
                case "GetSuppression2": return Lightweight ? 1 : 3;
                case "SetSuppression2":
                    if (!Lightweight || (int)call.Args[0]!=3) throw new Exception("Unexpected loading request");
                    Lightweight=false;
                    SelectionMark=0;
                    Loads++;
                    Selected.Clear();
                    return 0;
                case "GetBodies3": return new WithOutput {
                    Value=SecondOccurrence ? new object[]{Bodies[0],Bodies[2]} :
                        new object[]{Bodies[0],Bodies[1],ForeignOccurrence ? other : Bodies[2]},Argument=null};
                case "get_Name2": return "Component-1";
                case "GetPathName": return partPath;
                case "get_ReferencedConfiguration": return "Default";
                case "GetModelDoc2": return part;
            }
            return null;
        });
        var parent = Stub<Component2>(call => {
            if (call.MethodName=="GetSuppression2") return 3;
            if (call.MethodName=="get_Name2") return "Subassembly-1";
            if (call.MethodName=="GetChildren") return new object[]{component};
            return null;
        });
        for (int i=0;i<Datums.Length;i++)
        {
            int slot=i;
            int body=slot<3 ? 0 : slot<5 ? 1 : 2;
            Func<double[]> coordinates=()=>new double[]{
                (slot==1 ? .10 : slot==2 ? .05 : slot==6 ? -.25 : slot==7 ? .25+ShiftCap : 0)
                    + (slot==ChangedDatum ? ShiftDatum : 0),
                slot==8 ? .02 : 0, 0, 1, 0, 0, .01
            };
            var curve=Stub<Curve>(call=>{
                if (call.MethodName=="IsCircle") return true;
                if (call.MethodName=="get_CircleParams") return coordinates();
                return null;
            });
            var surface=Stub<Surface>(call=>{
                if (call.MethodName=="IsCylinder") return true;
                if (call.MethodName=="get_CylinderParams") return coordinates();
                return null;
            });
            Func<IMethodCallMessage,object> geometry=call=>{
                if (call.MethodName=="GetComponent") return ForeignEdge || (ForeignDatum && slot==ChangedDatum) ? otherOccurrence : component;
                if (call.MethodName=="GetBody") return Bodies[body];
                if (call.MethodName=="GetCurve") return curve;
                if (call.MethodName=="GetSurface") return surface;
                return null;
            };
            Datums[i]=slot==5 ? (object)Stub<FixtureFace>(geometry) : Stub<FixtureEdge>(geometry);
        }
        var math=Stub<MathUtility>(call=>{
            var coords=call.Args.Length>0?call.Args[0]:null;
            if (call.MethodName=="CreatePoint")
                return Stub<MathPoint>(point=>point.MethodName=="get_ArrayData"?coords:null);
            if (call.MethodName=="CreateVector")
                return Stub<MathVector>(vector=>vector.MethodName=="get_ArrayData"?coords:null);
            return null;
        });
        Occurrences=new[]{component,otherOccurrence};
        object[] entities = new object[] { component, Bodies[0], Bodies[1], Bodies[2], other, otherOccurrence, partBody, edge, parent }.Concat(Datums).ToArray();
        extension = Stub<ModelDocExtension>(call => {
            switch (call.MethodName)
            {
                case "GetObjectByPersistReference3":
                    var resolved=entities[((byte[])call.Args[0])[0]];
                    if (MissingDatum && ChangedDatum>=0 && ReferenceEquals(resolved,Datums[ChangedDatum]))
                        return new WithOutput {Value=null,Argument=1};
                    return new WithOutput {Value=resolved,Argument=0};
                case "GetPersistReference3":
                    int index = Array.FindIndex(entities, item => ReferenceEquals(item, call.Args[0]));
                    return index < 0 ? null : new byte[]{(byte)index};
            }
            return null;
        });
        var orientation = Stub<MathTransform>(call => new double[]{1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0});
        var translation = Stub<MathVector>(call => {if(ReadCamera!=null)ReadCamera();return new double[]{TranslationX,0,0};});
        var view = Stub<ModelView>(call => {
            switch (call.MethodName)
            {
                case "get_Scale2": return 0.5;
                case "get_Orientation3": return orientation;
                case "get_Translation3": return translation;
            }
            return null;
        });
        var model = Stub<ModelDoc2>(call => {
            switch (call.MethodName)
            {
                case "GetPathName": return Document;
                case "get_ActiveView": return view;
                case "SaveBMP":
                    LastBitmap=(string)call.Args[0];
                    using (var bitmap=new System.Drawing.Bitmap(96,54))
                    {
                        for (int i=0;i<96;i++)
                            for (int j=0;j<54;j++) bitmap.SetPixel(i,j,System.Drawing.Color.FromArgb(i*2,j*4,200));
                        bitmap.Save(LastBitmap,System.Drawing.Imaging.ImageFormat.Bmp);
                    }
                    if (PanDuringCapture) TranslationX+=0.01;
                    return !FailBitmap;
                case "GetTitle": return Path.GetFileName(Document);
                case "get_FeatureManager": return features;
                case "GetType": return 2;
                case "GetUpdateStamp": return Stamp;
                case "ViewZoomToSelection": Zooms++; return null;
                case "get_ConfigurationManager": return manager;
                case "get_Extension": return extension;
                case "get_SelectionManager": return selection;
                case "ClearSelection2": Highlighted.Clear(); Selected.Clear(); return null;
            }
            return null;
        });
        App = Stub<ISldWorks>(call => {
            switch (call.MethodName)
            {
                case "Frame": return Stub<Frame>(frame => frame.MethodName == "GetHWndx64" ? (object)window.ToInt64() : null);
                case "ActivateDoc3":
                    editingPart=(string)call.Args[0]==Path.GetFileName(partPath);
                    return new WithOutput {Value=editingPart ? (ModelDoc2)part : model, Argument=0};
                case "GetOpenDocumentByName": return model;
                case "get_ActiveDoc":
                case "get_IActiveDoc2": return editingPart ? (ModelDoc2)part : model;
                case "GetMathUtility": return math;
                case "GetMaterialDatabases": return new object[]{Database};
                case "IsSame": return ReferenceEquals(call.Args[0],call.Args[1]) ? 1 : 0;
            }
            return null;
        });
    }
}
