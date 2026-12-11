using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;

namespace BeamNG.Cad.Installer
{
    public static class RegistrationContract
    {
        public const string Clsid = "{CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60}";
        public const string ProgId = "BeamNG.Cad.MainSwAddIn";
        public const string ComponentId = "{0F7CD350-0A14-410A-AA97-2697CB2CCE4E}";
        public const string BackupRoot = @"SOFTWARE\BeamNG.cad\InstallerRegistration";
        public const string StatusRoot = @"SOFTWARE\BeamNG.cad\InstallerRegistrationStatus";
        public const int MaxJsonChars = 524288;
        public static readonly string[] MachineRoots = {
            @"Software\Classes\CLSID\" + Clsid,
            @"Software\Classes\" + ProgId,
            @"SOFTWARE\SolidWorks\Addins\" + Clsid
        };
        public static readonly string[] UserRoots = {
            // HKU\<SID>_Classes is the loaded backing hive for this user's
            // HKU\<SID>\Software\Classes OS link. Only this fixed SID is used.
            @"CLSID\" + Clsid,
            ProgId
        };

        // Restrict HKU access to an actual interactive account SID. Never open SYSTEM's HKCU,
        // service/app-pool SIDs, an arbitrary supplied hive, or an unloaded user profile.
        public static string UserSid(string value)
        {
            if (value == null || !Regex.IsMatch(value, @"^S-1-(5-21-\d+-\d+-\d+-\d+|12-1-\d+-\d+-\d+-\d+)$")) return "";
            foreach (string part in value.Substring(4).Split('-'))
            {
                uint number;
                if (!uint.TryParse(part, NumberStyles.None, CultureInfo.InvariantCulture, out number)
                    || number.ToString(CultureInfo.InvariantCulture) != part) return "";
            }
            return value;
        }

        public static void Require(bool condition, string message)
        {
            if (!condition) throw new InvalidDataException(message);
        }

        public static bool IsId(string value)
        {
            Guid id;
            return value != null && Guid.TryParseExact(value, "D", out id) && id != Guid.Empty;
        }

        public static string Id() { return Guid.NewGuid().ToString("D"); }

        public static void ValidateAssembly(string identity, string version, string target)
        {
            Require(identity != null && identity.Length < 1024 && version != null && version.Length < 64,
                "Invalid authored assembly identity.");
            var name = new AssemblyName(identity); // Parses metadata text only; never loads an assembly.
            Require(name.Name == "beamng.cad" && name.Version != null && name.Version.ToString() == version,
                "Unexpected authored assembly identity.");
            Require(target != null && target.Length < 32768 && !target.Contains("\0")
                && Regex.IsMatch(target, @"^[A-Za-z]:\\")
                && string.Equals(target.Substring(target.LastIndexOf('\\') + 1), "beamng.cad.dll", StringComparison.OrdinalIgnoreCase),
                "Invalid resolved add-in file target.");
        }

        public static GroupSnapshot DesiredMachine(string identity, string version, string target)
        {
            ValidateAssembly(identity, version, target);
            var group = GroupSnapshot.Empty("machine", "");
            var clsid = new RegistryNode();
            clsid.Set("", RegistryDatum.String(ProgId));
            var server = clsid.Child("InprocServer32");
            server.Set("", RegistryDatum.String("mscoree.dll"));
            server.Set("ThreadingModel", RegistryDatum.String("Both"));
            foreach (RegistryNode node in new[] { server, server.Child(version) })
            {
                node.Set("Class", RegistryDatum.String(ProgId));
                node.Set("Assembly", RegistryDatum.String(identity));
                node.Set("RuntimeVersion", RegistryDatum.String("v4.0.30319"));
                node.Set("CodeBase", RegistryDatum.String("file:///" + target));
            }
            clsid.Child("Implemented Categories").Child("{62C8FE65-4EBB-45E7-B440-6E39B2CDBF29}");
            clsid.Child("ProgId").Set("", RegistryDatum.String(ProgId));
            var progid = new RegistryNode();
            progid.Set("", RegistryDatum.String(ProgId));
            progid.Child("CLSID").Set("", RegistryDatum.String(Clsid));
            var addin = new RegistryNode();
            addin.Set("", new RegistryDatum { Kind = 4, Number = 0 });
            addin.Set("Title", RegistryDatum.String("beamng.cad"));
            addin.Set("Description", RegistryDatum.String("Prepare CAD selections and generate BeamNG static frame mods"));
            group.Keys = new[] { clsid, progid, addin };
            return group;
        }
    }

