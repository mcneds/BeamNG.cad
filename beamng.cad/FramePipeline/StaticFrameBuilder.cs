using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;

namespace BeamNG.Cad.FramePipeline
{
    internal static class StaticFrameBuilder
    {
        internal static Task<string> InstallAsync(string python, string receipt, string game, string mods,
            IProgress<string> progress, bool reinstall, string expectedInstalled)
        {
            if (!Path.IsPathRooted(python) || !File.Exists(python))
                throw new ArgumentException("Select a Python 3.10 or newer executable.");
            if (string.IsNullOrWhiteSpace(game) || string.IsNullOrWhiteSpace(mods))
                throw new ArgumentException("Set the BeamNG installation and mods folder in Settings first.");
            if (!File.Exists(receipt)) throw new FileNotFoundException("Select a completed frame build first.", receipt);
            var script = Path.Combine(Path.GetDirectoryName(typeof(StaticFrameBuilder).Assembly.Location),
                "FramePipeline", "build_static_frame.py");
            return Task.Run(() =>
            {
                var start = new ProcessStartInfo
                {
                    FileName = python, Arguments = "-X utf8 -E -s -u " + Quote(script) + " --install " + Quote(receipt)
                        + " --game " + Quote(game) + " --mods " + Quote(mods)
                        + " --expected-installed " + Quote(expectedInstalled) + (reinstall ? " --reinstall" : ""),
                    UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
                };
                const string prefix = "INSTALL RECEIPT SHA256 ";
                string receiptHash = null, lastError = null;
                using (var process = new Process { StartInfo = start })
                {
                    process.OutputDataReceived += (sender, args) => {
                        if (args.Data == null) return;
                        if (args.Data.StartsWith(prefix, StringComparison.Ordinal)) receiptHash = args.Data.Substring(prefix.Length);
                        progress?.Report(args.Data);
                    };
                    process.ErrorDataReceived += (sender, args) => {
                        if (string.IsNullOrWhiteSpace(args.Data)) return;
                        lastError = args.Data;
                        progress?.Report(args.Data);
                    };
                    process.Start();
                    process.BeginOutputReadLine();
                    process.BeginErrorReadLine();
                    process.WaitForExit();
                    if (process.ExitCode != 0)
                        throw new InvalidOperationException("installation_failed: " + (lastError ?? "Check the worker log and inspect the mods folder before retrying."));
                }
                return receiptHash;
            });
        }

        // Windows process arguments: quote each value without invoking a shell.
        internal static string Quote(string value)
        {
            var result = new StringBuilder("\"");
            var slashes = 0;
            foreach (var character in value)
            {
                if (character == '\\') { slashes++; continue; }
                result.Append('\\', character == '"' ? slashes * 2 + 1 : slashes);
                result.Append(character);
                slashes = 0;
            }
            return result.Append('\\', slashes * 2).Append('"').ToString();
        }
    }
}
