using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using BeamNG.Cad.Preparation;

// This process references the public assembly without access to editor internals.
public static class DrivelineDraftClient
{
    public const string Owner = "11223344556677889900aabbccddeeff";
    public static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    public static string Hash(string file)
    {
        using(var stream=File.OpenRead(file))using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }

    public static void Run(string root)
    {
        var input=Path.Combine(root,"inputs");
        var path=Path.Combine(input,"project.json");
        var pin=Hash(path);
        var result=new Dictionary<string,DrivelineDraftReceipt>();
        Func<string,string> read=name=>File.ReadAllText(Path.Combine(input,name+".json"));
        var graph=read("graph");
        result["empty"]=DrivelineDraft.Prepare(path,Owner,pin,"empty");
        result["sample"]=DrivelineDraft.Prepare(path,Owner,pin,"sample");
        result["standalone"]=DrivelineDraft.Prepare(path,Owner,pin,"import",graph);
        result["nested"]=DrivelineDraft.Prepare(path,Owner,pin,"import",read("nested"));
        result["ratios"]=DrivelineDraft.Edit(path,Owner,pin,read("ratios"),"ratios");
        result["add"]=DrivelineDraft.Edit(path,Owner,pin,graph,"add",deviceType:"differential",componentId:"diff");
        result["settings"]=DrivelineDraft.Edit(path,Owner,pin,graph,"settings","device","gear",
            deviceName:" Gear A ",portNames:new Dictionary<string,string>{{"in"," Entry "},{"out","Exit"}},
            parameters:new Dictionary<string,double>{{"gearRatio",2.75}});
        result["clutch"]=DrivelineDraft.Edit(path,Owner,pin,graph,"clutch","device","motor");
        result["halfshaft"]=DrivelineDraft.Edit(path,Owner,pin,graph,"halfshaft","connection","wheelWire");
        result["split"]=DrivelineDraft.Edit(path,Owner,pin,graph,"split","shaft","gear");
        result["settings-scoped"]=DrivelineDraft.Edit(path,Owner,pin,read("scoped"),"settings","device","device:part",
            deviceName:" Gear A ",portNames:new Dictionary<string,string>{{"IN"," Entry "},{"in","Exit"}},
            parameters:new Dictionary<string,double>{{"gearRatio",2.75}});
        foreach(var kind in new[]{"shaft","device","connection"})
            result["remove-"+kind]=DrivelineDraft.Edit(path,Owner,pin,graph,"remove",kind,kind=="connection"?"wheelWire":"gear");
        foreach(var reason in new[]{"wrong_identity","stale_project","unsupported_version","owner","port","shaft","record","ambiguous","foreign",
                                     "version","numeric","incomplete","unused","duplicate","comparer","two-input","two-output"})
        {
            try
            {
                switch(reason)
                {
                    case "comparer": DrivelineDraft.Edit(path,Owner,pin,read("scoped"),"settings","device","device:part",
                        deviceName:"Wrong",portNames:new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase)
                            {{"in","Same"},{"bogus","Wrong"}},parameters:new Dictionary<string,double>());break;
                    case "two-input":
                    case "two-output": DrivelineDraft.Edit(path,Owner,pin,read(reason),"halfshaft","connection","wheelWire");break;
                    case "wrong_identity": DrivelineDraft.Prepare(path,"wrong",pin,"empty");break;
                    case "stale_project": DrivelineDraft.Edit(path,Owner,new string('0',64),graph,"remove","shaft","gear");break;
                    case "unsupported_version": DrivelineDraft.Edit(path,Owner,pin,graph,"split","shaft","gear",version:2);break;
                    case "owner": DrivelineDraft.Edit(path,Owner,pin,graph,"add",deviceType:"clutch",componentId:"shaft");break;
                    case "port": DrivelineDraft.Edit(path,Owner,pin,graph,"settings","device","gear",deviceName:"A",
                        portNames:new Dictionary<string,string>{{"in","Entry"},{"other","Exit"}},parameters:new Dictionary<string,double>());break;
                    case "shaft": DrivelineDraft.Edit(path,Owner,pin,graph,"halfshaft","connection","torque");break;
                    case "record": DrivelineDraft.Edit(path,Owner,pin,graph,"split","shaft","motor");break;
                    case "ambiguous": DrivelineDraft.Edit(path,Owner,pin,read("ambiguous"),"ratios");break;
                    case "version": DrivelineDraft.Prepare(path,Owner,pin,"sample",version:2);break;
                    case "numeric": DrivelineDraft.Edit(path,Owner,pin,graph,"settings","device","gear",deviceName:"Gear",
                        portNames:new Dictionary<string,string>{{"in","Input"},{"out","Output"}},
                        parameters:new Dictionary<string,double>{{"gearRatio",double.NaN}});break;
                    case "incomplete": DrivelineDraft.Prepare(path,Owner,pin,"import","{}");break;
                    case "unused": DrivelineDraft.Prepare(path,Owner,pin,"empty",graph);break;
                    case "duplicate": DrivelineDraft.Edit(path,Owner,pin,graph,"add",deviceType:"engine");break;
                    case "foreign": DrivelineDraft.Prepare(path,Owner,pin,"import",read("foreign"));break;
                }
                throw new Exception("Accepted "+reason);
            }
            catch(Exception error)
            {
                var expected=reason=="foreign"||reason=="numeric"||reason=="incomplete"?"invalid_graph":
                    reason=="version"?"unsupported_version":reason.Contains("_")?reason:"invalid_draft";
                if(!error.Message.StartsWith(expected+":"))throw;
                Console.WriteLine("PASS client refusal "+reason);
            }
        }
        File.WriteAllText(Path.Combine(root,"client.json"),Json.Serialize(result));
    }
}
