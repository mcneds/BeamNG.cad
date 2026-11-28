using System;
using System.IO;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    // UI lifetime only. Saved projects and receipts retain their existing contracts.
    internal sealed class ProjectSession
    {
        public VehicleProject Project {get;private set;}
        public ModelDoc2 Model {get;private set;}
        public string Configuration {get;private set;}
        public string Edition {get;private set;}
        public event Action Changed;
        public void Select(VehicleProject project,ModelDoc2 model)
        {
            Project=project;Model=model;Configuration=model==null||model.IsOpenedViewOnly()?null:ConfigurationName(model);RefreshEdition();Changed?.Invoke();
        }
        public void Refresh()
        {
            if(Project!=null)Project=VehicleProject.Load(Project.FilePath);
            RefreshEdition();
            Changed?.Invoke();
        }
        private void RefreshEdition()
        {
            if(Project==null){Edition=null;return;}
            try {Edition=CompanionAssemblyLink.IsWorkingCopy(Project)?"Editing Working Copy":"Editing Source";}
            catch(Exception error) when(error is IOException||error is InvalidDataException||error is UnauthorizedAccessException||
                error is ArgumentException||error is System.Runtime.Serialization.SerializationException)
            {Edition="Companion link needs attention";}
        }
        public string ContextProblem(ISldWorks app)
        {
            if(Project==null)return "Choose New from CAD or open a saved project.";
            var active=app?.ActiveDoc as ModelDoc2;
            if(active==null||!ComponentAssignments.SameDocument(active.GetPathName(),Project.SourceDocument))return "Activate this project's assembly, or use Project > Resume current assembly.";
            if(active.IsOpenedViewOnly())return "Open this assembly in Resolved mode to edit CAD and use the saved assignments.";
            var current=ConfigurationName(active);
            if(current==null)return "Wait for SolidWorks to finish loading the active configuration.";
            if(Configuration!=null&&current!=Configuration)return "Activate configuration '"+Configuration+"', or resume the project in the current configuration.";
            // The same saved assembly can be reopened as a new native document.
            // Future editors must receive the current wrapper, not the closed one.
            Model=active;
            Configuration=current;
            return null;
        }
        private static string ConfigurationName(ModelDoc2 model)
        {
            var name=model.ConfigurationManager?.ActiveConfiguration?.Name;
            return string.IsNullOrWhiteSpace(name)||name=="??Config??"?null:name;
        }
        public string PackageLabel=>Project==null||!File.Exists(Project.LastBuildReceipt)?"No package generated":Path.GetFileName(Path.GetDirectoryName(Project.LastBuildReceipt));
    }
}
