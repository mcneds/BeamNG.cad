using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using BeamNG.Cad.Diagnostics;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    // Detached values: never change entities or setters on a source appearance.
    internal sealed class NativeAppearance
    {
        private readonly Dictionary<PropertyInfo,object> values=new Dictionary<PropertyInfo,object>();
        private readonly string file;
        private readonly double[] u,v,center;
        private static readonly PropertyInfo[] properties=typeof(IRenderMaterial).GetProperties()
            .Where(p=>p.CanRead&&p.CanWrite&&p.Name!="FileName"&&p.Name!="LinkToFile"&&p.Name!="IgnoreMissingFile").ToArray();
        // property_index is the zero-based position in this filtered IRenderMaterial
        // property list sorted by name with ordinal comparison. Do not log names or
        // values, and retain the original setter order within each phase below.
        private static readonly Dictionary<PropertyInfo,int> propertyIndices=properties.OrderBy(p=>p.Name,StringComparer.Ordinal)
            .Select((property,index)=>new {property,index}).ToDictionary(p=>p.property,p=>p.index);
        public NativeAppearance(RenderMaterial source)
        {
            file=source.FileName;
            foreach(var property in properties)values[property]=property.GetValue(source);
            double x,y,z;source.GetUDirection2(out x,out y,out z);u=new[]{x,y,z};
            source.GetVDirection2(out x,out y,out z);v=new[]{x,y,z};
            source.GetCenterPoint2(out x,out y,out z);center=new[]{x,y,z};
        }
        private static string Asset(string path,string folder,List<string> notes)
        {
            if(string.IsNullOrWhiteSpace(path))return path;
            if(!File.Exists(path)){notes.Add("Appearance asset unavailable: "+path);return "";}
            // SolidWorks can keep a writable handle to the shared material
            // library while another document reads it. Snapshot through a
            // compatible read handle, and hash exactly the bytes we copied.
            var directory=Path.Combine(folder,"appearances");Directory.CreateDirectory(directory);
            var temporary=Path.Combine(directory,Guid.NewGuid().ToString("N")+".tmp");
            try
            {
                var before=new FileInfo(path);var length=before.Length;var modified=before.LastWriteTimeUtc;
                using(var input=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
                using(var output=new FileStream(temporary,FileMode.CreateNew,FileAccess.Write,FileShare.None))input.CopyTo(output);
                var after=new FileInfo(path);
                if(after.Length!=length||after.LastWriteTimeUtc!=modified||new FileInfo(temporary).Length!=length)
                    throw new IOException("Appearance asset changed while being copied; retry after its edit finishes: "+path);
                string hash;using(var stream=File.OpenRead(temporary))using(var sha=SHA256.Create())hash=BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
                var destination=Path.Combine(directory,hash.Substring(0,16)+Path.GetExtension(path));
                if(!File.Exists(destination))File.Move(temporary,destination);
                return destination;
            }
            finally {if(File.Exists(temporary))File.Delete(temporary);}
        }
        // Register the finish. The caller refreshes once after applying all finishes to the part.
        public void Apply(ModelDoc2 part,IEnumerable<Face2> faces,string folder,List<string> notes,ISldWorks host=null) =>
            ApplyWithProgress(part,faces,folder,notes,null,null,host:host);

        internal void ApplyWithProgress(ModelDoc2 part,IEnumerable<Face2> faces,string folder,List<string> notes,
            Action<int> attachingFace,Action registering,DiagnosticOperation diagnostics=null,
            int? componentIndex=null,int? appearanceIndex=null,CancellationToken token=default,ISldWorks host=null)
        {
            T Native<T>(DiagnosticStage stage,Func<T> action,int? entityIndex=null,int? propertyIndex=null)
            {
                token.ThrowIfCancellationRequested();
                return diagnostics==null?action():diagnostics.Native(stage,action,componentIndex,
                    appearanceIndex:appearanceIndex,entityIndex:entityIndex,propertyIndex:propertyIndex);
            }
            void NativeAction(DiagnosticStage stage,Action action,int? propertyIndex=null) =>
                Native(stage,()=>{action();return true;},propertyIndex:propertyIndex);

            token.ThrowIfCancellationRequested();
            var sourceFile=Asset(file,folder,notes);
            if(string.IsNullOrEmpty(sourceFile))
            {
                // A saved CAD appearance often outlives the custom .p2m file on
                // its author's machine. Reconstruct its exposed values and maps.
                // Use the library of the connected session. Parallel installations
                // can be on different drives or in a numbered SOLIDWORKS folder.
                var root=Native(DiagnosticStage.ReadAppearanceLibrary,()=>host?.GetExecutablePath());
                if(string.Equals(Path.GetFileName(root),"SLDWORKS.exe",StringComparison.OrdinalIgnoreCase))
                    root=Path.GetDirectoryName(root);
                if(!string.IsNullOrWhiteSpace(root)&&Path.IsPathRooted(root))
                    sourceFile=Path.Combine(root,"data","graphics","materials","color.p2m");
                if(!File.Exists(sourceFile))throw new FileNotFoundException("Cannot recreate the saved CAD finish; locate its appearance file.",file);
            }
            var extension=Native(DiagnosticStage.ReadAppearanceExtension,()=>part.Extension);
            var material=Native(DiagnosticStage.CreateRenderMaterial,()=>extension.CreateRenderMaterial(sourceFile))??throw new InvalidOperationException("Could not recreate native appearance: "+file);
            // Shader/colour modes can reset colour and texture properties. Apply
            // modes first, then the saved values they control.
            foreach(var item in values.OrderBy(v=>v.Key.Name=="IlluminationShaderType"||v.Key.Name=="ColorForm"||v.Key.Name=="MappingType"?0:
                v.Key.Name.EndsWith("Color",StringComparison.Ordinal)||v.Key.Name.EndsWith("TextureFilename",StringComparison.Ordinal)?2:1))
            {
                token.ThrowIfCancellationRequested();
                var value=item.Value;
                if(item.Key.Name.EndsWith("TextureFilename",StringComparison.Ordinal))value=Asset((string)value,folder,notes);
                NativeAction(DiagnosticStage.SetAppearanceProperty,()=>item.Key.SetValue(material,value),propertyIndices[item.Key]);
            }
            NativeAction(DiagnosticStage.SetAppearanceUDirection,()=>material.SetUDirection2(u[0],u[1],u[2]));
            NativeAction(DiagnosticStage.SetAppearanceVDirection,()=>material.SetVDirection2(v[0],v[1],v[2]));
            NativeAction(DiagnosticStage.SetAppearanceCenterPoint,()=>material.SetCenterPoint2(center[0],center[1],center[2]));
            var faceIndex=0;
            foreach(var face in faces)
            {
                token.ThrowIfCancellationRequested();
                faceIndex++;
                attachingFace?.Invoke(faceIndex);
                // entity_index follows the existing one-based progress counter.
                if(!Native(DiagnosticStage.AddAppearanceEntity,()=>material.AddEntity(face),entityIndex:faceIndex))throw new InvalidOperationException("Could not attach the copied appearance to an imported face.");
            }
            token.ThrowIfCancellationRequested();
            registering?.Invoke();
            int id1=0,id2=0;
            var configurationManager=Native(DiagnosticStage.ReadAppearanceConfigurationManager,()=>part.ConfigurationManager);
            var configuration=Native(DiagnosticStage.ReadAppearanceActiveConfiguration,()=>configurationManager.ActiveConfiguration);
            var displayStates=Native(DiagnosticStage.ReadAppearanceDisplayStates,()=>configuration.GetDisplayStates());
            extension=Native(DiagnosticStage.ReadAppearanceExtension,()=>part.Extension);
            if(!Native(DiagnosticStage.RegisterRenderMaterial,()=>extension.AddDisplayStateSpecificRenderMaterial(material,(int)swDisplayStateOpts_e.swSpecifyDisplayState,displayStates,out id1,out id2)))
                throw new InvalidOperationException("Could not save the copied native appearance: "+file);
        }
    }
}
