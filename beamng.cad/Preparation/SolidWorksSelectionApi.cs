using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Threading;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    public static class SolidWorksSelectionApi
    {
        // The returned directory contains the neutral geometry and the exact native selection it represents.
        public static string ExportStep(ISldWorks app, string projectPath, string document, string configuration,
            string componentId, string bodyId, string outputDirectory, CancellationToken cancellation)
        {
            if (Thread.CurrentThread.GetApartmentState() != ApartmentState.STA)
                throw new InvalidOperationException("wrong_thread: use the SolidWorks owning STA.");
            var model = app.ActiveDoc as ModelDoc2;
            var project = VehicleProject.Load(projectPath);
            if (model == null || !ComponentAssignments.SameDocument(model.GetPathName(), document) ||
                !ComponentAssignments.SameDocument(project.SourceDocument, document))
                throw new InvalidOperationException("wrong_document: activate the bound assembly.");
            var selection = new FrameSelection(app, model, true);
            selection.ValidateDocument();
            if (selection.Configuration != configuration)
                throw new InvalidOperationException("wrong_configuration: activate the requested configuration.");
            var component = project.Components.SingleOrDefault(c => c.Id == componentId);
            if (component == null)
                throw new InvalidOperationException($"missing_binding: resolve component {componentId} in {document} ({configuration}).");
            var assignment = new FrameAssignment { Id = component.Id, Configuration = configuration, Selections = component.Selections };
            var tagged = selection.SnapshotBodies(assignment).ToDictionary(p => selection.BodyId(p.Item1, p.Item2));
            if (!new HashSet<string>(component.BodyIds).SetEquals(tagged.Keys) ||
                (bodyId != null && !tagged.ContainsKey(bodyId)))
                throw new InvalidOperationException("stale_selection: resolve the tagged bodies again.");
            var output = Path.GetFullPath(outputDirectory);
            if (Directory.Exists(output) || File.Exists(output)) throw new IOException("Choose a fresh selection directory.");
            var temp = Path.Combine(Path.GetDirectoryName(output), ".cad-selection-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(temp);
            ModelDoc2 part = null;
            try
            {
                var ids = bodyId == null ? tagged.Keys.OrderBy(id => id).ToArray() : new[] { bodyId };
                var copies = new List<Body2>();
                var metadata = new List<object>();
                foreach (var id in ids)
                {
                    cancellation.ThrowIfCancellationRequested();
                    var pair = tagged[id];
                    var copy = (Body2)pair.Item2.Copy2(false);
                    if (copy == null || (pair.Item1.Transform2 != null && !copy.ApplyTransform(pair.Item1.Transform2)))
                        throw new InvalidOperationException("Could not copy the selected body into assembly coordinates.");
                    copies.Add(copy);
                    metadata.Add(new { id, body = pair.Item2.Name, component = pair.Item1.Name2 });
                }
                var template = app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart);
                part = (ModelDoc2)app.NewDocument(template, 0, 0, 0);
                if (part == null) throw new InvalidOperationException("Could not create a temporary part from the SolidWorks part template.");
                foreach (var copy in copies)
                {
                    cancellation.ThrowIfCancellationRequested();
                    if (((PartDoc)part).CreateFeatureFromBody3(copy, false, (int)swCreateFeatureBodyOpts_e.swCreateFeatureBodyCheck) == null)
                        throw new InvalidOperationException("SolidWorks rejected a selected body.");
                }
                int error = 0, warning = 0;
                var step = Path.Combine(temp, "selection.step");
                if (!part.Extension.SaveAs(step, 0, (int)swSaveAsOptions_e.swSaveAsOptions_Silent, null, ref error, ref warning) || error != 0)
                    throw new IOException("STEP export failed with SolidWorks error " + error);
                app.CloseDoc(part.GetTitle());
                part = null;
                int activation = 0;
                app.ActivateDoc3(model.GetTitle(), false, (int)swRebuildOnActivation_e.swDontRebuildActiveDoc, ref activation);
                if (activation != 0 || !ComponentAssignments.SameDocument((app.ActiveDoc as ModelDoc2)?.GetPathName(), document) ||
                    selection.Configuration != configuration)
                    throw new InvalidOperationException("The owning assembly context changed during STEP export.");
                cancellation.ThrowIfCancellationRequested();
                JsonFile.Write(Path.Combine(temp, "component.json"), component);
                string Hash(string name)
                {
                    using var algorithm = SHA256.Create();
                    using var file = File.OpenRead(Path.Combine(temp, name));
                    return BitConverter.ToString(algorithm.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
                }
                var lengthUnits = File.ReadLines(Path.Combine(temp, "selection.step"))
                    .Where(line => Regex.IsMatch(line, @"\bLENGTH_UNIT\s*\("))
                    .Select(line => line.Substring(line.IndexOf('=') + 1).Trim()).Distinct().ToArray();
                var receipt = new { version = 1, document, configuration, componentId, bodyId, bodies = metadata, lengthUnits,
                    frame = "assembly", file = "selection.step", sha256 = Hash("selection.step"),
                    componentMetadata = "component.json", componentSha256 = Hash("component.json"), warning };
                File.WriteAllText(Path.Combine(temp, "selection.json"), new JavaScriptSerializer().Serialize(receipt));
                Directory.Move(temp, output);
                return Path.Combine(output, "selection.json");
            }
            finally
            {
                if (part != null) app.CloseDoc(part.GetTitle());
                if (Directory.Exists(temp)) Directory.Delete(temp, true);
            }
        }
    }
}
