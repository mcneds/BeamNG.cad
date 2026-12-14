using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private TabPage projectFilesPage;
        private readonly TabControl setupPages = new TabControl { Name = "VehicleSetupPages", Dock = DockStyle.Fill };

        internal void ShowSetupAction(bool companion)
        {
            setupPages.SelectedTab = companion ? setupPages.TabPages["CompanionTools"] : setupPages.TabPages[0];
        }

        private TabPage CreateVehicleSetup(TabControl workflow, TabPage joints)
        {
            var page = new TabPage("Vehicle setup");
            page.Controls.Add(setupPages);

            var layout = DetailPage(setupPages, "Layout");
            var suspension = Section(layout, "Suspension", "Choose the suspension at each axle to set the required CAD groups.");
            foreach (var set in mvpCatalog.SuspensionSets)
            {
                var choice = new ComboBox {
                    Name = "MvpTemplate_" + set.Id, DropDownStyle = ComboBoxStyle.DropDownList,
                    DisplayMember = "Label", Width = 300
                };
                choice.Items.AddRange(set.Options.Cast<object>().ToArray());
                choice.DropDownWidth = Math.Max(choice.Width, set.Options.Max(o => TextRenderer.MeasureText(o.Label, Font).Width) + 28);
                templateChoices.Add(set.Id, choice);
                Labeled(suspension, set.Label, choice);
            }
            RefreshSuspensionChoices();
            Button(suspension, "Apply vehicle setup", () => Run(ApplySuspension));

            var drive = new LinkLabel { Name = "OpenDriveline", Text = "Open driveline", AutoSize = true };
            drive.LinkClicked += (s,e) => workflow.SelectedTab = workflow.TabPages.Cast<TabPage>().Single(p => p.Text == "Driveline");
            var definition = new LinkLabel { Name = "OpenJointDefinition", Text = "Open joint definition", AutoSize = true };
            definition.LinkClicked += (s,e) => { jointsPanel.ShowDefinition(); workflow.SelectedTab = joints; };
            var links = Flow();
            links.Controls.Add(drive);
            links.Controls.Add(definition);
            layout.Controls.Add(links, 0, layout.RowCount++);

            var checklist = new TabPage("CAD checklist");
            checklist.Controls.Add(mvpChecklist);
            setupPages.TabPages.Add(checklist);

            var files = DetailPage(setupPages, "Project files");
            projectFilesPage = (TabPage)files.Parent;
            files.Controls.Add(templateImport, 0, files.RowCount++);
            templateImport.ImportRequested += () => Run(ImportPhysicsTemplate);
            templateImport.ResetRequested += () => Run(ResetPhysicsTemplate);
            templateImport.FreshRequested += () => Run(StartFreshProject);
            templateImport.OpenRequested += () => Run(OpenProject);

            var companion = DetailPage(setupPages, "Companion");
            companion.Parent.Name = "CompanionTools";
            companion.Controls.Add(companionPanel, 0, companion.RowCount++);
            companionPanel.CreateRequested += RequestCompanionCopy;
            companionPanel.LocateRequested += () => Run(LocateCompanion, false, false);
            companionPanel.UpdateRequested += () => Run(UpdateWorkingAssembly, false);
            companionPanel.OpenRequested += RequestOpenCompanion;
            companionPanel.AppearanceRefreshRequested += () => Run(RefreshCompanionAppearances);
            return page;
        }

        private void RefreshSuspensionChoices()
        {
            foreach (var set in mvpCatalog.SuspensionSets)
                templateChoices[set.Id].SelectedItem = mvpCatalog.Selected(project, set);
        }

        private void SetSuspensionChoices(VehicleProject target)
        {
            foreach (var set in mvpCatalog.SuspensionSets)
            {
                var option = (MvpTemplateOption)templateChoices[set.Id].SelectedItem;
                target.MvpTemplates.RemoveAll(choice => choice.Category == set.Id);
                target.MvpTemplates.Add(new MvpTemplateChoice { Category = set.Id, Template = option.Id });
            }
        }

        private Task ApplySuspension()
        {
            RequireSourceAssignment();
            if (Selected != null) SaveParameters();
            SetSuspensionChoices(project);
            var imported = !string.IsNullOrEmpty(project.PhysicsTemplateReceipt);
            if (!imported) mvpCatalog.AddMissingGroups(project);
            Save();
            RefreshLists();
            RefreshRoles(Selected);
            status.Text = imported ? "Layout saved for the guide. This project uses imported physics."
                : "Layout saved. See CAD checklist for required assignments.";
            return Task.CompletedTask;
        }
    }
}
