using System;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

// Keep callback observation and async message pumping inside a managed
// WinForms context, independently of the PowerShell caller's runspace.
public sealed class DeliveryInspectionUi : IDisposable
{
    private static readonly object logLock = new object();
    private static string tracePath;
    private static Exception uiFailure;
    private readonly Control inputs;
    private readonly Button apply, install;
    public int DisabledEntries { get; private set; }
    public bool ButtonsDisabled { get; private set; }

    public static void Initialize(string path)
    {
        tracePath = path;
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Control.CheckForIllegalCrossThreadCalls = true;
        Application.ThreadException += (sender, args) => RecordFailure(args.Exception);
        AppDomain.CurrentDomain.UnhandledException += (sender, args) =>
            RecordFailure(args.ExceptionObject as Exception ?? new Exception(args.ExceptionObject.ToString()));
        Trace("Managed UI diagnostics initialized");
    }

    public static void Trace(string message)
    {
        var context = SynchronizationContext.Current;
        var line = DateTime.UtcNow.ToString("o") + " thread=" + Thread.CurrentThread.ManagedThreadId +
            " context=" + (context == null ? "none" : context.GetType().Name) + " " + message;
        lock (logLock) File.AppendAllText(tracePath, line + Environment.NewLine);
        Console.WriteLine(line);
    }

    private static void RecordFailure(Exception error)
    {
        uiFailure = error;
        Trace("UI EXCEPTION: " + error);
        Console.Error.WriteLine(error);
    }

    public static void RequireHealthy()
    {
        if (uiFailure != null) throw new InvalidOperationException("The delivery UI raised an unhandled exception.", uiFailure);
    }

    public static void Dump(Control form)
    {
        foreach (var name in new[] {"ModStatus", "ModReceipt", "ModLog"})
        {
            var found = form.Controls.Find(name, true);
            if (found.Length == 1) Trace(name + ": " + found[0].Text);
        }
    }

    public DeliveryInspectionUi(Control parent, Button applyAction, Button installAction)
    {
        inputs = parent; apply = applyAction; install = installAction;
        ButtonsDisabled = true;
        inputs.EnabledChanged += ObserveDisabled;
    }

    private void ObserveDisabled(object sender, EventArgs args)
    {
        if (!inputs.Enabled)
        {
            DisabledEntries++;
            ButtonsDisabled = ButtonsDisabled && !apply.Enabled && !install.Enabled;
            Trace("Entered disabled parent state " + DisabledEntries + "; buttons disabled=" + ButtonsDisabled);
        }
    }

    public void Click(Control form, Button button, PropertyInfo busy, string caption)
    {
        if (button == null || !button.Enabled || !button.Visible)
            throw new InvalidOperationException("Missing enabled action: " + caption);
        var entries = DisabledEntries;
        var previous = SynchronizationContext.Current;
        Trace("Preparing " + caption);
        try
        {
            // Match the native host's message-loop context for the entire click
            // and its awaited worker. PowerShell itself need not retain one.
            SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
            Trace("Clicking " + caption);
            button.PerformClick();
            var deadline = DateTime.UtcNow.AddSeconds(30);
            while ((bool)busy.GetValue(form, null))
            {
                Application.DoEvents();
                RequireHealthy();
                if (DateTime.UtcNow > deadline) throw new TimeoutException("Timed out waiting for " + caption);
                Thread.Sleep(10);
            }
            Application.DoEvents();
            RequireHealthy();
            Dump(form);
            if (DisabledEntries != entries + 1 || !ButtonsDisabled || !inputs.Enabled)
                throw new InvalidOperationException(caption + " did not enter and leave the disabled parent state.");
            Trace("Completed " + caption);
        }
        catch
        {
            Dump(form);
            throw;
        }
        finally { SynchronizationContext.SetSynchronizationContext(previous); }
    }

    public void Dispose() { inputs.EnabledChanged -= ObserveDisabled; }
}
