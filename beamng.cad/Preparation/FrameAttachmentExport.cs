using System;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    internal static class FrameAttachmentExport
    {
        internal static async Task<string> CaptureAsync(ISldWorks app, ModelDoc2 model, VehicleProject project,
            string directory, CancellationToken token, Action<string> report)
        {
            var panels=project.Components.Where(c=>c.WeldedToFrame).ToArray();
            if(panels.Length==0)return null;
            var selection=new FrameSelection(app,model,true);
            var stamp=model.GetUpdateStamp();
            Directory.CreateDirectory(directory);
            foreach(var panel in panels)
            {
                token.ThrowIfCancellationRequested();
                if(panel.Configuration!=selection.Configuration)
                    throw new InvalidOperationException(panel.Name+": activate its saved CAD configuration before preparing welds.");
                var destination=Path.Combine(directory,Guid.NewGuid().ToString("N"));
                var assignment=new FrameAssignment {Id=panel.Id,Role=panel.Template,Configuration=panel.Configuration,Selections=panel.Selections,Hull=panel.Hull};
                var geometry=await selection.ExportPhysicalAsync(assignment,destination,token,report);
                if(!geometry.Meshes.Select(m=>m.Id).OrderBy(id=>id).SequenceEqual(panel.BodyIds.OrderBy(id=>id)))
                    throw new InvalidOperationException(panel.Name+": CAD body ownership changed. Review its assignment.");
                panel.GeometryDirectory=destination;
            }
            if(model.GetUpdateStamp()!=stamp)throw new InvalidOperationException("CAD changed while preparing welded panels. Prepare again.");
            var path=Path.Combine(directory,"project.json");
            JsonFile.Write(path,project);
            return path;
        }
    }
}
