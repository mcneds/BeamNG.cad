using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using WixToolset.Dtf.WindowsInstaller;

namespace BeamNG.Cad.Installer
{
    public static class CustomActions
    {
        private static readonly string[] DeferredIds = {
            "BeamngRegistrationApply", "BeamngRegistrationRollback", "BeamngRegistrationCommit"
        };

        [CustomAction]
        public static ActionResult PlanRegistration(Session session)
        {
            string stage = "reading the requested setup operation";
            try
            {
                var plan = new RegistrationPlan { TransactionId = RegistrationContract.Id(), ProductCode = session["ProductCode"],
                    UserSid = RegistrationContract.UserSid(session["UserSID"]), Operation = Operation(session),
                    Upgrading = !string.IsNullOrEmpty(session["UPGRADINGPRODUCTCODE"]) };
                if (plan.Operation != "noop")
                {
                    var registry = new WindowsRegistrationRegistry();
                    try
                    {
                        stage = "reading the existing machine registration";
                        plan.PreMachine = registry.Capture("machine", "");
                        stage = "reading the initiating user's registration";
                        if (plan.UserSid != "" && registry.UserHiveAvailable(plan.UserSid))
                            plan.PreUser = registry.Capture("user", plan.UserSid);
                    }
                    catch (Exception error) when (plan.Operation == "remove")
                    {
                        // A damaged/locked registration must not prevent opening maintenance UI
                        // or removing files. Without a verified preimage, preserve registration.
                        session.Log("Registration capture unavailable while {0} ({1}); removal will preserve registration and backups.", stage, ErrorCode(error));
                        plan.Operation = "noop";
                    }
                    if (plan.Operation == "install")
                    {
                        if (plan.UserSid != "" && plan.PreUser == null)
                            return Failure(session, "The initiating user's registry hive is not loaded. Retry setup from that user's signed-in session. No developer registration was changed.");
                        string identity = session["BeamngAssemblyIdentity"], version = session["BeamngAssemblyVersion"];
                        stage = "resolving the MSI registration target";
                        plan.Desired = RegistrationContract.DesiredMachine(identity, version, session.Format("[#AddinDll]"));
                        stage = "identifying the previous MSI registration";
                        plan.PreMachineMsiOwned = !plan.PreMachine.IsEmpty
                            && InstalledComponentPaths().Any(path => MatchesInstalledMsi(plan.PreMachine, path, identity, version));
                        if (session["RollbackDisabled"] == "1" || session["DISABLEROLLBACK"] == "1")
                            return Failure(session, "Registration migration requires Windows Installer rollback to be enabled. No migration was started.");
                        plan.Migrate = session["MIGRATE_DEV_REGISTRATION"] == "1";
                        if (RegistrationEngine.NeedsMigration(plan) && !plan.Migrate)
                        {
                            stage = "confirming the registration backup choice";
                            if (session["BEAMNG_REGISTRATION_UI_REVIEWED"] == "1"
                                && session["MIGRATE_DEV_REGISTRATION"] == "0")
                            {
                                session.Log("Developer registration replacement was declined on the backup page; installation was cancelled without registration changes.");
                                return ActionResult.UserExit;
                            }
                            if (session["MIGRATE_DEV_REGISTRATION"] == "" && Interactive(session))
                            {
                                if (!Ask(session, "Migrate developer registration?\n\nSetup found a developer registration for this add-in. "
                                    + "Back up the complete machine registration and this initiating user's override, then replace them with MSI registration? "
                                    + "The protected backups will remain available for optional restoration when you uninstall. Other users' overrides are unchanged."))
                                    return ActionResult.UserExit;
                                plan.Migrate = true;
                            }
                            else return Failure(session, "Developer registration requires explicit migration consent (MIGRATE_DEV_REGISTRATION=1).");
                        }
                    }
                    else if (plan.Operation == "remove")
                    {
                        stage = "confirming the developer restoration choice";
                        plan.Restore = !plan.Upgrading && session["RESTORE_DEV_REGISTRATION"] == "1";
                        if (!plan.Upgrading && session["RESTORE_DEV_REGISTRATION"] == "" && Interactive(session)
                            && WindowsRegistrationBackups.HasBackupHint(plan.UserSid))
                            plan.Restore = Ask(session, "Restore developer registration?\n\nAfter removing MSI registration, restore the latest backed-up developer registration "
                                + "for the machine and this initiating user? Restoration only fills an entirely empty registration group. "
                                + "Newer developer registrations are preserved. Choosing No keeps the protected backups without restoring them.");
                        if (session["RollbackDisabled"] == "1" || session["DISABLEROLLBACK"] == "1")
                        {
                            session.Log("Rollback is disabled; removal preserves registration and backups instead of applying an unjournaled change.");
                            plan.Operation = "noop";
                        }
                    }
                }
                stage = "validating the registration plan";
                plan.Validate();
                stage = "preparing the registration transaction";
                string data = Convert.ToBase64String(Encoding.UTF8.GetBytes(JsonData.Write(plan)));
                foreach (string id in DeferredIds) session[id] = data;
                session.Log("Registration transaction planned without changing registry state.");
                return ActionResult.Success;
            }
            catch (InstallCanceledException) { return ActionResult.UserExit; }
            catch (Exception error)
            {
                session.Log("Registration planning failed safely while {0} ({1}).", stage, ErrorCode(error));
                return Failure(session, "Registration migration could not be completed safely while " + stage + ". "
                    + "No registration was changed by the planning action. Error: " + ErrorCode(error) + ".");
            }
        }

