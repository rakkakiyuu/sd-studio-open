using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Web.Script.Serialization;

namespace SDStudioCore
{
    internal static class Program
    {
        private static int Main(string[] args)
        {
            string self = Assembly.GetExecutingAssembly().Location;
            string exeName = Path.GetFileName(self).ToLowerInvariant();

            // Mode A: Native uninstaller when invoked as installer\unins000.exe
            if (exeName.StartsWith("unins"))
            {
                return RunUninstall(self, args);
            }

            // Mode B: Silent core extractor when invoked by Setup.exe with /DIR=
            string targetDir = null;
            string logFile = null;
            foreach (string arg in args)
            {
                if (arg.StartsWith("/DIR=", StringComparison.OrdinalIgnoreCase))
                    targetDir = arg.Substring(5).Trim('"');
                else if (arg.StartsWith("/LOG=", StringComparison.OrdinalIgnoreCase))
                    logFile = arg.Substring(5).Trim('"');
            }
            if (string.IsNullOrWhiteSpace(targetDir)) return 1;

            string tempTools = Path.Combine(Path.GetTempPath(), "sd-core-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            try
            {
                Directory.CreateDirectory(targetDir);
                Directory.CreateDirectory(tempTools);
                ExtractResource("7z.exe", Path.Combine(tempTools, "7z.exe"));
                ExtractResource("7z.dll", Path.Combine(tempTools, "7z.dll"));

                var psi = new ProcessStartInfo
                {
                    FileName = Path.Combine(tempTools, "7z.exe"),
                    Arguments = string.Format("x -y \"-o{0}\" \"{1}\"", targetDir, self),
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true
                };
                using (var p = Process.Start(psi))
                {
                    string stdout = p.StandardOutput.ReadToEnd();
                    string stderr = p.StandardError.ReadToEnd();
                    p.WaitForExit();
                    if (!string.IsNullOrWhiteSpace(logFile))
                    {
                        try
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(logFile));
                            File.WriteAllText(logFile, stdout + Environment.NewLine + stderr);
                        }
                        catch { }
                    }
                    if (p.ExitCode != 0) return p.ExitCode;
                }

                // Write native uninstaller stub (PE-only without 7z payload) + unins000.dat
                string instDir = Path.Combine(targetDir, "installer");
                Directory.CreateDirectory(instDir);
                string uninsExe = Path.Combine(instDir, "unins000.exe");
                string uninsDat = Path.Combine(instDir, "unins000.dat");
                long peLen = GetPeLength(self);
                using (var src = File.OpenRead(self))
                using (var dst = File.Create(uninsExe))
                {
                    byte[] buf = new byte[65536];
                    long rem = peLen;
                    while (rem > 0)
                    {
                        int r = src.Read(buf, 0, (int)Math.Min(buf.Length, rem));
                        if (r <= 0) break;
                        dst.Write(buf, 0, r);
                        rem -= r;
                    }
                }
                File.WriteAllText(uninsDat, "SD-Studio-Core-Uninstaller-v1\n", Encoding.UTF8);
                return 0;
            }
            catch (Exception ex)
            {
                if (!string.IsNullOrWhiteSpace(logFile))
                {
                    try { File.WriteAllText(logFile, ex.ToString()); } catch { }
                }
                return 2;
            }
            finally
            {
                try { if (Directory.Exists(tempTools)) Directory.Delete(tempTools, true); } catch { }
            }
        }

        private static int RunUninstall(string selfPath, string[] args)
        {
            string completionFile = null;
            foreach (string arg in args ?? new string[0])
            {
                if (arg.StartsWith("/COMPLETIONFILE=", StringComparison.OrdinalIgnoreCase))
                    completionFile = arg.Substring(16).Trim('"');
            }
            try
            {
                string instDir = Path.GetDirectoryName(selfPath);
                string root = Path.GetDirectoryName(instDir);
                string coreJson = Path.Combine(instDir, "core-files.json");
                if (File.Exists(coreJson))
                {
                    var js = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
                    var items = js.Deserialize<List<Dictionary<string, object>>>(File.ReadAllText(coreJson, Encoding.UTF8));
                    if (items != null)
                    {
                        foreach (var item in items)
                        {
                            if (!item.ContainsKey("path")) continue;
                            string rel = Convert.ToString(item["path"]).Replace('/', '\\');
                            string full = Path.Combine(root, rel);
                            if (string.Equals(Path.GetFullPath(full), Path.GetFullPath(selfPath), StringComparison.OrdinalIgnoreCase)) continue;
                            if (rel.Equals("installer\\uninstall-request.json", StringComparison.OrdinalIgnoreCase)) continue;
                            try
                            {
                                if (File.Exists(full))
                                {
                                    File.SetAttributes(full, FileAttributes.Normal);
                                    File.Delete(full);
                                }
                            }
                            catch { }
                        }
                    }
                    try { File.Delete(coreJson); } catch { }
                }

                // Remove ownership markers so uninstall_cleanup.ps1 retires unins000.exe cleanly
                try { File.Delete(Path.Combine(root, "installed-product.txt")); } catch { }
                try { File.Delete(Path.ChangeExtension(selfPath, ".dat")); } catch { }

                foreach (string dir in Directory.GetDirectories(root, "*", SearchOption.AllDirectories).OrderByDescending(d => d.Length))
                {
                    try
                    {
                        if (Directory.GetFileSystemEntries(dir).Length == 0)
                            Directory.Delete(dir, false);
                    }
                    catch { }
                }
                if (!string.IsNullOrWhiteSpace(completionFile))
                {
                    try
                    {
                        Directory.CreateDirectory(Path.GetDirectoryName(completionFile));
                        File.WriteAllText(completionFile, "0", new UTF8Encoding(false));
                    }
                    catch { }
                }
                return 0;
            }
            catch
            {
                if (!string.IsNullOrWhiteSpace(completionFile))
                {
                    try
                    {
                        Directory.CreateDirectory(Path.GetDirectoryName(completionFile));
                        File.WriteAllText(completionFile, "1", new UTF8Encoding(false));
                    }
                    catch { }
                }
                return 1;
            }
        }

        private static long GetPeLength(string exePath)
        {
            using (var fs = File.OpenRead(exePath))
            using (var br = new BinaryReader(fs))
            {
                fs.Seek(0x3C, SeekOrigin.Begin);
                int peOff = br.ReadInt32();
                fs.Seek(peOff + 6, SeekOrigin.Begin);
                ushort nsec = br.ReadUInt16();
                fs.Seek(peOff + 20, SeekOrigin.Begin);
                ushort optSz = br.ReadUInt16();
                int secOff = peOff + 24 + optSz;
                long end = 0;
                for (int i = 0; i < nsec; i++)
                {
                    fs.Seek(secOff + i * 40 + 16, SeekOrigin.Begin);
                    uint rawSz = br.ReadUInt32();
                    uint rawPtr = br.ReadUInt32();
                    if ((long)rawPtr + rawSz > end) end = (long)rawPtr + rawSz;
                }
                return end;
            }
        }

        private static void ExtractResource(string name, string dst)
        {
            var asm = Assembly.GetExecutingAssembly();
            string res = asm.GetManifestResourceNames()
                .FirstOrDefault(r => r.EndsWith(name, StringComparison.OrdinalIgnoreCase));
            using (var s = asm.GetManifestResourceStream(res))
            using (var fs = File.Create(dst))
                s.CopyTo(fs);
        }
    }
}
