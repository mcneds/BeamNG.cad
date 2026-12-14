using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    internal static class CadMaterialInvalidation
    {
        // CAD writes cannot be rolled back by the project transaction. Report any
        // failure to invalidate saved geometry with the native readback intact.
        internal static void Save(CadMaterialAssignmentReceipt receipt)
        {
            var review = receipt.Review;
            var context = review.Context;
            if (context.Project == null || !receipt.MayHaveWritten) return;
            var path = context.Project.FilePath;
            InvalidDataException Stale() => new InvalidDataException("stale_project: reload before exporting the affected geometry.");
            try
            {
                VehicleProject.WithProjectLock(path, () => {
                    var files = new SavedFileBatch(Stale, "material_recovery_required");
                    string[] pending;
                    using (var input = File.OpenRead(path))
                    {
                        if (ModPackage.Hash(input) != review.ProjectSha256) throw Stale();
                        var project = VehicleProject.Load(path);
                        var component = review.Scope == "component" ? context.RequireComponent(review.GroupId) : null;
                        var direct = new HashSet<string>(receipt.AffectedBodyIds, StringComparer.Ordinal);
                        var affected = Invalidate(project, review.Document, component, receipt.Result.Warnings.Add,
                            direct, receipt.Result.AffectedKeys);
                        pending = affected.OrderBy(id => id, StringComparer.Ordinal).ToArray();
                        if (affected.Count == 0) return false;
                        project.PlanSave(files);
                    }
                    receipt.CleanupPending = files.Commit(() => {
                        var saved = VehicleProject.Load(path);
                        if (saved.Identity.Id != review.ProjectId || saved.Identity.Namespace != context.Project.Identity.Namespace)
                            throw Stale();
                        receipt.SavedProjectSha256 = saved.OpenedRevision;
                    });
                    receipt.InvalidatedGroups = Array.AsReadOnly(pending);
                    return true;
                });
            }
            catch (Exception error)
            {
                receipt.SavedProjectSha256 = null;
                var message = "material_cache_pending: CAD material may have changed. Reload the project and re-export affected geometry before building. " + error.Message;
                receipt.Result.Error = string.IsNullOrEmpty(receipt.Result.Error) ? message : receipt.Result.Error + " " + message;
                receipt.Result.Warnings.Add(message);
            }
        }

        private static HashSet<string> Invalidate(VehicleProject project, string document, ComponentDefinition saved,
            Action<string> report,
            HashSet<string> targetIds,HashSet<(string Document,string Configuration,string Body)> targets)
        {
            var affected=new HashSet<string>(StringComparer.Ordinal);
            var sourceDocuments=new Dictionary<string,string>(StringComparer.Ordinal);
            var incompleteTargets=targets.Where(key=>!FrameSelection.HasMaterialBodyKey(key)).ToArray();
            bool MatchesOccurrence(ComponentDefinition component)
            {
                if(component.BodyIds?.Any(targetIds.Contains)!=true)return false;
                try
                {
                    return string.IsNullOrWhiteSpace(component.CadSourceDocument) ||
                        ComponentAssignments.SameDocument(component.CadSourceDocument,document);
                }
                catch(ArgumentException) {return true;}
                catch(NotSupportedException) {return true;}
            }
            bool AffectedGeometry(GeometryPackage geometry)
            {
                if(geometry?.Meshes?.Count>0)
                    return geometry.Meshes.Any(mesh=>
                    {
                        if(mesh==null)return true;
                        var key=FrameSelection.MaterialBodyKey(mesh.SourceDocument,mesh.Configuration,mesh.Body);
                        if(targets.Contains(key))return true;
                        if(FrameSelection.HasMaterialBodyKey(key))return incompleteTargets.Any(target=>CompatibleMaterialBodyKeys(target,key));
                        return targets.Any(target=>CompatibleMaterialBodyKeys(target,key));
                    });
                return true;
            }
            foreach(var component in project.Components)
            {
                var direct=(saved!=null && saved.Id==component.Id) || MatchesOccurrence(component);
                GeometryPackage geometry=null;
                if(!string.IsNullOrWhiteSpace(component.GeometryDirectory) && (!direct || string.IsNullOrWhiteSpace(component.CadSourceDocument)))
                    geometry=ReadCachedMaterialGeometry(component.GeometryDirectory,component.Name, report);
                if(direct || (!string.IsNullOrWhiteSpace(component.GeometryDirectory) && AffectedGeometry(geometry)))
                {
                    affected.Add(component.Id);
                    // Older projects might record the assembly only in the cached export.
                    var source=geometry?.SourceDocument;
                    sourceDocuments[component.Id]=string.IsNullOrWhiteSpace(source)&&direct?document:source;
                }
            }
            foreach(var member in project.JointWorkspace.Members)
            {
                if(affected.Contains(member.ComponentId) || string.IsNullOrWhiteSpace(member.GeometryDirectory))continue;
                var geometry=ReadCachedMaterialGeometry(member.GeometryDirectory,member.Name, report);
                if(AffectedGeometry(geometry))
                {
                    affected.Add(member.ComponentId);
                    sourceDocuments[member.ComponentId]=geometry?.SourceDocument;
                }
            }
            if(affected.Count==0)return affected;
            foreach(var component in project.Components.Where(c=>affected.Contains(c.Id)))
            {
                if(string.IsNullOrWhiteSpace(component.CadSourceDocument))
                    component.CadSourceDocument=sourceDocuments[component.Id];
                component.GeometryDirectory=null;
                component.MassAcknowledgement="";
            }
            foreach(var member in project.JointWorkspace.Members.Where(m=>affected.Contains(m.ComponentId)))
                member.GeometryDirectory=null;
            return affected;
        }

        internal static GeometryPackage ReadCachedMaterialGeometry(string directory,string owner,Action<string> report)
        {
            try
            {
                var path=Path.Combine(directory,"geometry.json");
                return File.Exists(path)?JsonFile.Read<GeometryPackage>(path):null;
            }
            catch(Exception error) when(error is IOException||error is UnauthorizedAccessException||error is SerializationException||error is ArgumentException)
            {
                report("Could not inspect cached geometry for "+owner+": "+error.Message);
                return null;
            }
        }

        private static bool CompatibleMaterialBodyKeys(
            (string Document,string Configuration,string Body) left,(string Document,string Configuration,string Body) right)
        {
            bool Match(string a,string b)=>string.IsNullOrWhiteSpace(a)||string.IsNullOrWhiteSpace(b)||StringComparer.Ordinal.Equals(a,b);
            return Match(left.Document,right.Document) && Match(left.Configuration,right.Configuration) && Match(left.Body,right.Body);
        }
    }
}
