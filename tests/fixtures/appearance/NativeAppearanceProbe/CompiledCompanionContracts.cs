// Execute the compiled add-in's capture/receipt owners with managed API fakes.
// This validates control flow and data contracts, not native SolidWorks geometry or rendering.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

internal static class CompiledCompanionContracts
{
    private const BindingFlags Instance=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;

    internal static void Run(string path)
    {
        var assembly=Assembly.LoadFrom(path);
        var owner=assembly.GetType("BeamNG.Cad.Preparation.AssociationAssembly",true);
        var option=owner.GetField("copyDetailedAppearances",Instance);
        var original=Activator.CreateInstance(owner,Instance,null,new object[]{null,null},null);
        Program.Check(option!=null&&option.IsInitOnly&&(bool)option.GetValue(original),"The existing two-argument companion constructor must preserve immutable full appearance copying by default.");
        ReceiptRoundTrips(assembly,owner);
        WorkingPartVisibility(owner);
        CopyBodyRetainsGeometryAndColors(owner,false);
        CopyBodyRetainsGeometryAndColors(owner,true);
        Console.WriteLine("Compiled companion contracts passed: default option, old/null/false/true receipts, working part visibility and basic/full body capture using managed fakes.");
    }

    private static void WorkingPartVisibility(Type owner)
    {
        var create=owner.GetMethod("NewWorkingPart",Instance);
        foreach(var detailed in new[]{false,true})
        foreach(var previous in new[]{false,true})
        foreach(var fail in new[]{false,true})
        {
            var visible=previous;
            var created=false;
            var part=Proxy.Create<ModelDoc2>((method,args)=>throw Unexpected(method));
            var error=new InvalidOperationException("fixture creation failure");
            var app=Proxy.Create<ISldWorks>((method,args)=>{
                var type=(int)swDocumentTypes_e.swDocPART;
                if(method.Name=="GetDocumentVisible"&&(int)args[0]==type)return visible;
                if(method.Name=="DocumentVisible"&&(int)args[1]==type){visible=(bool)args[0];return null;}
                if(method.Name=="NewDocument")
                {
                    Program.Check(visible==detailed,"Only a detailed copy should open a working part with a view.");
                    created=true;
                    if(fail)throw error;
                    return part;
                }
                throw Unexpected(method);
            });
            var instance=Activator.CreateInstance(owner,Instance,null,new object[]{app,null,detailed},null);
            try
            {
                var result=create.Invoke(instance,new object[]{"fixture.prtdot",detailed});
                Program.Check(!fail&&ReferenceEquals(result,part),"Return the generated part or propagate the creation failure.");
            }
            catch(TargetInvocationException ex) when(fail&&ReferenceEquals(ex.InnerException,error)){}
            Program.Check(created&&visible==previous,"Restore the previous part visibility even if document creation fails.");
        }
    }