        private static string Operation(Session session)
        {
            bool installed = session["Installed"] != "";
            if (installed && Includes(session["REMOVE"], "ALL")) return "remove";
            var feature = session.Features["Addin"];
            if (installed && feature.RequestState == InstallState.Absent) return "remove";
            if (!installed || Includes(session["REINSTALL"], "ALL") || Includes(session["REINSTALL"], "Addin")
                || Includes(session["ADDLOCAL"], "ALL") || Includes(session["ADDLOCAL"], "Addin")
                || (feature.CurrentState != InstallState.Local && feature.RequestState == InstallState.Local)) return "install";
            return "noop"; // A handbook-only feature change is not a request to migrate registration.
        }

        private static bool Includes(string list, string value)
        {
            return (list ?? "").Split(',').Any(item => string.Equals(item.Trim(), value, StringComparison.OrdinalIgnoreCase));
        }

        private static bool Interactive(Session session)
        {
            int level;
            return int.TryParse(session["UILevel"], NumberStyles.Integer, CultureInfo.InvariantCulture, out level) && level > 2;
        }

        private static bool Ask(Session session, string text)
        {
            using (var record = new Record(0))
            {
                record.FormatString = text;
                // Native MSI USER message: Yes/No/Cancel, question icon, default No.
                var result = session.Message((InstallMessage)((int)InstallMessage.User | 3 | 0x20 | 0x100), record);
                // DTF raises InstallCanceledException for Cancel; the caller returns UserExit.
                return result == MessageResult.Yes;
            }
        }

        private static ActionResult Failure(Session session, string message)
        {
            session.Log(message);
            using (var record = new Record(1))
            {
                // Deferred handles cannot read arbitrary MSI properties.
                string log = session.GetMode(InstallRunMode.Scheduled) || session.GetMode(InstallRunMode.Rollback)
                    || session.GetMode(InstallRunMode.Commit) ? "" : session["MsiLogFileLocation"];
                record.FormatString = "[1]";
                record.SetString(1, message + (string.IsNullOrEmpty(log) ? "" : "\n\nSetup log: " + log));
                session.Message(InstallMessage.Error, record);
            }
            return ActionResult.Failure;
        }

        // Never log arbitrary exception text: registry values, assembly metadata and
        // developer paths can contain private information. The stage and numeric code
        // locate the failing operation without publishing the captured registration.
        private static string ErrorCode(Exception error)
        {
            var native = error as Win32Exception;
            return error.GetType().Name + (native == null
                ? " / HRESULT 0x" + error.HResult.ToString("X8", CultureInfo.InvariantCulture)
                : " / Windows " + native.NativeErrorCode.ToString(CultureInfo.InvariantCulture));
        }

        private static RegistrationPlan DeferredPlan(Session session)
        {
            string data = session["CustomActionData"];
            RegistrationContract.Require(data != null && data.Length <= RegistrationContract.MaxJsonChars * 2,
                "Invalid action data length.");
            var plan = JsonData.Read<RegistrationPlan>(Encoding.UTF8.GetString(Convert.FromBase64String(data)));
            plan.Validate(); return plan;
        }

        private static RegistrationEngine Engine(Session session)
        {
            return new RegistrationEngine(new WindowsRegistrationRegistry(), new WindowsRegistrationBackups(), message => session.Log(message));
        }

