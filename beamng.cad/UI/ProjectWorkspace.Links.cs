using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ProjectWorkspace
    {
        private readonly Button openCurrent = new Button {
            Name = "OpenCurrentCompanion", Text = "Open current companion", Dock = DockStyle.Top,
            AutoSize = true, Visible = false
        };

        private void ShowProjectLinks(Control panel)
        {
            session.RefreshEdition();
            UpdateHeader();
            var project = session.Project;
            var linked = session.LinkedCopy;
            var selected = session.SourceChoice;
            if (linked == null)
            {
                AddProjectPair(panel, session.LinkProblem == null ? "Source" : "Selected files",
                    project.SourceDocument, project.FilePath, () => OpenLinkedPair(true));
                if (session.LinkProblem == null) Explanation(panel, "No companion linked.");
            }
            else
            {
                AddProjectPair(panel, "Source", linked.SourceDocument, linked.SourceProject, () => OpenLinkedPair(true));
                if (selected != null)
                    AddProjectPair(panel, "Companion selected by source", selected.Assembly, selected.Project, () => OpenLinkedPair(false));
                if (!ComponentAssignments.SameDocument(project.FilePath, linked.SourceProject) &&
                    !ComponentAssignments.SameDocument(project.FilePath, selected?.Project))
                    AddProjectPair(panel, "Selected working copy", project.SourceDocument, project.FilePath);
                Explanation(panel, "Edit CAD assignments in the source. Add reference geometry and mates in the companion. Update companion assembly applies saved source changes.");
            }
            if (session.LinkProblem != null) Explanation(panel, session.LinkProblem);
            Action(panel, "Locate existing companion...", () => {
                if (ResolveChanges() && ProjectLinkDialog.Locate(this, session.Project))
                {
                    session.Refresh();
                    Navigate("Project");
                }
            }, "ProjectLocateCompanion");
        }

        private void AddProjectPair(Control parent, string role, string assembly, string project, System.Action open = null)
        {
            var selected = ComponentAssignments.SameDocument(session.Project.FilePath, project);
            var active = selected && cadContextProblem == null;
            var box = new GroupBox { Text = role + (active ? " (editing)" : selected ? " (selected)" : ""),
                AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
            var files = new FlowLayoutPanel { FlowDirection = FlowDirection.TopDown, WrapContents = false,
                Dock = DockStyle.Fill, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
            box.Controls.Add(files);
            parent.Controls.Add(box);
            AddFile(files, "CAD assembly", assembly);
            AddFile(files, "Vehicle project", project);
            if (open != null && !active)
                Action(files, role == "Companion selected by source" ? "Open current companion" : "Open source project", open);
            Action(files, "Show project file in folder", () => {
                if (!File.Exists(project)) throw new FileNotFoundException("Vehicle project is missing: " + project);
                Process.Start(new ProcessStartInfo("explorer.exe", "/select,\"" + project + "\"") { UseShellExecute = true });
            });
        }

        private static void AddFile(Control parent, string label, string path)
        {
            parent.Controls.Add(new Label { AutoSize = true, MaximumSize = new System.Drawing.Size(235, 0), UseMnemonic = false,
                Text = label + (File.Exists(path) ? "" : " (missing)") + "  " + Path.GetFileName(path) });
            parent.Controls.Add(new TextBox { ReadOnly = true, Width = 235, Text = path, AccessibleName = label });
        }

        private void OpenLinkedPair(bool source)
        {
            if (!ResolveChanges()) return;
            session.RefreshEdition();
            var receipt = source ? session.LinkedCopy : session.SourceChoice;
            if (receipt == null && !source) throw new InvalidOperationException(session.LinkProblem ?? "Locate the companion first.");
            var assembly = source ? receipt?.SourceDocument ?? session.Project.SourceDocument : receipt.Assembly;
            var projectPath = source ? receipt?.SourceProject ?? session.Project.FilePath : receipt.Project;
            var project = CompanionAssemblyLink.CheckProjectAssembly(projectPath, assembly);
            if (!File.Exists(assembly)) throw new FileNotFoundException("CAD assembly is missing: " + assembly);
            int error = 0, warning = 0;
            var model = app.GetOpenDocumentByName(assembly) as ModelDoc2 ??
                app.OpenDoc6(assembly, 2, 1, "", ref error, ref warning) as ModelDoc2;
            if (model == null) throw new IOException("Could not open " + assembly + " (" + error + ").");
            var active = app.ActivateDoc3(model.GetTitle(), false, 0, ref error) as ModelDoc2;
            if (active == null || !ComponentAssignments.SameDocument(active.GetPathName(), assembly))
                throw new IOException("Could not activate " + assembly + " (" + error + ").");
            SelectProject(project, active);
            Navigate("Project");
        }
    }

    internal static class ProjectLinkDialog
    {
        internal static bool Locate(IWin32Window owner, VehicleProject project)
        {
            using var picker = new OpenFileDialog { Title = "Locate the companion's original working folder",
                Filter = "Companion receipt|working-assembly.json", InitialDirectory = Path.GetDirectoryName(project.FilePath) };
            if (picker.ShowDialog(owner) != DialogResult.OK) return false;
            var proposed = CompanionAssemblyLink.ReviewAttachment(project, picker.FileName);
            string previous;
            try
            {
                var selected = CompanionAssemblyLink.SelectedReceipt(proposed.SourceProject);
                previous = selected == null ? "No saved link" : CompanionAssemblyLink.ReadIdentity(selected).Assembly;
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException ||
                error is InvalidDataException || error is ArgumentException || error is System.Runtime.Serialization.SerializationException)
            { previous = error.Message; }

            var message = "Source assembly\n" + proposed.SourceDocument + "\nSource project\n" + proposed.SourceProject +
                "\n\nCurrently opens\n" + previous + "\n\nSelected companion assembly\n" + proposed.Assembly +
                "\nCompanion project\n" + proposed.Project + "\nWorking folder receipt\n" + picker.FileName +
                "\n\nSave this companion as the source project's link?";
            if (MessageBox.Show(owner, message, "Review companion link", MessageBoxButtons.YesNo,
                MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return false;
            CompanionAssemblyLink.Attach(project, picker.FileName);
            return true;
        }
    }
}
