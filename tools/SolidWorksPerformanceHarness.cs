using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;
using BeamNG.Cad.UI;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
using Timer = System.Windows.Forms.Timer;

namespace BeamNG.Cad
{
    // Compiled only into the isolated performance add-in. The config belongs to
    // the process launched for the benchmark, never to the shared SW settings.
    internal static class PerformanceHarness
    {
        public static void Schedule(ISldWorks app)
        {
            var config = System.Environment.GetEnvironmentVariable("BEAMNG_CAD_PERF_CONFIG");
            if (string.IsNullOrEmpty(config)) return;
            var destination = Path.GetDirectoryName(config);
            File.WriteAllText(Path.Combine(destination, "addin-connected.txt"), typeof(PerformanceHarness).Assembly.Location);
            var timer = new Timer { Interval = 1500 };
            timer.Tick += async (sender, args) =>
            {
                timer.Dispose();
                var previous = SynchronizationContext.Current;
                SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                try { await Run(app, config); }
                catch (Exception error) { File.WriteAllText(Path.Combine(destination, "startup-error.txt"), error.ToString()); }
                finally { SynchronizationContext.SetSynchronizationContext(previous); }
            };
            timer.Start();
        }

        public static async Task Run(ISldWorks app, string config)
        {
            var location = Path.GetDirectoryName(Path.GetFullPath(config));
            var serializer = new JavaScriptSerializer();
            var options = serializer.Deserialize<Options>(File.ReadAllText(config));
            using var process = Process.GetCurrentProcess();
            var result = new Result { Pid = process.Id, InProcess = process.ProcessName.Equals("SLDWORKS", StringComparison.OrdinalIgnoreCase) };
            Write(serializer, location, "started.json", result);
            var stopwatch = Stopwatch.StartNew();
            var previousCommandState = app.CommandInProgress;
            try
            {
                app.CommandInProgress = options.CommandInProgress;
                var project = VehicleProject.Load(options.Project);
                int errors = 0, warnings = 0;
                var model = app.GetOpenDocumentByName(project.SourceDocument) as ModelDoc2 ??
                    app.OpenDoc6(project.SourceDocument, (int)swDocumentTypes_e.swDocASSEMBLY,
                        (int)(swOpenDocOptions_e.swOpenDocOptions_Silent | swOpenDocOptions_e.swOpenDocOptions_ReadOnly),
                        options.Configuration, ref errors, ref warnings) as ModelDoc2;
                if (model == null || !ComponentAssignments.SameDocument(model.GetPathName(), project.SourceDocument))
                    throw new InvalidOperationException("Could not open the benchmark companion read-only. SolidWorks error " + errors);
                if (new FrameSelection(app, model, true).Configuration != options.Configuration)
                    throw new InvalidOperationException("The benchmark configuration was not activated.");
                Write(serializer, location, "ready.json", new { open_seconds = stopwatch.Elapsed.TotalSeconds, warnings });
                if (System.Environment.GetEnvironmentVariable("BEAMNG_CAD_PERF_HOLD") == "1")
                {
                    var deadline = DateTime.UtcNow.AddMinutes(3);
                    while (!File.Exists(Path.Combine(location, "start-export")))
                    {
                        if (DateTime.UtcNow >= deadline) throw new TimeoutException("No profiling start signal arrived.");
                        await Task.Delay(200);
                    }
                }
                var trials = options.Repetitions + (options.Slices == null ? 0 : options.ControlRepetitions);
                for (var trial = 1; trial <= trials; trial++)
                {
                    BuildTiming.ControlWithoutTiming = trial > options.Repetitions;
                    result.TimingEnabled = BuildTiming.Enabled;
                    result.Trial = trial;
                    var trialPath = Path.Combine(location, $"trial-{trial}");
                    Directory.CreateDirectory(trialPath);
                    stopwatch.Restart();
                    if (options.Slices != null)
                        await ExportSlices(app, model, project, trialPath, options.Slices);
                    else
                        result.Receipt = await Build(app, model, options, trialPath);
                    result.Seconds = stopwatch.Elapsed.TotalSeconds;
                    Write(serializer, trialPath, "completed.json", result);
                }
            }
            catch (Exception error) { result.Error = error.ToString(); }
            finally
            {
                BuildTiming.ControlWithoutTiming = false;
                try { app.CommandInProgress = previousCommandState; }
                catch (System.Runtime.InteropServices.COMException) { }
                BuildTiming.Flush();
                Write(serializer, location, "finished.json", result);
            }
        }

