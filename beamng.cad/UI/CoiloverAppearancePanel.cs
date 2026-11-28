using System;
using System.Drawing;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class CoiloverAppearancePanel : TableLayoutPanel
    {
        private readonly Label feedback = new Label { Name = "CoiloverAppearanceFeedback", AutoSize = true };
        private readonly CoiloverReferenceGuide guide = new CoiloverReferenceGuide { Dock = DockStyle.Fill, Margin = new Padding(12, 0, 0, 0) };
        internal CoiloverProcedurePanel ProcedureEditor { get; } = new CoiloverProcedurePanel();

        internal CoiloverAppearancePanel()
        {
            Name = "CoiloverAppearanceEditor";
            Dock = DockStyle.Fill;
            Padding = new Padding(8);
            ColumnCount = 2;
            RowCount = 1;
            ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 56));
            ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 44));
            RowStyles.Add(new RowStyle(SizeType.Percent, 100));

            var scroll = new Panel { Name = "CoiloverSettingsScroll", Dock = DockStyle.Fill, AutoScroll = true, Margin = Padding.Empty };
            var settings = new FlowLayoutPanel
            {
                Dock = DockStyle.Top,
                AutoSize = true,
                AutoSizeMode = AutoSizeMode.GrowAndShrink,
                FlowDirection = FlowDirection.TopDown,
                WrapContents = false
            };
            settings.Controls.AddRange(new Control[] { ProcedureEditor, feedback });
            scroll.Controls.Add(settings);
            scroll.ClientSizeChanged += (s, e) => FitSettingsWidth(scroll.ClientSize.Width - SystemInformation.VerticalScrollBarWidth);
            Controls.Add(scroll, 0, 0);
            Controls.Add(guide, 1, 0);

            ProcedureEditor.GuideSelectionChanged += UpdateGuide;
            UpdateGuide();
        }

        private void FitSettingsWidth(int availableWidth)
        {
            var width = Math.Max(160, availableWidth - ProcedureEditor.Margin.Horizontal);
            feedback.MaximumSize = new Size(width, 0);
            ProcedureEditor.FitWidth(width);
        }

        private void UpdateGuide()
        {
            var selection = ProcedureEditor.GuideSelection;
            guide.ShowReference(selection.Key, selection.Label, selection.Generated, selection.Dual, selection.TenderAtShaft);
        }

        internal void SetComponent(ComponentDefinition component)
        {
            Enabled = CoiloverAppearance.Supported(component);
            ProcedureEditor.SetComponent(component);
        }

        internal void SetFeedback(string message, bool failed = false)
        {
            feedback.ForeColor = failed ? Color.DarkRed : SystemColors.ControlText;
            feedback.Text = message;
        }
    }
}