    private static void ReceiptRoundTrips(Assembly assembly,Type owner)
    {
        var receipt=owner.GetNestedType("Receipt",BindingFlags.NonPublic);
        var mode=receipt.GetField("CopyDetailedAppearances");
        var json=assembly.GetType("BeamNG.Cad.Preparation.JsonFile",true);
        var read=json.GetMethod("Read").MakeGenericMethod(receipt);
        var write=json.GetMethod("Write").MakeGenericMethod(receipt);
        var root=Path.Combine(Path.GetTempPath(),"companion-receipt-contract-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(root);
        try
        {
            var old=Path.Combine(root,"old.json");File.WriteAllText(old,"{\"Format\":\"beamng-association-assembly\",\"Version\":4}");
            Program.Check(mode.GetValue(read.Invoke(null,new object[]{old}))==null,"A historical receipt without the option must remain readable with a null compatibility value.");
            foreach(var value in new bool?[]{null,false,true})
            {
                var instance=Activator.CreateInstance(receipt,true);mode.SetValue(instance,value);
                var path=Path.Combine(root,(value.HasValue?value.Value.ToString():"null")+".json");
                write.Invoke(null,new[]{(object)path,instance});
                var text=File.ReadAllText(path);var actual=read.Invoke(null,new object[]{path});
                Program.Check(Equals(mode.GetValue(actual),value),"Production receipt read/write must preserve null, false and true exactly.");
                Program.Check(value.HasValue?text.Contains("\"CopyDetailedAppearances\":"+(value.Value?"true":"false")):!text.Contains("CopyDetailedAppearances"),"False must be written explicitly, while the historical null value may remain omitted.");
            }
        }
        finally {Directory.Delete(root,true);}
    }

    private static void CopyBodyRetainsGeometryAndColors(Type owner,bool detailed)
    {
        var faceId=0;var sourceMutations=0;var detailedReads=0;var copied=false;Component2 component=null;
        Func<bool,Face2> face=destination=>Proxy.Create<Face2>((method,args)=>{
            if(method.Name=="GetBox")return new[]{0.0,0.0,0.0,1.0,1.0,0.0};
            if(method.Name=="GetArea")return 1.0;
            if(method.Name=="SetFaceId")
            {
                if(!destination){sourceMutations++;throw new InvalidOperationException("Source face must never be stamped.");}
                faceId=(int)args[0];return null;
            }
            throw Unexpected(method);
        });
        var sourceFace=face(false);var copiedFace=face(true);
        var copiedBody=Proxy.Create<Body2>((method,args)=>{if(method.Name=="GetFaces")return new object[]{copiedFace};throw Unexpected(method);});
        var sourceBody=Proxy.Create<Body2>((method,args)=>{
            if(method.Name=="Copy2"){Program.Check(!(bool)args[0],"Detached geometry must be copied without source attributes.");copied=true;return copiedBody;}
            if(method.Name=="GetFaces")return new object[]{sourceFace};
            if(method.Name=="get_Name")return "FixtureBody";
            if(method.Name=="HasMaterialPropertyValues")return false;
            throw Unexpected(method);
        });
        var material=Proxy.Create<RenderMaterial>((method,args)=>{
            if(method.Name=="GetEntities")return new object[]{component};
            if(new[]{"GetUDirection2","GetVDirection2","GetCenterPoint2"}.Contains(method.Name)){detailedReads++;for(var i=0;i<3;i++)args[i]=(double)i;return null;}
            if(method.Name.StartsWith("get_",StringComparison.Ordinal))
            {
                if(method.Name=="get_Ambient")detailedReads++;
                if(method.Name=="get_PrimaryColor")return 0x336699;
                if(method.Name=="get_FileName")return "fixture.p2m";
                return method.ReturnType==typeof(string)?(object)"":method.ReturnType==typeof(double)?(object)0.25:method.ReturnType==typeof(int)?(object)0:(object)false;
            }
            throw Unexpected(method);
        });
        var extension=Proxy.Create<ModelDocExtension>((method,args)=>{
            if(method.Name=="GetRenderMaterials2")return Array.Empty<object>();
            if(method.Name=="GetPersistReference3")return new byte[]{1,2,3};
            throw Unexpected(method);
        });
        var configuration=Proxy.Create<Configuration>((method,args)=>{if(method.Name=="get_Name")return "Default";throw Unexpected(method);});
        var manager=Proxy.Create<ConfigurationManager>((method,args)=>{if(method.Name=="get_ActiveConfiguration")return configuration;throw Unexpected(method);});
        var part=Proxy.Create<ModelDoc2>((method,args)=>{
            if(method.Name=="get_Extension")return extension;
            if(method.Name=="get_ConfigurationManager")return manager;
            if(method.Name=="GetPathName")return "fixture.SLDPRT";
            if(method.Name=="get_MaterialPropertyValues")return null;
            throw Unexpected(method);
        });
        component=Proxy.Create<Component2>((method,args)=>{
            if(method.Name=="GetModelDoc2")return part;
            if(method.Name=="GetParent"||method.Name=="get_Transform2")return null;
            if(method.Name=="GetRenderMaterials2")return new object[]{material};
            if(method.Name=="get_Name2")return "FixtureComponent";
            throw Unexpected(method);
        });
        var app=Proxy.Create<ISldWorks>((method,args)=>{if(method.Name=="IsSame")return ReferenceEquals(args[0],args[1])?(int)swObjectEquality.swObjectSame:0;throw Unexpected(method);});
        var instance=Activator.CreateInstance(owner,Instance,null,new object[]{app,part,detailed},null);
        Program.Check((bool)owner.GetField("copyDetailedAppearances",Instance).GetValue(instance)==detailed,"Explicit basic/full construction must retain its selected immutable option.");
        var scene=owner.Assembly.GetType("BeamNG.Cad.Preparation.SolidWorksAppearances+Scene",true);
        owner.GetField("appearanceScene",Instance).SetValue(instance,Activator.CreateInstance(scene,Instance,null,new object[]{part},null));
        var capture=owner.GetMethod("CopyBody",Instance);
        var native=(IDictionary)Activator.CreateInstance(capture.GetParameters()[1].ParameterType);
        var notes=new List<string>();var progress=0;
        var result=capture.Invoke(instance,new object[]{Tuple.Create(component,sourceBody),native,notes,(Action<int,int>)((i,total)=>{Program.Check(i==1&&total==1,"Body capture progress must retain its face count.");progress++;})});
        var type=result.GetType();var colors=(IDictionary)type.GetField("FaceColors").GetValue(result);var finishes=(IDictionary)type.GetField("NativeFinishes").GetValue(result);
        Program.Check(copied&&ReferenceEquals(type.GetField("Geometry").GetValue(result),copiedBody)&&faceId==1&&sourceMutations==0&&progress==1,"Both modes must retain detached geometry and stamp only copied faces.");
        var color=(double[])colors[1];
        Program.Check(colors.Count==1&&Math.Abs(color[0]-0x99/255.0)<1e-12&&Math.Abs(color[1]-0x66/255.0)<1e-12&&Math.Abs(color[2]-0x33/255.0)<1e-12,"Both modes must retain the captured simple face colors.");
        Program.Check(native.Count==(detailed?1:0)&&finishes.Count==(detailed?1:0),"Basic mode must leave no detailed appearance objects available for application.");
        Program.Check(detailedReads==(detailed?4:0),"Only full mode may construct NativeAppearance and read its detailed material properties and mapping vectors.");
        Program.Check(notes.Count==0,"Unambiguous fixture capture must not produce an appearance warning.");
    }

    private static Exception Unexpected(MethodInfo method)=>new InvalidOperationException("Unexpected API call: "+method.DeclaringType.Name+"."+method.Name);
}
