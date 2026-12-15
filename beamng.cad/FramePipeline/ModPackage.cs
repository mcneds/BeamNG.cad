using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Runtime.Serialization;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.Preparation;
using BeamNG.Cad.Diagnostics;

namespace BeamNG.Cad.FramePipeline
{
    [DataContract] internal sealed class ModProfile
    {
        [DataMember] public string Name="Frame";
        [DataMember] public string Brand="Mochi";
        [DataMember] public string Author="ak1di";
        [DataMember] public string Description="Generated static frame from CAD.";
        [DataMember] public string Configuration="CAD frame";
        [DataMember] public string PreviewImage="";
        public static string DefaultPath => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"beamng.cad","mod-profile.json");
        public static ModProfile Load(string path) => File.Exists(path)?JsonFile.Read<ModProfile>(path):new ModProfile();
        public void Save(string path)
        {
            if(string.IsNullOrWhiteSpace(Name)||string.IsNullOrWhiteSpace(Configuration))throw new InvalidDataException("Enter a vehicle name and configuration name.");
            if(!string.IsNullOrEmpty(PreviewImage)&&!File.Exists(PreviewImage))throw new FileNotFoundException("Choose an existing preview image.",PreviewImage);
            JsonFile.Write(path,this);
        }
    }
    [DataContract] internal sealed class ModBuildRecord
    {
        [DataMember] public string format=null;
        [DataMember] public int version=0;
        [DataMember] public ProjectIdentity identity=null;
        [DataMember] public ModIdentityExport identity_export=null;
        [DataMember] public ModParentPins component_provenance_sha256=null;
        [DataMember] public string status=null;
        [DataMember] public string zip_file=null;
        [DataMember] public string zip_sha256=null;
        [DataMember(EmitDefaultValue=false)] public string component_manifest_sha256=null;
        [DataMember(EmitDefaultValue=false)] public string physics_sha256=null;
        [DataMember] public string parent_receipt=null;
        [DataMember(EmitDefaultValue=false)] public ModProfile customization=null;
        [DataMember] public string generation_status=null;
        [DataMember] public string recording_status=null;
        [DataMember] public string qualification_status=null;
        [DataMember] public ModCalibrationRecord calibration=null;
    }
    [DataContract] internal sealed class ModIdentityExport
    {
        [DataMember] public string source_sha256=null;
    }
    [DataContract] internal sealed class ModCalibrationRecord
    {
        [DataMember] public ModCalibrationInputs input_sha256=null;
        [DataMember(Name="case")] public string MaterialCase=null;
        [DataMember] public string generation=null;
    }
    [DataContract] internal sealed class ModCalibrationInputs
    {
        [DataMember(Name="mochi_hull.off")] public string Hull=null;
    }
    [DataContract] internal sealed class ModParentPins
    {
        [DataMember(Name="provenance/frame-receipt.json")] public string Frame=null;
        [DataMember(Name="provenance/baseline-receipt.json")] public string Baseline=null;
        [DataMember(Name="provenance/wheel-reuse-baseline-receipt.json")] public string WheelBaseline=null;
        internal string Parent => WheelBaseline ?? Baseline ?? Frame;
    }
    [DataContract] internal sealed class ModSelectorInfo
    {
        [DataMember] public string Name=null;
        [DataMember] public string Brand=null;
    }
    internal static class ModPackage
    {
        public static string Model(ModBuildRecord record)=>record.identity?.Namespace??"mochi";
        public static string ZipName(ModBuildRecord record)=>record.identity==null?"ak1di_mochi.zip":record.identity.Namespace+".zip";
        public static string ArchivePath(string receipt)
        {
            if(!File.Exists(receipt))throw new FileNotFoundException("Package the mod first, or choose an existing build receipt.",receipt);
            var record=JsonFile.Read<ModBuildRecord>(receipt);
            var archive=ResolveArchive(receipt,record);
            if(!File.Exists(archive)||Hash(archive)!=record.zip_sha256)throw new InvalidDataException("Selected build ZIP is missing or has changed since generation.");
            return archive;
        }
        internal static string ResolveArchive(string receipt,ModBuildRecord record)
        {
            record.identity?.Validate();
            if(record.format!="truemesh-static-frame-build" || (record.version!=1 && record.version!=2) || record.status!="succeeded" || record.zip_file!="work/dist/"+ZipName(record))
                throw new InvalidDataException("Choose a successful, supported build receipt.");
            return Path.Combine(Path.GetDirectoryName(Path.GetFullPath(receipt)),"work","dist",ZipName(record));
        }
        public static string Hash(string file)
        {using(var stream=File.OpenRead(file))return Hash(stream);}
        internal static string Hash(Stream stream)
        {using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();}
        public static string Describe(string receipt,string mods)
        {
            if(!File.Exists(receipt))return "No completed build selected. Generate a mod or choose a build receipt.";
            return PackageDeliveryInspection.Open(receipt,mods).Description;
        }
        public static string CalibrationReport(string receipt)
        {
            var record=JsonFile.Read<ModBuildRecord>(receipt);
            if(record.calibration==null)throw new InvalidOperationException("This legacy build has no CAD calibration report.");
            var path=Path.Combine(record.calibration.generation,"study","index.html");
            if(!File.Exists(path))path=Path.Combine(record.calibration.generation,"study","build-result.json");
            if(!File.Exists(path))throw new FileNotFoundException("The generation report is unavailable; calibration provenance remains beside the build receipt.",path);
            return path;
        }
        public static Task<string> CustomizeAsync(string python,string receipt,string profile,IProgress<string> progress,CancellationToken token)
            =>CustomizeForProjectAsync(python,receipt,profile,progress,token,null,null);
        public static Task<string> CustomizeForProjectAsync(string python,string receipt,string profile,IProgress<string> progress,CancellationToken token,string outputRoot,string project)
        {
            ArchivePath(receipt);
            var output=Path.Combine(outputRoot??Path.Combine(Path.GetDirectoryName(Path.GetFullPath(receipt)),".."),"mod-"+DateTime.UtcNow.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,8));
            output=Path.GetFullPath(output);
            return Task.Run(()=>DiagnosticLog.Observe(DiagnosticOperationKind.WorkerProcess, DiagnosticStage.CustomizePackage, operation =>
            {
                var report = new WorkerProgress(progress, operation);
                if(!File.Exists(python))throw new FileNotFoundException("Configure Python in Settings.",python);
                var script=Path.Combine(Path.GetDirectoryName(typeof(ModPackage).Assembly.Location),"FramePipeline","build_static_frame.py");
                var start=new ProcessStartInfo(python,"-X utf8 -E -s -u "+StaticFrameBuilder.Quote(script)+" --customize "+StaticFrameBuilder.Quote(receipt)+" --profile "+StaticFrameBuilder.Quote(profile)+" --output "+StaticFrameBuilder.Quote(output)+(project==null?"":" --project "+StaticFrameBuilder.Quote(project)))
                {UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true};
                BuildStorage.ConfigureScratch(start,Path.GetDirectoryName(output));
                using(var process=new Process {StartInfo=start})
                {
                    process.OutputDataReceived+=(s,e)=> {if(e.Data!=null)report.Report(e.Data);};
                    string lastError=null;
                    process.ErrorDataReceived+=(s,e)=> {if(!string.IsNullOrWhiteSpace(e.Data)){lastError=e.Data;report.Report(e.Data);}};
                    token.ThrowIfCancellationRequested();process.Start();process.BeginOutputReadLine();process.BeginErrorReadLine();
                    using(token.Register(()=> {try{if(!process.HasExited)process.Kill();}catch(InvalidOperationException){}}))process.WaitForExit();
                    operation?.ReturnCode(DiagnosticStage.WorkerExit, process.ExitCode);
                    if(token.IsCancellationRequested)
                        throw new OperationCanceledException("Revision cancelled. Check for partial output at "+output,token);
                    if(process.ExitCode!=0)throw new InvalidOperationException("customization_failed: "+
                        (lastError??"Review the worker log.")+" Check for partial output at "+output);
                }
                operation?.Checkpoint(DiagnosticStage.CheckWorkerOutput);
                return StaticFrameBuilder.RequireReceipt(output);
            }),token);
        }
        public static string ImportImage(string source,string profilePath)
        {
            using var input=File.OpenRead(source);
            Image decoded;
            try { decoded=Image.FromStream(input,false,true); }
            catch(ArgumentException error)
            {
                throw new InvalidDataException("invalid_preview: choose a readable JPEG, PNG or BMP image.",error);
            }
            using(var original=decoded)using(var target=new Bitmap(1024,576))using(var graphics=Graphics.FromImage(target))
            {
                graphics.Clear(Color.FromArgb(35,40,46));graphics.InterpolationMode=InterpolationMode.HighQualityBicubic;
                var scale=Math.Min(1024d/original.Width,576d/original.Height);var w=Math.Max(1,(int)(original.Width*scale));var h=Math.Max(1,(int)(original.Height*scale));
                graphics.DrawImage(original,(1024-w)/2,(576-h)/2,w,h);return SaveImage(target,profilePath);
            }
        }
        private static string SaveImage(Bitmap image,string profilePath)
        {
            var assets=Path.Combine(Path.GetDirectoryName(Path.GetFullPath(profilePath)),"mod-images");Directory.CreateDirectory(assets);
            var path=Path.Combine(assets,Guid.NewGuid().ToString("N")+".jpg");
            using var buffer=new MemoryStream();
            image.Save(buffer,ImageFormat.Jpeg);
            using(var file=File.Open(path,FileMode.CreateNew,FileAccess.Write,FileShare.None))
            {
                try { buffer.WriteTo(file);file.Flush(); }
                catch { file.Dispose();File.Delete(path);throw; }
            }
            return path;
        }
        public static string HullImage(string receipt,string profilePath)
        {
            using var lineage=new HullLineage();
            return RenderHull(lineage.Resolve(PackageDeliveryInspection.Open(receipt,null)),profilePath);
        }
        internal static string RenderHull(string hull,string profilePath)
        {
            (System.Windows.Media.Media3D.Point3D[] Vertices,int[] Indices) surface;
            try { surface=PreviewSurface.ReadWireframe(hull); }
            catch(Exception error) when(error is InvalidDataException||error is FormatException||
                error is IndexOutOfRangeException||error is OverflowException)
            {
                throw new InvalidDataException("invalid_hull: restore a complete OFF mesh or choose an image.",error);
            }
            var points=surface.Vertices.Select(p=>new[]{p.X-.65*p.Z,p.Y+.25*p.Z+.15*p.X}).ToArray();
            var minX=points.Min(p=>p[0]);var maxX=points.Max(p=>p[0]);var minY=points.Min(p=>p[1]);var maxY=points.Max(p=>p[1]);
            var scale=Math.Min(900/Math.Max(maxX-minX,.000001),460/Math.Max(maxY-minY,.000001));
            Func<int,PointF> project=i=>new PointF((float)(512+(points[i][0]-(minX+maxX)/2)*scale),(float)(278-(points[i][1]-(minY+maxY)/2)*scale));
            using(var image=new Bitmap(1024,576))using(var g=Graphics.FromImage(image))using(var pen=new Pen(Color.FromArgb(245,165,50),2))using(var font=new Font("Segoe UI",15))
            {
                g.Clear(Color.FromArgb(35,40,46));g.SmoothingMode=SmoothingMode.AntiAlias;
                var indices=surface.Indices;
                for(var edge=0;edge<indices.Length;edge+=2)
                    g.DrawLine(pen,project(indices[edge]),project(indices[edge+1]));
                g.DrawString("CAD frame hull",font,Brushes.White,20,535);return SaveImage(image,profilePath);
            }
        }
    }
}
