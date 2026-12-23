using System.Drawing;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    // SolidWorks can supply a dark visual-style background to system-rendered
    // ToolStrips while WinForms still draws their labels in dark text.
    internal sealed class DrivelineMenuRenderer : ToolStripRenderer
    {
        private static readonly Color Bar = Color.FromArgb(241, 243, 245);
        private static readonly Color Ink = Color.FromArgb(32, 40, 50);
        private static readonly Color Muted = Color.FromArgb(82, 96, 109);
        private static readonly Color Hover = Color.FromArgb(225, 235, 248);
        private static readonly Color Active = Color.FromArgb(211, 226, 246);
        private static readonly Color FocusBorder = Color.FromArgb(36, 90, 147);
        private static readonly Color MenuBorder = Color.FromArgb(161, 174, 187);

        private static bool Checked(ToolStripItem item) => item is ToolStripButton button && button.Checked;
        private static bool Highlighted(ToolStripItem item) => item.Enabled && (item.Selected || item.Pressed || Checked(item));

        private static Color ItemInk(ToolStripItem item)
        {
            if (!SystemInformation.HighContrast) return item.Enabled ? Ink : Muted;
            if (!item.Enabled) return SystemColors.GrayText;
            if (Highlighted(item)) return SystemColors.HighlightText;
            return item.IsOnDropDown ? SystemColors.MenuText : SystemColors.ControlText;
        }

        protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e)
        {
            bool menu = e.ToolStrip is ToolStripDropDown;
            var color = SystemInformation.HighContrast
                ? (menu ? SystemColors.Menu : SystemColors.Control)
                : (menu ? Color.White : Bar);
            using (var brush = new SolidBrush(color))
                e.Graphics.FillRectangle(brush, e.AffectedBounds);
        }

        protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e)
        {
            if (!(e.ToolStrip is ToolStripDropDown)) return;
            var bounds = e.ToolStrip.ClientRectangle;
            if (bounds.Width < 2 || bounds.Height < 2) return;
            using (var pen = new Pen(SystemInformation.HighContrast ? SystemColors.MenuText : MenuBorder))
                e.Graphics.DrawRectangle(pen, bounds.X, bounds.Y, bounds.Width - 1, bounds.Height - 1);
        }

        private static void DrawItemState(ToolStripItemRenderEventArgs e)
        {
            if (!Highlighted(e.Item)) return;
            var bounds = new Rectangle(Point.Empty, e.Item.Size);
            bounds.Inflate(-1, -1);
            if (bounds.Width < 2 || bounds.Height < 2) return;

            bool highContrast = SystemInformation.HighContrast;
            bool isChecked = Checked(e.Item);
            var fill = highContrast ? SystemColors.Highlight : (e.Item.Pressed || isChecked ? Active : Hover);
            using (var brush = new SolidBrush(fill))
                e.Graphics.FillRectangle(brush, bounds);
            using (var pen = new Pen(highContrast ? SystemColors.HighlightText : FocusBorder))
            {
                if (e.Item.Selected || e.Item.Pressed)
                    e.Graphics.DrawRectangle(pen, bounds.X, bounds.Y, bounds.Width - 1, bounds.Height - 1);
                if (isChecked)
                    e.Graphics.DrawLine(pen, bounds.Left + 1, bounds.Bottom - 2, bounds.Right - 2, bounds.Bottom - 2);
            }
        }

        protected override void OnRenderButtonBackground(ToolStripItemRenderEventArgs e) => DrawItemState(e);
        protected override void OnRenderDropDownButtonBackground(ToolStripItemRenderEventArgs e) => DrawItemState(e);
        protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e) => DrawItemState(e);

        protected override void OnRenderOverflowButtonBackground(ToolStripItemRenderEventArgs e)
        {
            DrawItemState(e);
            DrawArrow(new ToolStripArrowRenderEventArgs(e.Graphics, e.Item, new Rectangle(Point.Empty, e.Item.Size),
                ItemInk(e.Item), ArrowDirection.Down));
        }

        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
        {
            e.TextColor = ItemInk(e.Item);
            // The base renderer replaces the supplied color with GrayText on disabled items.
            TextRenderer.DrawText(e.Graphics, e.Text, e.TextFont, e.TextRectangle, e.TextColor, e.TextFormat);
        }

        protected override void OnRenderArrow(ToolStripArrowRenderEventArgs e)
        {
            e.ArrowColor = ItemInk(e.Item);
            base.OnRenderArrow(e);
        }
    }
}
