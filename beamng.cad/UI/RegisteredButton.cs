using System;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        internal sealed partial class RegisteredButton : Button
        {
            internal ButtonHandbook.Entry Help { get; }

            private RegisteredButton(string id, Action execute)
            {
                if (execute == null) throw new ArgumentNullException(nameof(execute));
                Help = ButtonHandbook.ById(id);
                Text = Help.label;
                AutoSize = true;
                Click += (sender, args) => execute();
            }
        }
    }
}
