using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using BeamNG.Cad.Diagnostics;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

internal static class Program
{
    private static int checks;
    private static void Main(string[] args)
    {
        if(args.Length==2&&args[0]=="--assembly"){CompiledCompanionContracts.Run(args[1]);return;}
        SuccessfulCopyUsesDetachedValuesAndNativeOrder();
        MissingFinishUsesConnectedLibrary();
        NullCreationStopsBeforeMutation();
        EntityRefusalStopsBeforeRegistration();
        RegistrationRefusalIsReported();
        SetterFailureStopsAtTheFailingNativeCall();
        PersistedTracePrecedesEveryNativeCall();
        FailingCallsRetainTheirExactStageAndIndex();
        RefusalsRetainTheActualNativeResult();
        CancellationStopsBeforeTheNextNativeCall();
        Console.WriteLine(checks+" native appearance contracts passed with real SolidWorks interop interfaces and managed fakes.");
    }

    internal static void Check(bool condition,string message)
    {
        if(!condition)throw new InvalidOperationException(message);
        checks++;
    }

    private static void Throws<T>(Action action,string message) where T:Exception
    {
        try {action();}
        catch(T) {checks++;return;}
        throw new InvalidOperationException(message);
    }

    private static void SuccessfulCopyUsesDetachedValuesAndNativeOrder()
    {
        using(var fixture=new Fixture())
        {
            var sourceValues=new Dictionary<string,object>(fixture.SourceValues);
            var appearance=new NativeAppearance(fixture.Source);
            Check(fixture.Events.All(x=>x.StartsWith("source:get_",StringComparison.Ordinal)||x.StartsWith("source:Get",StringComparison.Ordinal)),"Snapshot must only read its source.");
            var expectedReads=Fixture.CopiedProperties.Select(p=>"source:get_"+p.Name).Concat(new[]{"source:get_FileName","source:GetUDirection2","source:GetVDirection2","source:GetCenterPoint2"}).OrderBy(x=>x).ToArray();
            Check(fixture.Events.OrderBy(x=>x).SequenceEqual(expectedReads),"Snapshot must read every supported property and mapping vector exactly once.");
            fixture.SourceValues["PrimaryColor"]=0xABCDEF;
            fixture.Events.Clear();
            using(var shared=new FileStream(fixture.MaterialFile,FileMode.Open,FileAccess.ReadWrite,FileShare.Read))
                appearance.ApplyWithProgress(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,
                    i=>fixture.Events.Add("progress:face-"+i),()=>fixture.Events.Add("progress:register"));

            Check(fixture.Events.All(x=>!x.StartsWith("source:",StringComparison.Ordinal)),"Application must not return to the source material.");
            Check(fixture.CreatedFrom!=fixture.MaterialFile&&File.ReadAllBytes(fixture.CreatedFrom).SequenceEqual(fixture.MaterialBytes),"CreateRenderMaterial must use a detached byte-identical material snapshot.");
            string hash;using(var sha=SHA256.Create())hash=BitConverter.ToString(sha.ComputeHash(fixture.MaterialBytes)).Replace("-","").ToLowerInvariant();
            Check(Path.GetFileName(fixture.CreatedFrom)==hash.Substring(0,16)+".p2m","Material snapshot must be named from its exact content hash.");
            Check(fixture.CopyValues.Keys.OrderBy(x=>x).SequenceEqual(Fixture.CopiedProperties.Select(p=>p.Name).OrderBy(x=>x)),"Copy must write precisely the supported property set, excluding source identity and link flags.");
            foreach(var pair in sourceValues.Where(p=>Fixture.CopiedProperties.Any(q=>q.Name==p.Key)))
            {
                var copied=fixture.CopyValues[pair.Key];
                if(pair.Key=="TextureFilename")Check((string)copied!=fixture.TextureFile&&File.ReadAllBytes((string)copied).SequenceEqual(fixture.TextureBytes),"Texture must be snapshotted without changing bytes.");
                else Check(Equals(copied,pair.Value),"Detached property value changed: "+pair.Key);
            }
            Check(fixture.CopyVectors["SetUDirection2"].SequenceEqual(new[]{1.0,2.0,3.0})&&fixture.CopyVectors["SetVDirection2"].SequenceEqual(new[]{4.0,5.0,6.0})&&fixture.CopyVectors["SetCenterPoint2"].SequenceEqual(new[]{7.0,8.0,9.0}),"Mapping vectors must remain detached and exact.");
            var events=fixture.Events;
            Check(events[0]=="part:get_Extension"&&events[1]=="extension:CreateRenderMaterial","Create must precede all material mutations.");
            var setters=events.Where(x=>x.StartsWith("copy:set_",StringComparison.Ordinal)).ToArray();
            Check(setters.Length==Fixture.CopiedProperties.Length,"Every supported property must be assigned exactly once.");
            Check(setters.Take(3).OrderBy(x=>x).SequenceEqual(new[]{"copy:set_ColorForm","copy:set_IlluminationShaderType","copy:set_MappingType"}),"Mode setters must precede dependent values.");
            var lastRegular=Array.FindLastIndex(setters,x=>!x.EndsWith("Color",StringComparison.Ordinal)&&!x.EndsWith("TextureFilename",StringComparison.Ordinal));
            var firstDependent=Array.FindIndex(setters,x=>x.EndsWith("Color",StringComparison.Ordinal)||x.EndsWith("TextureFilename",StringComparison.Ordinal));
            Check(lastRegular<firstDependent,"Color and texture setters must follow ordinary properties.");
            var boundary=events.IndexOf("copy:SetUDirection2");
            Check(events.Take(boundary).Skip(2).SequenceEqual(setters),"No face attachment or mapping setter may interleave with property assignment.");
            var expectedTail=new[]{"copy:SetUDirection2","copy:SetVDirection2","copy:SetCenterPoint2","progress:face-1","copy:AddEntity","progress:face-2","copy:AddEntity","progress:register","part:get_ConfigurationManager","manager:get_ActiveConfiguration","configuration:GetDisplayStates","part:get_Extension","extension:AddDisplayStateSpecificRenderMaterial"};
            Check(events.Skip(boundary).SequenceEqual(expectedTail),"Mapping, per-face progress, attachment and registration must retain exact native call order.");
            Check(fixture.Attached==2&&fixture.Registered==1,"Both faces must attach before one registration.");
            Check(fixture.Notes.Count==0&&!Directory.EnumerateFiles(fixture.Output,"*.tmp",SearchOption.AllDirectories).Any(),"Successful snapshot must leave no warning or temporary file.");
        }
    }