        [CustomAction]
        public static ActionResult ApplyRegistration(Session session)
        {
            try
            {
                Engine(session).Apply(DeferredPlan(session), session["UserSID"]);
                return ActionResult.Success;
            }
            catch (Exception error)
            {
                session.Log("Registration migration could not be completed safely ({0}); Windows Installer rollback will restore the transaction preimage.", ErrorCode(error));
                return Failure(session, "Registration migration could not be completed safely. Existing registration and protected backups are retained or restored by rollback.");
            }
        }

        [CustomAction]
        public static ActionResult RollbackRegistration(Session session)
        {
            try { Engine(session).Rollback(DeferredPlan(session), session["UserSID"]); }
            catch (Exception error)
            {
                session.Log("Registration rollback could not finish ({0}); protected archives and the journal are retained for recovery.", error.GetType().Name);
            }
            return ActionResult.Success;
        }

        [CustomAction]
        public static ActionResult CommitRegistration(Session session)
        {
            try { Engine(session).Commit(DeferredPlan(session)); }
            catch (Exception error)
            {
                session.Log("Registration journal cleanup was deferred ({0}); developer archives are unchanged.", error.GetType().Name);
            }
            return ActionResult.Success;
        }

        // Fixed component registration establishes legacy MSI ownership without reading or
        // executing its file. The path may name a missing DLL and still identify the old MSI.
        [DllImport("msi.dll", CharSet = CharSet.Unicode, EntryPoint = "MsiEnumClientsW")]
        private static extern uint MsiEnumClients(string component, uint index, StringBuilder product);
        [DllImport("msi.dll", CharSet = CharSet.Unicode, EntryPoint = "MsiGetComponentPathW")]
        private static extern int MsiGetComponentPath(string product, string component, StringBuilder path, ref uint size);
        [DllImport("msi.dll", CharSet = CharSet.Unicode, EntryPoint = "MsiEnumRelatedProductsW")]
        private static extern uint MsiEnumRelatedProducts(string upgradeCode, uint reserved, uint index, StringBuilder product);

        private static HashSet<string> KnownProducts()
        {
            var products = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string upgrade in new[] { "{40A6355E-E55E-4EBD-9421-04DB79F1EE98}", "{90A498C5-0BB0-4869-BDD2-63C4949B7DD4}" })
            {
                bool complete = false;
                for (uint index = 0; index < 64; index++)
                {
                    var product = new StringBuilder(39);
                    uint error = MsiEnumRelatedProducts(upgrade, 0, index, product);
                    if (error == 259) { complete = true; break; }
                    if (error != 0) throw new Win32Exception((int)error, "BeamNG MSI product ownership could not be enumerated.");
                    products.Add(product.ToString());
                }
                RegistrationContract.Require(complete, "BeamNG MSI product ownership exceeds its supported limit.");
            }
            return products;
        }

        private static IEnumerable<string> InstalledComponentPaths()
        {
            var known = KnownProducts();
            for (uint index = 0; index < 64; index++)
            {
                var product = new StringBuilder(39);
                uint error = MsiEnumClients(RegistrationContract.ComponentId, index, product);
                if (error == 259 || (index == 0 && error == 1607)) yield break;
                if (error != 0) throw new Win32Exception((int)error, "Installed component ownership could not be enumerated.");
                if (!known.Contains(product.ToString())) continue;
                var path = new StringBuilder(32768); uint length = (uint)path.Capacity;
                int state = MsiGetComponentPath(product.ToString(), RegistrationContract.ComponentId, path, ref length);
                if ((state == (int)InstallState.Local || state == (int)InstallState.Absent) && path.Length != 0)
                    yield return path.ToString();
            }
            throw new InvalidOperationException("Installed component ownership exceeds its supported limit.");
        }

        private static bool MatchesInstalledMsi(GroupSnapshot observed, string path, string identity, string version)
        {
            try
            {
                if (observed.SubsetOf(RegistrationContract.DesiredMachine(identity, version, path))) return true;
                var assembly = observed.Keys[0]?.Find("InprocServer32")?.Value("Assembly");
                if (assembly == null || assembly.Kind != 1) return false;
                var oldIdentity = new AssemblyName(assembly.Text);
                return oldIdentity.Version != null && observed.SubsetOf(
                    RegistrationContract.DesiredMachine(assembly.Text, oldIdentity.Version.ToString(), path));
            }
            catch (Exception) { return false; }
        }
    }
}
