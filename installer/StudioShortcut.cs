using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

// WScript.Shell converts paths through the system code page. Use the Unicode
// shell interface for both setup and uninstallation, including ownership checks.
public static class StudioShortcut
{
    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellLinkW
    {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int size, IntPtr data, uint flags);
        void GetIDList(out IntPtr value);
        void SetIDList(IntPtr value);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int size);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string value);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int size);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string value);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int size);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string value);
        void GetHotkey(out short value);
        void SetHotkey(short value);
        void GetShowCmd(out int value);
        void SetShowCmd(int value);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int size, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string value, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string value, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string value);
    }

    static void WithLink(string path, Action<IShellLinkW> action)
    {
        var type = Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046"));
        var link = (IShellLinkW)Activator.CreateInstance(type);
        try {
            if (File.Exists(path)) ((IPersistFile)link).Load(path, 0);
            action(link);
        } finally { Marshal.FinalReleaseComObject(link); }
    }

    public static string WorkingDirectory(string path)
    {
        var value = new StringBuilder(32768);
        WithLink(path, link => link.GetWorkingDirectory(value, value.Capacity));
        return value.ToString();
    }

    public static void Create(string root, string desktop)
    {
        Update(root, Path.Combine(desktop, "SD Studio.lnk"), false);
        Update(root, Path.Combine(desktop, "SD Studio 1.0 Beta.lnk"), true);
    }

    public static void Update(string root, string path, bool remove)
    {
        if (remove && !File.Exists(path)) return;
        var current = Path.Combine(root, @"comfyui\ComfyUI_windows_portable\python_embeded\pythonw.exe");
        var legacy = Path.Combine(root, @"runtime\pythonw.exe");
        var entry = Path.Combine(root, "portable.py");
        WithLink(path, link => {
            var value = new StringBuilder(32768);
            link.GetPath(value, value.Capacity, IntPtr.Zero, 4);
            var target = value.ToString();
            bool owned = String.Equals(target, current, StringComparison.OrdinalIgnoreCase)
                      || String.Equals(target, legacy, StringComparison.OrdinalIgnoreCase);
            if (remove) {
                if (!owned) return;
                link.GetArguments(value, value.Capacity);
                if (value.ToString().IndexOf(entry, StringComparison.OrdinalIgnoreCase) >= 0)
                    File.Delete(path);
                return;
            }
            if (!owned && File.Exists(path))
                throw new IOException("An existing shortcut belongs to another installation");
            link.SetPath(current);
            link.SetArguments("-I \"" + entry + "\"");
            link.SetWorkingDirectory(root);
            link.SetIconLocation(Path.Combine(root, @"client\assets\tray.ico"), 0);
            link.SetDescription("SD Studio");
            ((IPersistFile)link).Save(path, true);
        });
    }
}
