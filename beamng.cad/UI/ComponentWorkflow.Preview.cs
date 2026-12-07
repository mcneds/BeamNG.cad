using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly FramePreviewWindow hullPreview = new FramePreviewWindow(null,true)
        {
            Name="ComponentHullViewport", TopLevel=false, FormBorderStyle=FormBorderStyle.None,
            MinimumSize=System.Drawing.Size.Empty, Dock=DockStyle.Fill
        };
        private readonly Timer hullPreviewContext = new Timer {Interval=500};
        private ComponentDefinition hullPreviewOwner;
        private string hullPreviewGeometry;
        private string hullPreviewMounts;
        private int hullPreviewStamp;

        private void AttachHullViewport(TabPage page, TableLayoutPanel settingsTable)
        {
            page.AutoScroll=false;
            page.Controls.Remove(settingsTable);
            var settingsScroll=new Panel {Dock=DockStyle.Fill,AutoScroll=true};
            settingsScroll.Controls.Add(settingsTable);
            var layout=new TableLayoutPanel {Dock=DockStyle.Fill,ColumnCount=1,RowCount=2};
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute,0));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent,100));
            layout.Controls.Add(settingsScroll,0,0);
            layout.Controls.Add(hullPreview,0,1);
            page.Controls.Add(layout);
            bool arranging=false;
            void Arrange()
            {
                if(arranging)return;
                arranging=true;
                try
                {
                    var settingsHeight=Math.Min(settingsTable.Height,layout.ClientSize.Height*3/7);
                    ResponsiveLayout.Split(layout,settingsScroll,hullPreview,layout.ClientSize.Width<680,settingsHeight);
                }
                finally {arranging=false;}
            }
            layout.SizeChanged+=(s,e)=>Arrange();
            settingsTable.SizeChanged+=(s,e)=>Arrange();
            hullPreviewContext.Tick+=(s,e)=>{if(cancel==null)CheckHullPreviewContext(false);};
            page.VisibleChanged+=(s,e)=>
            {
                if(page.Visible)
                {
                    Arrange();
                    CheckHullPreviewContext();
                    hullPreview.Show();
                    hullPreviewContext.Start();
                }
                else hullPreviewContext.Stop();
            };
            page.Disposed+=(s,e)=>hullPreviewContext.Dispose();
        }

        private void InvalidateHullPreview(ComponentDefinition component)
        {
            if(component==null||hullPreviewOwner?.Id!=component.Id)return;
            ClearHullPreview("Generate a preview for the selected component.");
        }

        private void ClearHullPreview(string message)
        {
            hullPreviewOwner=null;
            hullPreviewGeometry=hullPreviewMounts=null;
            if(!hullPreview.IsDisposed)hullPreview.MarkStale(message);
        }

        private string HullPreviewMountKey(ComponentDefinition component)
        {
            var anchors=project.Anchors.Where(a=>a.ComponentId==component.Id)
                .Where(a=>!project.IsRackAxisPoint(a.Id)||project.Connections.Any(c=>c.AnchorA==a.Id||c.AnchorB==a.Id))
                .Select(a=>new {a.Id,a.Position,a.Status});
            return new JavaScriptSerializer().Serialize(new {component.IsFixedDrivelineHousing,Anchors=anchors});
        }

        private void CheckHullPreviewContext(bool checkMounts=true)
        {
            if(hullPreviewOwner==null)return;
            if(!ReferenceEquals(hullPreviewOwner,Selected)||hullPreviewGeometry!=hullPreviewOwner.GeometryDirectory||
                (checkMounts&&hullPreviewMounts!=HullPreviewMountKey(hullPreviewOwner)))
            {
                InvalidateHullPreview(hullPreviewOwner);
                return;
            }
            if(cancel!=null)return;
            try
            {
                ValidateHullPreviewContext(hullPreviewOwner,hullPreviewStamp);
            }
            catch(Exception error) when(error is InvalidOperationException||error is System.Runtime.InteropServices.COMException)
            {
                ClearHullPreview("CAD context changed. Generate a fresh component preview.");
            }
        }

        private void ValidateHullPreviewContext(ComponentDefinition component,int stamp)
        {
            selection.ValidateDocument();
            if(!ReferenceEquals(component,Selected)||component.Configuration!=selection.Configuration||model.GetUpdateStamp()!=stamp)
                throw new InvalidOperationException("The component or its CAD changed during preview. Generate a fresh preview.");
        }

        private async Task Preview()
        {
            var component=Required();
            if(component.Template=="calibrated_frame")
                throw new InvalidOperationException("Use the frame workflow to preview its calibrated hull.");

            var path = project.FilePath;
            ClearHullPreview("Generating component preview…");
            try
            {
                var receipt = await ComponentPreviewApi.GenerateAsync(app, path, ModPackage.Hash(path), selection.Document,
                    selection.Configuration, component.Id, cancel.Token, settings, new Progress<string>(Report),
                    HasComponentDraft ? (Action<ComponentDefinition>)WriteParameters : null);
                log.AppendText(receipt.Operation + " / " + component.Name + " / " + receipt.Configuration +
                    Environment.NewLine + receipt.ReceiptPath + Environment.NewLine);
                ValidateHullPreviewContext(component, receipt.UpdateStamp);
                project = VehicleProject.Load(path);
                RefreshLists();
                ProjectChanged?.Invoke();
                component = project.Components.Single(c => c.Id == receipt.ComponentId);
                var stamp = receipt.UpdateStamp;
                ValidateHullPreviewContext(component, stamp);
                var geometry = receipt.GeometryDirectory;
                var mounts = HullPreviewMountKey(component);
                var output = receipt.OutputDirectory;

                var reportText=File.ReadAllText(Path.Combine(output,"report.json"));
                log.AppendText(reportText+Environment.NewLine);
                var report=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(reportText);
                var visual=Convert.ToString(report["qualification"])=="visual_only";
                var kind=visual?ComponentPreviewKind.Visual:
                    component.Method=="rigid"||component.IsFixedDrivelineHousing?ComponentPreviewKind.Rigid:ComponentPreviewKind.Collision;
                // The host can request a preview before the tab's first Show.
                _=hullPreview.Handle;
                await hullPreview.ShowComponentAsync(Path.Combine(output,"preview.off"),geometry,kind,cancel.Token);
                cancel.Token.ThrowIfCancellationRequested();
                ValidateHullPreviewContext(component,stamp);
                hullPreviewOwner=component;
                hullPreviewStamp=stamp;
                hullPreviewMounts=mounts;
                hullPreviewGeometry=geometry;
                status.Text=visual?"Visual surface preview finished. The surface follows its physical parent and has no independent collision or breakaway.":
                    "Component preview finished. Mass fitted. Stiffness and damage remain provisional.";
                if (component.Method==StiffPanelMethod && report.TryGetValue("mass",out var fit) &&
                    fit is Dictionary<string,object> mass && mass.TryGetValue("actual_mass_kg",out var kilograms))
                {
                    status.Text=$"{component.Name} uses {report["nodes"]} physics nodes and {report["collision_triangles"]} collision triangles. "+
                        $"Panel mass {Convert.ToDouble(kilograms):0.###} kg. Manage its bolts in Fasteners.";
                }
            }
            catch(OperationCanceledException)
            {
                ClearHullPreview("Preview stopped. Generate a fresh component preview.");
                throw;
            }
            catch(Exception error)
            {
                ClearHullPreview("Preview unavailable. "+error.Message);
                throw;
            }
        }
    }
}
