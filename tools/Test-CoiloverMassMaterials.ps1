param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference='Stop'
$assemblyPath=Join-Path (Resolve-Path -LiteralPath $OutputDirectory).Path 'beamng.cad.dll'
$interop=Join-Path (Split-Path -Parent $assemblyPath) 'SolidWorks.Interop.sldworks.dll'
[void][Reflection.Assembly]::LoadFrom($interop)
Add-Type -ReferencedAssemblies @('System.Core',$interop) -TypeDefinition @'
using System;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Remoting.Messaging;
using System.Runtime.Remoting.Proxies;
using SolidWorks.Interop.sldworks;

public static class CoiloverMassExportTest {
    const BindingFlags Flags=BindingFlags.Static|BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
    sealed class Proxy:RealProxy {
        readonly Func<IMethodCallMessage,object> dispatch;
        public Proxy(Type type,Func<IMethodCallMessage,object> dispatch):base(type){this.dispatch=dispatch;}
        public override IMessage Invoke(IMessage message){
            var call=(IMethodCallMessage)message;
            try{return new ReturnMessage(dispatch(call),null,0,call.LogicalCallContext,call);}
            catch(Exception error){return new ReturnMessage(error,call);}
        }
    }
    static object Stub(Type type,Func<IMethodCallMessage,object> f){return new Proxy(type,f).GetTransparentProxy();}
    static object Coordinate(Type type,double[] xyz,bool translate){
        return Stub(type,call=>{
            if(call.MethodName=="get_ArrayData")return xyz;
            if(call.MethodName!="MultiplyTransform")throw new Exception(call.MethodName);
            return Coordinate(type,new[]{-xyz[1]+(translate?1:0),xyz[0]+(translate?2:0),xyz[2]+(translate?3:0)},false);
        });
    }
    static void Equal(double[] actual,double[] expected){
        if(actual.Length!=expected.Length || actual.Zip(expected,(a,b)=>Math.Abs(a-b)).Max()>1e-12)
            throw new Exception("Native area, volume, center or axes differ");
    }
    static void CheckCall(MethodInfo caller,MethodInfo callee){
        if(caller==null || callee==null)throw new Exception("The add-in does not contain the coilover physical export implementation");
        var state=caller.GetCustomAttribute<AsyncStateMachineAttribute>();
        if(state!=null)caller=state.StateMachineType.GetMethod("MoveNext",Flags);
        byte[] il=caller.GetMethodBody().GetILAsByteArray();
        for(int i=0;i+4<il.Length;i++)if((il[i]==0x28 || il[i]==0x6f) && BitConverter.ToInt32(il,i+1)==callee.MetadataToken)return;
        throw new Exception(caller.DeclaringType+" does not call "+callee.Name);
    }
    public static void Run(string path){
        var assembly=Assembly.LoadFrom(path);
        var frame=assembly.GetType("BeamNG.Cad.Preparation.FrameSelection",true);
        var intake=assembly.GetType("BeamNG.Cad.Preparation.AttachmentBuildIntake",true).GetMethod("ExportGeometryAsync",Flags);
        var geometry=assembly.GetType("BeamNG.Cad.Preparation.VehicleCadIntake",true).GetMethod("ExportComponentGeometryAsync",Flags);
        var componentExport=frame.GetMethod("ExportComponentPhysicalAsync",Flags);
        var capture=frame.GetMethod("CaptureNativeMoments",Flags);
        CheckCall(assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow",true).GetMethod("ExportSnapshot",Flags),geometry);
        CheckCall(geometry,intake);
        CheckCall(intake,componentExport);
        CheckCall(geometry,componentExport);
        CheckCall(componentExport,frame.GetMethod("ExportCoreAsync",Flags));
        CheckCall(frame.GetMethod("ExportCoreAsync",Flags),capture);
        var body=assembly.GetType("BeamNG.Cad.Preparation.MeshRecord",true);
        var values=new[]{.1,.2,.3,.004,.5,.004,.06,.07,.08,.01,.02,.03};
        var swBody=Stub(typeof(Body2),call=>{
            if(call.MethodName!="GetMassProperties" || Convert.ToDouble(call.Args[0])!=1)throw new Exception("Expected native unit density");
            return values;
        });
        var math=Stub(typeof(MathUtility),call=>{
            if(call.MethodName=="CreatePoint")return Coordinate(typeof(MathPoint),(double[])call.Args[0],true);
            if(call.MethodName=="CreateVector")return Coordinate(typeof(MathVector),(double[])call.Args[0],false);
            throw new Exception(call.MethodName);
        });
        var transform=Stub(typeof(MathTransform),call=>{throw new Exception(call.MethodName);});
        var record=Activator.CreateInstance(body,true);
        capture.Invoke(null,new[]{record,swBody,transform,math});
        Equal((double[])body.GetField("NativeUnitDensityProperties").GetValue(record),values);
        Equal((double[])body.GetField("NativeCenterAssembly").GetValue(record),new[]{.8,2.1,3.3});
        var axes=(double[][])body.GetField("NativeAxesAssembly").GetValue(record);
        Equal(axes[0],new[]{0d,1d,0d}); Equal(axes[1],new[]{-1d,0d,0d}); Equal(axes[2],new[]{0d,0d,1d});
        Console.WriteLine("Passed component and moving-member physical export wiring, native unit density, transformed center and three axes.");
    }
}
'@
[CoiloverMassExportTest]::Run($assemblyPath)
