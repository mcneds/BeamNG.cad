using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class CoiloverReferenceGuide : UserControl
    {
        private readonly Label request = new Label
        {
            Name = "CoiloverGuideRequest", AutoSize = true, Dock = DockStyle.Fill,
            Font = SystemFonts.CaptionFont, Margin = new Padding(0, 0, 0, 4)
        };
        private readonly Label instruction = new Label
        {
            Name = "CoiloverGuideInstruction", AutoSize = true, Dock = DockStyle.Fill, Margin = Padding.Empty
        };
        private readonly Diagram diagram = new Diagram();

        internal CoiloverReferenceGuide()
        {
            Name = "CoiloverReferenceGuide";
            AccessibleName = "Synthetic coilover reference";
            AccessibleRole = AccessibleRole.Grouping;
            TabStop = false;
            Padding = new Padding(8);
            var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 4, TabStop = false };
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.Controls.Add(new Label
            {
                Text = AccessibleName, AutoSize = true, Dock = DockStyle.Fill,
                Font = SystemFonts.CaptionFont, Margin = new Padding(0, 0, 0, 6)
            }, 0, 0);
            layout.Controls.Add(diagram, 0, 1);
            layout.Controls.Add(request, 0, 2);
            layout.Controls.Add(instruction, 0, 3);
            Controls.Add(layout);
        }

        internal void ShowReference(string key, string label, bool generated, bool dual, bool tenderAtShaft)
        {
            var selected = generated ? key : null;
            request.Text = selected == null ? string.Empty : label;
            request.Visible = selected != null;
            instruction.Text = generated
                ? SelectionInstruction(selected)
                : "Enable Generate spring geometry to see what each reference requests.";
            diagram.SetReference(selected, dual, tenderAtShaft);
        }

        private static string SelectionInstruction(string key)
        {
            switch (key)
            {
                case "housing_seat": return "Select the flat spring seat face on the housing where the spring rests.";
                case "shaft_seat": return "Select the flat spring seat face on the shaft where the spring rests.";
                case "axis": return CoiloverSeatGeometry.ShockAxisSelectionHint + " A cylindrical face supplies its centerline.";
                case "housing_datum": return "Optional. Select a flat face on the housing as the start of the crossover distance. The default is the housing spring seat.";
                case "separator_datum": return "Optional. Select a flat face on the separator as the second crossover datum. The default is the separator seat toward the housing.";
                case "housing_concentric": return "Select a cylindrical face on the housing that shares the shock axis.";
                case "separator_concentric": return "Select a cylindrical face on the separator that shares the shock axis.";
                case "separator_housing_seat": return "Select the flat spring seat on the separator that faces the housing.";
                case "separator_shaft_seat": return "Select the flat spring seat on the separator that faces the shaft.";
                case "main_original": return "Select the original main spring body or one of its faces to identify the coil to replace.";
                case "tender_original": return "Select the original tender spring body or one of its faces to identify the coil to replace.";
                case "main_donor": return "When copying the finish, select a face on the original main spring. A donor face is needed if that spring has mixed finishes.";
                case "tender_donor": return "When copying the finish, select a face on the original tender spring. A donor face is needed if that spring has mixed finishes.";
                default: return "Choose a spring geometry reference to see where to pick it.";
            }
        }

        private sealed class Diagram : Control
        {
            private const float LeftCalloutGutter = 22;
            private const float DiagramWidth = 258 + LeftCalloutGutter;
            private const float DiagramHeight = 318;
            private const float Center = 129;
            private const float ShaftSeat = 66;
            private const float HousingSeat = 251;
            private const float HousingDatum = 233;
            private const float CollarHalfHeight = 7;
            private static readonly Color Accent = Color.FromArgb(190, 77, 14);
            private static readonly Color AccentFill = Color.FromArgb(255, 208, 152);
            private static readonly Color Steel = Color.FromArgb(113, 132, 153);
            private static readonly Color Outline = Color.FromArgb(126, 146, 166);
            private static readonly Color Metal = Color.FromArgb(203, 216, 230);
            private static readonly Color CutMetal = Color.FromArgb(227, 235, 243);
            private static readonly Color TextColor = Color.FromArgb(44, 61, 79);

            internal string ReferenceKey { get; private set; }
            internal bool IsDual { get; private set; }
            internal bool TenderAtShaft { get; private set; }

            internal Diagram()
            {
                Name = "CoiloverGuideDiagram";
                AccessibleName = "Coilover cutaway";
                AccessibleRole = AccessibleRole.Graphic;
                BackColor = Color.FromArgb(247, 249, 252);
                Dock = DockStyle.Fill;
                DoubleBuffered = true;
                Margin = new Padding(0, 0, 0, 9);
                ResizeRedraw = true;
                TabStop = false;
            }

            internal void SetReference(string key, bool dual, bool tenderAtShaft)
            {
                if (ReferenceKey == key && IsDual == dual && TenderAtShaft == tenderAtShaft) return;
                ReferenceKey = key;
                IsDual = dual;
                TenderAtShaft = tenderAtShaft;
                Invalidate();
            }

            protected override void OnPaint(PaintEventArgs e)
            {
                base.OnPaint(e);
                if (ClientSize.Width <= 2 || ClientSize.Height <= 2) return;
                var graphics = e.Graphics;
                graphics.SmoothingMode = SmoothingMode.AntiAlias;
                using (var border = new Pen(Color.FromArgb(217, 226, 237)))
                    graphics.DrawRectangle(border, 0, 0, ClientSize.Width - 1, ClientSize.Height - 1);

                var scale = Math.Min((ClientSize.Width - 2) / DiagramWidth, (ClientSize.Height - 2) / DiagramHeight);
                var state = graphics.Save();
                graphics.TranslateTransform((ClientSize.Width - DiagramWidth * scale) / 2 + LeftCalloutGutter * scale,
                    (ClientSize.Height - DiagramHeight * scale) / 2);
                graphics.ScaleTransform(scale, scale);

                var separator = TenderAtShaft ? 127f : 190f;
                var hardwareState = graphics.Save();
                graphics.TranslateTransform(0, DiagramHeight);
                graphics.ScaleTransform(1, -1);
                DrawHardware(graphics, separator);
                var upper = ShaftSeat + 2;
                var lower = HousingSeat - 2;
                var mainTop = IsDual && TenderAtShaft ? separator + CollarHalfHeight : upper;
                var mainBottom = IsDual && !TenderAtShaft ? separator - CollarHalfHeight : lower;
                var tenderTop = TenderAtShaft ? upper : separator + CollarHalfHeight;
                var tenderBottom = TenderAtShaft ? separator - CollarHalfHeight : lower;
                DrawSpring(graphics, mainTop, mainBottom, ReferenceKey == "main_original", ReferenceKey == "main_donor");
                if (IsDual)
                    DrawSpring(graphics, tenderTop, tenderBottom, ReferenceKey == "tender_original", ReferenceKey == "tender_donor");
                DrawHighlightedHardware(graphics, separator);
                graphics.Restore(hardwareState);

                float LabelY(float y) => DiagramHeight - y;
                using var font = new Font(Font.FontFamily, 11.5f, FontStyle.Regular, GraphicsUnit.Pixel);
                using var labels = new SolidBrush(TextColor);
                using var leader = new Pen(Outline, .85f);
                RightLabel(graphics, font, labels, leader, "Shaft", LabelY(29), 151);
                RightLabel(graphics, font, labels, leader, "Housing", LabelY(291), 151);
                LeftLabel(graphics, font, labels, leader, "Shaft seat", LabelY(ShaftSeat - 1), 64);
                LeftLabel(graphics, font, labels, leader, "Housing seat", LabelY(HousingSeat + 3), 64);
                LeftLabel(graphics, font, labels, leader, "Main spring", LabelY((mainTop + mainBottom) / 2), 70);
                if (IsDual)
                {
                    LeftLabel(graphics, font, labels, leader, "Tender spring", LabelY((tenderTop + tenderBottom) / 2), 70);
                    RightLabel(graphics, font, labels, leader, "Separator", LabelY(separator), 194);
                }
                graphics.Restore(state);
            }

            private void DrawHardware(Graphics graphics, float separator)
            {
                using var outline = new Pen(Outline);
                using var cutMetal = new SolidBrush(CutMetal);
                using var metal = new SolidBrush(Metal);
                using var bore = new SolidBrush(BackColor);
                Mount(graphics, metal, bore, outline, 29);
                Mount(graphics, metal, bore, outline, 291);
                Box(graphics, metal, outline, 121, 42, 16, 30);
                Box(graphics, cutMetal, outline, 122, ShaftSeat, 14, 115);
                Box(graphics, metal, outline, 64, ShaftSeat - 6, 130, 6);
                Box(graphics, cutMetal, outline, 108, 147, 42, 127);
                Box(graphics, metal, outline, 108, 147, 7, 106);
                Box(graphics, metal, outline, 143, 147, 7, 106);
                Box(graphics, metal, outline, 98, HousingDatum, 62, 5);
                Box(graphics, metal, outline, 64, HousingSeat, 130, 8);
                Box(graphics, metal, outline, 119, 269, 20, 10);

                if (IsDual)
                {
                    Box(graphics, metal, outline, 64, separator - CollarHalfHeight, 130, 2 * CollarHalfHeight);
                    Box(graphics, cutMetal, outline, 115, separator - CollarHalfHeight, 28, 2 * CollarHalfHeight);
                    graphics.DrawLine(outline, 65, separator, 89, separator);
                    graphics.DrawLine(outline, 169, separator, 193, separator);
                }
            }

            private static void Mount(Graphics graphics, Brush metal, Brush bore, Pen outline, float y)
            {
                var outer = new RectangleF(Center - 15, y - 15, 30, 30);
                var inner = new RectangleF(Center - 7, y - 7, 14, 14);
                graphics.FillEllipse(metal, outer);
                graphics.DrawEllipse(outline, outer);
                graphics.FillEllipse(bore, inner);
                graphics.DrawEllipse(outline, inner);
            }

            private static void Box(Graphics graphics, Brush fill, Pen outline, float x, float y, float width, float height)
            {
                graphics.FillRectangle(fill, x, y, width, height);
                graphics.DrawRectangle(outline, x, y, width, height);
            }

            private void DrawHighlightedHardware(Graphics graphics, float separator)
            {
                using var edge = new Pen(Accent, 1.6f);
                using var surface = new SolidBrush(AccentFill);
                switch (ReferenceKey)
                {
                    case "shaft_seat":
                        PairedSurfaces(graphics, surface, edge, 64, ShaftSeat - 1.5f, 56, 3);
                        break;
                    case "housing_seat":
                        PairedSurfaces(graphics, surface, edge, 64, HousingSeat - 1.5f, 43, 3);
                        break;
                    case "axis":
                        using (var exampleOutline = new Pen(Accent, 1) { DashStyle = DashStyle.Dot })
                            Box(graphics, surface, exampleOutline, 122, 85, 14, 31);
                        using (var axis = new Pen(Accent, 2.2f) { DashStyle = DashStyle.Dash })
                            graphics.DrawLine(axis, Center, 12, Center, 309);
                        break;
                    case "housing_datum":
                        PairedSurfaces(graphics, surface, edge, 98, HousingDatum - 1.5f, 10, 3);
                        break;
                    case "separator_datum":
                        PairedSurfaces(graphics, surface, edge, 64, separator - 1.5f, 25, 3);
                        break;
                    case "housing_concentric":
                        PairedSurfaces(graphics, surface, edge, 108, 149, 7, HousingDatum - 149);
                        break;
                    case "separator_concentric":
                        PairedSurfaces(graphics, surface, edge, 115, separator - CollarHalfHeight, 5, 2 * CollarHalfHeight);
                        break;
                    case "separator_housing_seat":
                        PairedSurfaces(graphics, surface, edge, 64, separator + CollarHalfHeight - 1.5f, 49, 3);
                        break;
                    case "separator_shaft_seat":
                        PairedSurfaces(graphics, surface, edge, 64, separator - CollarHalfHeight - 1.5f, 49, 3);
                        break;
                }
            }

            private static void PairedSurfaces(Graphics graphics, Brush surface, Pen edge, float x, float y, float width, float height)
            {
                Box(graphics, surface, edge, x, y, width, height);
                Box(graphics, surface, edge, 2 * Center - x - width, y, width, height);
            }

            private static void DrawSpring(Graphics graphics, float top, float bottom, bool original, bool donor)
            {
                var turns = Math.Max(2, (int)Math.Round((bottom - top) / 28));
                const int SamplesPerTurn = 32;
                var points = new PointF[turns * SamplesPerTurn + 1];
                for (var i = 0; i < points.Length; i++)
                {
                    var fraction = (float)i / (points.Length - 1);
                    var sweep = i * Math.PI * 2 / SamplesPerTurn;
                    points[i] = new PointF(Center - 60 * (float)Math.Cos(sweep), top + fraction * (bottom - top));
                }

                using var stroke = new Pen(original ? Accent : Steel, 5) { LineJoin = LineJoin.Round, StartCap = LineCap.Round, EndCap = LineCap.Round };
                graphics.DrawLines(stroke, points);
                if (original)
                {
                    using var light = new Pen(AccentFill, 1.15f) { LineJoin = LineJoin.Round };
                    graphics.DrawLines(light, points);
                }
                if (donor)
                {
                    // Show a small visible patch of the original coil surface near the middle turn.
                    var patch = new PointF[9];
                    var rightEdge = (turns / 2) * SamplesPerTurn + SamplesPerTurn / 2;
                    Array.Copy(points, rightEdge - patch.Length / 2, patch, 0, patch.Length);
                    using var donorStroke = new Pen(Accent, 7) { LineJoin = LineJoin.Round, StartCap = LineCap.Round, EndCap = LineCap.Round };
                    using var donorLight = new Pen(AccentFill, 2) { LineJoin = LineJoin.Round };
                    graphics.DrawLines(donorStroke, patch);
                    graphics.DrawLines(donorLight, patch);
                }
            }

            private static void LeftLabel(Graphics graphics, Font font, Brush text, Pen leader, string label, float y, float x)
            {
                var size = graphics.MeasureString(label, font);
                var labelX = Math.Max(4 - LeftCalloutGutter, x - size.Width - 8);
                graphics.DrawString(label, font, text, labelX, y - size.Height / 2);
                graphics.DrawLine(leader, Math.Max(x - 6, labelX + size.Width), y, x, y);
            }

            private static void RightLabel(Graphics graphics, Font font, Brush text, Pen leader, string label, float y, float x)
            {
                graphics.DrawLine(leader, x, y, x + 7, y);
                graphics.DrawString(label, font, text, x + 7, y - font.Height / 2f);
            }
        }
    }
}
