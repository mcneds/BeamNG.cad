using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BeamNG.Cad.Installer;

internal static class Program
{
    private const string Sid = "S-1-5-21-1-2-3-1001";
    private const string OtherSid = "S-1-5-21-1-2-3-1002";
    private const string Product = "{10C6B406-A6E6-401A-B109-3B18CD94E248}";
    private const string NewProduct = "{AA5C2D42-6168-40F9-A980-9F66D119743E}";
    private const string Identity = "beamng.cad, Version=1.0.0.0, Culture=neutral, PublicKeyToken=null";
    private static int passed;

    private static int Main()
    {
        try
        {
            Run("clean install and default uninstall", CleanInstall);
            Run("migration requires explicit consent", ConsentRequired);
            Run("typed snapshots and immutable developer archives", TypedMigration);
            Run("repair fills missing owned values and preserves original archives", Repair);
            Run("uninstall preserves entire changed machine and user groups", ForeignPreservation);
            Run("default uninstall keeps backups without restoring", DefaultNoRestore);
            Run("explicit restore reproduces both original groups", Restore);
            Run("upgrade suppresses restore and keeps archives through new install", Upgrade);
            Run("wrong initiating SID cannot migrate another user", WrongSidInstall);
            Run("wrong initiating SID during removal retains user backup", WrongSidRemove);
            Run("unloaded user hive is never loaded for restoration", UnavailableHive);
            Run("user hive disappearing before install refuses before writes", UnavailableInstall);
            Run("archive failure occurs before registration deletion", BackupFailure);
            Run("state failure occurs before registration deletion", StateFailure);
            Run("partial write rollback restores actual preimage", PartialWriteRollback);
            Run("rollback preserves a concurrent foreign group and retains journal", ForeignRollback);
            Run("legacy preimage archive differs from post-REP rollback preimage", LegacyPrePost);
            Run("failure before Apply leaves recovery to legacy MSI transaction", LegacyFailureBeforeApply);
            Run("legacy MSI ownership is not archived as developer registration", LegacyMsiOwnership);
            Run("unexpected post-REP values refuse migration", ChangedAfterPlanning);
            Run("unknown and malformed archive restoration is refused safely", InvalidArchive);
            Run("malformed state refuses install and permits file removal", InvalidState);
            Run("user archive cannot be restored into a different SID", WrongArchiveSid);
            Run("uninstall without matching product ownership preserves registration", WrongProduct);
            Run("no-op performs no registry or backup operations", Noop);
            Run("service SIDs and malformed snapshot roots are rejected", InvalidInputs);
            Run("other users' backup records survive repair and removal", OtherUserBackups);
            Run("race after backup persistence preserves changed group", RaceBeforeReplace);
            Run("unavailable rollback user retains complete journal", UnavailableRollback);
            Console.WriteLine("Registration engine: {0} substantive checks passed; no registry, MSI, add-in DLL or native application was executed.", passed);
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }

    private static void Run(string name, Action test)
    {
        try { test(); passed++; Console.WriteLine("PASS " + name); }
        catch (Exception error) { throw new Exception("FAIL " + name, error); }
    }
    private static void Check(bool condition, string message) { if (!condition) throw new Exception(message); }
    private static void Throws(Action action)
    {
        bool thrown = false; try { action(); } catch { thrown = true; }
        Check(thrown, "Expected a safe refusal.");
    }

    private static GroupSnapshot Developer(string scope, string sid)
    {
        var group = GroupSnapshot.Empty(scope, sid);
        var clsid = new RegistryNode();
        clsid.Child("InprocServer32").Set("CodeBase", RegistryDatum.String(@"file:///C:\Developer Build\missing add-in.dll"));
        clsid.Set("Environment", new RegistryDatum { Kind = 2, Text = @"%LOCALAPPDATA%\Developer Build\missing.dll" });
        clsid.Set("Multi", new RegistryDatum { Kind = 7, Strings = new[] { "alpha", "beta with spaces" } });
        clsid.Set("Binary", new RegistryDatum { Kind = 3, Bytes = new byte[] { 0, 1, 255 } });
        clsid.Set("None", new RegistryDatum { Kind = 0, Bytes = new byte[] { 4, 0, 8 } });
        clsid.Set("Dword", new RegistryDatum { Kind = 4, Number = int.MinValue });
        clsid.Set("Qword", new RegistryDatum { Kind = 11, Number = long.MinValue });
        clsid.Child("Retained empty child");
        group.Keys[0] = clsid;
        group.Keys[1] = new RegistryNode(); group.Keys[1].Set("", RegistryDatum.String("Developer program id"));
        if (scope == "machine") { group.Keys[2] = new RegistryNode(); group.Keys[2].Set("Developer", RegistryDatum.String("original")); }
        group.Validate(); return group;
    }

    private sealed class Fixture
    {
        public readonly MemoryRegistry Registry = new MemoryRegistry();
        public readonly MemoryBackups Backups = new MemoryBackups();
        public readonly List<string> Logs = new List<string>();
        public RegistrationEngine Engine { get { return new RegistrationEngine(Registry, Backups, Logs.Add); } }
        public Fixture(bool developer = false)
        {
            Registry.Set(GroupSnapshot.Empty("machine", "")); Registry.Set(GroupSnapshot.Empty("user", Sid));
            Registry.Set(GroupSnapshot.Empty("user", OtherSid));
            if (developer) { Registry.Set(Developer("machine", "")); Registry.Set(Developer("user", Sid)); }
        }
        public RegistrationPlan Plan(string operation = "install", bool msiOwned = false)
        {
            return new RegistrationPlan { TransactionId = RegistrationContract.Id(), ProductCode = Product, UserSid = Sid,
                Operation = operation, PreMachine = Registry.Capture("machine", ""),
                PreUser = Registry.Available ? Registry.Capture("user", Sid) : null, PreMachineMsiOwned = msiOwned,
                Desired = RegistrationContract.DesiredMachine(Identity, "1.0.0.0", @"C:\Program Files\BeamNG.cad\beamng.cad.dll") };
        }
        public RegistrationPlan Install(bool migrate = true)
        {
            var plan = Plan(); plan.Migrate = migrate; Engine.Apply(plan, Sid); Engine.Commit(plan); return plan;
        }
        public void Remove(bool restore)
        {
            var plan = Plan("remove", true); plan.Restore = restore; Engine.Apply(plan, Sid); Engine.Commit(plan);
        }
    }

    private sealed class MemoryRegistry : IRegistrationRegistry
    {
        private readonly Dictionary<string, GroupSnapshot> groups = new Dictionary<string, GroupSnapshot>();
        public bool Available = true;
        public int Writes;
        public bool PartialFailure;
        public readonly List<string> ReadSids = new List<string>();
        private static string Key(string scope, string sid) { return scope + ":" + sid; }
        public void Set(GroupSnapshot value) { groups[Key(value.Scope, value.Sid)] = JsonData.Clone(value); }
        public bool UserHiveAvailable(string sid) { ReadSids.Add(sid); return Available; }
        public GroupSnapshot Capture(string scope, string sid)
        {
            if (scope == "user") { ReadSids.Add(sid); if (!Available) throw new IOException("Hive not loaded"); }
            return JsonData.Clone(groups[Key(scope, sid)]);
        }
        public void Replace(GroupSnapshot value)
        {
            Writes++;
            if (PartialFailure)
            {
                PartialFailure = false;
                var partial = Capture(value.Scope, value.Sid);
                partial.Keys[0] = JsonData.Clone(value.Keys[0]); Set(partial);
                throw new IOException("Deliberate interrupted registry write");
            }
            Set(value);
        }
    }

    private sealed class MemoryBackups : IRegistrationBackups
    {
        public string State;
        public readonly Dictionary<string, string> Archives = new Dictionary<string, string>();
        public readonly Dictionary<string, string> Journals = new Dictionary<string, string>();
        public bool FailArchive, FailState;
        public int Calls;
        public Action OnSave;
        public BackupState LoadState() { Calls++; return State == null ? new BackupState() : JsonData.Read<BackupState>(State); }
        public void SaveState(BackupState state)
        {
            Calls++;
            if (FailState) { FailState = false; throw new IOException("Deliberate state persistence failure"); }
            State = JsonData.Write(state); OnSave?.Invoke();
        }
        public void AppendArchive(Archive archive)
        {
            Calls++;
            if (FailArchive) throw new IOException("Deliberate archive persistence failure");
            Archives.Add(archive.Id, JsonData.Write(archive));
        }
        public Archive ReadArchive(string id) { Calls++; return Archives.ContainsKey(id) ? JsonData.Read<Archive>(Archives[id]) : null; }
        public void WriteJournal(Journal journal) { Calls++; Journals.Add(journal.Id, JsonData.Write(journal)); }
        public Journal ReadJournal(string id) { Calls++; return Journals.ContainsKey(id) ? JsonData.Read<Journal>(Journals[id]) : null; }
        public void DeleteJournal(string id) { Calls++; Journals.Remove(id); }
    }

    private static void CleanInstall()
    {
        var f = new Fixture(); var plan = f.Install(false);
        Check(f.Registry.Capture("machine", "").Same(plan.Desired), "Canonical registration missing.");
        Check(f.Backups.Archives.Count == 0, "Empty state was incorrectly archived.");
        f.Remove(false); Check(f.Registry.Capture("machine", "").IsEmpty, "Owned registration not removed.");
    }
    private static void ConsentRequired()
    {
        var f = new Fixture(true); var before = f.Registry.Capture("machine", "");
        Throws(() => f.Engine.Apply(f.Plan(), Sid));
        Check(f.Registry.Writes == 0 && before.Same(f.Registry.Capture("machine", "")) && f.Backups.Archives.Count == 0,
            "Unconsented migration changed state.");
    }
    private static void TypedMigration()
    {
        var f = new Fixture(true); var machine = f.Registry.Capture("machine", ""); var user = f.Registry.Capture("user", Sid);
        f.Install(); var state = f.Backups.LoadState();
        Check(f.Backups.Archives.Count == 2, "Expected one immutable archive per displaced group.");
        Check(machine.Same(f.Backups.ReadArchive(state.MachineArchiveId).Snapshot), "Machine types/subtrees changed in backup.");
        Check(user.Same(f.Backups.ReadArchive(state.User(Sid, false).ArchiveId).Snapshot), "User types/subtrees changed in backup.");
        Check(f.Registry.Capture("user", Sid).IsEmpty, "User override still shadows MSI.");
        Throws(() => f.Backups.AppendArchive(f.Backups.ReadArchive(state.MachineArchiveId)));
    }
    private static void Repair()
    {
        var f = new Fixture(true); f.Install(); var originals = new Dictionary<string, string>(f.Backups.Archives);
        var partial = f.Registry.Capture("machine", ""); partial.Keys[1] = null;
        partial.Keys[0].Find("InprocServer32").Values.RemoveAll(v => v.Name == "CodeBase"); f.Registry.Set(partial);
        var repair = f.Plan("install", true); f.Engine.Apply(repair, Sid); f.Engine.Commit(repair);
        Check(f.Registry.Capture("machine", "").Same(repair.Desired), "Repair did not reconstruct missing owned registration.");
        Check(originals.Count == f.Backups.Archives.Count && originals.All(p => f.Backups.Archives[p.Key] == p.Value), "Repair replaced developer archives.");
    }
    private static void ForeignPreservation()
    {
        var f = new Fixture(true); f.Install();
        var foreign = f.Registry.Capture("machine", ""); foreign.Keys[0].Find("InprocServer32").Set("CodeBase", RegistryDatum.String(@"file:///C:\New Developer\new.dll"));
        f.Registry.Set(foreign); var user = Developer("user", Sid); f.Registry.Set(user); f.Remove(true);
        Check(f.Registry.Capture("machine", "").Same(foreign), "Uninstall deleted identical siblings of changed machine registration.");
        Check(f.Registry.Capture("user", Sid).Same(user), "Uninstall overwrote newer user registration.");
        Check(f.Backups.Archives.Count == 2, "Foreign conflict lost original backups.");
    }
    private static void DefaultNoRestore()
    {
        var f = new Fixture(true); f.Install(); var archives = new Dictionary<string, string>(f.Backups.Archives); f.Remove(false);
        Check(f.Registry.Capture("machine", "").IsEmpty && f.Registry.Capture("user", Sid).IsEmpty, "Default uninstall restored without opt-in.");
        Check(archives.All(p => f.Backups.Archives[p.Key] == p.Value), "Default uninstall removed backup data.");
    }
    private static void Restore()
    {
        var f = new Fixture(true); var machine = f.Registry.Capture("machine", ""); var user = f.Registry.Capture("user", Sid); f.Install(); f.Remove(true);
        Check(f.Registry.Capture("machine", "").Same(machine) && f.Registry.Capture("user", Sid).Same(user), "Explicit restoration lost original typed groups.");
        Check(f.Backups.Archives.Count == 2, "Restoration consumed immutable backup archives.");
    }
    private static void Upgrade()
    {
        var f = new Fixture(true); f.Install(); var state = f.Backups.State;
        var next = f.Plan("install", true); next.ProductCode = NewProduct;
        var remove = f.Plan("remove", true); remove.Upgrading = true; remove.Restore = true;
        f.Engine.Apply(remove, Sid); f.Engine.Commit(remove);
        Check(f.Registry.Capture("machine", "").IsEmpty && f.Registry.Capture("user", Sid).IsEmpty, "Upgrade restored developer registration.");
        f.Engine.Apply(next, Sid); f.Engine.Commit(next);
        Check(f.Backups.Archives.Count == 2 && f.Backups.LoadState().Machine.ProductCode == NewProduct, "Upgrade lost archives or current ownership.");
    }
    private static void WrongSidInstall()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true;
        Throws(() => f.Engine.Apply(plan, OtherSid));
        Check(f.Registry.Writes == 0 && f.Backups.Archives.Count == 0, "Wrong MSI SID migrated registration.");
    }
    private static void WrongSidRemove()
    {
        var f = new Fixture(true); f.Install(); f.Registry.ReadSids.Clear();
        var plan = f.Plan("remove", true); plan.Restore = true; f.Registry.ReadSids.Clear(); f.Engine.Apply(plan, OtherSid);
        Check(f.Registry.ReadSids.Count == 0, "Mismatched deferred SID opened a user hive.");
        Check(f.Backups.LoadState().User(Sid, false).ArchiveId != null, "Mismatched SID lost user archive reference.");
        Check(f.Registry.Capture("user", Sid).IsEmpty, "Mismatched SID restored original user registration.");
    }
    private static void UnavailableHive()
    {
        var f = new Fixture(true); f.Install(); var plan = f.Plan("remove", true); plan.Restore = true; f.Registry.Available = false;
        f.Engine.Apply(plan, Sid); Check(f.Backups.LoadState().User(Sid, false).ArchiveId != null, "Unavailable user archive was lost.");
        Check(f.Registry.Capture("machine", "").Same(Developer("machine", "")), "Unavailable user blocked independent machine restoration.");
    }
    private static void UnavailableInstall()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true; f.Registry.Available = false;
        Throws(() => f.Engine.Apply(plan, Sid));
        Check(f.Registry.Writes == 0 && f.Backups.Calls == 0, "Unavailable user left a shadowing override after successful machine migration.");
    }
    private static void BackupFailure()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true; f.Backups.FailArchive = true;
        Throws(() => f.Engine.Apply(plan, Sid));
        Check(f.Registry.Writes == 0, "Registration deleted before archive persistence.");
        f.Engine.Rollback(plan, Sid); Check(f.Registry.Capture("machine", "").Same(plan.PreMachine), "Backup failure rollback changed original.");
    }
    private static void StateFailure()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true; f.Backups.FailState = true;
        Throws(() => f.Engine.Apply(plan, Sid)); Check(f.Registry.Writes == 0, "Registry changed before ownership persistence.");
        f.Engine.Rollback(plan, Sid); Check(f.Backups.Archives.Count == 2, "Rollback discarded already-written immutable archives.");
    }
    private static void PartialWriteRollback()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true; f.Registry.PartialFailure = true;
        Throws(() => f.Engine.Apply(plan, Sid)); f.Engine.Rollback(plan, Sid);
        Check(f.Registry.Capture("machine", "").Same(plan.PreMachine) && f.Registry.Capture("user", Sid).Same(plan.PreUser), "Rollback lost interrupted-write preimage.");
    }
    private static void ForeignRollback()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true; f.Engine.Apply(plan, Sid);
        var foreign = f.Registry.Capture("machine", ""); foreign.Keys[1].Set("New owner", RegistryDatum.String("keep entire group")); f.Registry.Set(foreign);
        f.Engine.Rollback(plan, Sid);
        Check(f.Registry.Capture("machine", "").Same(foreign), "Rollback clobbered concurrent developer registration.");
        Check(f.Backups.Journals.ContainsKey(plan.TransactionId), "Incomplete rollback lost its recovery journal.");
    }
    private static void LegacyPrePost()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true;
        var afterRep = GroupSnapshot.Empty("machine", ""); afterRep.Keys[0] = new RegistryNode();
        afterRep.Keys[0].Set("Environment", plan.PreMachine.Keys[0].Value("Environment")); f.Registry.Set(afterRep);
        f.Engine.Apply(plan, Sid); var state = f.Backups.LoadState(); var journal = f.Backups.ReadJournal(plan.TransactionId);
        Check(f.Backups.ReadArchive(state.MachineArchiveId).Snapshot.Same(plan.PreMachine), "Legacy migration archived only the partial post-REP tree.");
        Check(journal.BeforeMachine.Same(afterRep), "Rollback journal incorrectly used the pre-REP developer image.");
        f.Engine.Rollback(plan, Sid); Check(f.Registry.Capture("machine", "").Same(afterRep), "Our rollback interfered with old MSI's earlier transaction.");
        f.Registry.Set(plan.PreMachine); // The legacy MSI's own rollback completes its earlier work.
        Check(f.Registry.Capture("machine", "").Same(plan.PreMachine), "Legacy rollback composition failed.");
    }
    private static void LegacyFailureBeforeApply()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true;
        f.Registry.Set(GroupSnapshot.Empty("machine", "")); f.Engine.Rollback(plan, Sid);
        Check(f.Backups.Archives.Count == 0 && f.Registry.Writes == 0, "A pre-Apply failure performed new migration mutations.");
        f.Registry.Set(plan.PreMachine); Check(f.Registry.Capture("machine", "").Same(plan.PreMachine), "Legacy owner could not restore its preimage.");
    }
    private static void LegacyMsiOwnership()
    {
        var f = new Fixture(); var desired = f.Plan().Desired; f.Registry.Set(desired);
        var plan = f.Plan("install", true); f.Registry.Set(GroupSnapshot.Empty("machine", "")); f.Engine.Apply(plan, Sid);
        Check(f.Backups.Archives.Count == 0, "Legacy MSI registration was mislabelled as developer backup.");
    }
    private static void ChangedAfterPlanning()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true;
        var foreign = f.Registry.Capture("machine", ""); foreign.Keys[2].Set("New owner", RegistryDatum.String("late change")); f.Registry.Set(foreign);
        Throws(() => f.Engine.Apply(plan, Sid)); Check(f.Registry.Writes == 0 && f.Backups.Archives.Count == 0, "Unplanned foreign values were migrated.");
    }
    private static void InvalidArchive()
    {
        foreach (bool unknown in new[] { true, false })
        {
            var f = new Fixture(true); f.Install(); string id = f.Backups.LoadState().MachineArchiveId;
            string bad = unknown ? f.Backups.Archives[id].Replace("\"Version\":1", "\"Version\":99") : "{broken json";
            f.Backups.Archives[id] = bad; f.Remove(true);
            Check(f.Registry.Capture("machine", "").IsEmpty && f.Backups.Archives[id] == bad, "Invalid backup was imported or deleted.");
            Check(f.Logs.Any(s => s.Contains("restoration refused")), "Refused restoration was not recorded.");
        }
    }
    private static void InvalidState()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true; f.Backups.State = "{not state";
        Throws(() => f.Engine.Apply(plan, Sid)); Check(f.Registry.Writes == 0, "Malformed state allowed migration.");
        f.Engine.Apply(f.Plan("remove"), Sid); Check(f.Registry.Writes == 0 && f.Backups.State == "{not state", "Uninstall changed malformed state.");
    }
    private static void WrongArchiveSid()
    {
        var f = new Fixture(true); f.Install(); string id = f.Backups.LoadState().User(Sid, false).ArchiveId;
        var archive = f.Backups.ReadArchive(id); archive.Snapshot.Sid = OtherSid; f.Backups.Archives[id] = JsonData.Write(archive);
        f.Remove(true); Check(f.Registry.Capture("user", Sid).IsEmpty && f.Registry.Capture("user", OtherSid).IsEmpty, "Backup restored into a mismatched SID.");
    }
    private static void WrongProduct()
    {
        var f = new Fixture(); f.Install(false); var before = f.Registry.Capture("machine", "");
        var plan = f.Plan("remove", true); plan.ProductCode = NewProduct; f.Engine.Apply(plan, Sid);
        Check(f.Registry.Capture("machine", "").Same(before), "Another product's uninstall removed current ownership.");
    }
    private static void Noop()
    {
        var f = new Fixture(); var plan = f.Plan(); plan.Operation = "noop"; f.Registry.ReadSids.Clear();
        f.Engine.Apply(plan, Sid); f.Engine.Rollback(plan, Sid); f.Engine.Commit(plan);
        Check(f.Registry.ReadSids.Count == 0 && f.Registry.Writes == 0 && f.Backups.Calls == 0, "Feature-only no-op touched registration.");
    }
    private static void InvalidInputs()
    {
        foreach (string value in new[] { "S-1-5-18", "S-1-5-19", "S-1-5-20", "S-1-5-80-1234", "S-1-5-21-1-2-3-4294967296", Sid + "\\Elsewhere" })
            Check(RegistrationContract.UserSid(value) == "", "Invalid/service SID was accepted.");
        var f = new Fixture(); var bad = f.Plan(); bad.PreUser.Sid = OtherSid; Throws(bad.Validate);
        bad = f.Plan(); bad.PreMachine.Keys[0] = new RegistryNode();
        bad.PreMachine.Keys[0].Children.Add(new NamedNode { Name = @"Injected\Path", Node = new RegistryNode() }); Throws(bad.Validate);
        bad = f.Plan(); bad.Version = 99; Throws(bad.Validate);
        var datum = RegistryDatum.String(new string('x', 32769)); Throws(datum.Validate);
        var unknown = new RegistryDatum { Kind = 6, Bytes = new byte[] { 0 } }; Throws(unknown.Validate);
        Throws(() => JsonData.Read<BackupState>(new string('x', RegistrationContract.MaxJsonChars + 1)));
    }
    private static void OtherUserBackups()
    {
        var f = new Fixture(true); var archive = new Archive { Id = RegistrationContract.Id(), Snapshot = Developer("user", OtherSid) };
        f.Backups.AppendArchive(archive); var state = new BackupState(); state.User(OtherSid, true).ArchiveId = archive.Id; f.Backups.SaveState(state);
        f.Install(); var repair = f.Plan("install", true); f.Engine.Apply(repair, Sid); f.Engine.Commit(repair); f.Remove(true);
        Check(f.Backups.LoadState().User(OtherSid, false).ArchiveId == archive.Id && f.Backups.Archives.ContainsKey(archive.Id), "Other user's backup was changed.");
        Check(!f.Registry.ReadSids.Contains(OtherSid), "Operation opened another user's hive.");
    }
    private static void RaceBeforeReplace()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true;
        var foreign = Developer("machine", ""); foreign.Keys[2].Set("Changed", RegistryDatum.String("during backup"));
        f.Backups.OnSave = () => { f.Registry.Set(foreign); f.Backups.OnSave = null; };
        Throws(() => f.Engine.Apply(plan, Sid)); Check(f.Registry.Writes == 0 && f.Registry.Capture("machine", "").Same(foreign), "Race overwrote new registration.");
    }
    private static void UnavailableRollback()
    {
        var f = new Fixture(true); var plan = f.Plan(); plan.Migrate = true; f.Engine.Apply(plan, Sid); f.Registry.Available = false;
        f.Engine.Rollback(plan, Sid);
        Check(f.Backups.Journals.ContainsKey(plan.TransactionId) && f.Backups.Archives.Count == 2, "Unavailable user rollback lost recovery data.");
    }
}
