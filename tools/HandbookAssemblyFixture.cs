using System;
using System.Reflection;
using System.IO;
using System.Collections.Generic;
using System.Runtime.Remoting.Messaging;
using System.Runtime.Remoting.Proxies;
using SolidWorks.Interop.sldworks;

// The handbook exercises project selection and document activation without opening native CAD.
public sealed class HandbookAssemblyFixture : RealProxy
{
    private readonly Func<IMethodCallMessage, object> read;
    private readonly Type contract;

    private HandbookAssemblyFixture(Type contract, Func<IMethodCallMessage, object> read) : base(contract)
    {
        this.contract = contract;
        this.read = read;
    }

    private static T Stub<T>(Func<IMethodCallMessage, object> read)
    {
        return (T)new HandbookAssemblyFixture(typeof(T), read).GetTransparentProxy();
    }

    public override IMessage Invoke(IMessage message)
    {
        var call = (IMethodCallMessage)message;
        var resultType = ((MethodInfo)call.MethodBase).ReturnType;
        object value = call.MethodName == "GetType" && resultType == typeof(Type) ? contract : read(call);
        if (value == null && resultType.IsValueType && resultType != typeof(void))
            value = Activator.CreateInstance(resultType);
        return new ReturnMessage(value, null, 0, call.LogicalCallContext, call);
    }

    public static ISldWorks Create(string assemblyPath)
    {
        return CreateWithFrame(assemblyPath, IntPtr.Zero);
    }

    public static ISldWorks CreateWithFrame(string assemblyPath, IntPtr handle)
    {
        return CreateHost(assemblyPath, handle, null);
    }

    public static ISldWorks CreateHost(string assemblyPath, IntPtr handle, string unavailableConfigurationPath, bool loading=false)
    {
        var config = Stub<Configuration>(call => call.MethodName == "get_Name" ? "Default" : null);
        var manager = Stub<ConfigurationManager>(call => call.MethodName == "get_ActiveConfiguration" ? config : null);
        var pending = Stub<Configuration>(call => call.MethodName == "get_Name" ? "??Config??" : null);
        var unavailable = loading ? Stub<ConfigurationManager>(call => call.MethodName == "get_ActiveConfiguration" ? pending : null) : null;
        Func<string,ModelDoc2> document = path => Stub<ModelDoc2>(call => {
            switch (call.MethodName)
            {
                case "GetPathName": return path;
                case "GetTitle": return Path.GetFileName(path);
                case "GetType": return 2; // swDocASSEMBLY
                case "get_ConfigurationManager": return path == unavailableConfigurationPath ? unavailable : manager;
                default: return null;
            }
        });
        var model = document(assemblyPath);
        var opened = new Dictionary<string,ModelDoc2>(StringComparer.OrdinalIgnoreCase) { {assemblyPath, model} };
        return Stub<ISldWorks>(call => {
            if (call.MethodName == "Frame" && handle != IntPtr.Zero)
                return Stub<Frame>(frame => frame.MethodName == "GetHWndx64" ? (object)handle.ToInt64() : null);
            if (call.MethodName == "GetOpenDocumentByName") {
                ModelDoc2 found;
                return opened.TryGetValue((string)call.Args[0], out found) ? found : null;
            }
            if (call.MethodName == "OpenDoc6") {
                var path = (string)call.Args[0];
                if (!File.Exists(path)) return null;
                return opened[path] = document(path);
            }
            if (call.MethodName == "CloseDoc") {
                string close = null;
                foreach (var entry in opened)
                    if (Path.GetFileName(entry.Key) == (string)call.Args[0]) close = entry.Key;
                if (close != null) opened.Remove(close);
                return null;
            }
            if (call.MethodName == "ActivateDoc3") {
                foreach (var entry in opened)
                    if (Path.GetFileName(entry.Key) == (string)call.Args[0]) return model = entry.Value;
                return null;
            }
            if (call.MethodName == "get_ActiveDoc" || call.MethodName == "get_IActiveDoc2") return model;
            if (call.MethodName == "IsSame") return ReferenceEquals(call.Args[0], call.Args[1]) ? 1 : 0;
            return null;
        });
    }
}
