using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class Driveline
    {
        internal const int FixedAxisVersion=3;
        internal const string ShaftRole="drive_shaft";
        [DataMember(Name="version")] public int Version {get;set;}=1;
        [DataMember(Name="devices")] public List<DriveDevice> Devices {get;set;}=new List<DriveDevice>();
        [DataMember(Name="endpoints")] public List<DriveEndpoint> Endpoints {get;set;}=new List<DriveEndpoint>();
        [DataMember(Name="shafts")] public List<DriveShaft> Shafts {get;set;}=new List<DriveShaft>();
        [DataMember(Name="connections")] public List<DriveConnection> Connections {get;set;}=new List<DriveConnection>();
        public static readonly string[] DeviceTypes={"engine","clutch","cvt","reduction","shaft","differential","splitter","wheel"};
        internal static bool IsLegacyShaftRole(string role)=>role=="front_propshaft"||role=="cvt_output_shaft"||(role??"").EndsWith("_halfshaft",StringComparison.Ordinal);
        internal static bool IsHousingRole(string role)=>role=="engine"||role=="cvt"||role=="front_diff"||
            role=="gearbox"||role=="rear_diff"||role=="rear_final_drive"||role=="drive_housing";
        public static bool IsDriveRole(string role)=>IsLegacyShaftRole(role)||IsHousingRole(role)||
            role==ShaftRole||role=="shaft_carrier"||role=="drive_carrier";
        public Driveline Copy(){using(var stream=new MemoryStream()){var serializer=new DataContractJsonSerializer(typeof(Driveline));serializer.WriteObject(stream,this);stream.Position=0;return (Driveline)serializer.ReadObject(stream);}}
        public static Driveline Read(string path)=>FromJson(File.ReadAllText(path));
        public static Driveline FromJson(string json){using(var stream=new MemoryStream(System.Text.Encoding.UTF8.GetBytes(json))){var result=(Driveline)new DataContractJsonSerializer(typeof(Driveline),new DataContractJsonSerializerSettings {UseSimpleDictionaryFormat=true}).ReadObject(stream);result.Normalize();return result;}}
        public void Normalize()
        {
            if(Version<1||Version>FixedAxisVersion)throw new InvalidDataException("Unsupported driveline graph version.");
            Devices=Devices??new List<DriveDevice>();Endpoints=Endpoints??new List<DriveEndpoint>();Shafts=Shafts??new List<DriveShaft>();Connections=Connections??new List<DriveConnection>();
            foreach(var device in Devices){if(string.IsNullOrWhiteSpace(device.Name))device.Name=device.Id??"Device";device.Ports=device.Ports??new List<DrivePort>();device.Parameters=device.Parameters??new Dictionary<string,double>();foreach(var port in device.Ports)if(string.IsNullOrWhiteSpace(port.Name))port.Name=port.Id??"Port";}
            foreach(var endpoint in Endpoints)if(string.IsNullOrWhiteSpace(endpoint.Name))endpoint.Name=endpoint.Id??"Endpoint";
            foreach(var shaft in Shafts)if(string.IsNullOrWhiteSpace(shaft.Name))shaft.Name=shaft.Id??"Shaft";
            foreach(var connection in Connections)if(string.IsNullOrWhiteSpace(connection.Name))connection.Name=connection.Id??"Connection";
        }
        // 1 = centre, 2 = centre and axis. Wheel datums can come from suspension.
        internal Dictionary<string,int> DatumRequirements()
        {
            var result=new Dictionary<string,int>();
            void Require(string id,int level){if(!string.IsNullOrEmpty(id))result[id]=Math.Max(result.TryGetValue(id,out var prior)?prior:0,level);}
            if(Version==1){foreach(var endpoint in Endpoints)Require(endpoint.Id,2);return result;}
            foreach(var shaft in Shafts.Where(s=>s.Measurement==null))
                foreach(var end in new[]{shaft.A,shaft.B})
                    Require(end,shaft.Representation=="ideal"||Version>=FixedAxisVersion&&shaft.Representation=="fixed_axis"?1:2);
            foreach(var link in Connections.Where(l=>l.Kind!="internal" && l.Kind!="direct"))
            {int level=link.Kind=="slider"?2:1;Require(link.A,level);Require(link.B,level);}
            foreach(var device in Devices.Where(d=>d.Type=="engine"))foreach(var port in device.Ports)Require(port.Endpoint,2);
            var outputs=new HashSet<string>(Devices.SelectMany(d=>d.Ports).Where(p=>p.Direction=="output").Select(p=>p.Endpoint));
            foreach(var wheel in Devices.Where(d=>d.Type=="wheel").SelectMany(d=>d.Ports))
            {
                var pending=new Stack<string>();var visited=new HashSet<string>();pending.Push(wheel.Endpoint);
                while(pending.Count>0){
                    var current=pending.Pop();
                    if(string.IsNullOrEmpty(current)||!visited.Add(current))continue;
                    if(outputs.Contains(current)){Require(current,2);continue;}
                    foreach(var shaft in Shafts.Where(s=>s.A==current||s.B==current))pending.Push(shaft.A==current?shaft.B:shaft.A);
                    foreach(var link in Connections.Where(l=>l.Kind!="bearing" && (l.A==current||l.B==current)))pending.Push(link.A==current?link.B:link.A);
                }
                if(wheel.Endpoint!=null)result.Remove(wheel.Endpoint);
            }
            return result;
        }

        internal bool IsEngineOutput(string endpointId) => Devices.Any(d => d.Type == "engine" &&
            d.Ports.Any(p => p.Direction == "output" && p.Endpoint == endpointId));

        internal bool IsHalfshaftReactionPort(string endpointId)
        {
            if (Version != FixedAxisVersion || string.IsNullOrEmpty(endpointId) ||
                !Devices.Any(d => d.Type != "engine" && d.Ports.Any(p => p.Direction == "output" && p.Endpoint == endpointId)))
                return false;

            var wheelInputs = new HashSet<string>(Devices.Where(d => d.Type == "wheel" &&
                (d.Wheel == "FL" || d.Wheel == "FR" || d.Wheel == "RL" || d.Wheel == "RR"))
                .SelectMany(d => d.Ports).Where(p => p.Direction == "input" && !string.IsNullOrEmpty(p.Endpoint))
                .Select(p => p.Endpoint));
            return Shafts.Any(s => s.Representation == "ideal" && s.A != s.B &&
                (s.A == endpointId && wheelInputs.Contains(s.B) || s.B == endpointId && wheelInputs.Contains(s.A)));
        }

        internal bool UsesCircularReactionAxis(VehicleProject project, DriveEndpoint endpoint)
        {
            if (string.IsNullOrEmpty(endpoint.Anchor) || !string.IsNullOrEmpty(endpoint.AxisAnchor) ||
                !string.IsNullOrEmpty(endpoint.Joint) || !IsHalfshaftReactionPort(endpoint.Id))
                return false;

            var axis = project.Anchors.FirstOrDefault(a => a.Id == endpoint.Anchor &&
                a.ComponentId == endpoint.Component && a.Status == "resolved")?.CircleAxis;
            if (axis?.Length != 3 || axis.Any(v => double.IsNaN(v) || double.IsInfinity(v))) return false;
            var length = Math.Sqrt(axis.Sum(v => v * v));
            return length >= 1e-8 && Math.Abs(axis[0]) / length > 1e-6;
        }

        public IEnumerable<string> ReferenceIssues(VehicleProject project) => ReferenceIssueDetails(project).Select(issue => issue.Message);

        internal IEnumerable<(string Message, bool EngineAxis, string TargetKind, string TargetId)> ReferenceIssueDetails(VehicleProject project)
        {
            var requirements=DatumRequirements();
            foreach(var engine in Devices.Where(d=>d.Type=="engine"))
            {
                var output=engine.Ports.FirstOrDefault(p=>p.Direction=="output")?.Endpoint;
                if(output==null)continue;
                var links=Connections.Where(c=>c.A==output||c.B==output).ToArray();
                var nextId=links.Length==1?(links[0].A==output?links[0].B:links[0].A):null;
                var next=nextId==null?null:Devices.FirstOrDefault(d=>d.Ports.Any(p=>p.Direction=="input"&&p.Endpoint==nextId));
                if(next?.Type!="clutch"||Shafts.Any(s=>s.A==output||s.B==output))
                {
                    var destination=next==null||next.Type=="clutch"?null:DrivelineEditing.LaunchClutchDestination(next);
                    var route=destination==null?"directly after the engine":"between the engine and "+destination;
                    yield return (engine.Name+": connect a launch clutch "+route+".",false,"device",engine.Id);
                }
            }
            foreach(var endpoint in Endpoints)
            {
                requirements.TryGetValue(endpoint.Id,out var required);
                var owner=project.Components.FirstOrDefault(c=>c.Id==endpoint.Component);
                if(owner==null){yield return (endpoint.Name+": missing CAD owner", false, "endpoint", endpoint.Id);continue;}
                if(ComponentAssignments.State(project,owner,false)!="saved")yield return (endpoint.Name+": assign this assembly's physical CAD", false, "endpoint", endpoint.Id);
                if(Version>=FixedAxisVersion&&required==0)continue;
                var engineAxis = required == 2 && IsEngineOutput(endpoint.Id);
                var halfshaftAxis = required == 2 && IsHalfshaftReactionPort(endpoint.Id);
                var captureAxis = halfshaftAxis ? "capture the reaction axis from the circular output edge or an axis point" : "capture axis point";
                (string, bool, string, string) DatumIssue(string other, string crank) =>
                    (endpoint.Name + ": " + (engineAxis ? crank : other), engineAxis, "endpoint", endpoint.Id);
                bool ResolvedAnchor(string id) => project.Anchors.Any(a=>a.Id==id&&a.ComponentId==owner.Id&&a.Status=="resolved");
                if((Version>=FixedAxisVersion && UsesSuspensionDatum(endpoint.Id)) ||
                    (Version>=2 && endpoint.Position==null && endpoint.Axis==null && string.IsNullOrEmpty(endpoint.Anchor)&&string.IsNullOrEmpty(endpoint.AxisAnchor)&&string.IsNullOrEmpty(endpoint.Joint))){
                    var missing = halfshaftAxis ? "capture centre and reaction axis at the circular output edge" :
                        required == 2 ? "capture centre and axis point" : "capture centre";
                    if(required>0)yield return DatumIssue(missing,
                        "Select the engine output socket. Capture the crankshaft centre and a second point along its positive axis for torque reaction.");
                    continue;
                }
                if(!string.IsNullOrEmpty(endpoint.Joint))
                {
                    var joint=project.JointWorkspace.Joints.FirstOrDefault(j=>j.Id==endpoint.Joint&&j.Status=="approved"&&string.IsNullOrEmpty(j.Issue)&&(j.Parent==owner.Id||j.Child==owner.Id));
                    var axisReady=required<2||(!string.IsNullOrEmpty(endpoint.AxisAnchor)?ResolvedAnchor(endpoint.AxisAnchor):joint?.Axis?.Length==3);
                    if(joint?.Center?.Length!=3||!axisReady)
                        yield return DatumIssue("review joint centre and capture axis point", "Review the joint supplying the crankshaft centre and axis on the engine output socket.");
                }
                else if(!string.IsNullOrEmpty(endpoint.Anchor)||!string.IsNullOrEmpty(endpoint.AxisAnchor)){
                    if(!ResolvedAnchor(endpoint.Anchor))
                        yield return DatumIssue(string.IsNullOrEmpty(endpoint.Anchor) ? "capture centre" : "repair captured centre",
                            "Capture the crankshaft centre on the engine output socket.");
                    if (required==2 && !string.IsNullOrEmpty(endpoint.AxisAnchor) && !ResolvedAnchor(endpoint.AxisAnchor))
                        yield return DatumIssue("repair captured axis point", "Capture a second point along the positive crankshaft axis on the engine output socket.");
                    if (required == 2 && string.IsNullOrEmpty(endpoint.AxisAnchor) && !UsesCircularReactionAxis(project, endpoint))
                        yield return DatumIssue(captureAxis, "Capture a second point along the positive crankshaft axis on the engine output socket.");
                }else if(required>0 && endpoint.Position?.Length!=3 || required==2 && endpoint.Axis?.Length!=3)
                    yield return DatumIssue("complete the required datum", "Complete the crankshaft centre and axis on the engine output socket.");
            }
            foreach(var shaft in Shafts.Where(s=>s.Representation=="ideal"||s.Representation=="fixed_axis"))
            {
                var owner=project.Components.FirstOrDefault(c=>c.Id==shaft.Component);
                if(owner==null)yield return (shaft.Name+": missing CAD owner", false, "shaft", shaft.Id);
                else if(Version>=FixedAxisVersion&&(owner.MvpRole!=ShaftRole||owner.Representation=="visual_only"))yield return (shaft.Name+": assign a physical Driveshaft CAD group", false, "shaft", shaft.Id);
                else if(ComponentAssignments.State(project,owner,false)!="saved")yield return (shaft.Name+": assign this assembly's physical CAD", false, "shaft", shaft.Id);
                else if(shaft.Measurement!=null && (shaft.Measurement.HasNativeReferences
                    ? !shaft.Measurement.References.All(id=>id!=null&&project.Anchors.Any(a=>a.Id==id&&a.ComponentId==owner.Id&&a.Status=="resolved"))
                    : !shaft.Measurement.HasReviewedGeometry))
                    yield return (shaft.Name+": measure the shaft cylinder and both caps again.", false, "shaft", shaft.Id);
            }
            if(Devices.Count(d=>d.Type=="engine")!=1||Devices.Count(d=>d.Type=="cvt")!=1)yield return ("Declare one engine and one controlled CVT", false, null, null);
            if(!Devices.Any(d=>d.Type=="wheel"))yield return ("Connect at least one wheel hub", false, null, null);
            if(Version>=FixedAxisVersion)
                foreach(var device in Devices.Where(d=>d.Type=="wheel"))
                {
                    var input=device.Ports.FirstOrDefault(p=>p.Direction=="input")?.Endpoint;
                    if(!Shafts.Any(s=>s.Representation=="ideal"&&(s.A==input||s.B==input)))
                        yield return (device.Name+": bind one Driveshaft CAD group to this suspension halfshaft", false, "device", device.Id);
                }
        }
        internal bool UsesSuspensionDatum(string id)=>Devices.Any(d=>d.Type=="wheel"&&d.Ports.Any(p=>p.Endpoint==id));
        internal IEnumerable<JointDefinition> CompatiblePortJoints(VehicleProject project,DriveEndpoint endpoint)
        {
            DatumRequirements().TryGetValue(endpoint.Id,out var level);
            return project.JointWorkspace.Joints.Where(j=>j.Status=="approved"&&string.IsNullOrEmpty(j.Issue)&&FiniteVector(j.Center)&&
                (j.Parent==endpoint.Component||j.Child==endpoint.Component)&&
                (endpoint.Member==null||j.ParentMember==endpoint.Member||j.ChildMember==endpoint.Member)&&
                (level<2&&j.Axis==null||FiniteVector(j.Axis)&&j.Axis.Sum(v=>v*v)>1e-16));
        }
        private static bool FiniteVector(double[] value)=>value?.Length==3&&!value.Any(v=>double.IsNaN(v)||double.IsInfinity(v));
    }
    [DataContract] internal sealed class DriveDevice
    {
        [DataMember(Name="id"),ReadOnly(true)] public string Id {get;set;}="device_"+Guid.NewGuid().ToString("N");
        [DataMember(Name="name")] public string Name {get;set;}="Device";
        [DataMember(Name="type")] public string Type {get;set;}="reduction";
        [DataMember(Name="component")] public string Component {get;set;}
        [DataMember(Name="wheel",EmitDefaultValue=false)] public string Wheel {get;set;}
        [DataMember(Name="ports")] public List<DrivePort> Ports {get;set;}=new List<DrivePort>();
        [DataMember(Name="parameters")] public Dictionary<string,double> Parameters {get;set;}=new Dictionary<string,double>();
        public override string ToString()=>Name+" ("+Type+")";
    }
    [DataContract] internal sealed class DrivePort
    {
        [DataMember(Name="id"),ReadOnly(true)] public string Id {get;set;}="port_"+Guid.NewGuid().ToString("N");
        [DataMember(Name="name")] public string Name {get;set;}="Port";
        [DataMember(Name="direction")] public string Direction {get;set;}="output";
        [DataMember(Name="index")] public int Index {get;set;}=1;
        [DataMember(Name="endpoint")] public string Endpoint {get;set;}
        public override string ToString()=>Name+" ("+Direction+" "+Index+")";
    }
    [DataContract] internal sealed class DriveEndpoint
    {
        [DataMember(Name="id"),ReadOnly(true)] public string Id {get;set;}="endpoint_"+Guid.NewGuid().ToString("N");
        [DataMember(Name="name")] public string Name {get;set;}="Endpoint";
        [DataMember(Name="component")] public string Component {get;set;}
        [DataMember(Name="member",EmitDefaultValue=false)] public string Member {get;set;}
        [DataMember(Name="anchor",EmitDefaultValue=false),ReadOnly(true)] public string Anchor {get;set;}
        [DataMember(Name="axis_anchor",EmitDefaultValue=false),ReadOnly(true)] public string AxisAnchor {get;set;}
        [DataMember(Name="joint",EmitDefaultValue=false),ReadOnly(true)] public string Joint {get;set;}
        [DataMember(Name="position",EmitDefaultValue=false),Browsable(false)] public double[] Position {get;set;}
        [DataMember(Name="axis",EmitDefaultValue=false),Browsable(false)] public double[] Axis {get;set;}
        public override string ToString()=>Name;
    }
    [DataContract] internal sealed class DriveShaft
    {
        [DataMember(Name="id"),ReadOnly(true)] public string Id {get;set;}="section_"+Guid.NewGuid().ToString("N");
        [DataMember(Name="name")] public string Name {get;set;}="Shaft section";
        [DataMember(Name="component")] public string Component {get;set;}
        [DataMember(Name="member",EmitDefaultValue=false)] public string Member {get;set;}
        [DataMember(Name="a")] public string A {get;set;}
        [DataMember(Name="b")] public string B {get;set;}
        [DataMember(Name="representation",EmitDefaultValue=false)] public string Representation {get;set;}
        [DataMember(Name="half_travel_m",EmitDefaultValue=false)] public double HalfTravel {get;set;}
        [DataMember(Name="legacy_plunge_m",EmitDefaultValue=false),ReadOnly(true)] public double LegacyPlunge {get;set;}
        [DataMember(Name="measurement",EmitDefaultValue=false)] public DriveShaftMeasurement Measurement {get;set;}
        public override string ToString()=>Name;
    }
    [DataContract] internal sealed class DriveShaftMeasurement
    {
        [DataMember(Name="shaft_axis",EmitDefaultValue=false)] public string ShaftAxis;
        [DataMember(Name="input_cap",EmitDefaultValue=false)] public string InputCap;
        [DataMember(Name="output_cap",EmitDefaultValue=false)] public string OutputCap;
        [DataMember(Name="axis_origin",EmitDefaultValue=false)] public double[] Origin;
        [DataMember(Name="axis",EmitDefaultValue=false)] public double[] Axis;
        [DataMember(Name="input",EmitDefaultValue=false)] public double[] Input;
        [DataMember(Name="output",EmitDefaultValue=false)] public double[] Output;
        [DataMember(Name="input_normal",EmitDefaultValue=false)] public double[] InputNormal;
        [DataMember(Name="output_normal",EmitDefaultValue=false)] public double[] OutputNormal;
        internal IEnumerable<string> References=>new[]{ShaftAxis,InputCap,OutputCap};
        internal bool HasNativeReferences=>References.Any(id=>id!=null);
        internal bool HasReviewedGeometry=>new[]{Origin,Axis,Input,Output,InputNormal,OutputNormal}.All(Finite);

        private static double Dot(double[] a,double[] b)=>a.Zip(b,(x,y)=>x*y).Sum();
        private static double[] Diff(double[] a,double[] b)=>a.Zip(b,(x,y)=>x-y).ToArray();
        private static bool Finite(double[] value)=>value?.Length==3&&!value.Any(x=>double.IsNaN(x)||double.IsInfinity(x));
        internal static void CheckCap(MountAnchor axis,MountAnchor cap)
        {
            if(!Finite(axis.Position)||!Finite(axis.CircleAxis)||!Finite(cap.Position)||!Finite(cap.CircleAxis))
                throw new InvalidOperationException("The shaft cylinder and cap need a measurable centre and direction.");
            var u=axis.CircleAxis;
            var offset=Diff(cap.Position,axis.Position);
            var projection=Dot(offset,u);
            var lateral=Diff(offset,u.Select(v=>projection*v).ToArray());
            if(Dot(lateral,lateral)>1e-8||Math.Abs(Dot(cap.CircleAxis,u))<Math.Sqrt(1-1e-6))
                throw new InvalidOperationException("The cap centre must lie on the shaft cylinder axis and its face must be normal to the axis.");
        }
        internal static double[] Direction(MountAnchor axis,MountAnchor input,MountAnchor output)
        {
            CheckCap(axis,input);
            CheckCap(axis,output);
            var u=axis.CircleAxis;
            var distance=Dot(Diff(output.Position,input.Position),u);
            if(Math.Abs(distance)<.001)
                throw new InvalidOperationException("Pick distinct input and output caps at least 1 mm apart along the shaft axis.");
            return u.Select(v=>distance<0?-v:v).ToArray();
        }
    }
    [DataContract] internal sealed class DriveConnection
    {
        [DataMember(Name="id"),ReadOnly(true)] public string Id {get;set;}="connection_"+Guid.NewGuid().ToString("N");
        [DataMember(Name="name")] public string Name {get;set;}="Joint";
        [DataMember(Name="a")] public string A {get;set;}
        [DataMember(Name="b")] public string B {get;set;}
        [DataMember(Name="kind")] public string Kind {get;set;}="spherical";
        [DataMember(Name="travel")] public double Travel {get;set;}
        public override string ToString()=>Name+" ("+Kind+")";
    }
}