        private static async Task ExportSlices(ISldWorks app, ModelDoc2 model, VehicleProject project, string output, Slice[] slices)
        {
            var selection = new FrameSelection(app, model, true);
            foreach (var slice in slices)
            {
                var owner = project.Components.Single(component => component.Name == slice.Name);
                using var group = BuildTiming.Group(owner.Name);
                var previous = JsonFile.Read<GeometryPackage>(Path.Combine(owner.GeometryDirectory, "geometry.json"));
                var bodies = slice.BodyIds.Select(id => previous.Meshes.Single(mesh => mesh.Id == id)).ToArray();
                var assignment = new FrameAssignment
                {
                    Id = owner.Id, Configuration = owner.Configuration,
                    Selections = bodies.Select(body => new SelectionReference
                    {
                        Kind = "body", Name = body.Body, Reference = body.BodyReference, ComponentReference = body.ComponentReference
                    }).ToList()
                };
                var folder = Path.Combine(output, owner.Id);
                var captured = await selection.ExportComponentPhysicalAsync(assignment, owner, folder, CancellationToken.None, _ => { });
                if (!captured.Meshes.Select(mesh => mesh.Id).OrderBy(id => id).SequenceEqual(slice.BodyIds.OrderBy(id => id)))
                    throw new InvalidOperationException("Unexpected body identities in " + owner.Name);
            }
        }

        private static async Task<string> Build(ISldWorks app, ModelDoc2 model, Options options, string output)
        {
            var path = Path.Combine(output, Path.GetFileName(options.Project));
            File.Copy(options.Project, path);
            var project = VehicleProject.Load(path);
            if (project.VehicleCalibration is { } profile && !Path.IsPathRooted(profile.File))
            {
                var source = Path.Combine(Path.GetDirectoryName(options.Project), profile.File);
                var destination = Path.Combine(output, profile.File);
                Directory.CreateDirectory(Path.GetDirectoryName(destination));
                File.Copy(source, destination);
            }
            var settingsPath = Path.Combine(output, "settings.xml");
            File.Copy(options.Settings, settingsPath);
            var settings = new ExporterSettings(settingsPath) { FrameOutput = output };
            settings.SelectProject(project);
            settings.Save();
            using var form = new ComponentWorkflow(app, model, settings, useProjectMaterials: true);
            using var cancel = new CancellationTokenSource();
            const BindingFlags flags = BindingFlags.Instance | BindingFlags.NonPublic;
            var cancelField = typeof(ComponentWorkflow).GetField("cancel", flags);
            cancelField.SetValue(form, cancel);
            try { await (Task)typeof(ComponentWorkflow).GetMethod("Build", flags).Invoke(form, null); }
            finally
            {
                File.WriteAllText(Path.Combine(output, "workflow.log"),
                    ((TextBoxBase)typeof(ComponentWorkflow).GetField("log", flags).GetValue(form)).Text);
                cancelField.SetValue(form, null);
            }
            return VehicleProject.Load(path).PhysicsBuildReceipt;
        }

        private static void Write(JavaScriptSerializer serializer, string location, string name, object value)
            => File.WriteAllText(Path.Combine(location, name), serializer.Serialize(value));

        private sealed class Result
        {
            public int Pid { get; set; }
            public bool InProcess { get; set; }
            public bool TimingEnabled { get; set; }
            public int Trial { get; set; }
            public double Seconds { get; set; }
            public string Receipt { get; set; }
            public string Error { get; set; }
        }

        private sealed class Options
        {
            public string Project { get; set; }
            public string Settings { get; set; }
            public string Configuration { get; set; }
            public bool CommandInProgress { get; set; }
            public int Repetitions { get; set; }
            public int ControlRepetitions { get; set; }
            public Slice[] Slices { get; set; }
        }

        private sealed class Slice
        {
            public string Name { get; set; }
            public string[] BodyIds { get; set; }
        }
    }
}
