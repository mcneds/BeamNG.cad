// Compiled with Test-CompanionState.ps1. Only the picker and confirmation are simulated.
public static partial class CompanionStateTest
{
    static CompanionAttachmentReceipt Attach(string path, string receipt)
    {
        return CompanionAttachment.Review(path, Hash(path), receipt).Commit();
    }

    static object LinkBatch()
    {
        var owner=typeof(CompanionAttachment);
        var type=owner.Assembly.GetType("BeamNG.Cad.Preparation.SavedFileBatch",true);
        var changed=Delegate.CreateDelegate(typeof(Func<InvalidDataException>),
            owner.GetMethod("Changed",BindingFlags.NonPublic|BindingFlags.Static));
        return Activator.CreateInstance(type,BindingFlags.NonPublic|BindingFlags.Instance,null,
            new object[]{changed,"link_recovery_required"},null);
    }

    static void LateWriteFailure(string folder, CompanionAttachment review)
    {
        // Acquire a real Windows lock after staging. Force File.Replace to refuse the last destination.
        var batch=LinkBatch();var type=batch.GetType();
        var instance=BindingFlags.NonPublic|BindingFlags.Instance;
        var plan=type.GetMethod("Plan",instance);
        var changes=(IList)Member(batch,"writes");
        var previous=File.Exists(review.SourceLink+".bak")?File.ReadAllBytes(review.SourceLink+".bak"):null;
        File.WriteAllText(review.SourceLink+".bak","retained backup");
        var snapshot=Snapshot(folder);
        var bytes=File.ReadAllBytes(review.SourceLink).Concat(new byte[]{32}).ToArray();
        var failed=false;
        try
        {
            plan.Invoke(batch,new object[]{review.WorkingLink,null,bytes,true});
            plan.Invoke(batch,new object[]{review.SourceLink,review.PreviousSourceSha256,bytes,true});
            foreach (var change in changes) change.GetType().GetMethod("Stage",instance).Invoke(change,null);
            using (var held=File.OpenRead(review.SourceLink))
            {
                try { type.GetMethod("Publish",instance).Invoke(batch,new object[]{new Action(()=>{})}); }
                catch (TargetInvocationException e) { failed=e.InnerException is IOException; }
            }
        }
        finally
        {
            foreach (var change in changes) change.GetType().GetMethod("Cleanup",instance).Invoke(change,null);
        }
        Check(failed&&changes.Count==3,"late source replacement refuses after publishing the working link and backup");
        Preserved(folder,snapshot);
        if(previous==null)File.Delete(review.SourceLink+".bak");else File.WriteAllBytes(review.SourceLink+".bak",previous);
    }

