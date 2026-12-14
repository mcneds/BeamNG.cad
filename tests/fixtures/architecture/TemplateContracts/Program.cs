using System;
using System.IO;
using System.Linq;
using System.Reflection;
using BeamNG.Cad.Preparation;

internal static class Program
{
    private static void Check(bool condition,string message)
    {
        if(!condition)throw new Exception(message);
    }

    private static VehicleProject Draft()=>new VehicleProject {
        Components={new ComponentDefinition {Id="original",Name="Original group",MvpRole="accessory",Template="auto"}}
    };

    private static void Refuses(string name,Action<MvpCatalog,VehicleProject> edit)
    {
        var catalog=MvpCatalog.Load();
        var project=Draft();
        edit(catalog,project);
        var list=project.Components;
        var component=list[0];
        var path=Path.GetTempFileName();
        var saved=new byte[] {11,38,72,93};
        File.WriteAllBytes(path,saved);
        try
        {
            try { catalog.AddMissingGroups(project); throw new Exception("Accepted "+name); }
            catch(InvalidDataException error) { Check(error.Message.StartsWith("Unknown"),name+": actionable refusal"); }
            Check(ReferenceEquals(project.Components,list)&&list.Count==1&&ReferenceEquals(list[0],component),name+": mutated components");
            Check(component.Name=="Original group"&&component.MvpRole=="accessory",name+": mutated original owner");
            Check(File.ReadAllBytes(path).SequenceEqual(saved),name+": changed existing saved output");
        }
        finally { File.Delete(path); }
    }

    private static void Main()
    {
        var catalog=MvpCatalog.Load();
        var project=Draft();
        Check(catalog.SuspensionSets.Select(set=>set.Id).SequenceEqual(new[]{"front_suspension","rear_suspension"}),
            "Native template selectors must expose only suspension layouts");
        var group=catalog.TemplateSets[0];
        var selected=catalog.Selected(project,group);
        Check(ReferenceEquals(selected,group.Options.Single(o=>o.Id==group.Default)),"ComboBox option identity changed");
        catalog.AddMissingGroups(project);
        Check(project.Components.Any(c=>c.MvpRole=="frame"&&c.Template=="calibrated_frame"),"Missing required frame");
        Check(project.Components.Any(c=>c.MvpRole=="rl_trailing_arm"),"Historical default rear template changed");
        Check(!project.Components.Any(c=>c.MvpRole=="rl_upper_wishbone"),"Invented alternate suspension groups");
        var count=project.Components.Count;
        catalog.AddMissingGroups(project);
        Check(project.Components.Count==count,"Repeated planning duplicated required groups");

        var legacyBrakes=new[]{"fl_brake","fr_brake","rl_brake","rr_brake"};
        var brake=catalog.AssignableRoles(project).Single(role=>role.Id=="brake");
        Check(brake.Label=="Brake hardware"&&brake.Repeatable&&!brake.Required,"Generic brake must be optional and repeatable");
        Check(!catalog.ActiveRoles(project).Any(role=>legacyBrakes.Contains(role.Id)),"Empty corner brake entries remain in the checklist");
        foreach(var legacy in legacyBrakes)
        {
            var old=new ComponentDefinition {Id="saved_"+legacy,Name="Saved "+legacy,MvpRole=legacy,Template="bulk"};
            project.Components.Add(old);
            var before=project.Components.ToArray();
            Check(catalog.ActiveRoles(project).Any(role=>role.Id==legacy),"Lost saved corner brake admission");
            Check(!catalog.AssignableRoles(project).Any(role=>legacyBrakes.Contains(role.Id)),"New group still offers a corner brake");
            catalog.AddMissingGroups(project);
            Check(project.Components.SequenceEqual(before)&&old.MvpRole==legacy,"Required-group planning changed a saved brake owner");
        }

        Refuses("unknown category",(c,p)=>p.MvpTemplates.Add(new MvpTemplateChoice {Category="unknown",Template="unused"}));
        Refuses("duplicate category",(c,p)=>{
            var s=c.TemplateSets[0];
            p.MvpTemplates.Add(new MvpTemplateChoice {Category=s.Id,Template=s.Default});
            p.MvpTemplates.Add(new MvpTemplateChoice {Category=s.Id,Template=s.Default});
        });
        Refuses("null choice",(c,p)=>p.MvpTemplates.Add(null));
        Refuses("unknown option",(c,p)=>p.MvpTemplates.Add(new MvpTemplateChoice {Category=c.TemplateSets[0].Id,Template="unknown"}));
        Refuses("null option",(c,p)=>p.MvpTemplates.Add(new MvpTemplateChoice {Category=c.TemplateSets[0].Id,Template=null}));
        Refuses("undefined selected role",(c,p)=>{
            var s=c.TemplateSets.Last();
            s.Options.Single(o=>o.Id==s.Default).Roles.Add("unregistered_engineering_role");
        });
        Refuses("undefined base role",(c,p)=>c.BaseRoles.Add("unregistered_engineering_role"));
        Refuses("unresolved joint owner",(c,p)=>{
            var request=c.TemplateSets.SelectMany(s=>s.Options.Single(o=>o.Id==s.Default).JointRequests??new System.Collections.Generic.List<JointRequest>()).First();
            request.Role="unregistered_engineering_role";
        });

        // The plan is private, has no writable public surface, and carries no
        // aliases back to mutable catalog records.
        var type=typeof(MvpCatalog).GetNestedType("ValidatedGroups",BindingFlags.NonPublic);
        Check(type!=null&&type.IsSealed,"Missing sealed validated plan");
        Check(type.GetConstructors(BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic).All(c=>c.IsPrivate),"Open plan constructor");
        Check(type.GetFields(BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic).All(f=>f.IsPrivate&&f.IsInitOnly),"Writable plan state");
        var draft=Draft();
        var plan=type.GetMethod("Create",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[] {catalog,draft});
        var frame=catalog.Roles.Single(r=>r.Id=="frame");
        frame.Id="edited_after_validation";
        frame.Label="Edited after validation";
        type.GetMethod("Apply",BindingFlags.Instance|BindingFlags.NonPublic).Invoke(plan,new object[] {draft});
        Check(draft.Components.Any(c=>c.MvpRole=="frame")&&!draft.Components.Any(c=>c.MvpRole==frame.Id),"Plan retained a mutable catalog alias");
        Console.WriteLine("Template contracts passed: valid default, identity, retry, eight refusals, preserved state, detached plan.");
    }
}
