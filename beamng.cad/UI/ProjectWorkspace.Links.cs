using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ProjectWorkspace
    {
        private readonly RegisteredButton openCurrent;
        private string linkRefusal;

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
                    project.SourceDocument, project.FilePath, true);
                if (session.LinkProblem == null) Explanation(panel, "No companion linked.");
            }
            else
            {
                AddProjectPair(panel, "Source", linked.SourceDocument, linked.SourceProject, true);
                if (selected != null)
                    AddProjectPair(panel, "Companion selected by source", selected.Assembly, selected.Project, false);
                if (!ComponentAssignments.SameDocument(project.FilePath, linked.SourceProject) &&
                    !ComponentAssignments.SameDocument(project.FilePath, selected?.Project))
                    AddProjectPair(panel, "Selected working copy", project.SourceDocument, project.FilePath);
                Explanation(panel, "Edit CAD assignments in the source. Add reference geometry and mates in the companion. Update companion assembly applies saved source changes.");
            }
            if (session.LinkProblem != null) Explanation(panel, session.LinkProblem);
            ProjectAction(panel, RegisteredButton.ProjectLocateCompanion(this));
        }

        private readonly ProjectLinkDialog companionLinks = new ProjectLinkDialog();
        private void LocateProjectCompanion()
        {
            try
            {
                if (!ResolveChanges()) return;
                var result = companionLinks.Locate(this, session.Project);
                if (result == null) return;
                creationLog = new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(result);
                session.Refresh();
                Navigate("Project");
            }
            catch (Exception error) { task.Text = error.Message; }
        }

        private void AddProjectPair(Control parent, string role, string assembly, string project, bool? source = null)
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
            if (source.HasValue && !active)
                ProjectAction(files, source.Value ? RegisteredButton.OpenSourceProject(this) : RegisteredButton.OpenSelectedCompanion(this));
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
            var review = source ? session.SourceReview : session.CurrentReview;
            try
            {
                if (!ResolveChanges()) return;
                if (review == null) throw new InvalidOperationException(session.LinkProblem ?? "Reopen Project and review the companion link.");
                var opened = CompanionOpening.OpenWorkspace(app, review);
                SelectProject(opened.Review.Target.Project, opened.Document);
                creationLog = new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(opened);
                Navigate("Project");
            }
            catch (Exception error)
            {
                linkRefusal = error.Message;
                UpdateHeader();
            }
        }
    }

    internal sealed class ProjectLinkDialog
    {
        internal Func<IWin32Window,string,string> Pick = ChooseReceipt;
        internal Func<IWin32Window,string,bool> Confirm = (owner, message) =>
            MessageBox.Show(owner, message, "Review companion link", MessageBoxButtons.YesNo,
                MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes;

        private static string ChooseReceipt(IWin32Window owner, string projectPath)
        {
            using var picker = new OpenFileDialog { Title = "Locate the companion's original working folder",
                Filter = "Companion receipt|working-assembly.json", InitialDirectory = Path.GetDirectoryName(projectPath) };
            return picker.ShowDialog(owner) == DialogResult.OK ? picker.FileName : null;
        }

        internal CompanionAttachmentReceipt Locate(IWin32Window owner, VehicleProject project)
        {
            var path = Pick(owner, project.FilePath);
            if (path == null) return null;
            var pin = BitConverter.ToString(project.OpenedSha256()).Replace("-", "");
            var proposed = CompanionAttachment.Review(project.FilePath, pin, path, project.Identity.Id, project.Identity.Namespace);
            var previous = proposed.PreviousAssembly ?? (proposed.PreviousSourceSha256 == null ? "No saved link" : "Unavailable. Review the replacement carefully.");
            var message = "Source assembly\n" + proposed.Source.SourceDocument + "\nSource project\n" + proposed.Source.ProjectPath +
                "\n\nCurrently opens\n" + previous + "\n\nSelected companion assembly\n" + proposed.Working.SourceDocument +
                "\nCompanion project\n" + proposed.Working.ProjectPath + "\nWorking folder receipt\n" + proposed.ReceiptPath +
                "\n\nSave this companion as the source project's link?";
            return Confirm(owner, message) ? proposed.Commit() : null;
        }
    }
}
