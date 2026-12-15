using BeamNG.Cad.Diagnostics;
using SolidWorks.Interop.sldworks;
using System;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using BeamNG.Cad.Properties;
using BeamNG.Cad.UI;
using BeamNG.Cad.Preparation;
using BeamNG.Cad.FramePipeline;
using System.Diagnostics;
using Xarial.XCad.Base.Attributes;
using Xarial.XCad.Base.Enums;
using Xarial.XCad.SolidWorks;
using Xarial.XCad.SolidWorks.UI;
using Xarial.XCad.UI.TaskPane;
using Xarial.XCad.UI.Commands;                
using Xarial.XCad.UI.Commands.Attributes;
using Xarial.XCad.UI.Commands.Enums;
using Xarial.XCad.UI.Commands.Structures;

namespace BeamNG.Cad
{
    [ComVisible(true)]
    [Guid("CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60")]
    [Title("beamng.cad")]
    [Description("Prepare CAD selections and generate BeamNG static frame mods")]
    public partial class MainSwAddIn : SwAddInEx
    {
        [Title("beamng.cad")]
        [CommandGroupInfo(1, "beamng.cad")]
        private enum Commands_e
        {
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Settings")]
            [Description("Edit the workstation paths and worker configuration.")]
            [CommandItemInfo(true, true, WorkspaceTypes_e.All, true)]
            Settings = 20,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Project")]
            [Description("Open project selection and template setup.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.All,true)]
            Project = 21,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Components")]
            [Description("Edit tagged groups, their roles and build settings.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Components = 22,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Materials")]
            [Description("Review CAD assignments and physical material data.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Materials = 29,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Joints")]
            [Description("Review mate-derived joints and bind their vehicle datums.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Joints = 23,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Driveline")]
            [Description("Open the assembly's powertrain device graph.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Driveline = 28,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Frame")]
            [Description("Review frame assignments, hull preparation and calibration.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Frame = 24,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Build")]
            [Description("Open the vehicle generation and packaging workflow.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Build = 25,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Verify")]
            [Description("Review verification actions for the selected package.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Verify = 26,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Delivery")]
            [Description("Open the package manager and installation controls.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.All,true)]
            Delivery = 27
        }
        [Title("Frame")]
        [CommandGroupInfo(2, "beamng.cad")]
        [CommandGroupParent(typeof(Commands_e))]
        private enum FrameCommands
        {
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Define Frame")]
            [Description("Open the Frame page to define the frame selection.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Define = 10,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Show Frame Selection")]
            [Description("Highlight the saved frame selection in the active assembly configuration.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Show = 11,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Generate Frame Mod")]
            [Description("Open the Build page for the active assembly.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.Assembly,true)]
            Generate = 12
        }
        [Title("Mod")]
        [CommandGroupInfo(3, "beamng.cad")]
        [CommandGroupParent(typeof(Commands_e))]
        private enum ModCommands
        {
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Manage Mod")]
            [Description("Open the package manager for the current build.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.All,true)]
            Install = 30,
            [Icon(typeof(CommandIcons), nameof(CommandIcons.Export))]
            [Title("Open Build Folder")]
            [Description("Open the folder containing the selected completed build receipt.")]
            [CommandItemInfo(true,true,WorkspaceTypes_e.All,true)]
            Open = 31
        }
        private ISwTaskPane<DockedProjectHost> projectPane;
        private ProjectWorkspace workspace;

        private static EnumCommandGroupSpec CreateWorkspaceCommandSpec(IXCommandManager commandManager)
        {
            var spec = XCommandManagerExtension.CreateSpecFromEnum<Commands_e>(commandManager, null, null);
            var commands = spec.Commands.ToList();
            // xCAD reads enum members in numeric order. Move Materials without changing command IDs.
            var materials = commands.Single(command => (Commands_e)command.Value == Commands_e.Materials);
            commands.Remove(materials);
            var componentsIndex = commands.FindIndex(command => (Commands_e)command.Value == Commands_e.Components);
            commands.Insert(componentsIndex + 1, materials);
            spec.Commands = commands.ToArray();
            return spec;
        }

        private static bool CommandHelp(ButtonHandbook.Entry entry) =>
            (Control.ModifierKeys & Keys.Control) != 0 && ButtonHandbook.Open(entry, false);
        internal static SavedFrameReceipt ShowSavedFrame(ISldWorks app, ModelDoc2 model)
        {
            var selection = new FrameSelection(app, model);
            selection.ValidateDocument();
            var saved = PreparationFile.Read(selection.Document, false);
            return SavedFrame.Show(app, selection.Document, selection.Configuration, model.GetUpdateStamp(),
                saved.Frame(selection.Configuration)?.Id, saved.Revision, System.Threading.CancellationToken.None);
        }

        public override void OnConnect()
        {
            var diagnosticSession = DiagnosticLog.Start();
            using (var operation = diagnosticSession.BeginOperation(DiagnosticOperationKind.AddInLifecycle, DiagnosticSource.AddIn))
            {
                try
                {
                    var revision = operation.Native(DiagnosticStage.HostVersion, () => Application.Sw.RevisionNumber());
                    diagnosticSession.SetHostRevision(revision);
                    operation.Complete();
                }
                catch (Exception error) { operation.Fail(error); }
            }
            try
            {
                DiagnosticLog.Observe(DiagnosticOperationKind.AddInLifecycle, DiagnosticStage.RegisterCommands, _ =>
                {
                    RegisterCommands();
                    return true;
                });
            }
            catch
            {
                DiagnosticLog.Stop();
                throw;
            }
        }

        private void RegisterCommands()
        {
            CommandManager.AddCommandGroup(CreateWorkspaceCommandSpec(CommandManager)).CommandClick += command =>
                OnButtonClick((Commands_e)((XCommandManagerExtension.EnumCommandSpec)command).Value);
            CommandManager.AddCommandGroup<FrameCommands>().CommandClick += cmd => Guard(() => {
                if (CommandHelp(HelpFor(cmd))) return;
                var model = Application.Documents.Active?.Model as ModelDoc2;
                if(model == null) throw new InvalidOperationException("Open an assembly first.");
                if(cmd == FrameCommands.Show) {
                    ShowSavedFrame(Application.Sw, model);
                } else {
                    OpenWorkspace(cmd==FrameCommands.Define?"Frame":"Build");
                }
            });
            CommandManager.AddCommandGroup<ModCommands>().CommandClick += cmd => Guard(() => {
                if (CommandHelp(HelpFor(cmd))) return;
                if(cmd == ModCommands.Install) {
                    OpenWorkspace("Delivery");
                }
                else {
                    var settings = new ExporterSettings(null);
                    if(!File.Exists(settings.LastBuildReceipt)) throw new InvalidOperationException("Generate a mod first, or select a completed build in Manage Mod.");
                    Process.Start(new ProcessStartInfo(Path.GetDirectoryName(settings.LastBuildReceipt)) { UseShellExecute=true });
                }
            });
        }
        private void Guard(Action action) { try { action(); } catch(Exception e) { Application.ShowMessageBox(e.Message, MessageBoxIcon_e.Error); } }
        private void OnButtonClick(Commands_e cmd) => Guard(() => {
            if (!CommandHelp(HelpFor(cmd))) OpenWorkspace(cmd == Commands_e.Project ? "Overview" : cmd.ToString());
        });
        private void OpenWorkspace(string stage)
        {
            if(workspace==null||workspace.IsDisposed)
            {
                projectPane=CreateTaskPane<DockedProjectHost>(new TaskPaneSpec {Title="beamng.cad - Vehicle project"});
                projectPane.Activated+=pane=>pane.Control.RefreshAfterDocking();
                workspace=new ProjectWorkspace(Application.Sw);
                projectPane.Control.Controls.Add(workspace);
            }
            projectPane.IsActive=true;workspace.Navigate(stage);
            projectPane.Control.RefreshAfterDocking();
        }
        public override void OnDisconnect()
        {
            try
            {
                DiagnosticLog.Observe(DiagnosticOperationKind.AddInLifecycle, DiagnosticStage.Disconnect, _ =>
                {
                    workspace?.StopTask();
                    projectPane?.Dispose();
                    workspace?.Dispose();
                    workspace = null;
                    projectPane = null;
                    return true;
                });
            }
            finally { DiagnosticLog.Stop(); }
        }
    }
}
