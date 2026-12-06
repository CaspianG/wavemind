using System;
using System.Diagnostics;
using System.IO;

// Console bootstrap only. No shell, inherited command line, package updates
// or profile access. The packaged interpreter uses its private ._pth file.
internal static class BrainLauncher {
    public static int Main() {
        try {
            string home = AppDomain.CurrentDomain.BaseDirectory;
            var start = new ProcessStartInfo(
                Path.Combine(home, @"runtime\python.exe"),
                "-I -B \"" + Path.Combine(home, "launch.py") + "\"");
            start.UseShellExecute = false;
            start.WorkingDirectory = home;
            using (var child = Process.Start(start)) {
                child.WaitForExit();
                return child.ExitCode;
            }
        } catch (Exception ex) {
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
    }
}