    [DataContract]
    public sealed class RegistryDatum
    {
        [DataMember] public int Kind;
        [DataMember(EmitDefaultValue = false)] public string Text;
        [DataMember(EmitDefaultValue = false)] public string[] Strings;
        [DataMember(EmitDefaultValue = false)] public byte[] Bytes;
        [DataMember] public long Number;
        public static RegistryDatum String(string value) { return new RegistryDatum { Kind = 1, Text = value }; }
        public void Validate()
        {
            bool valid = (Kind == 1 || Kind == 2) ? Text != null && Text.Length <= 32768 && Strings == null && Bytes == null && Number == 0
                : Kind == 7 ? Strings != null && Strings.Length <= 1024 && Strings.All(s => s != null && s.Length <= 32768) && Text == null && Bytes == null && Number == 0
                : (Kind == 0 || Kind == 3) ? Bytes != null && Bytes.Length <= 65536 && Text == null && Strings == null && Number == 0
                : Kind == 4 ? Number >= int.MinValue && Number <= int.MaxValue && Text == null && Strings == null && Bytes == null
                : Kind == 11 && Text == null && Strings == null && Bytes == null;
            RegistrationContract.Require(valid, "Unsupported or malformed registry value.");
        }
        public bool Same(RegistryDatum other)
        {
            return other != null && Kind == other.Kind && Text == other.Text && Number == other.Number
                && ((Strings == null && other.Strings == null) || (Strings != null && other.Strings != null && Strings.SequenceEqual(other.Strings)))
                && ((Bytes == null && other.Bytes == null) || (Bytes != null && other.Bytes != null && Bytes.SequenceEqual(other.Bytes)));
        }
    }

    [DataContract]
    public sealed class NamedValue
    {
        [DataMember] public string Name;
        [DataMember] public RegistryDatum Value;
    }

    [DataContract]
    public sealed class NamedNode
    {
        [DataMember] public string Name;
        [DataMember] public RegistryNode Node;
    }

