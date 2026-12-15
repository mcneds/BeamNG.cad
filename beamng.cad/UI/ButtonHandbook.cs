using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    internal class HandbookForm : Form
    {
        public HandbookForm() => ButtonHandbook.Attach(this);
    }

    internal sealed class ButtonHandbook
    {
        private sealed class CatalogRow
        {
            public string[] operations { get; set; }
            public string id { get; set; }
            public string label { get; set; }
            public string name { get; set; }
            public string description { get; set; }
        }

        internal sealed class Entry
        {
            public string id { get; }
            public string label { get; }
            public string name { get; }
            public string description { get; }
            internal IReadOnlyList<string> Operations { get; }
            internal string Link => Page + "#" + id;

            internal Entry(string id, string label, string description, string name, string[] operations)
            {
                if (string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(label) || string.IsNullOrWhiteSpace(description))
                    throw new InvalidDataException("A button needs a handbook ID, caption and description.");
                Operations = Array.AsReadOnly(operations ?? Array.Empty<string>());
                this.id = id;
                this.label = label;
                this.description = description;
                this.name = name;
            }
        }

        private const string Page = "https://beamng-cad.mcneds.dev/reference/add-in-buttons/";
        private const string Hint = "\r\nFocus the control and press F1 for the handbook.";
        private static readonly Entry[] Catalog = ReadCatalog();
        private static readonly Dictionary<string, Entry> Ids = Catalog.ToDictionary(entry => entry.id);
        internal static Entry ById(string id) => Ids[id];
        internal static Entry ForControl(Control control) =>
            control is RegisteredButton button ? button.Help : Find(control.Name, control.Text);

        // Only non-engineering controls may opt into help by name or caption.
        private static readonly Entry[] Ordinary = Catalog.Where(e => e.Operations.Count == 0).ToArray();
        private static readonly Dictionary<string, Entry> Names = Ordinary.Where(e => !string.IsNullOrEmpty(e.name)).ToDictionary(e => e.name);
        private static readonly Dictionary<string, Entry> Labels = Ordinary.GroupBy(e => e.label).Where(g => g.Count() == 1).ToDictionary(g => g.Key, g => g.Single());
        private readonly ToolTip hover = new ToolTip { AutoPopDelay = 16000, ShowAlways = true };
        private readonly ContextMenuStrip buttonMenu = new ContextMenuStrip();
        private Control disabledTarget;
        private readonly Action<string, bool> navigate = Visit;

        private bool OpenControl(Control control, bool copy)
        {
            var entry = ForControl(control);
            if (entry == null) return false;
            navigate(entry.Link, copy);
            return true;
        }

        private ButtonHandbook()
        {
            void OpenFromMenu(bool copy)
            {
                var source = buttonMenu.SourceControl;
                if (source != null) OpenControl(source, copy);
            }
            buttonMenu.Items.Add("Open handbook entry", null, (s,e) => OpenFromMenu(false));
            buttonMenu.Items.Add("Copy handbook link", null, (s,e) => OpenFromMenu(true));
        }
        private readonly ConditionalWeakTable<Control, object> bound = new ConditionalWeakTable<Control, object>();

        private static Entry[] ReadCatalog()
        {
            using var stream = typeof(ButtonHandbook).Assembly.GetManifestResourceStream("BeamNG.Cad.ButtonHelp");
            using var reader = new StreamReader(stream);
            return new JavaScriptSerializer().Deserialize<CatalogRow[]>(reader.ReadToEnd())
                .Select(row => new Entry(row.id, row.label, row.description, row.name, row.operations)).ToArray();
        }

        internal static Entry Find(string name, string label)
        {
            if (name != null && Names.TryGetValue(name, out var named)) return named;
            if (label != null && Labels.TryGetValue(label.Replace("&", ""), out var entry)) return entry;
            return name?.StartsWith("FastenerPick", StringComparison.Ordinal) == true ? Labels["Pick fastener reference"] : null;
        }

        internal static bool Open(Entry entry, bool copy)
        {
            if (entry == null) return false;
            Visit(entry.Link, copy);
            return true;
        }

        private static void Visit(string link, bool copy)
        {
            if (copy) Clipboard.SetText(link);
            else Process.Start(new ProcessStartInfo(link) { UseShellExecute = true });
        }

        private static readonly ConditionalWeakTable<Control, ButtonHandbook> Roots = new ConditionalWeakTable<Control, ButtonHandbook>();
        internal static ButtonHandbook Attach(Control root) => Roots.GetValue(root, AttachRoot);

        private static ButtonHandbook AttachRoot(Control root)
        {
            var handbook = new ButtonHandbook();
            handbook.Bind(root);
            root.Disposed += (s, e) => { handbook.hover.Dispose(); handbook.buttonMenu.Dispose(); };
            return handbook;
        }

        private void Bind(Control control)
        {
            if (bound.TryGetValue(control, out _)) return;
            bound.Add(control, new object());
            if (control is ButtonBase button)
            {
                void Refresh() {
                    var entry = ForControl(button);
                    if (button.ContextMenuStrip == null || button.ContextMenuStrip == buttonMenu)
                        button.ContextMenuStrip = entry == null ? null : buttonMenu;
                    var hint = button.ContextMenuStrip == buttonMenu ? "\r\nRight-click for handbook options." : Hint;
                    hover.SetToolTip(button, entry == null ? null : entry.description + hint);
                }
                Refresh();
                button.TextChanged += (s, e) => Refresh();
                if (button is RegisteredButton command) command.IdentityChanged += Refresh;
                button.Disposed += (s, e) => hover.SetToolTip(button, null);
                button.KeyDown += (s, e) => {
                    if (e.KeyCode == Keys.F1 && OpenControl(button, e.Control))
                        e.SuppressKeyPress = true;
                };
            }
            if (control is DataGridView grid)
                grid.KeyDown += (s, e) => {
                    if (e.KeyCode == Keys.F1 && grid.CurrentCell is DataGridViewButtonCell cell
                        && Open(Find(null, cell.FormattedValue?.ToString()), e.Control)) e.SuppressKeyPress = true;
                };
            if (control is ToolStrip strip) BindStrip(strip);
            if (!(control is ButtonBase))
            {
                control.MouseMove += (s, e) => ShowDisabled(control, e.Location);
                control.MouseLeave += (s, e) => {
                    if (disabledTarget != null) { hover.Hide(control); disabledTarget = null; }
                };
            }
            control.ControlAdded += (s, e) => { if (!(e.Control is HandbookForm)) Bind(e.Control); };
            foreach (Control child in control.Controls) if (!(child is HandbookForm)) Bind(child);
        }

        private void ShowDisabled(Control parent, System.Drawing.Point point)
        {
            Control target = parent.GetChildAtPoint(point);
            while (target != null && !target.Enabled && !(target is ButtonBase))
                target = target.GetChildAtPoint(target.PointToClient(parent.PointToScreen(point)));
            if (!(target is ButtonBase) || target.Enabled) target = null;
            if (target == disabledTarget) return;
            if (disabledTarget != null) hover.Hide(parent);
            disabledTarget = target;
            if (target != null && ForControl(target) is Entry entry)
                hover.Show(entry.description, parent, point.X + 12, point.Y + 18, hover.AutoPopDelay);
        }

        private static readonly ConditionalWeakTable<ToolStrip, object> Strips = new ConditionalWeakTable<ToolStrip, object>();
        internal static void BindStrip(ToolStrip strip)
        {
            Entry HelpFor(ToolStripItem item) => item is RegisteredButton.MenuCommand command
                ? command.Help : item is RegisteredButton.StripCommand stripCommand
                    ? stripCommand.Help : Find(item.Name, item.Text);
            if (Strips.TryGetValue(strip, out _)) return;
            Strips.Add(strip, new object());
            void BindItem(ToolStripItem item)
            {
                var entry = HelpFor(item);
                if (entry != null) {
                    item.AutoToolTip = false;
                    item.ToolTipText = entry.description + Hint;
                }
                if (item is ToolStripDropDownItem menu && menu.HasDropDownItems) BindStrip(menu.DropDown);
            }
            strip.ShowItemToolTips = true;
            foreach (ToolStripItem item in strip.Items) BindItem(item);
            strip.ItemAdded += (s, e) => BindItem(e.Item);
            strip.KeyDown += (s, e) => {
                var item = strip.Items.Cast<ToolStripItem>().FirstOrDefault(i => i.Selected);
                if (e.KeyCode == Keys.F1 && item != null && Open(HelpFor(item), e.Control))
                    e.SuppressKeyPress = true;
            };
        }
    }
}
