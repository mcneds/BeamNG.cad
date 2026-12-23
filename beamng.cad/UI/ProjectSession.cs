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
        public AssociationAssembly.Receipt LinkedCopy { get; private set; }
        public AssociationAssembly.Receipt SourceChoice { get; private set; }
        public string LinkProblem { get; private set; }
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
        internal void RefreshEdition()
        {
            LinkedCopy = null;
            SourceChoice = null;
            LinkProblem = null;
            Edition = Project == null ? null : "Editing Source";
            if (Project == null) return;
            try
            {
                var path = CompanionAssemblyLink.Find(Project);
                if (path == null) return;
                LinkedCopy = CompanionAssemblyLink.ReadIdentity(path);
                var isSource = ComponentAssignments.SameDocument(Project.FilePath, LinkedCopy.SourceProject);
                var isCurrent = ComponentAssignments.SameDocument(Project.FilePath, LinkedCopy.Project);
                Edition = isSource ? "Editing Source" : isCurrent ? "Editing current companion" : "Editing earlier companion revision";
                var selected = isSource ? path : CompanionAssemblyLink.SelectedReceipt(LinkedCopy.SourceProject);
                if (selected == null)
                    LinkProblem = "The source project has no companion link. Use Locate existing companion to restore it.";
                else if (ComponentAssignments.SameDocument(path, selected))
                    SourceChoice = LinkedCopy;
                else
                {
                    SourceChoice = CompanionAssemblyLink.ReadIdentity(selected);
                    if (!ComponentAssignments.SameDocument(SourceChoice.SourceProject, LinkedCopy.SourceProject))
                    {
                        SourceChoice = null;
                        throw new InvalidDataException("The source project's selected receipt belongs to a different project.");
                    }
                    Edition += " (source opens another companion)";
                }
            }
            catch(Exception error) when(error is IOException||error is InvalidDataException||error is UnauthorizedAccessException||
                error is ArgumentException||error is System.Runtime.Serialization.SerializationException)
            {
                LinkProblem = error.Message;
                if (LinkedCopy == null) Edition = "Companion link needs attention";
            }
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