    static void CompetingWriters(string folder, CompanionAttachment review)
    {
        var instance=BindingFlags.NonPublic|BindingFlags.Instance;
        var statics=BindingFlags.NonPublic|BindingFlags.Static;
        var batch=LinkBatch();var owner=batch.GetType();
        var change=owner.GetNestedType("Change",BindingFlags.NonPublic);
        var changes=(IList)Member(batch,"writes");
        var saved=System.Text.Encoding.UTF8.GetBytes("our selection");
        var path=Path.Combine(folder,"late-write.json");
        var second=Path.Combine(folder,"other-write.json");
        Func<string,object> stage=dest=>{
            File.WriteAllText(dest,"reviewed");
            var item=Activator.CreateInstance(change,instance,null,new object[]{dest,Hash(dest),saved,Member(batch,"changed")},null);
            change.GetMethod("Stage",instance).Invoke(item,null);
            return item;
        };
        Action<object,string> run=(item,method)=>change.GetMethod(method,instance).Invoke(item,null);

        var replaced=stage(path);
        File.WriteAllText(path,"between comparison and replacement");
        bool refused=false;
        try { run(replaced,"Replace"); }
        catch (TargetInvocationException error) { refused=error.InnerException.Message.Contains("stale_link"); }
        run(replaced,"Restore");
        run(replaced,"Cleanup");
        Check(refused&&File.ReadAllText(path)=="between comparison and replacement","restore the actual displaced selection");

        var published=stage(path);
        run(published,"Publish");
        File.WriteAllText(path,"newer writer");
        changes.Add(published);
        refused=false;
        try { owner.GetMethod("Publish",instance).Invoke(batch,new object[]{new Action(()=>{throw new IOException("stale");})}); }
        catch (TargetInvocationException error) { refused=error.InnerException.Message.Contains("link_recovery_required"); }
        run(published,"Cleanup");
        var original=(string)Member(published,"original");
        Check(refused&&File.ReadAllText(path)=="newer writer"&&File.ReadAllText(original)=="reviewed",
            "rollback preserves another writer's selection and the displaced original for recovery");
        File.Delete(original);

        var one=stage(path);var two=stage(second);
        run(one,"Publish");run(two,"Publish");
        changes.Clear();changes.Add(one);changes.Add(two);
        var heldPath=(string)Member(one,"original");
        using (var held=File.OpenRead(heldPath))
        {
            var pending=(string[])owner.GetMethod("Cleanup",statics).Invoke(null,new object[]{changes});
            Check(pending.SequenceEqual(new[]{heldPath})&&!File.Exists((string)Member(two,"original"))&&
                File.ReadAllBytes(path).SequenceEqual(saved)&&File.ReadAllBytes(second).SequenceEqual(saved),
                "successful publication reports only the locked original and still cleans subsequent files");
        }
        File.Delete(heldPath);File.Delete(path);File.Delete(second);
    }