    private static void MissingFinishUsesConnectedLibrary()
    {
        foreach(var executable in new[]{false,true})
        using(var fixture=new Fixture())
        {
            var root=Path.Combine(fixture.Root,"SOLIDWORKS (2)");
            var template=Path.Combine(root,"data","graphics","materials","color.p2m");
            Directory.CreateDirectory(Path.GetDirectoryName(template));
            File.WriteAllBytes(template,fixture.MaterialBytes);
            File.Delete(fixture.MaterialFile);
            var host=Proxy.Create<ISldWorks>((method,args)=>{
                Check(method.Name=="GetExecutablePath","Query the connected host only for its installation path.");
                return executable?Path.Combine(root,"SLDWORKS.exe"):root;
            });
            var appearance=new NativeAppearance(fixture.Source);
            appearance.Apply(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,host);
            Check(fixture.CreatedFrom==template && fixture.Registered==1,"Use the connected host's material template.");
            Check(fixture.CopyValues["PrimaryColor"].Equals(fixture.SourceValues["PrimaryColor"]),"Restore the original colour.");
            File.Delete(template);
            fixture.Events.Clear();
            Throws<FileNotFoundException>(()=>appearance.Apply(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,host),
                "A missing source and missing template must stop the copy.");
            Check(fixture.Events.Count==0,"No mutation before a usable material is found.");
        }
    }

