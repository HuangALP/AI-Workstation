using System;
using System.IO;
using System.Diagnostics;
internal static class SilentLaunch {
    static int Main() {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        try {
            var info = new ProcessStartInfo {
                FileName = Path.Combine(dir, "node.exe"),
                Arguments = "ClashGuard.cjs --apply",
                WorkingDirectory = dir,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            using (var child = Process.Start(info)) {
                child.WaitForExit();
                return child.ExitCode;
            }
        } catch (Exception e) {
            try { File.AppendAllText(Path.Combine(dir, "ClashGuard.log"),
                DateTime.Now.ToString("s") + " launcher error " + e.GetType().Name + Environment.NewLine); } catch {}
            return 1;
        }
    }
}
