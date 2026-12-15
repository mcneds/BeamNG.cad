using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class MovingMembersPanel : HandbookForm
    {
        private readonly DataGridView grid=new DataGridView {Name="MovingBodyRows",Dock=DockStyle.Fill,AllowUserToAddRows=false,AllowUserToDeleteRows=false,AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.Fill,SelectionMode=DataGridViewSelectionMode.FullRowSelect,MultiSelect=true};
        private readonly VehicleProject project;
        private readonly ComponentDefinition component;
        private readonly Label operationFeedback=new Label {Name="MovingOperationFeedback",AutoSize=true,MaximumSize=new System.Drawing.Size(680,0)};
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly ComboBox assignKind = new ComboBox {
            Name="MovingPieceChoice", DropDownStyle=ComboBoxStyle.DropDownList, Width=130
        };
        private MovingMemberReview review;
        internal Func<bool> CurrentOwner { get; set; }
        internal MovingMemberReview LastMemberReview => review;
        internal MovingMemberReceipt LastMemberAssignment { get; private set; }
        internal MovingMemberReceipt LastMemberSave { get; private set; }
        internal MovingMemberReceipt LastMemberHighlight { get; private set; }
        internal CoiloverAppearancePanel CoiloverAppearanceEditor {get;}
        public event Action Saved,SplitRequested,AppearanceRefreshRequested;
        public MovingMembersPanel(ISldWorks app,ModelDoc2 model,VehicleProject project,ComponentDefinition component)
        {
            this.app=app;this.model=model;this.project=project;this.component=component;Text=component.Name+" - moving members";Width=740;Height=580;
            var help=new Label {Dock=DockStyle.Top,Height=80,Padding=new Padding(8),Text="Click a body row to highlight it in the assembly. Ctrl or Shift selects several. Give every body a moving-piece name. Use housing, shaft, spring and separator for coilovers. Use housing and rack for steering. Splitting creates a new companion revision."};
            grid.Columns.Add(new DataGridViewTextBoxColumn {Name="Body",ReadOnly=true,HeaderText="CAD body",SortMode=DataGridViewColumnSortMode.NotSortable});
            var coilover=CoiloverAppearance.Supported(component);
            review = Inspect();
            var choices = new[]{""}.Concat(review.Choices).ToArray();
            var memberColumn=new DataGridViewComboBoxColumn {Name="Member",HeaderText="Moving piece",SortMode=DataGridViewColumnSortMode.NotSortable,FlatStyle=FlatStyle.Flat,
                DisplayStyle=DataGridViewComboBoxDisplayStyle.DropDownButton};
            memberColumn.Items.AddRange(choices);memberColumn.DefaultCellStyle.NullValue="Choose moving piece";grid.Columns.Add(memberColumn);
            grid.EditMode=DataGridViewEditMode.EditOnEnter;
            grid.CurrentCellDirtyStateChanged+=(s,e)=>{if(grid.IsCurrentCellDirty)grid.CommitEdit(DataGridViewDataErrorContexts.Commit);};
            foreach (var row in review.Bodies) grid.Rows.Add(row.Label, row.Kind);
            var feedback=new Label {Name="MovingBodyFeedback",AutoSize=true,MaximumSize=new System.Drawing.Size(680,0)};
            // SelectionChanged fires repeatedly during Ctrl/Shift selection and
            // validation. Coalesce it into one CAD call after the event finishes.
            var highlightPending=false;
            grid.SelectionChanged+=(s,e)=>{
                if(highlightPending||!IsHandleCreated||IsDisposed||!grid.Visible)return;
                highlightPending=true;BeginInvoke(new Action(()=>{
                    highlightPending=false;if(IsDisposed||Disposing||!grid.Visible)return;
                    try{ShowBodies(false);}catch(Exception error){feedback.Text="Could not highlight: "+error.Message;}
                }));
            };
            grid.CellValueChanged+=(s,e)=>{if(e.RowIndex>=0)grid.Rows[e.RowIndex].Cells[1].Style.BackColor=System.Drawing.Color.Empty;};
            var buttons=new FlowLayoutPanel {Dock=DockStyle.Bottom,AutoSize=true};
            assignKind.Items.AddRange(review.Choices.ToArray());
            assignKind.SelectedIndex=0;
            var assign=RegisteredButton.AssignMovingBodies(this);
            buttons.Controls.Add(assignKind);buttons.Controls.Add(assign);buttons.SetFlowBreak(assign,true);
            var save=RegisteredButton.SaveMovingMembers(this);
            var split=new Button {Text="Create moving companion revision",AutoSize=true};split.Click+=(s,e)=>Try(()=>{
                grid.EndEdit();var missing=grid.Rows.Cast<DataGridViewRow>().Where(r=>string.IsNullOrWhiteSpace(Convert.ToString(r.Cells[1].Value))).ToArray();
                if(missing.Length>0){grid.ClearSelection();foreach(var row in missing){row.Selected=true;row.Cells[1].Style.BackColor=System.Drawing.Color.MistyRose;}
                    throw new InvalidOperationException(missing.Length+" bodies have no moving-piece assignment. The selected rows identify them. Choose their piece from the dropdown before splitting.");}
                Save();SplitRequested?.Invoke();});
            var zoomButton=RegisteredButton.ZoomMovingBodies(this);
            var refresh=new Button {Name="RefreshMovingAppearances",Text="Refresh colours from original CAD",AutoSize=true};
            refresh.Click+=(s,e)=>AppearanceRefreshRequested?.Invoke();
            new ToolTip().SetToolTip(refresh,"Restore original finishes without splitting again or replacing parts. Keeps folders and mates. Save companion CAD first.");
            buttons.Controls.Add(save);buttons.Controls.Add(zoomButton);buttons.Controls.Add(split);buttons.SetFlowBreak(split,true);buttons.Controls.Add(refresh);buttons.SetFlowBreak(refresh,true);buttons.Controls.Add(operationFeedback);buttons.SetFlowBreak(operationFeedback,true);buttons.Controls.Add(feedback);

            Control physical=this;
            if(coilover)
            {
                MinimumSize=new System.Drawing.Size(680,440);
                var tabs=new TabControl {Name="MovingMembersTabs",Dock=DockStyle.Fill};
                var physicalPage=new TabPage("Physical moving pieces") {Name="PhysicalMovingPieces"};
                var appearancePage=new TabPage("Coilover appearance") {Name="CoiloverAppearance"};
                CoiloverAppearanceEditor=new CoiloverAppearancePanel();
                CoiloverAppearanceEditor.SetComponent(component);
                appearancePage.Controls.Add(CoiloverAppearanceEditor);
                tabs.TabPages.AddRange(new[]{physicalPage,appearancePage});
                Controls.Add(tabs);
                physical=physicalPage;
            }
            physical.Controls.Add(grid);physical.Controls.Add(help);physical.Controls.Add(buttons);
        }
        public void OperationFeedback(string message,bool failed=false)
        {
            if(IsDisposed)return;
            operationFeedback.ForeColor=failed?System.Drawing.Color.DarkRed:System.Drawing.SystemColors.ControlText;
            operationFeedback.Text=message;
        }
        public void OperationFailed(Exception error)
        {
            if(IsDisposed)return;
            OperationFeedback("Failed: "+error.Message,true);
            MessageBox.Show(this,error.Message,"Moving members — action failed",MessageBoxButtons.OK,MessageBoxIcon.Warning);
        }
        private void Try(Action action)
        {
            try { action(); }
            catch (InvalidOperationException error) { OperationFeedback("Failed: " + error.Message, true); }
            catch (Exception error) { OperationFailed(error); }
        }
        private MovingMemberReview Inspect()
        {
            new FrameSelection(app, model, true).ValidateDocument();
            return MovingMembers.Inspect(app, project.FilePath, project.Identity.Id, project.OpenedRevision,
                model.GetPathName(), component.Configuration, model.GetUpdateStamp(), component.Id,
                System.Threading.CancellationToken.None);
        }

        private MovingMemberReview Reviewed()
        {
            if (CurrentOwner?.Invoke() == false || project.OpenedRevision != review.ProjectSha256)
                throw new InvalidOperationException("stale_project: reopen Moving pieces in the current project.");
            return review;
        }

        private Dictionary<string,string> Draft()
        {
            if (!grid.EndEdit()) throw new InvalidOperationException("Finish editing the moving-piece cell.");
            return review.Bodies.Select((row,i) => new {row.BodyId, Kind=Convert.ToString(grid.Rows[i].Cells[1].Value)})
                .ToDictionary(row => row.BodyId, row => row.Kind);
        }

        private string[] SelectedBodies(bool allowCurrent)
        {
            var rows = grid.SelectedRows.Cast<DataGridViewRow>().ToArray();
            if (allowCurrent && rows.Length == 0 && grid.CurrentRow != null) rows = new[] {grid.CurrentRow};
            return rows.Select(row => review.Bodies[row.Index].BodyId).ToArray();
        }

        private void ShowBodies(bool zoom)
        {
            LastMemberHighlight = null;
            var ids = SelectedBodies(true);
            if (!zoom && ids.Length == 0) return;
            LastMemberHighlight = MovingMembers.Show(Reviewed(), ids, zoom);
            Controls.Find("MovingBodyFeedback", true).Single().Text = ids.Length + " bodies highlighted in CAD.";
        }

        private void AssignBodies()
        {
            LastMemberAssignment = null;
            LastMemberAssignment = MovingMembers.Assign(Reviewed(), Draft(), SelectedBodies(false),
                Convert.ToString(assignKind.SelectedItem));
            for (var i=0; i<LastMemberAssignment.Bodies.Length; i++)
                grid.Rows[i].Cells[1].Value = LastMemberAssignment.Bodies[i].Kind;
        }

        private void Save()
        {
            LastMemberSave = null;
            LastMemberSave = MovingMembers.Save(Reviewed(), Draft());
            project.AcceptMovingMembers(LastMemberSave);
            OperationFeedback(LastMemberSave.MembershipChanged ? "Classifications saved. Review affected joints and rescan mates." : "Classifications saved. Membership unchanged.");
            Saved?.Invoke();
            var updated = Inspect();
            if (!review.Bodies.Select(row => row.BodyId).SequenceEqual(updated.Bodies.Select(row => row.BodyId)))
                throw new InvalidOperationException("Classifications saved. Body order changed. Reopen Moving pieces.");
            review = updated;
        }
    }
}
