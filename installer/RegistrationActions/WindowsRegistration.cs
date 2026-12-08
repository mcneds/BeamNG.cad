using System;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

namespace BeamNG.Cad.Installer
{
    public sealed class WindowsRegistrationRegistry : IRegistrationRegistry
    {
        private const int ReadKey = 0x20019;
        private const int WriteKey = 0x20006;
        private const int DeleteKey = 0x10000;
        private const int Wow64 = 0x100;
        private const int OpenLink = 8;

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "RegOpenKeyExW")]
        private static extern int RegOpenKeyEx(SafeRegistryHandle key, string subkey, int options, int access, out SafeRegistryHandle result);

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "RegCreateKeyExW")]
        private static extern int RegCreateKeyEx(SafeRegistryHandle key, string subkey, int reserved, string keyClass,
            int options, int access, IntPtr security, out SafeRegistryHandle result, out int disposition);

        [DllImport("ntdll.dll")]
        private static extern int NtDeleteKey(SafeRegistryHandle key);

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "RegQueryValueExW")]
        private static extern int RegQueryValueEx(SafeRegistryHandle key, string name, IntPtr reserved, out uint type,
            IntPtr data, ref uint bytes);

        [StructLayout(LayoutKind.Sequential)]
        private struct SecurityAttributes
        {
            public int Length;
            public IntPtr Descriptor;
            public int InheritHandle;
        }

        internal static RegistryKey OpenHive(RegistryHive hive)
        {
            RegistrationContract.Require(hive == RegistryHive.LocalMachine || hive == RegistryHive.Users,
                "Unsupported registration hive.");
            using (var predefined = RegistryKey.OpenBaseKey(hive, RegistryView.Registry64))
            {
                // In .NET Framework, Handle on an OpenBaseKey wrapper reopens the
                // predefined root with READ | WRITE. Immediate MSI planning runs as
                // the initiating user, so that fails before even a read-only capture.
                // Open it read-only first; the non-system wrapper uses its existing
                // handle for the no-follow, per-segment native operations below.
                var root = predefined.OpenSubKey(string.Empty, false);
                if (root == null) throw new IOException("Cannot open the fixed registration hive for reading.");
                return root;
            }
        }

        public bool UserHiveAvailable(string sid)
        {
            if (RegistrationContract.UserSid(sid) != sid || sid == "") return false;
            using (var users = OpenHive(RegistryHive.Users))
            using (var user = OpenSingle(users, sid, false))
            using (var classes = OpenSingle(users, sid + "_Classes", false)) return user != null && classes != null;
        }

        internal static RegistryKey OpenSingle(RegistryKey parent, string name, bool writable, bool deletion = false)
        {
            RegistrationContract.Require(!string.IsNullOrEmpty(name) && !name.Contains("\\") && !name.Contains("\0"), "Invalid fixed registry segment.");
            SafeRegistryHandle handle;
            int error = RegOpenKeyEx(parent.Handle, name, OpenLink, ReadKey | (writable ? WriteKey : 0) | (deletion ? DeleteKey : 0) | Wow64, out handle);
            if (error == 2) { handle?.Dispose(); return null; }
            if (error != 0) { handle?.Dispose(); throw new Win32Exception(error, "Cannot access a fixed registration key."); }
            var key = RegistryKey.FromHandle(handle, RegistryView.Registry64);
            try
            {
                // REG_LINK is never a supported registration value. OPEN_LINK prevents a
                // developer-created symbolic link redirecting this fixed-root operation.
                uint type, bytes = 0;
                int query = RegQueryValueEx(key.Handle, "SymbolicLinkValue", IntPtr.Zero, out type, IntPtr.Zero, ref bytes);
                if (query == 0 && type == 6)
                    throw new InvalidDataException("Registry links or unknown value types are not supported.");
                if (query != 0 && query != 2) throw new Win32Exception(query, "Cannot verify a fixed registry key's type.");
                return key;
            }
            catch { key.Dispose(); throw; }
        }

        internal static RegistryKey CreateSingle(RegistryKey parent, string name, RegistrySecurity security, out bool created)
        {
            RegistrationContract.Require(!string.IsNullOrEmpty(name) && !name.Contains("\\") && !name.Contains("\0"), "Invalid fixed registry segment.");
            IntPtr descriptor = IntPtr.Zero, attributes = IntPtr.Zero;
            try
            {
                if (security != null)
                {
                    byte[] bytes = security.GetSecurityDescriptorBinaryForm();
                    descriptor = Marshal.AllocHGlobal(bytes.Length); Marshal.Copy(bytes, 0, descriptor, bytes.Length);
                    var value = new SecurityAttributes { Length = Marshal.SizeOf(typeof(SecurityAttributes)), Descriptor = descriptor };
                    attributes = Marshal.AllocHGlobal(value.Length); Marshal.StructureToPtr(value, attributes, false);
                }
                SafeRegistryHandle handle; int disposition;
                int error = RegCreateKeyEx(parent.Handle, name, 0, null, OpenLink, ReadKey | WriteKey | Wow64, attributes, out handle, out disposition);
                if (error != 0) { handle?.Dispose(); throw new Win32Exception(error, "Cannot create a fixed registration key."); }
                created = disposition == 1;
                if (created) return RegistryKey.FromHandle(handle, RegistryView.Registry64);
                // Keep OPEN_LINK on create as well as open. For an existing leaf, additionally
                // reopen and validate its type before using any returned handle for a write.
                handle.Dispose();
                var existing = OpenSingle(parent, name, true);
                if (existing == null) throw new IOException("Registry key changed during creation.");
                return existing;
            }
            finally
            {
                if (attributes != IntPtr.Zero) Marshal.FreeHGlobal(attributes);
                if (descriptor != IntPtr.Zero) Marshal.FreeHGlobal(descriptor);
            }
        }

        internal static RegistryKey OpenChain(RegistryKey parent, string path, bool writable, bool create, RegistrySecurity finalSecurity = null)
        {
            RegistryKey owned = null;
            try
            {
                string[] parts = path.Split('\\');
                for (int i = 0; i < parts.Length; i++)
                {
                    string part = parts[i];
                    RegistryKey next = OpenSingle(owned ?? parent, part, writable);
                    bool created;
                    if (next == null && create) next = CreateSingle(owned ?? parent, part, i == parts.Length - 1 ? finalSecurity : null, out created);
                    owned?.Dispose(); owned = next;
                    if (owned == null) return null;
                }
                var result = owned; owned = null; return result;
            }
            finally { owned?.Dispose(); }
        }

        private static RegistryKey OpenBase(string scope, string sid, bool writable)
        {
            if (scope == "machine") return OpenHive(RegistryHive.LocalMachine);
            RegistrationContract.Require(scope == "user" && sid != "" && RegistrationContract.UserSid(sid) == sid,
                "Invalid initiating user hive.");
            using (var users = OpenHive(RegistryHive.Users))
            {
                using (var user = OpenSingle(users, sid, false))
                    if (user == null) throw new InvalidOperationException("The initiating user's hive is not loaded.");
                var hive = OpenSingle(users, sid + "_Classes", writable);
                if (hive == null) throw new InvalidOperationException("The initiating user's hive is not loaded.");
                return hive;
            }
        }

        public GroupSnapshot Capture(string scope, string sid)
        {
            var result = GroupSnapshot.Empty(scope, sid);
            result.Validate();
            using (var hive = OpenBase(scope, sid, false))
            {
                var roots = scope == "machine" ? RegistrationContract.MachineRoots : RegistrationContract.UserRoots;
                int nodes = 0, values = 0;
                for (int i = 0; i < roots.Length; i++)
                    using (var key = OpenChain(hive, roots[i], false, false))
                        if (key != null) result.Keys[i] = ReadTree(key, 0, ref nodes, ref values);
            }
            result.Validate();
            JsonData.Write(result); // Enforce the aggregate serialization bound before planning writes.
            return result;
        }

        private static RegistryNode ReadTree(RegistryKey key, int depth, ref int nodes, ref int values)
        {
            RegistrationContract.Require(depth <= 16 && ++nodes <= 128, "Registration subtree exceeds the backup limit.");
            RegistrationContract.Require(key.ValueCount <= 1024 && key.SubKeyCount <= 128, "Registration subtree exceeds the entry limit.");
            var node = new RegistryNode();
            foreach (string name in key.GetValueNames())
            {
                RegistrationContract.Require(++values <= 1024, "Registration value count exceeds the backup limit.");
                uint rawType, byteCount = 0;
                int query = RegQueryValueEx(key.Handle, name, IntPtr.Zero, out rawType, IntPtr.Zero, ref byteCount);
                if (query != 0) throw new Win32Exception(query, "Cannot size a registration value.");
                RegistrationContract.Require(byteCount <= 131072, "Registration value exceeds the backup byte limit.");
                var kind = key.GetValueKind(name);
                object value = key.GetValue(name, null, RegistryValueOptions.DoNotExpandEnvironmentNames);
                var datum = new RegistryDatum { Kind = (int)kind };
                switch (kind)
                {
                    case RegistryValueKind.None: datum.Kind = 0; datum.Bytes = (byte[])value; break;
                    case RegistryValueKind.Binary: datum.Bytes = (byte[])value; break;
                    case RegistryValueKind.String:
                    case RegistryValueKind.ExpandString: datum.Text = (string)value; break;
                    case RegistryValueKind.MultiString: datum.Strings = (string[])value; break;
                    case RegistryValueKind.DWord: datum.Number = (int)value; break;
                    case RegistryValueKind.QWord: datum.Number = (long)value; break;
                    default: throw new InvalidDataException("Unsupported registry value type; no registration was changed.");
                }
                datum.Validate(); node.Set(name, datum);
            }
            foreach (string name in key.GetSubKeyNames())
                using (var child = OpenSingle(key, name, false))
                {
                    if (child == null) throw new IOException("Registration changed while being captured.");
                    node.Children.Add(new NamedNode { Name = name, Node = ReadTree(child, depth + 1, ref nodes, ref values) });
                }
            return node;
        }

        public void Replace(GroupSnapshot snapshot)
        {
            snapshot.Validate();
            using (var hive = OpenBase(snapshot.Scope, snapshot.Sid, true))
            {
                string[] roots = snapshot.Scope == "machine" ? RegistrationContract.MachineRoots : RegistrationContract.UserRoots;
                for (int i = 0; i < roots.Length; i++)
                {
                    int separator = roots[i].LastIndexOf('\\');
                    string parentPath = separator < 0 ? null : roots[i].Substring(0, separator), leaf = roots[i].Substring(separator + 1);
                    using (var parent = parentPath == null ? null : OpenChain(hive, parentPath, true, snapshot.Keys[i] != null))
                    {
                        if (parentPath != null && parent == null) continue;
                        DeleteTree(parent ?? hive, leaf, 0);
                        if (snapshot.Keys[i] != null)
                        {
                            bool created;
                            using (var key = CreateSingle(parent ?? hive, leaf, null, out created))
                            {
                                RegistrationContract.Require(created, "A registration key appeared during replacement; its values were preserved.");
                                WriteTree(key, snapshot.Keys[i]);
                            }
                        }
                    }
                }
            }
        }

        private static void DeleteTree(RegistryKey parent, string name, int depth)
        {
            RegistrationContract.Require(depth <= 16, "Registration changed beyond the transaction limit.");
            using (var key = OpenSingle(parent, name, true, true))
            {
                if (key == null) return;
                foreach (string child in key.GetSubKeyNames()) DeleteTree(key, child, depth + 1);
                DeleteOpenedKey(key);
            }
        }

        internal static void DeleteOpenedKey(RegistryKey key)
        {
            // Delete the exact validated handle. RegistryKey.DeleteSubKey would reopen by
            // name and could follow a user-created replacement link during that second open.
            int status = NtDeleteKey(key.Handle);
            if (status != 0) throw new IOException("Native deletion of a verified registry key failed (0x" + status.ToString("X8") + ").");
        }

        private static void WriteTree(RegistryKey key, RegistryNode node)
        {
            foreach (var value in node.Values)
            {
                var data = value.Value;
                object stored = (data.Kind == 1 || data.Kind == 2) ? (object)data.Text
                    : data.Kind == 7 ? data.Strings : (data.Kind == 0 || data.Kind == 3) ? data.Bytes
                    : data.Kind == 4 ? (object)(int)data.Number : data.Number;
                key.SetValue(value.Name, stored, data.Kind == 0 ? RegistryValueKind.None : (RegistryValueKind)data.Kind);
            }
            foreach (var child in node.Children)
            {
                bool created;
                using (var keyChild = CreateSingle(key, child.Name, null, out created))
                {
                    RegistrationContract.Require(created, "A registration child appeared during replacement; its values were preserved.");
                    WriteTree(keyChild, child.Node);
                }
            }
            key.Flush();
        }
    }

    public sealed class WindowsRegistrationBackups : IRegistrationBackups
    {
        private static readonly SecurityIdentifier SystemSid = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);
        private static readonly SecurityIdentifier AdminSid = new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null);

        private static RegistrySecurity Security(bool publicRead)
        {
            var security = new RegistrySecurity();
            security.SetAccessRuleProtection(true, false);
            security.SetOwner(AdminSid);
            foreach (var sid in new[] { SystemSid, AdminSid })
                security.AddAccessRule(new RegistryAccessRule(sid, RegistryRights.FullControl, InheritanceFlags.ContainerInherit,
                    PropagationFlags.None, AccessControlType.Allow));
            if (publicRead)
                security.AddAccessRule(new RegistryAccessRule(new SecurityIdentifier(WellKnownSidType.BuiltinUsersSid, null),
                    RegistryRights.ReadKey, InheritanceFlags.ContainerInherit, PropagationFlags.None, AccessControlType.Allow));
            return security;
        }

        private static void VerifyProtection(RegistryKey key, bool root, bool publicRead = false)
        {
            var security = key.GetAccessControl(AccessControlSections.Access | AccessControlSections.Owner);
            var owner = (SecurityIdentifier)security.GetOwner(typeof(SecurityIdentifier));
            RegistrationContract.Require((owner == SystemSid || owner == AdminSid) && (!root || security.AreAccessRulesProtected),
                "Backup registry ownership/protection is invalid.");
            foreach (RegistryAccessRule rule in security.GetAccessRules(true, true, typeof(SecurityIdentifier)))
                RegistrationContract.Require(rule.AccessControlType == AccessControlType.Deny
                    || rule.IdentityReference.Equals(SystemSid) || rule.IdentityReference.Equals(AdminSid)
                    || (publicRead && rule.IdentityReference.Equals(new SecurityIdentifier(WellKnownSidType.BuiltinUsersSid, null))
                        && (rule.RegistryRights & ~RegistryRights.ReadKey) == 0),
                    "Backup registry grants access outside administrators and SYSTEM.");
            if (key.GetValueNames().Any(n => key.GetValueKind(n) == RegistryValueKind.Unknown))
                throw new InvalidDataException("Backup registry contains an unsupported link/value.");
        }

        private static RegistryKey Root(bool create)
        {
            using (var machine = WindowsRegistrationRegistry.OpenHive(RegistryHive.LocalMachine))
            {
                var root = WindowsRegistrationRegistry.OpenChain(machine, RegistrationContract.BackupRoot, true, create, Security(false));
                if (root == null) return null;
                try { VerifyProtection(root, true); return root; }
                catch { root.Dispose(); throw; }
            }
        }

        private static string ReadData(string child)
        {
            using (var root = Root(false))
            {
                if (root == null) return null;
                using (var key = WindowsRegistrationRegistry.OpenChain(root, child, false, false))
                {
                    if (key == null) return null;
                    VerifyProtection(key, false);
                    RegistrationContract.Require(key.GetValueKind("Data") == RegistryValueKind.String, "Backup data has an invalid value type.");
                    return (string)key.GetValue("Data", null, RegistryValueOptions.DoNotExpandEnvironmentNames);
                }
            }
        }

        private static void WriteData(string child, string json, bool immutable)
        {
            RegistrationContract.Require(json != null && json.Length <= RegistrationContract.MaxJsonChars, "Backup exceeds its storage limit.");
            using (var root = Root(true))
            {
                int separator = child.LastIndexOf('\\');
                string parentPath = separator < 0 ? null : child.Substring(0, separator), leaf = child.Substring(separator + 1);
                using (var parent = parentPath == null ? null : WindowsRegistrationRegistry.OpenChain(root, parentPath, true, true))
                {
                    bool created;
                    using (var key = WindowsRegistrationRegistry.CreateSingle(parent ?? root, leaf, null, out created))
                    {
                        RegistrationContract.Require(!immutable || created, "An immutable archive or journal already exists.");
                        VerifyProtection(key, false);
                        key.SetValue("Data", json, RegistryValueKind.String); key.Flush();
                        RegistrationContract.Require((string)key.GetValue("Data") == json, "Backup persistence verification failed.");
                    }
                }
                root.Flush();
            }
        }

        public BackupState LoadState()
        {
            // Validate both fixed stores before persisting any journal/archive, including a
            // pre-existing status link or writable key planted before the first installation.
            using (var machine = WindowsRegistrationRegistry.OpenHive(RegistryHive.LocalMachine))
            using (var marker = WindowsRegistrationRegistry.OpenChain(machine, RegistrationContract.StatusRoot, false, false))
                if (marker != null) VerifyProtection(marker, true, true);
            string json = ReadData("State");
            if (json == null) return new BackupState();
            var state = JsonData.Read<BackupState>(json); state.Validate(); return state;
        }

        public void SaveState(BackupState state)
        {
            state.Validate(); WriteData("State", JsonData.Write(state), false);
            // This public-read hint is for the consent prompt only. Deferred restoration reads
            // and validates the protected state and archive, never this marker's contents.
            using (var machine = WindowsRegistrationRegistry.OpenHive(RegistryHive.LocalMachine))
            using (var marker = WindowsRegistrationRegistry.OpenChain(machine, RegistrationContract.StatusRoot, true, true, Security(true)))
            {
                VerifyProtection(marker, true, true);
                marker.SetValue("MachineBackup", state.MachineArchiveId == null ? 0 : 1, RegistryValueKind.DWord);
                foreach (var user in state.Users)
                    marker.SetValue("UserBackup_" + user.Sid, user.ArchiveId == null ? 0 : 1, RegistryValueKind.DWord);
            }
        }

        public static bool HasBackupHint(string sid)
        {
            try
            {
                using (var machine = WindowsRegistrationRegistry.OpenHive(RegistryHive.LocalMachine))
                using (var marker = WindowsRegistrationRegistry.OpenChain(machine, RegistrationContract.StatusRoot, false, false))
                    return marker != null && (Equals(marker.GetValue("MachineBackup"), 1)
                        || (sid != "" && RegistrationContract.UserSid(sid) == sid && Equals(marker.GetValue("UserBackup_" + sid), 1)));
            }
            catch (Exception) { return false; }
        }

        public void AppendArchive(Archive archive)
        {
            archive.Validate(); WriteData("Archives\\" + archive.Id, JsonData.Write(archive), true);
        }
        public Archive ReadArchive(string id)
        {
            RegistrationContract.Require(RegistrationContract.IsId(id), "Invalid archive reference.");
            var json = ReadData("Archives\\" + id);
            if (json == null) return null;
            var archive = JsonData.Read<Archive>(json); archive.Validate();
            RegistrationContract.Require(archive.Id == id, "Archive identity mismatch."); return archive;
        }
        public void WriteJournal(Journal journal)
        {
            journal.Validate(); WriteData("Transactions\\" + journal.Id, JsonData.Write(journal), true);
        }
        public Journal ReadJournal(string id)
        {
            RegistrationContract.Require(RegistrationContract.IsId(id), "Invalid journal reference.");
            string json = ReadData("Transactions\\" + id);
            if (json == null) return null;
            var journal = JsonData.Read<Journal>(json); journal.Validate(); return journal;
        }
        public void DeleteJournal(string id)
        {
            RegistrationContract.Require(RegistrationContract.IsId(id), "Invalid journal reference.");
            using (var root = Root(false))
            {
                if (root == null) return;
                using (var transactions = WindowsRegistrationRegistry.OpenSingle(root, "Transactions", true))
                {
                    if (transactions == null) return;
                    VerifyProtection(transactions, false);
                    // Journals have one value and no subtrees. Refuse an unexpected subtree.
                    using (var journal = WindowsRegistrationRegistry.OpenSingle(transactions, id, true, true))
                        if (journal != null)
                        {
                            VerifyProtection(journal, false);
                            RegistrationContract.Require(journal.SubKeyCount == 0, "Unexpected journal subtree.");
                            WindowsRegistrationRegistry.DeleteOpenedKey(journal);
                        }
                }
            }
        }
    }
}
