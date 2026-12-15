using System;
using System.IO;

namespace BeamNG.Cad.Installer
{
    public interface IRegistrationRegistry
    {
        bool UserHiveAvailable(string sid);
        GroupSnapshot Capture(string scope, string sid);
        void Replace(GroupSnapshot snapshot);
    }

    public interface IRegistrationBackups
    {
        BackupState LoadState();
        void SaveState(BackupState state);
        void AppendArchive(Archive archive);
        Archive ReadArchive(string id);
        void WriteJournal(Journal journal);
        Journal ReadJournal(string id);
        void DeleteJournal(string id);
    }

    // This class knows no MSI handles, registry API, files, COM server, or native application.
    // All decisions are tested with typed in-memory trees and deliberate persistence failures.
    public sealed class RegistrationEngine
    {
        private readonly IRegistrationRegistry registry;
        private readonly IRegistrationBackups backups;
        private readonly Action<string> log;

        public RegistrationEngine(IRegistrationRegistry registry, IRegistrationBackups backups, Action<string> log)
        {
            this.registry = registry; this.backups = backups; this.log = log ?? (_ => { });
        }

        public static bool NeedsMigration(RegistrationPlan plan)
        {
            return plan.Operation == "install" && ((!plan.PreMachine.IsEmpty && !plan.PreMachineMsiOwned)
                || (plan.PreUser != null && !plan.PreUser.IsEmpty));
        }

        public void Apply(RegistrationPlan plan, string actualMsiUserSid)
        {
            plan.Validate();
            if (plan.Operation == "noop") return;
            bool matchingUser = plan.UserSid == RegistrationContract.UserSid(actualMsiUserSid);
            if (!matchingUser && plan.Operation == "install")
                throw new InvalidDataException("The initiating MSI user changed. Registration migration was not applied.");
            if (!matchingUser) log("The initiating user does not match; the user registration and its backup are retained.");
            bool availableUser = matchingUser && plan.UserSid != "" && registry.UserHiveAvailable(plan.UserSid);
            if (plan.Operation == "install" && plan.UserSid != "" && !availableUser)
                throw new InvalidOperationException("The initiating user's hive is unavailable. Retry setup from that user's signed-in session.");
            if (plan.UserSid != "" && !availableUser)
                log("The initiating user's hive is unavailable; its registration backup is retained.");

            BackupState state;
            GroupSnapshot machine, user;
            try
            {
                state = backups.LoadState() ?? new BackupState(); state.Validate();
                machine = registry.Capture("machine", ""); machine.Validate();
                user = availableUser ? registry.Capture("user", plan.UserSid) : null;
                user?.Validate();
            }
            catch (Exception) when (plan.Operation == "remove")
            {
                log("Registration ownership or backup state could not be verified; registration and backups were preserved. Removal continues.");
                return;
            }
            var beforeState = JsonData.Clone(state);
            var nextMachine = machine;
            var nextUser = user;
            if (plan.Operation == "install")
            {
                if (NeedsMigration(plan) && !plan.Migrate)
                    throw new InvalidOperationException("Developer registration requires explicit migration consent (MIGRATE_DEV_REGISTRATION=1).");
                // Early RemoveExistingProducts may remove all or part of the old machine group.
                // It cannot justify a new value or key that was not in the read-only preimage.
                if (!machine.SubsetOf(plan.PreMachine))
                    throw new InvalidOperationException("Machine registration changed after planning. Retry setup to review the current registration.");
                if (user != null && (plan.PreUser == null || !user.Same(plan.PreUser)))
                    throw new InvalidOperationException("User registration changed after planning. Retry setup to review the current registration.");

                // Journal the ACTUAL post-REP state, not the pre-upgrade developer snapshot.
                // Old MSI rollback owns recovery of the old MSI's earlier registry mutations.
                nextMachine = plan.Desired;
                nextUser = user == null ? null : GroupSnapshot.Empty("user", plan.UserSid);
                var journal = MakeJournal(plan, beforeState, machine, nextMachine, user, nextUser);
                backups.WriteJournal(journal);

                // Immutable archives are persisted before the first registration delete/write.
                // A failed backup or failed state write aborts before displacing developer keys.
                if (!plan.PreMachineMsiOwned && !plan.PreMachine.IsEmpty)
                    state.MachineArchiveId = ArchiveGroup(plan.PreMachine);
                if (plan.PreUser != null && !plan.PreUser.IsEmpty)
                    state.User(plan.UserSid, true).ArchiveId = ArchiveGroup(plan.PreUser);
                state.Machine = new Ownership { ProductCode = plan.ProductCode, Expected = JsonData.Clone(nextMachine) };
                if (nextUser != null)
                    state.User(plan.UserSid, true).Ownership = new Ownership { ProductCode = plan.ProductCode, Expected = JsonData.Clone(nextUser) };
                state.Validate(); backups.SaveState(state);
                ReplaceIfChanged(machine, nextMachine);
                if (nextUser != null) ReplaceIfChanged(user, nextUser);
                log("MSI registration applied; displaced developer registration remains in protected immutable archives.");
                return;
            }

            // Treat each ownership group as a unit. One foreign value preserves all siblings.
            if (OwnedBy(state.Machine, plan.ProductCode))
            {
                if (machine.Same(state.Machine.Expected)) nextMachine = GroupSnapshot.Empty("machine", "");
                else if (!machine.IsEmpty) log("Machine registration has changed; the entire machine group is preserved.");
                state.Machine = null;
            }
            var userState = plan.UserSid == "" ? null : state.User(plan.UserSid, false);
            if (user != null && userState != null && OwnedBy(userState.Ownership, plan.ProductCode))
            {
                if (user.Same(userState.Ownership.Expected)) nextUser = GroupSnapshot.Empty("user", plan.UserSid);
                else if (!user.IsEmpty) log("User registration has changed; the entire user group is preserved.");
                userState.Ownership = null;
            }
            if (plan.Restore && !plan.Upgrading)
            {
                nextMachine = RestoreIfEmpty(nextMachine, state.MachineArchiveId);
                if (nextUser != null && userState != null) nextUser = RestoreIfEmpty(nextUser, userState.ArchiveId);
            }
            else if (plan.Upgrading && plan.Restore) log("Developer restoration is suppressed during a major upgrade.");

            var removeJournal = MakeJournal(plan, beforeState, machine, nextMachine, user, nextUser);
            try { backups.WriteJournal(removeJournal); }
            catch (Exception)
            {
                log("A rollback journal could not be persisted; registration and backups were preserved. Removal continues.");
                return;
            }
            // If persistence fails now, rollback still has its protected before-state.
            backups.SaveState(state);
            ReplaceIfChanged(machine, nextMachine);
            if (nextUser != null) ReplaceIfChanged(user, nextUser);
            log("MSI registration removal completed; developer archives remain available.");
        }

