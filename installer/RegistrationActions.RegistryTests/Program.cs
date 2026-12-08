using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.Principal;
using BeamNG.Cad.Installer;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

internal static class Program
{
    private const uint TokenDuplicate = 0x0002;
    private const uint TokenQuery = 0x0008;
    private const uint DisableMaxPrivilege = 0x0001;
    private static string stage = "runtime prerequisites";

    [StructLayout(LayoutKind.Sequential)]
    private struct SidAndAttributes
    {
        public IntPtr Sid;
        public uint Attributes;
    }

    [DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentProcess();

    [DllImport("advapi32.dll")]
    private static extern int RegDisablePredefinedCacheEx();

    [DllImport("advapi32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool OpenProcessToken(IntPtr process, uint access, out SafeAccessTokenHandle token);

    [DllImport("advapi32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateRestrictedToken(SafeAccessTokenHandle existingToken, uint flags,
        uint disabledSidCount, [In] SidAndAttributes[] disabledSids,
        uint deletedPrivilegeCount, IntPtr deletedPrivileges,
        uint restrictedSidCount, IntPtr restrictedSids, out SafeAccessTokenHandle token);

    private static int Main()
    {
        try
        {
            Require(Environment.OSVersion.Platform == PlatformID.Win32NT && Environment.Is64BitProcess,
                "Run the registry regression as a 64-bit Windows process.");
            Require(typeof(object).Assembly.GetName().Name == "mscorlib",
                "Run the registry regression on .NET Framework, which has the affected base-key Handle behavior.");

            // This changes only this test process. Do not retain privileged predefined handles
            // across the impersonation boundary used by the failure controls below.
            stage = "test-process predefined-handle cache";
            int cacheError = RegDisablePredefinedCacheEx();
            if (cacheError != 0) throw new Win32Exception(cacheError, "Disabling the test process registry cache failed.");

            string sid;
            bool originalAdministrator;
            using (var identity = WindowsIdentity.GetCurrent())
            {
                sid = RegistrationContract.UserSid(identity.User?.Value);
                Require(sid != "", "Run the registry regression from an interactive account with its profile loaded.");
                originalAdministrator = new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator);
            }

            // Read only: no fixture creates, deletes, ACL changes, backup writes or native applications.
            // The same executable can inspect clean roots or an existing isolated lifecycle fixture.
            var registry = new WindowsRegistrationRegistry();
            stage = "initial machine snapshot";
            var machine = registry.Capture("machine", "");
            stage = "initial user hive availability";
            Require(registry.UserHiveAvailable(sid), "The initiating user's profile and classes hive must be loaded.");
            stage = "initial user snapshot";
            var user = registry.Capture("user", sid);

            stage = "restricted token creation";
            using (var restricted = RestrictedToken())
                WindowsIdentity.RunImpersonated(restricted, () =>
                {
                    stage = "restricted identity";
                    using (var identity = WindowsIdentity.GetCurrent())
                    {
                        Require(identity.User?.Value == sid, "The restricted token must retain the initiating account.");
                        Require(!new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator),
                            "The regression must run without an enabled Administrators group.");
                    }
                    Console.WriteLine("PASS registry regression impersonates the initiating account without administrator membership");

                    // Negative controls reproduce the original hidden write request. Without these,
                    // an accidentally privileged test could pass while leaving the production defect.
                    stage = "legacy HKLM base-key Handle denial control";
                    RequireLegacyHandleDenied(RegistryHive.LocalMachine);
                    Console.WriteLine("PASS legacy HKLM base-key Handle is denied under the restricted token");
                    stage = "legacy HKU base-key Handle denial control";
                    RequireLegacyHandleDenied(RegistryHive.Users);
                    Console.WriteLine("PASS legacy HKU base-key Handle is denied under the restricted token");

                    stage = "restricted machine capture";
                    Require(machine.Same(registry.Capture("machine", "")), "Restricted machine capture differs from the original snapshot.");
                    Console.WriteLine("PASS real machine registration capture succeeds under the restricted token");
                    stage = "restricted user hive availability";
                    Require(registry.UserHiveAvailable(sid), "Restricted user hive detection must find the loaded initiating profile.");
                    Console.WriteLine("PASS real initiating-user hive detection succeeds under the restricted token");
                    stage = "restricted user capture";
                    Require(user.Same(registry.Capture("user", sid)), "Restricted user capture differs from the original snapshot.");
                    Console.WriteLine("PASS real initiating-user registration capture succeeds under the restricted token");
                });

            stage = "identity restoration";
            using (var identity = WindowsIdentity.GetCurrent())
                Require(identity.User?.Value == sid
                    && new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator) == originalAdministrator,
                    "The original thread identity must be restored after the regression.");
            stage = "unchanged snapshots";
            Require(machine.Same(registry.Capture("machine", "")) && user.Same(registry.Capture("user", sid)),
                "Registration must remain unchanged after the read-only regression.");
            Console.WriteLine("PASS original identity is restored and both registration snapshots remain unchanged");
            return 0;
        }
        catch (Exception error)
        {
            var native = error as Win32Exception;
            Console.Error.WriteLine("FAIL registry read regression at " + stage + " (" + error.GetType().Name
                + ", HRESULT=0x" + error.HResult.ToString("X8")
                + (native == null ? "" : ", Win32=" + native.NativeErrorCode) + ").");
            // Do not write registry contents, account names, SIDs or exception text to CI logs.
            return 1;
        }
    }

    private static SafeAccessTokenHandle RestrictedToken()
    {
        SafeAccessTokenHandle original;
        if (!OpenProcessToken(GetCurrentProcess(), TokenDuplicate | TokenQuery, out original))
        {
            int error = Marshal.GetLastWin32Error();
            original?.Dispose();
            throw new Win32Exception(error, "Opening the process token failed.");
        }
        using (original)
        {
            var administrators = new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null);
            var bytes = new byte[administrators.BinaryLength];
            administrators.GetBinaryForm(bytes, 0);
            IntPtr sid = Marshal.AllocHGlobal(bytes.Length);
            try
            {
                Marshal.Copy(bytes, 0, sid, bytes.Length);
                SafeAccessTokenHandle restricted;
                // Deny-only Administrators plus disabled privileges; no AppLocker/security bypass flags.
                if (!CreateRestrictedToken(original, DisableMaxPrivilege, 1,
                    new[] { new SidAndAttributes { Sid = sid } }, 0, IntPtr.Zero, 0, IntPtr.Zero, out restricted))
                {
                    int error = Marshal.GetLastWin32Error();
                    restricted?.Dispose();
                    throw new Win32Exception(error, "Creating the restricted token failed.");
                }
                return restricted;
            }
            finally { Marshal.FreeHGlobal(sid); }
        }
    }

    private static void RequireLegacyHandleDenied(RegistryHive hive)
    {
        try
        {
            using (var key = RegistryKey.OpenBaseKey(hive, RegistryView.Registry64))
            using (var handle = key.Handle)
                Require(!handle.IsInvalid, "The legacy root handle control returned an invalid handle.");
        }
        catch (UnauthorizedAccessException) { return; }
        throw new InvalidOperationException("The legacy root Handle must fail with UnauthorizedAccessException for this regression to be meaningful.");
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}
