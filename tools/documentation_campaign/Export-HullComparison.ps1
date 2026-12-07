param([string]$AssemblyPath,[string]$Capture,[string]$Prepared,[string]$Destination)
$ErrorActionPreference='Stop'
$package=Get-Content (Join-Path $Capture 'geometry.json') -Raw | ConvertFrom-Json
if ((Get-FileHash (Join-Path $Capture 'geometry.json')).Hash -ne (Get-FileHash (Join-Path $Prepared 'geometry.json')).Hash) {throw 'Capture and prepared geometry receipts differ.'}
$wpf=Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'WPF'
$refs=@('System.Core','System.Windows.Forms','System.Drawing','System.Web.Extensions',
 (Join-Path $wpf WindowsBase.dll),(Join-Path $wpf PresentationCore.dll),(Join-Path $wpf PresentationFramework.dll),(Join-Path $wpf WindowsFormsIntegration.dll))
$refs+='System.Xaml'
foreach($dll in $refs[4..7]){[void][Reflection.Assembly]::LoadFrom($dll)}
$code= [Reflection.Assembly]::LoadFrom($AssemblyPath)
$kind=$code.GetType('BeamNG.Cad.Preparation.HullOptions',$true)
$options=[Activator]::CreateInstance($kind,$true)
foreach($property in $package.Assignment.Hull.PSObject.Properties){
 $field=$kind.GetField($property.Name)
 if($field){$field.SetValue($options,[Convert]::ChangeType($property.Value,$field.FieldType,[cultureinfo]::InvariantCulture))}
}
Add-Type -ReferencedAssemblies $refs -TypeDefinition @'
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections.Generic;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Forms;
using System.Windows.Media;
using System.Windows.Media.Media3D;
using System.Windows.Media.Imaging;
using System.Windows.Controls;
public static class HullPair {
    static readonly BindingFlags members=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
    static object Field(object o,string name){return o.GetType().GetField(name,members).GetValue(o);}
    static double[] Xyz(Point3D p){return new double[]{p.X,p.Y,p.Z};}
    static object Mesh(MeshGeometry3D mesh) {
        return new {points=mesh.Positions.Select(Xyz).ToArray(),triangles=mesh.TriangleIndices.ToArray()};
    }
    static Point3D[] Read(string[] paths) {
        var points=new List<Point3D>();
        foreach(var path in paths)using(var r=new BinaryReader(File.OpenRead(path))){
            r.ReadBytes(80);uint count=r.ReadUInt32();
            if(r.BaseStream.Length!=84+50L*count)throw new InvalidDataException("Invalid binary STL");
            for(int i=0;i<count;i++){
                r.ReadBytes(12);
                for(int v=0;v<3;v++)points.Add(new Point3D(r.ReadSingle(),r.ReadSingle(),r.ReadSingle()));
                r.ReadUInt16();
            }
        }
        return points.ToArray();
    }
    static void Picture(Form form,object scene,string file) {
        var type=form.GetType();
        type.GetField("scene",members).SetValue(form,scene);
        type.GetMethod("Render",members).Invoke(form,null);
        var viewport=(Viewport3D)Field(form,"viewport");
        var size=new Size(810,480);
        viewport.Measure(size);viewport.Arrange(new Rect(size));viewport.UpdateLayout();
        var bmp=new RenderTargetBitmap(810,480,96,96,PixelFormats.Pbgra32);
        bmp.Render(viewport);
        var encoder=new PngBitmapEncoder();encoder.Frames.Add(BitmapFrame.Create(bmp));
        using(var stream=File.Create(file))encoder.Save(stream);
    }
    public static void Run(Assembly code, string[] paths,object options,string prepared,string folder) {
        var geom=code.GetType("BeamNG.Cad.Preparation.PreviewGeometry");
        var source=Read(paths);
        var proxy=geom.GetMethod("Proxy").Invoke(null,new object[]{source,options,CancellationToken.None});
        var exact=geom.GetMethod("Exact").Invoke(null,new object[]{Path.Combine(prepared,"mochi_hull.off"),proxy,CancellationToken.None});
        if(!Object.ReferenceEquals(Field(proxy,"Source"),Field(exact,"Source")))throw new Exception("View lost its source reference");
        using(var form=(Form)Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.FramePreviewWindow"),true)) {
            form.GetType().GetMethod("ResetCamera",members).Invoke(form,null);
            Picture(form,proxy,Path.Combine(folder,"proxy.png"));
            Picture(form,exact,Path.Combine(folder,"prepared.png"));
            var camera=(PerspectiveCamera)Field(form,"camera");
            var json=new JavaScriptSerializer {MaxJsonLength=32000000};
            var data=new {source=Mesh((MeshGeometry3D)Field(proxy,"Source")),
                proxy=Mesh((MeshGeometry3D)Field(proxy,"Overlay")),prepared=Mesh((MeshGeometry3D)Field(exact,"Overlay")),
                centerMetres=Xyz((Point3D)Field(proxy,"Center")),scaleMetres=(double)Field(proxy,"Scale"),
                camera=Xyz(camera.Position),horizontalFov=camera.FieldOfView,
                proxySummary=(string)Field(proxy,"Summary"),preparedSummary=(string)Field(exact,"Summary")};
            File.WriteAllText(Path.Combine(folder,"native-scenes.json"),json.Serialize(data));
            Console.WriteLine(data.proxySummary);Console.WriteLine(data.preparedSummary);
        }
    }
}
'@
[IO.Directory]::CreateDirectory($Destination) | Out-Null
$paths=[string[]]@($package.Meshes | ForEach-Object {Join-Path $Capture $_.File})
[HullPair]::Run($code,$paths,$options,$Prepared,$Destination)
