using System;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal sealed partial class AssociationAssembly
    {
        internal sealed class BodyVisibilityEdit
        {
            private readonly Action restore;
            internal ModelDoc2 Part { get; }

            internal BodyVisibilityEdit(ModelDoc2 part, Action restore)
            {
                Part = part;
                this.restore = restore;
            }

            internal void Restore() => restore();
        }

        internal BodyVisibilityEdit SetCompanionBodyVisibility(ModelDoc2 assembly, Component2 instance,
            IReadOnlyCollection<string> hideNames, IReadOnlyCollection<string> showNames)
        {
            if (!(assembly is AssemblyDoc) || !(instance.GetModelDoc2() is ModelDoc2 part) || !(part is PartDoc partDocument))
                throw new InvalidOperationException("Resolve the copied part before changing body visibility.");
            var show = new HashSet<string>(showNames, StringComparer.Ordinal);
            var hide = new HashSet<string>(hideNames, StringComparer.Ordinal);
            if (show.Overlaps(hide)) throw new InvalidOperationException("A body cannot be shown and hidden in the same edit.");

            Activate(assembly);
            var assemblyStates = DisplayStates(assembly.ConfigurationManager.ActiveConfiguration);
            if (assemblyStates.Length == 0) throw new InvalidOperationException("The working assembly has no active display state.");
            var configName = instance.ReferencedConfiguration;
            var initial = assemblyStates.ToDictionary(name => name, name => ReferencedState(instance, name, assemblyStates.Length));
            var derived = new Dictionary<string, string>(StringComparer.Ordinal);
            var baselineVisibility = new Dictionary<string, HashSet<string>>(StringComparer.Ordinal);
            var created = new List<string>();
            var reassigned = false;
            var restored = false;

            void Restore()
            {
                if (restored) return;
                if (reassigned)
                {
                    Activate(assembly);
                    foreach (var state in initial) SetReferencedState(instance, state.Key, state.Value, assemblyStates.Length);
                }
                if (created.Count > 0)
                    InPartVisibilityConfiguration(assembly, part, configName, configuration =>
                    {
                        foreach (var state in baselineVisibility)
                        {
                            ApplyPartDisplayState(configuration, state.Key);
                            SetVisibleBodies(partDocument, state.Value);
                        }
                        foreach (var state in created.Where(name => DisplayStates(configuration).Contains(name)))
                            if (!configuration.DeleteDisplayState(state))
                                throw new InvalidOperationException("Could not remove the temporary body visibility state " + state + ".");
                    });
                Activate(assembly);
                assembly.GraphicsRedraw2();
                restored = true;
            }

            var edit = new BodyVisibilityEdit(part, Restore);
            if (hide.Count + show.Count == 0) return edit;
            try
            {
                InPartVisibilityConfiguration(assembly, part, configName, configuration =>
                {
                    foreach (var original in initial.Values.Distinct())
                    {
                        ApplyPartDisplayState(configuration, original);
                        var originalBodies = PartBodies(partDocument, false).ToDictionary(body => body.Name, StringComparer.Ordinal);
                        if (hide.Concat(show).Any(name => !originalBodies.ContainsKey(name)))
                            throw new InvalidOperationException("A copied body is missing from the part's referenced configuration.");
                        var originalVisible = VisiblePartBodies(partDocument);
                        baselineVisibility.Add(original, originalVisible);
                        var expected = new HashSet<string>(originalVisible, StringComparer.Ordinal);
                        expected.ExceptWith(hide);
                        expected.UnionWith(show);
                        var next = "BeamNG body visibility " + Guid.NewGuid().ToString("N").Substring(0, 12);
                        created.Add(next);
                        if (!configuration.CreateDisplayState(next))
                            throw new InvalidOperationException("SolidWorks could not create a display state for the working copy.");
                        ApplyPartDisplayState(configuration, next);
                        CopyDisplayStateFinishes(part, original, next);
                        SetVisibleBodies(partDocument, expected);
                        derived.Add(original, next);
                    }
                    foreach (var state in baselineVisibility)
                    {
                        ApplyPartDisplayState(configuration, state.Key);
                        if (!state.Value.SetEquals(VisiblePartBodies(partDocument)))
                            throw new InvalidOperationException("The copied body visibility would affect an existing display state.");
                    }
                });
                reassigned = true;
                foreach (var state in initial) SetReferencedState(instance, state.Key, derived[state.Value], assemblyStates.Length);
                assembly.GraphicsRedraw2();
                return edit;
            }
            catch (Exception failure)
            {
                try { edit.Restore(); }
                catch (Exception rollback) { throw new AggregateException("Could not restore the original display states.", failure, rollback); }
                throw;
            }
        }

        private void InPartVisibilityConfiguration(ModelDoc2 assembly, ModelDoc2 part, string configName, Action<Configuration> action)
        {
            Activate(part);
            var previousConfig = part.ConfigurationManager.ActiveConfiguration.Name;
            Configuration target = null;
            string previousState = null;
            try
            {
                if (previousConfig != configName && !part.ShowConfiguration2(configName))
                    throw new InvalidOperationException("Could not activate the copied part's referenced configuration.");
                target = part.ConfigurationManager.ActiveConfiguration;
                previousState = DisplayStates(target).FirstOrDefault();
                if (previousState == null) throw new InvalidOperationException("The copied part has no active display state.");
                action(target);
            }
            finally
            {
                try
                {
                    if (previousState != null && DisplayStates(target).Contains(previousState))
                        ApplyPartDisplayState(target, previousState);
                    if (previousConfig != configName && !part.ShowConfiguration2(previousConfig))
                        throw new InvalidOperationException("Could not restore the copied part's active configuration.");
                }
                finally { Activate(assembly); }
            }
        }

        private static void ApplyPartDisplayState(Configuration configuration, string state)
        {
            if (DisplayStates(configuration).FirstOrDefault() != state && !configuration.ApplyDisplayState(state))
                throw new InvalidOperationException("Could not activate the copied part's display state " + state + ".");
        }

        private static string[] DisplayStates(Configuration configuration) =>
            (configuration?.GetDisplayStates() as Array)?.Cast<string>().ToArray() ?? Array.Empty<string>();

        private static string ReferencedState(Component2 instance, string assemblyState, int stateCount)
        {
            var values = instance.GetReferencedDisplayStates((int)swDisplayStateOpts_e.swSpecifyDisplayState, new[] { assemblyState }) as Array;
            var state = values?.Length == 1 ? values.GetValue(0) as string : null;
            if (string.IsNullOrEmpty(state) && stateCount == 1) state = instance.ReferencedDisplayState2;
            if (string.IsNullOrEmpty(state))
                throw new InvalidOperationException("The copied part's display state could not be resolved for " + assemblyState + ".");
            return state;
        }

        private static void SetReferencedState(Component2 instance, string assemblyState, string partState, int stateCount)
        {
            if (!instance.SetReferencedDisplayStates(partState, (int)swDisplayStateOpts_e.swSpecifyDisplayState, new[] { assemblyState }) && stateCount == 1)
                instance.ReferencedDisplayState2 = partState;
            if (ReferencedState(instance, assemblyState, stateCount) != partState)
                throw new InvalidOperationException("Could not set the working copy's part display state for " + assemblyState + ".");
        }

        private static IEnumerable<Body2> PartBodies(PartDoc part, bool visible) =>
            new[] { swBodyType_e.swSolidBody, swBodyType_e.swSheetBody }.SelectMany(type =>
                (part.GetBodies2((int)type, visible) as Array)?.Cast<Body2>() ?? Enumerable.Empty<Body2>());

        private static HashSet<string> VisiblePartBodies(PartDoc part) =>
            new HashSet<string>(PartBodies(part, true).Select(body => body.Name), StringComparer.Ordinal);

        private static void SetVisibleBodies(PartDoc part, HashSet<string> expected)
        {
            var visible = VisiblePartBodies(part);
            if (expected.SetEquals(visible)) return;
            foreach (var body in PartBodies(part, false))
                if (visible.Contains(body.Name) != expected.Contains(body.Name)) body.HideBody(!expected.Contains(body.Name));
            if (!expected.SetEquals(VisiblePartBodies(part)))
                throw new InvalidOperationException("SolidWorks could not verify the requested copied body visibility.");
        }

        private static void CopyDisplayStateFinishes(ModelDoc2 part, string original, string next)
        {
            var originalFinishes = DisplayStateFinishes(part, original);
            if (originalFinishes.Length == 0) return;
            var currentIds = new HashSet<(int, int)>(DisplayStateFinishes(part, next).Select(FinishIdentity));
            foreach (var material in originalFinishes)
            {
                if (currentIds.Contains(FinishIdentity(material))) continue;
                int id1 = 0, id2 = 0;
                if (!part.Extension.AddDisplayStateSpecificRenderMaterial(material, (int)swDisplayStateOpts_e.swSpecifyDisplayState,
                    new[] { next }, out id1, out id2))
                    throw new InvalidOperationException("Could not preserve the copied part's appearance in the working display state.");
            }
        }

        private static RenderMaterial[] DisplayStateFinishes(ModelDoc2 part, string state) =>
            (part.Extension.GetRenderMaterials2((int)swDisplayStateOpts_e.swSpecifyDisplayState, new[] { state }) as Array)?
                .Cast<RenderMaterial>().ToArray() ?? Array.Empty<RenderMaterial>();

        private static (int, int) FinishIdentity(RenderMaterial material)
        {
            material.GetMaterialIds(out var first, out var second);
            return (first, second);
        }

        internal sealed class NativeReferenceSnapshot
        {
            internal string Configuration;
            internal readonly Dictionary<string, (int Total, int Dangling, int Broken)> Sketches =
                new Dictionary<string, (int, int, int)>(StringComparer.Ordinal);
            internal readonly Dictionary<string, (int Total, int Missing)> Mates =
                new Dictionary<string, (int, int)>(StringComparer.Ordinal);
            internal readonly Dictionary<string, (int Code, bool Warning)> FeatureErrors =
                new Dictionary<string, (int, bool)>(StringComparer.Ordinal);
        }

        internal static NativeReferenceSnapshot CaptureNativeReferenceHealth(ModelDoc2 assembly)
        {
            if (!(assembly is AssemblyDoc)) throw new InvalidOperationException("Open the working assembly to verify native references.");
            var snapshot = new NativeReferenceSnapshot { Configuration = assembly.ConfigurationManager.ActiveConfiguration.Name };
            for (var feature = assembly.FirstFeature() as Feature; feature != null; feature = feature.GetNextFeature() as Feature)
            {
                var type = feature.GetTypeName2();
                CaptureFeatureError(feature, type + " / " + feature.Name, snapshot);
                if ((type == "3DProfileFeature" || type == "ProfileFeature") && !feature.IsSuppressed())
                {
                    var relations = (feature.GetSpecificFeature2() as Sketch)?.RelationManager;
                    if (relations == null) throw new InvalidOperationException("Could not inspect native sketch " + feature.Name + ".");
                    snapshot.Sketches[feature.Name] = (relations.GetRelationsCount((int)swSketchRelationFilterType_e.swAll),
                        relations.GetRelationsCount((int)swSketchRelationFilterType_e.swDangling),
                        relations.GetRelationsCount((int)swSketchRelationFilterType_e.swBroken));
                }
                else if (type == "MateGroup") CaptureMateHealth(feature, snapshot);
            }
            return snapshot;
        }

        private static void CaptureMateHealth(Feature parent, NativeReferenceSnapshot snapshot)
        {
            for (var feature = parent.GetFirstSubFeature() as Feature; feature != null; feature = feature.GetNextSubFeature() as Feature)
            {
                if (!feature.IsSuppressed() && feature.GetSpecificFeature2() is Mate2 mate)
                {
                    CaptureFeatureError(feature, "Mate / " + feature.Name, snapshot);
                    var total = mate.GetMateEntityCount();
                    int missing = 0;
                    for (var index = 0; index < total; index++)
                        if (mate.MateEntity(index)?.Reference == null) missing++;
                    snapshot.Mates[feature.Name] = (total, missing);
                }
                CaptureMateHealth(feature, snapshot);
            }
        }

        private static void CaptureFeatureError(Feature feature, string name, NativeReferenceSnapshot snapshot)
        {
            if (feature.IsSuppressed()) return;
            var code = feature.GetErrorCode2(out var warning);
            if (code != 0) snapshot.FeatureErrors[name] = (code, warning);
        }

        internal static void VerifyNativeReferenceHealth(ModelDoc2 assembly, NativeReferenceSnapshot baseline)
        {
            var current = CaptureNativeReferenceHealth(assembly);
            if (current.Configuration != baseline.Configuration)
                throw new InvalidOperationException("The working assembly configuration changed while checking native references.");
            var degraded = new List<string>();
            foreach (var sketch in baseline.Sketches)
                if (!current.Sketches.TryGetValue(sketch.Key, out var actual) || actual.Total < sketch.Value.Total ||
                    actual.Dangling > sketch.Value.Dangling || actual.Broken > sketch.Value.Broken) degraded.Add("sketch " + sketch.Key);
            foreach (var mate in baseline.Mates)
                if (!current.Mates.TryGetValue(mate.Key, out var actual) || actual.Total < mate.Value.Total || actual.Missing > mate.Value.Missing)
                    degraded.Add("mate " + mate.Key);
            foreach (var feature in current.FeatureErrors)
                if (!baseline.FeatureErrors.TryGetValue(feature.Key, out var error) || feature.Value != error)
                    degraded.Add(feature.Key);
            if (degraded.Count > 0)
                throw new InvalidOperationException("The change would damage native references in " + string.Join(", ", degraded.Distinct()) + ".");
        }
    }
}