    static void CheckAttachment(Type fixture, Assembly code, string folder, string path, string working, string receipt, string replacement)
    {
        var source = SavedProjectOpening.Open(path);
        var target = SavedProjectOpening.Open(working);
        var sourceLink = path + ".companion.json";
        var workingLink = working + ".companion.json";
        var backup = sourceLink + ".bak";
        var original = File.ReadAllBytes(sourceLink);
        var prior = File.Exists(backup) ? File.ReadAllBytes(backup) : null;
        Check(!File.Exists(workingLink), "attachment fixture starts with an unlinked alternate");
        var output = Directory.CreateDirectory(Path.Combine(folder, "attachment")).FullName;
        var serializer = new System.Web.Script.Serialization.JavaScriptSerializer();
        var changed=serializer.Deserialize<Dictionary<string,object>>(File.ReadAllText(receipt));
        changed["Project"]=replacement;
        changed["Assembly"]=SavedProjectOpening.Open(replacement).SourceDocument;
        var unrelated=serializer.Deserialize<Dictionary<string,object>>(File.ReadAllText(receipt));
        unrelated["SourceProject"]=replacement;
        unrelated["SourceDocument"]=SavedProjectOpening.Open(replacement).SourceDocument;
        var choice=serializer.Deserialize<Dictionary<string,object>>(File.ReadAllText(sourceLink));
        choice["Receipt"]=receipt;
        var flags = BindingFlags.NonPublic | BindingFlags.Instance;
        var originalReceipt = File.ReadAllBytes(receipt);
        var before = Snapshot(folder);
        foreach (var reason in new[]{"invalid_request","missing_project_pin","wrong_identity","stale_project"})
        {
            var blocked = false;
            try
            {
                CompanionAttachment.Review(path,reason=="missing_project_pin"?null:reason=="stale_project"?new string('0',64):Hash(path),
                    receipt,source.ProjectId,reason=="wrong_identity"?"unrelated":source.VehicleNamespace,reason=="invalid_request"?2:1);
            }
            catch (InvalidDataException error) { blocked = error.Message.Contains(reason); }
            Check(blocked, "attachment refuses " + reason);
        }
        Preserved(folder, before);
        LateWriteFailure(folder,CompanionAttachment.Review(path,Hash(path),receipt));
        CompetingWriters(output,CompanionAttachment.Review(path,Hash(path),receipt));
        Preserved(folder,before);
        string expected = null;
        byte[] expectedLink = null;
        foreach (var caller in new[]{"client","workspace","components"})
        {
            var settingsPath = Path.Combine(output, caller + ".xml");
            var settings = Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ExporterSettings"), new object[]{settingsPath});
            var project = code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
            var workspace = caller=="workspace";
            using (var host = new Form {Width=800,Height=720})
            {
                var app = (ISldWorks)fixture.GetMethod("CreateWithFrame").Invoke(null,new object[]{source.SourceDocument,host.Handle});
                Control view = null;
                Button button = null;
                if (workspace)
                {
                    var type=code.GetType("BeamNG.Cad.UI.ProjectWorkspace");
                    view=(Control)Activator.CreateInstance(type,flags,null,new object[]{app,settings},null);
                    host.Controls.Add(view);host.Show();
                    type.GetMethod("SelectProject",flags).Invoke(view,new object[]{project,app.ActiveDoc});
                    type.GetMethod("Navigate",flags).Invoke(view,new object[]{"Project"});
                }
                else if (caller=="components")
                {
                    settings.GetType().GetMethod("SelectProject").Invoke(settings,new[]{project});
                    settings.GetType().GetMethod("Save").Invoke(settings,null);
                    var type=code.GetType("BeamNG.Cad.UI.ComponentWorkflow");
                    view=(Form)Activator.CreateInstance(type,flags,null,new object[]{app,app.ActiveDoc,settings,true},null);
                    view.Show();
                    type.GetMethod("ShowStage",flags).Invoke(view,new object[]{"Project"});
                    type.GetMethod("ShowSetupAction",flags).Invoke(view,new object[]{true});
                }
                using (view)
                {
                    if (view!=null)
                    {
                        Application.DoEvents();
                        button=(Button)view.Controls.Find(workspace?"ProjectLocateCompanion":"LocateCompanion",true).Single();
                        Check(button.Visible&&button.Enabled,caller+" exposes Locate existing companion");
                    }
                    foreach (var scenario in new[]{"cancel","unrelated","receipt","choice","working","locked","accept"})
                    {
                        if (scenario=="cancel"&&view==null) continue;
                        string result=null, failure=null;
                        FileStream held=null;
                        before=null;
                        Action intervene=()=>{
                            if (scenario=="unrelated") throw new Exception("Unrelated pair reached confirmation");
                            if (scenario=="receipt")
                            {
                                File.WriteAllText(receipt,serializer.Serialize(changed));
                                if (CompanionAttachment.Review(path,Hash(path),receipt).Working.ProjectPath!=replacement)
                                    throw new Exception("The replacement pair is not a valid alternate.");
                            }
                            if (scenario=="choice") File.WriteAllText(sourceLink,serializer.Serialize(choice));
                            if (scenario=="working") File.WriteAllText(workingLink,serializer.Serialize(choice));
                            if (scenario=="locked") held=File.OpenRead(sourceLink);
                            before=Snapshot(folder);
                        };
                        try
                        {
                            if (scenario=="unrelated")
                            {
                                File.WriteAllText(receipt,serializer.Serialize(unrelated));
                                before=Snapshot(folder);
                            }
                            if (view==null)
                            {
                                try
                                {
                                    var review=CompanionAttachment.Review(path,Hash(path),receipt,source.ProjectId,source.VehicleNamespace);
                                    intervene();
                                    var saved=review.Commit();
                                    result=serializer.Serialize(saved);
                                    Check(saved.Operation=="companion.attach"&&saved.Version==1&&saved.Review.Source.ProjectId==source.ProjectId&&
                                        saved.Review.Working.ProjectId==target.ProjectId&&saved.Review.Working.ProjectSha256==Hash(working)&&
                                        saved.Review.ReceiptSha256==Hash(receipt)&&saved.Review.PreviousSourceSha256==before[sourceLink]&&
                                        saved.Review.PreviousWorkingSha256==null&&saved.SourceLinkSha256==Hash(sourceLink)&&
                                        saved.WorkingLinkSha256==Hash(workingLink),"attachment client receipt identifies both revisions");
                                }
                                catch (Exception error) { failure=error.Message; }
                            }
                            else
                            {
                                var dialog=Member(view,"companionLinks");
                                dialog.GetType().GetField("Pick",flags).SetValue(dialog,new Func<IWin32Window,string,string>((owner,file)=>file==path?receipt:null));
                                dialog.GetType().GetField("Confirm",flags).SetValue(dialog,new Func<IWin32Window,string,bool>((owner,message)=>{
                                    if (!message.Contains(source.SourceDocument)||!message.Contains(target.SourceDocument)||!message.Contains(receipt))
                                        throw new Exception("Incomplete attachment confirmation");
                                    intervene();
                                    return scenario!="cancel";
                                }));
                                button.PerformClick(); Application.DoEvents();
                                result=workspace?(string)Member(view,"creationLog"):((TextBoxBase)Member(view,"log")).Lines.LastOrDefault(line=>line.Contains("\"Operation\":\"companion.attach\""));
                                failure=((Control)Member(view,workspace?"task":"status")).Text;
                            }
                            Check(before!=null,caller+" checked the pair before "+scenario+" decision");
                            if (scenario!="accept")
                            {
                                var reason=scenario=="locked"?"link_write_failed":scenario=="unrelated"?"unrelated_link":"stale_link";
                                Check(string.IsNullOrEmpty(result)&&(scenario=="cancel"||failure.Contains(reason)),caller+" refused "+scenario+" with "+failure);
                                Preserved(folder,before);
                            }
                            else
                            {
                                if (caller=="client")
                                {
                                    expected=result;
                                    expectedLink=File.ReadAllBytes(sourceLink);
                                }
                                Check(!string.IsNullOrEmpty(result)&&result==expected,caller+" complete attachment receipt matches client");
                                var links=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink");
                                foreach(var file in new[]{path,working})
                                    Check((string)links.GetMethod("SelectedReceipt",BindingFlags.NonPublic|BindingFlags.Static).Invoke(null,new object[]{file})==receipt,
                                        caller+" selected the reviewed root on "+Path.GetFileName(file));
                                var after=Snapshot(folder);
                                Check(original.SequenceEqual(File.ReadAllBytes(backup))&&Hash(sourceLink)==Hash(workingLink)&&
                                    before.All(row=>row.Key==sourceLink||row.Key==backup||after[row.Key]==row.Value)&&
                                    after.Keys.All(file=>file==workingLink||file==backup||before.ContainsKey(file)),caller+" only writes links and expected backup");
                                Check(expectedLink!=null&&expectedLink.SequenceEqual(File.ReadAllBytes(sourceLink))&&
                                    expectedLink.SequenceEqual(File.ReadAllBytes(workingLink)),
                                    caller+" saved both links with the exact client bytes");
                                File.Copy(sourceLink,Path.Combine(output,caller+"-source.json"));
                                File.Copy(workingLink,Path.Combine(output,caller+"-working.json"));
                                File.Copy(backup,Path.Combine(output,caller+"-previous.json"));
                                File.WriteAllText(Path.Combine(output,caller+".json"),result);
                            }
                        }
                        finally
                        {
                            if(held!=null)held.Dispose();
                            if(scenario=="receipt"||scenario=="unrelated")File.WriteAllBytes(receipt,originalReceipt);
                            if(scenario=="working")File.Delete(workingLink);
                            if(scenario=="choice"||scenario=="accept")File.WriteAllBytes(sourceLink,original);
                            if(scenario=="accept")
                            {
                                File.Delete(workingLink);
                                if(prior==null)File.Delete(backup);else File.WriteAllBytes(backup,prior);
                            }
                        }
                    }
                }
            }
        }
    }
}