    [DataContract]
    public sealed class RegistryNode
    {
        [DataMember] public List<NamedValue> Values = new List<NamedValue>();
        [DataMember] public List<NamedNode> Children = new List<NamedNode>();
        public RegistryNode Child(string name)
        {
            var child = Children.FirstOrDefault(c => string.Equals(c.Name, name, StringComparison.OrdinalIgnoreCase));
            if (child == null) { child = new NamedNode { Name = name, Node = new RegistryNode() }; Children.Add(child); }
            return child.Node;
        }
        public RegistryNode Find(string name) { return Children.FirstOrDefault(c => string.Equals(c.Name, name, StringComparison.OrdinalIgnoreCase))?.Node; }
        public RegistryDatum Value(string name) { return Values.FirstOrDefault(v => string.Equals(v.Name, name, StringComparison.OrdinalIgnoreCase))?.Value; }
        public void Set(string name, RegistryDatum value)
        {
            Values.RemoveAll(v => string.Equals(v.Name, name, StringComparison.OrdinalIgnoreCase));
            Values.Add(new NamedValue { Name = name, Value = value });
        }
        internal void Validate(int depth, ref int nodes, ref int values)
        {
            RegistrationContract.Require(depth <= 16 && ++nodes <= 128 && Values != null && Children != null,
                "Registry snapshot exceeds its structural limit.");
            RegistrationContract.Require(Values.Count <= 1024 && Children.Count <= 128,
                "Registry snapshot exceeds its entry limit.");
            var valueNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var value in Values)
            {
                RegistrationContract.Require(value != null && value.Name != null && value.Name.Length <= 16383
                    && !value.Name.Contains("\0") && valueNames.Add(value.Name) && value.Value != null && ++values <= 1024,
                    "Invalid registry value name.");
                value.Value.Validate();
            }
            var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var child in Children)
            {
                RegistrationContract.Require(child != null && !string.IsNullOrEmpty(child.Name) && child.Name.Length <= 255
                    && !child.Name.Contains("\\") && !child.Name.Contains("\0") && names.Add(child.Name) && child.Node != null,
                    "Invalid registry child name.");
                child.Node.Validate(depth + 1, ref nodes, ref values);
            }
        }

        // Missing keys/values are acceptable for repair. Any extra or changed value is foreign.
        internal static bool Subset(RegistryNode actual, RegistryNode expected)
        {
            if (actual == null) return true;
            if (expected == null) return false;
            return actual.Values.All(v => v.Value.Same(expected.Value(v.Name)))
                && actual.Children.All(c => Subset(c.Node, expected.Find(c.Name)));
        }

        // A failed write can leave a mixture of the before/after trees. Rollback restores only
        // such a mixture; a newly written foreign value preserves the entire ownership group.
        internal static bool Between(RegistryNode actual, RegistryNode before, RegistryNode after)
        {
            if (actual == null) return true;
            if (before == null && after == null) return false;
            return actual.Values.All(v => v.Value.Same(before?.Value(v.Name)) || v.Value.Same(after?.Value(v.Name)))
                && actual.Children.All(c => Between(c.Node, before?.Find(c.Name), after?.Find(c.Name)));
        }
    }

    [DataContract]
    public sealed class GroupSnapshot
    {
        [DataMember] public string Scope;
        [DataMember] public string Sid;
        [DataMember] public RegistryNode[] Keys;
        public static GroupSnapshot Empty(string scope, string sid)
        {
            return new GroupSnapshot { Scope = scope, Sid = sid, Keys = new RegistryNode[scope == "machine" ? 3 : 2] };
        }
        public bool IsEmpty { get { return Keys.All(k => k == null); } }
        public void Validate()
        {
            RegistrationContract.Require(Scope == "machine" || Scope == "user", "Unknown registration scope.");
            RegistrationContract.Require(Scope == "machine" ? Sid == "" : Sid != "" && RegistrationContract.UserSid(Sid) == Sid,
                "Invalid registration SID.");
            RegistrationContract.Require(Keys != null && Keys.Length == (Scope == "machine" ? 3 : 2), "Invalid fixed registry roots.");
            int nodes = 0, values = 0;
            foreach (var key in Keys) key?.Validate(0, ref nodes, ref values);
        }
        public bool SubsetOf(GroupSnapshot expected)
        {
            return expected != null && Scope == expected.Scope && Sid == expected.Sid && Keys.Length == expected.Keys.Length
                && Keys.Select((key, index) => RegistryNode.Subset(key, expected.Keys[index])).All(b => b);
        }
        public bool Same(GroupSnapshot other) { return SubsetOf(other) && other.SubsetOf(this); }
        public bool Between(GroupSnapshot before, GroupSnapshot after)
        {
            return before != null && after != null && Scope == before.Scope && Sid == before.Sid && Scope == after.Scope && Sid == after.Sid
                && Keys.Select((key, index) => RegistryNode.Between(key, before.Keys[index], after.Keys[index])).All(b => b);
        }
    }

    [DataContract]
    public sealed class RegistrationPlan
    {
        [DataMember] public int Version = 1;
        [DataMember] public string TransactionId;
        [DataMember] public string Operation;
        [DataMember] public string ProductCode;
        [DataMember] public string UserSid = "";
        [DataMember] public bool Upgrading;
        [DataMember] public bool Migrate;
        [DataMember] public bool Restore;
        [DataMember] public bool PreMachineMsiOwned;
        [DataMember] public GroupSnapshot PreMachine;
        [DataMember] public GroupSnapshot PreUser;
        [DataMember] public GroupSnapshot Desired;
        public void Validate()
        {
            RegistrationContract.Require(Version == 1 && RegistrationContract.IsId(TransactionId)
                && (Operation == "install" || Operation == "remove" || Operation == "noop"), "Unknown or malformed registration plan.");
            Guid product;
            RegistrationContract.Require(Guid.TryParse(ProductCode, out product) && product != Guid.Empty, "Invalid product identity.");
            RegistrationContract.Require(UserSid != null && (UserSid == "" || RegistrationContract.UserSid(UserSid) == UserSid), "Invalid initiating SID.");
            if (Operation == "noop") return;
            RegistrationContract.Require(PreMachine != null && PreMachine.Scope == "machine", "Missing machine preimage.");
            PreMachine.Validate();
            if (PreUser != null)
            {
                PreUser.Validate();
                RegistrationContract.Require(PreUser.Scope == "user" && PreUser.Sid == UserSid, "User preimage is not bound to the initiating SID.");
            }
            if (Operation == "install")
            {
                RegistrationContract.Require(Desired != null && Desired.Scope == "machine", "Missing desired registration.");
                Desired.Validate();
            }
        }
    }

    [DataContract]
    public sealed class Ownership
    {
        [DataMember] public string ProductCode;
        [DataMember] public GroupSnapshot Expected;
    }

    [DataContract]
    public sealed class UserState
    {
        [DataMember] public string Sid;
        [DataMember] public string ArchiveId;
        [DataMember] public Ownership Ownership;
    }

    [DataContract]
    public sealed class BackupState
    {
        [DataMember] public int Version = 1;
        [DataMember] public string MachineArchiveId;
        [DataMember] public Ownership Machine;
        [DataMember] public List<UserState> Users = new List<UserState>();
        public UserState User(string sid, bool create)
        {
            var user = Users.FirstOrDefault(u => u.Sid == sid);
            if (user == null && create) { user = new UserState { Sid = sid }; Users.Add(user); }
            return user;
        }
        public void Validate()
        {
            RegistrationContract.Require(Version == 1 && Users != null && Users.Count <= 64
                && (MachineArchiveId == null || RegistrationContract.IsId(MachineArchiveId)), "Unknown or malformed backup state.");
            ValidateOwnership(Machine, "machine", "");
            var sids = new HashSet<string>(StringComparer.Ordinal);
            foreach (var user in Users)
            {
                RegistrationContract.Require(user != null && user.Sid != "" && RegistrationContract.UserSid(user.Sid) == user.Sid
                    && sids.Add(user.Sid) && (user.ArchiveId == null || RegistrationContract.IsId(user.ArchiveId)), "Malformed user backup state.");
                ValidateOwnership(user.Ownership, "user", user.Sid);
            }
        }
        private static void ValidateOwnership(Ownership owner, string scope, string sid)
        {
            if (owner == null) return;
            Guid id;
            RegistrationContract.Require(Guid.TryParse(owner.ProductCode, out id) && id != Guid.Empty && owner.Expected != null,
                "Invalid ownership record.");
            owner.Expected.Validate();
            RegistrationContract.Require(owner.Expected.Scope == scope && owner.Expected.Sid == sid, "Ownership scope mismatch.");
        }
    }

    [DataContract]
    public sealed class Archive
    {
        [DataMember] public int Version = 1;
        [DataMember] public string Id;
        [DataMember] public GroupSnapshot Snapshot;
        public void Validate()
        {
            RegistrationContract.Require(Version == 1 && RegistrationContract.IsId(Id) && Snapshot != null, "Unknown or malformed backup archive.");
            Snapshot.Validate();
        }
    }

    [DataContract]
    public sealed class Journal
    {
        [DataMember] public int Version = 1;
        [DataMember] public string Id;
        [DataMember] public string UserSid;
        [DataMember] public BackupState BeforeState;
        [DataMember] public GroupSnapshot BeforeMachine;
        [DataMember] public GroupSnapshot AfterMachine;
        [DataMember] public GroupSnapshot BeforeUser;
        [DataMember] public GroupSnapshot AfterUser;
        public void Validate()
        {
            RegistrationContract.Require(Version == 1 && RegistrationContract.IsId(Id) && BeforeState != null
                && BeforeMachine != null && AfterMachine != null && UserSid != null, "Unknown or malformed rollback journal.");
            BeforeState.Validate(); BeforeMachine.Validate(); AfterMachine.Validate();
            RegistrationContract.Require(BeforeMachine.Scope == "machine" && AfterMachine.Scope == "machine", "Invalid rollback machine scope.");
            RegistrationContract.Require((BeforeUser == null) == (AfterUser == null), "Incomplete user rollback group.");
            if (BeforeUser != null)
            {
                BeforeUser.Validate(); AfterUser.Validate();
                RegistrationContract.Require(BeforeUser.Scope == "user" && AfterUser.Scope == "user"
                    && BeforeUser.Sid == UserSid && AfterUser.Sid == UserSid, "Invalid rollback user scope.");
            }
        }
    }

    public static class JsonData
    {
        private static DataContractJsonSerializer Serializer<T>()
        {
            return new DataContractJsonSerializer(typeof(T), new DataContractJsonSerializerSettings { MaxItemsInObjectGraph = 32768 });
        }
        public static string Write<T>(T value)
        {
            using (var stream = new MemoryStream())
            {
                Serializer<T>().WriteObject(stream, value);
                RegistrationContract.Require(stream.Length <= RegistrationContract.MaxJsonChars, "Registration data exceeds its byte limit.");
                var json = Encoding.UTF8.GetString(stream.ToArray());
                RegistrationContract.Require(json.Length <= RegistrationContract.MaxJsonChars, "Registration data exceeds its size limit.");
                return json;
            }
        }
        public static T Read<T>(string json)
        {
            RegistrationContract.Require(json != null && json.Length > 0 && json.Length <= RegistrationContract.MaxJsonChars,
                "Registration data exceeds its size limit.");
            byte[] data = Encoding.UTF8.GetBytes(json);
            RegistrationContract.Require(data.Length <= RegistrationContract.MaxJsonChars, "Registration data exceeds its byte limit.");
            var quotas = new XmlDictionaryReaderQuotas { MaxDepth = 128, MaxArrayLength = 65536,
                MaxStringContentLength = 131072, MaxBytesPerRead = 4096, MaxNameTableCharCount = 32768 };
            using (var reader = JsonReaderWriterFactory.CreateJsonReader(data, quotas))
                return (T)Serializer<T>().ReadObject(reader);
        }
        public static T Clone<T>(T value) { return Read<T>(Write(value)); }
    }
}