        private static bool OwnedBy(Ownership owner, string product)
        {
            return owner != null && string.Equals(owner.ProductCode, product, StringComparison.OrdinalIgnoreCase);
        }

        private static Journal MakeJournal(RegistrationPlan plan, BackupState state, GroupSnapshot beforeMachine,
            GroupSnapshot afterMachine, GroupSnapshot beforeUser, GroupSnapshot afterUser)
        {
            return new Journal { Id = plan.TransactionId, UserSid = plan.UserSid, BeforeState = state,
                BeforeMachine = JsonData.Clone(beforeMachine), AfterMachine = JsonData.Clone(afterMachine),
                BeforeUser = beforeUser == null ? null : JsonData.Clone(beforeUser),
                AfterUser = afterUser == null ? null : JsonData.Clone(afterUser) };
        }

        private string ArchiveGroup(GroupSnapshot group)
        {
            var archive = new Archive { Id = RegistrationContract.Id(), Snapshot = JsonData.Clone(group) };
            archive.Validate(); backups.AppendArchive(archive);
            return archive.Id;
        }

        private GroupSnapshot RestoreIfEmpty(GroupSnapshot target, string archiveId)
        {
            if (archiveId == null) return target;
            if (!target.IsEmpty)
            {
                log("Developer restoration skipped because the entire target group is not empty; the archive is retained.");
                return target;
            }
            try
            {
                var archive = backups.ReadArchive(archiveId);
                RegistrationContract.Require(archive != null && archive.Id == archiveId, "Backup archive is missing or mismatched.");
                archive.Validate();
                RegistrationContract.Require(archive.Snapshot.Scope == target.Scope && archive.Snapshot.Sid == target.Sid,
                    "Backup scope or initiating SID mismatch.");
                return JsonData.Clone(archive.Snapshot);
            }
            catch (Exception)
            {
                log("Developer restoration refused an unavailable, unknown, malformed, or mismatched backup. The archive is retained; removal continues.");
                return target;
            }
        }

        private void ReplaceIfChanged(GroupSnapshot before, GroupSnapshot after)
        {
            if (before.Same(after)) return;
            // Recheck immediately before the whole-group mutation rather than trusting a
            // snapshot taken before backups were written or before another group changed.
            var current = registry.Capture(before.Scope, before.Sid);
            if (!current.Same(before))
                throw new InvalidOperationException("Registration changed during the transaction; no replacement was attempted.");
            registry.Replace(after);
        }

        public void Rollback(RegistrationPlan plan, string actualMsiUserSid)
        {
            plan.Validate();
            if (plan.Operation == "noop") return;
            var journal = backups.ReadJournal(plan.TransactionId);
            if (journal == null) return; // A failure before Apply has made no mutations here.
            journal.Validate();
            RegistrationContract.Require(journal.Id == plan.TransactionId && journal.UserSid == plan.UserSid,
                "Rollback journal identity mismatch.");
            bool complete = RollbackGroup(journal.BeforeMachine, journal.AfterMachine);
            if (journal.BeforeUser != null && plan.UserSid == RegistrationContract.UserSid(actualMsiUserSid)
                && registry.UserHiveAvailable(plan.UserSid))
                complete = RollbackGroup(journal.BeforeUser, journal.AfterUser) && complete;
            else if (journal.BeforeUser != null)
            {
                complete = false;
                log("Rollback retained a user backup because its original user hive is unavailable or mismatched.");
            }
            backups.SaveState(journal.BeforeState);
            if (complete) backups.DeleteJournal(journal.Id);
            else log("The protected rollback journal is retained because a registration group could not be restored.");
        }

        private bool RollbackGroup(GroupSnapshot before, GroupSnapshot after)
        {
            var current = registry.Capture(before.Scope, before.Sid);
            if (current.Same(before)) return true;
            if (!current.Between(before, after))
            {
                log("Rollback preserved an entire registration group containing a foreign change.");
                return false;
            }
            registry.Replace(before);
            return true;
        }

        public void Commit(RegistrationPlan plan)
        {
            plan.Validate();
            if (plan.Operation != "noop") backups.DeleteJournal(plan.TransactionId);
        }
    }
}