    private static void NullCreationStopsBeforeMutation()
    {
        using(var fixture=new Fixture {NullMaterial=true})
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            Throws<InvalidOperationException>(()=>appearance.Apply(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes),"Null material must be refused.");
            Check(fixture.Events.SequenceEqual(new[]{"part:get_Extension","extension:CreateRenderMaterial"}),"Null material must stop before any material setter or face call.");
        }
    }

    private static void EntityRefusalStopsBeforeRegistration()
    {
        using(var fixture=new Fixture {RefuseEntity=1})
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            Throws<InvalidOperationException>(()=>appearance.Apply(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes),"False AddEntity must be refused.");
            Check(fixture.Attached==1&&fixture.Registered==0&&fixture.Events.Last()=="copy:AddEntity","Refused face must stop before the next face and before registration.");
        }
    }

    private static void RegistrationRefusalIsReported()
    {
        using(var fixture=new Fixture {RefuseRegistration=true})
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            Throws<InvalidOperationException>(()=>appearance.Apply(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes),"False registration must be refused.");
            Check(fixture.Attached==2&&fixture.Registered==1&&fixture.Events.Last()=="extension:AddDisplayStateSpecificRenderMaterial","Registration refusal must occur after all attachments without further native calls.");
        }
    }

    private static void SetterFailureStopsAtTheFailingNativeCall()
    {
        using(var fixture=new Fixture {ThrowOn="copy:set_PrimaryColor"})
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            Throws<TargetInvocationException>(()=>appearance.Apply(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes),"Reflection setter failure must propagate.");
            Check(fixture.Events.Last()==fixture.ThrowOn&&fixture.Attached==0&&fixture.Registered==0,"Setter failure must stop before mapping, faces and registration.");
        }
    }

    private static string ReadSharedText(string path)
    {
        // The production logger remains open for writing while these assertions
        // inspect its durable boundary. Windows requires the reader to share writes.
        using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
        using(var reader=new StreamReader(stream))return reader.ReadToEnd();
    }

    private static DiagnosticRecord[] Records(DiagnosticSession session)=>Directory.GetFiles(session.DirectoryPath,"events-*.jsonl")
        .SelectMany(path=>ReadSharedText(path).Split(new[]{'\n'},StringSplitOptions.RemoveEmptyEntries))
        .Select(line=>DiagnosticRecord.Decode(Encoding.UTF8.GetBytes(line))).OrderBy(r=>r.Sequence).ToArray();

    private static string StageFor(string call)
    {
        if(call.StartsWith("copy:set_",StringComparison.Ordinal))return "SetAppearanceProperty";
        switch(call)
        {
            case "part:get_Extension":return "ReadAppearanceExtension";
            case "extension:CreateRenderMaterial":return "CreateRenderMaterial";
            case "copy:SetUDirection2":return "SetAppearanceUDirection";
            case "copy:SetVDirection2":return "SetAppearanceVDirection";
            case "copy:SetCenterPoint2":return "SetAppearanceCenterPoint";
            case "copy:AddEntity":return "AddAppearanceEntity";
            case "part:get_ConfigurationManager":return "ReadAppearanceConfigurationManager";
            case "manager:get_ActiveConfiguration":return "ReadAppearanceActiveConfiguration";
            case "configuration:GetDisplayStates":return "ReadAppearanceDisplayStates";
            case "extension:AddDisplayStateSpecificRenderMaterial":return "RegisterRenderMaterial";
            default:throw new InvalidOperationException("Unexpected trace boundary: "+call);
        }
    }

    private static int PropertyIndex(string name)=>Array.IndexOf(Fixture.CopiedProperties.Select(p=>p.Name).OrderBy(n=>n,StringComparer.Ordinal).ToArray(),name);

    private static void PersistedTracePrecedesEveryNativeCall()
    {
        using(var fixture=new Fixture())
        using(var session=DiagnosticSession.Start(Path.Combine(fixture.Root,"diagnostics")))
        using(var operation=session.BeginOperation(DiagnosticOperationKind.CompanionCreation,DiagnosticSource.NativeCaller))
        {
            Check(session.IsEnabled,"The isolated diagnostic session must be available.");
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            fixture.OnNativeCall=call=>{
                var record=Records(session).Last();
                Check(record.Kind=="native_enter"&&record.Stage==StageFor(call),"The exact enter boundary must be persisted before the native call begins.");
                Check(record.ComponentIndex==2&&record.AppearanceIndex==5&&record.BodyIndex==null,"Every appearance boundary must carry the component and appearance context.");
                if(call.StartsWith("copy:set_",StringComparison.Ordinal))Check(record.PropertyIndex==PropertyIndex(call.Substring(9)),"Property index must use the documented ordinal name ordering.");
                else Check(record.PropertyIndex==null,"Non-property boundaries must not inherit a prior property index.");
            };
            // Deliberately omit both progress callbacks: entity indices must still advance.
            appearance.ApplyWithProgress(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,null,null,operation,2,5);
            operation.Complete();
            var records=Records(session);var native=records.Where(r=>r.Kind.StartsWith("native_",StringComparison.Ordinal)).ToArray();
            Check(native.Count(r=>r.Kind=="native_enter")==fixture.Events.Count,"Every native API call must have exactly one enter boundary.");
            foreach(var pair in native.GroupBy(r=>r.CallId))
            {
                var rows=pair.ToArray();
                Check(rows.Length==2&&rows[0].Kind=="native_enter"&&rows[1].Kind=="native_return"&&rows[0].Stage==rows[1].Stage,"Successful calls must have one matching return.");
                Check(rows[0].ComponentIndex==rows[1].ComponentIndex&&rows[0].AppearanceIndex==rows[1].AppearanceIndex&&rows[0].EntityIndex==rows[1].EntityIndex&&rows[0].PropertyIndex==rows[1].PropertyIndex,"Call context must match on enter and return.");
            }
            Check(native.Where(r=>r.Kind=="native_enter"&&r.Stage=="AddAppearanceEntity").Select(r=>r.EntityIndex).SequenceEqual(new int?[]{1,2}),"Face indices must remain one-based and advance without a progress callback.");
            Check(native.All(r=>r.Stage=="AddAppearanceEntity"||r.EntityIndex==null),"Non-entity boundaries must not inherit a previous face index.");
            var raw=string.Join("\n",Directory.GetFiles(session.DirectoryPath,"events-*.jsonl").Select(ReadSharedText));
            Check(!raw.Contains(fixture.Root)&&!raw.Contains("PrimaryColor")&&!raw.Contains("fixture-display-state"),"Diagnostic persistence must not include native names, property names, paths or values.");
        }
    }

    private static void FailingCallsRetainTheirExactStageAndIndex()
    {
        foreach(var call in new[]{"part:get_Extension","extension:CreateRenderMaterial","copy:set_PrimaryColor","copy:SetUDirection2","copy:SetVDirection2","copy:SetCenterPoint2","copy:AddEntity","part:get_ConfigurationManager","manager:get_ActiveConfiguration","configuration:GetDisplayStates","extension:AddDisplayStateSpecificRenderMaterial"})
        using(var fixture=new Fixture {ThrowOn=call})
        using(var session=DiagnosticSession.Start(Path.Combine(fixture.Root,"diagnostics")))
        using(var operation=session.BeginOperation(DiagnosticOperationKind.CompanionCreation,DiagnosticSource.NativeCaller))
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            Exception failure=null;
            try {appearance.ApplyWithProgress(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,null,null,operation,2,5);}
            catch(Exception error){failure=error;operation.Fail(error);}
            Check(failure!=null&&fixture.Events.Last()==call,"Native failure must stop at the failing call: "+call);
            var records=Records(session);var failed=records.Single(r=>r.Kind=="native_error");
            Check(failed.Stage==StageFor(call)&&failed.ComponentIndex==2&&failed.AppearanceIndex==5,"Failure must identify its exact native stage and appearance.");
            Check(failed.PropertyIndex==(call=="copy:set_PrimaryColor"?(int?)PropertyIndex("PrimaryColor"):null)&&failed.EntityIndex==(call=="copy:AddEntity"?(int?)1:null),"Failure must retain only its applicable property or entity index.");
            Check(records.Count(r=>r.CallId==failed.CallId)==2&&records.Any(r=>r.CallId==failed.CallId&&r.Kind=="native_enter"),"The failed boundary must pair with its persisted enter record.");
            Check(!records.Any(r=>r.CallId==failed.CallId&&r.Kind=="native_return")&&records.Last().Outcome=="failed","A thrown native call must never be reported as returned or completed.");
        }
    }

    private static void RefusalsRetainTheActualNativeResult()
    {
        for(var mode=0;mode<3;mode++)
        using(var fixture=new Fixture {NullMaterial=mode==0,RefuseEntity=mode==1?1:0,RefuseRegistration=mode==2})
        using(var session=DiagnosticSession.Start(Path.Combine(fixture.Root,"diagnostics")))
        using(var operation=session.BeginOperation(DiagnosticOperationKind.CompanionCreation,DiagnosticSource.NativeCaller))
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            try {appearance.ApplyWithProgress(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,null,null,operation,2,5);throw new Exception("Expected native refusal.");}
            catch(InvalidOperationException error){operation.Fail(error);}
            var records=Records(session);var returned=records.Last(r=>r.Kind=="native_return");
            var expectedStage=mode==0?"CreateRenderMaterial":mode==1?"AddAppearanceEntity":"RegisterRenderMaterial";
            Check(returned.Stage==expectedStage&&returned.Outcome==(mode==0?"null":"false"),"Refusal must retain the actual returned null or false result.");
            Check(!records.Any(r=>r.Kind=="native_error")&&records.Last().Outcome=="failed","Managed refusal after a native return must fail the operation without inventing a native exception.");
        }
    }

    private static void CancellationStopsBeforeTheNextNativeCall()
    {
        using(var fixture=new Fixture())
        using(var cancellation=new CancellationTokenSource())
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();cancellation.Cancel();
            Throws<OperationCanceledException>(()=>appearance.ApplyWithProgress(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,null,null,token:cancellation.Token),"Pre-cancelled work must stop.");
            Check(fixture.Events.Count==0&&!Directory.Exists(fixture.Output),"Pre-cancellation must precede asset writes and native calls.");
        }
        using(var fixture=new Fixture())
        using(var cancellation=new CancellationTokenSource())
        using(var session=DiagnosticSession.Start(Path.Combine(fixture.Root,"diagnostics")))
        using(var operation=session.BeginOperation(DiagnosticOperationKind.CompanionCreation,DiagnosticSource.NativeCaller))
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            try {appearance.ApplyWithProgress(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,i=>cancellation.Cancel(),null,operation,2,5,cancellation.Token);throw new Exception("Expected cancellation.");}
            catch(OperationCanceledException error){operation.Fail(error);}
            var records=Records(session);
            Check(fixture.Attached==0&&fixture.Registered==0&&fixture.Events.Last()=="copy:SetCenterPoint2","Cancellation in face progress must stop before AddEntity.");
            Check(!records.Any(r=>r.Stage=="AddAppearanceEntity")&&records.Last().Outcome=="cancelled","An unentered face call must not appear in the persisted trace.");
        }
        using(var fixture=new Fixture())
        using(var cancellation=new CancellationTokenSource())
        {
            var appearance=new NativeAppearance(fixture.Source);fixture.Events.Clear();
            fixture.OnNativeCall=call=>{if(call=="copy:set_Ambient")cancellation.Cancel();};
            Throws<OperationCanceledException>(()=>appearance.ApplyWithProgress(fixture.Part,fixture.Faces,fixture.Output,fixture.Notes,null,null,token:cancellation.Token),"Cancellation after a property call must stop.");
            Check(fixture.Events.Last()=="copy:set_Ambient"&&fixture.CopyValues.ContainsKey("Ambient")&&fixture.Attached==0&&fixture.Registered==0,"A completed property call may return, but no following native call may run after cancellation.");
        }
    }

    private sealed class Fixture:IDisposable
    {
        internal static readonly PropertyInfo[] CopiedProperties=typeof(IRenderMaterial).GetProperties().Where(p=>p.CanRead&&p.CanWrite&&p.Name!="FileName"&&p.Name!="LinkToFile"&&p.Name!="IgnoreMissingFile").ToArray();
        internal readonly string Root=Path.Combine(Path.GetTempPath(),"native-appearance-contract-"+Guid.NewGuid().ToString("N"));
        internal readonly string MaterialFile,TextureFile,Output;
        internal readonly byte[] MaterialBytes={0,1,2,3,128,255},TextureBytes={7,6,5,4};
        internal readonly List<string> Events=new List<string>(),Notes=new List<string>();
        internal readonly Dictionary<string,object> SourceValues=new Dictionary<string,object>(),CopyValues=new Dictionary<string,object>();
        internal readonly Dictionary<string,double[]> CopyVectors=new Dictionary<string,double[]>();
        internal readonly RenderMaterial Source,Copy;
        internal readonly ModelDoc2 Part;
        internal readonly Face2[] Faces;
        internal string CreatedFrom,ThrowOn;
        internal Action<string> OnNativeCall;
        internal bool NullMaterial,RefuseRegistration;
        internal int Attached,Registered,RefuseEntity;

        internal Fixture()
        {
            Directory.CreateDirectory(Root);MaterialFile=Path.Combine(Root,"material.p2m");TextureFile=Path.Combine(Root,"texture.bin");Output=Path.Combine(Root,"output");
            File.WriteAllBytes(MaterialFile,MaterialBytes);File.WriteAllBytes(TextureFile,TextureBytes);
            foreach(var property in typeof(IRenderMaterial).GetProperties().Where(p=>p.CanRead&&p.CanWrite))
                SourceValues[property.Name]=property.PropertyType==typeof(string)?(object)"":property.PropertyType==typeof(double)?(object)0.375:property.PropertyType==typeof(int)?(object)7:(object)true;
            SourceValues["FileName"]=MaterialFile;SourceValues["TextureFilename"]=TextureFile;SourceValues["PrimaryColor"]=0x123456;
            Source=Proxy.Create<RenderMaterial>((method,args)=>{
                Record("source:"+method.Name);
                if(method.Name.StartsWith("get_",StringComparison.Ordinal))return SourceValues[method.Name.Substring(4)];
                var first=method.Name=="GetUDirection2"?1:method.Name=="GetVDirection2"?4:method.Name=="GetCenterPoint2"?7:0;
                if(first!=0){for(var i=0;i<3;i++)args[i]=(double)(first+i);return null;}
                throw Unexpected(method);
            });
            Faces=Enumerable.Range(0,2).Select(i=>Proxy.Create<Face2>((method,args)=>{throw Unexpected(method);})).ToArray();
            Copy=Proxy.Create<RenderMaterial>((method,args)=>{
                Record("copy:"+method.Name);
                if(method.Name.StartsWith("set_",StringComparison.Ordinal)){CopyValues[method.Name.Substring(4)]=args[0];return null;}
                if(new[]{"SetUDirection2","SetVDirection2","SetCenterPoint2"}.Contains(method.Name)){CopyVectors[method.Name]=args.Cast<double>().ToArray();return null;}
                if(method.Name=="AddEntity"){Check(ReferenceEquals(args[0],Faces[Attached]),"Each AddEntity must receive the original face in order.");return ++Attached!=RefuseEntity;}
                throw Unexpected(method);
            });
            var displayStates=new object[]{"fixture-display-state"};
            var configuration=Proxy.Create<Configuration>((method,args)=>{Record("configuration:"+method.Name);if(method.Name=="GetDisplayStates")return displayStates;throw Unexpected(method);});
            var manager=Proxy.Create<ConfigurationManager>((method,args)=>{Record("manager:"+method.Name);if(method.Name=="get_ActiveConfiguration")return configuration;throw Unexpected(method);});
            var extension=Proxy.Create<ModelDocExtension>((method,args)=>{
                Record("extension:"+method.Name);
                if(method.Name=="CreateRenderMaterial"){CreatedFrom=(string)args[0];return NullMaterial?null:Copy;}
                if(method.Name=="AddDisplayStateSpecificRenderMaterial")
                {
                    Check(ReferenceEquals(args[0],Copy)&&(int)args[1]==(int)swDisplayStateOpts_e.swSpecifyDisplayState&&ReferenceEquals(args[2],displayStates),"Registration must use the created material and active display states.");
                    args[3]=11;args[4]=12;Registered++;return !RefuseRegistration;
                }
                throw Unexpected(method);
            });
            Part=Proxy.Create<ModelDoc2>((method,args)=>{Record("part:"+method.Name);if(method.Name=="get_Extension")return extension;if(method.Name=="get_ConfigurationManager")return manager;throw Unexpected(method);});
        }

        private void Record(string call){Events.Add(call);OnNativeCall?.Invoke(call);if(call==ThrowOn)throw new COMException("fixture native call failed",unchecked((int)0x80004005));}
        private static Exception Unexpected(MethodInfo method)=>new InvalidOperationException("Unexpected API call: "+method.DeclaringType.Name+"."+method.Name);
        public void Dispose(){Directory.Delete(Root,true);}
    }
}

public class Proxy:DispatchProxy
{
    private Func<MethodInfo,object[],object> handler;
    public static T Create<T>(Func<MethodInfo,object[],object> handler) where T:class
    {
        var result=DispatchProxy.Create<T,Proxy>();((Proxy)(object)result).handler=handler;return result;
    }
    protected override object Invoke(MethodInfo method,object[] args)=>handler(method,args);
}
