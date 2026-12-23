using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace BeamNG.Cad.UI
{
    internal static class ToolDiscovery
    {
        internal static readonly Dictionary<string, string> Labels = new Dictionary<string, string>
        {
            {"PythonExecutable", "Python 3.10+"}, {"CalibrationPythonExecutable", "calibration Python"},
            {"CgalPythonExecutable", "CGAL alpha-wrap Python"}, {"BlenderExecutable", "Blender"},
            {"GameDirectory", "BeamNG.drive"}
        };

        private static IEnumerable<string> OnPath(string executable) =>
            (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator)
            .Select(p => p.Trim().Trim('"')).Where(p => p.Length > 0 && Path.IsPathRooted(p))
            .Select(p => Path.Combine(p, executable)).Where(File.Exists);

        private static IEnumerable<string> Subfolders(string root, string executable) =>
            Directory.Exists(root) ? Directory.GetDirectories(root).OrderByDescending(p => p, StringComparer.OrdinalIgnoreCase)
                .Select(p => Path.Combine(p, executable)).Where(File.Exists) : Enumerable.Empty<string>();

        private static string Run(string exe, string arguments)
        {
            if (!File.Exists(exe)) return "";
            try
            {
                var start = new ProcessStartInfo(exe, arguments) { UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true, WorkingDirectory = Path.GetDirectoryName(exe) };
                using (var process = Process.Start(start))
                {
                    var output = process.StandardOutput.ReadToEndAsync();
                    var errors = process.StandardError.ReadToEndAsync();
                    if (!process.WaitForExit(12000))
                    {
                        process.Kill();
                        return "";
                    }
                    return process.ExitCode == 0 ? output.GetAwaiter().GetResult() : "";
                }
            }
            catch (Exception e) when (e is Win32Exception || e is IOException || e is InvalidOperationException)
            { return ""; }
        }

        private static IEnumerable<string> SteamApps()
        {
            var steam = Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath", null) as string;
            if (string.IsNullOrEmpty(steam))
                steam = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Steam");
            yield return Path.Combine(steam, "steamapps");
            var libraries = Path.Combine(steam, "steamapps", "libraryfolders.vdf");
            if (!File.Exists(libraries)) yield break;
            foreach (Match match in Regex.Matches(File.ReadAllText(libraries), @"""path""\s+""([^""]+)"""))
                yield return Path.Combine(match.Groups[1].Value.Replace(@"\\", @"\"), "steamapps");
        }

        private static IEnumerable<string> SteamInstalls(IEnumerable<string> libraries, string appId)
        {
            foreach (var library in libraries)
            {
                var manifest = Path.Combine(library, "appmanifest_" + appId + ".acf");
                if (!File.Exists(manifest)) continue;
                var directory = Regex.Match(File.ReadAllText(manifest), @"""installdir""\s+""([^""]+)""").Groups[1].Value;
                if (directory.Length > 0) yield return Path.Combine(library, "common", directory);
            }
        }

        // A nonempty user selection is checked in place. Only empty fields receive suggestions.
        internal static Dictionary<string, string> Find(Dictionary<string, string> selected)
        {
            var found = new Dictionary<string, string>();
            var comparisons = StringComparer.OrdinalIgnoreCase;
            var libraries = SteamApps().Distinct(comparisons).ToArray();
            var game = selected["GameDirectory"];
            var games = game.Length > 0 ? new[] { game } : SteamInstalls(libraries, "284160");
            var match = games.FirstOrDefault(p => File.Exists(Path.Combine(p, "BeamNG.drive.exe")));
            if (match != null) found["GameDirectory"] = match;
            var blender = selected["BlenderExecutable"];
            var blenders = blender.Length > 0 ? new[] { blender } : OnPath("blender.exe")
                .Concat(Subfolders(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Blender Foundation"), "blender.exe"))
                .Concat(SteamInstalls(libraries, "365670").Select(p => Path.Combine(p, "blender.exe")));
            match = blenders.Distinct(comparisons).FirstOrDefault(p => Run(p, "--version").StartsWith("Blender ", StringComparison.Ordinal));
            if (match != null) found["BlenderExecutable"] = match;

            var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            var roles = new Dictionary<string, string> { {"basic","PythonExecutable"}, {"calibration","CalibrationPythonExecutable"}, {"cgal","CgalPythonExecutable"} };
            var candidates = roles.Values.Select(role => selected[role]).ToList();
            candidates.Add(Path.Combine(local, "beamng.cad", "python", "Scripts", "python.exe"));
            var venv = Environment.GetEnvironmentVariable("VIRTUAL_ENV");
            if (!string.IsNullOrEmpty(venv)) candidates.Add(Path.Combine(venv, "Scripts", "python.exe"));
            var launcher = OnPath("py.exe").FirstOrDefault();
            if (launcher != null)
                foreach (Match line in Regex.Matches(Run(launcher, "-0p"), @"(?im)((?:[a-z]:\\|\\\\)[^\r\n]*?python(?:w)?\.exe)\s*$"))
                    candidates.Add(line.Groups[1].Value);
            candidates.AddRange(Subfolders(Path.Combine(local, "Python"), "python.exe"));
            candidates.AddRange(Subfolders(Path.Combine(local, "Programs", "Python"), "python.exe"));
            var storeStub = Path.Combine(local, "Microsoft", "WindowsApps", "python.exe");
            candidates.AddRange(OnPath("python.exe").Where(p => !comparisons.Equals(p, storeStub)));
            var probe = Path.Combine(Path.GetDirectoryName(typeof(ToolDiscovery).Assembly.Location), "FramePipeline", "tool_probe.py");
            foreach (var exe in candidates.Where(File.Exists).Distinct(comparisons))
            {
                foreach (var role in Run(exe, "-B " + FramePipeline.OwnedWorker.Quote(probe)).Split(new[]{'\r','\n'}, StringSplitOptions.RemoveEmptyEntries))
                    if (roles.TryGetValue(role, out var key) && !found.ContainsKey(key) &&
                        (selected[key].Length == 0 || comparisons.Equals(selected[key], exe))) found[key] = exe;
                if (roles.Values.All(found.ContainsKey)) break;
            }
            return found;
        }
    }
}
