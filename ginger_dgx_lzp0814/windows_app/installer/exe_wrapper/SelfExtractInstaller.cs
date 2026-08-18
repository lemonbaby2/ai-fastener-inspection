using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;

internal static class SelfExtractInstaller
{
    private static int Main()
    {
        string tempRoot = Path.Combine(Path.GetTempPath(), "GingerDGXTeachingConsole_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(tempRoot);

        try
        {
            Assembly assembly = Assembly.GetExecutingAssembly();
            string resourceName = assembly.GetManifestResourceNames()
                .FirstOrDefault(name => name.EndsWith("payload.zip", StringComparison.OrdinalIgnoreCase));

            if (string.IsNullOrEmpty(resourceName))
            {
                Console.Error.WriteLine("payload.zip resource not found.");
                return 10;
            }

            string zipPath = Path.Combine(tempRoot, "payload.zip");
            using (Stream input = assembly.GetManifestResourceStream(resourceName))
            using (FileStream output = File.Create(zipPath))
            {
                input.CopyTo(output);
            }

            string payloadDir = Path.Combine(tempRoot, "payload");
            ZipFile.ExtractToDirectory(zipPath, payloadDir);

            string installCmd = Path.Combine(payloadDir, "install_ginger_dgx_console.cmd");
            if (!File.Exists(installCmd))
            {
                Console.Error.WriteLine("install_ginger_dgx_console.cmd not found.");
                return 11;
            }

            ProcessStartInfo psi = new ProcessStartInfo
            {
                FileName = "cmd.exe",
                Arguments = "/c \"" + installCmd + "\"",
                WorkingDirectory = payloadDir,
                UseShellExecute = false,
                CreateNoWindow = false
            };

            using (Process process = Process.Start(psi))
            {
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.ToString());
            return 99;
        }
    }
}

