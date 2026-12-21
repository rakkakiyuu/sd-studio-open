using System;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace SDStudioSetup
{
    internal static class InstallerFolderPicker
    {
        const uint PickFolders = 0x20, ForceFileSystem = 0x40, PathMustExist = 0x800;
        const uint FileSystemPath = 0x80058000;
        const int Cancelled = unchecked((int)0x800704C7);
        const string Home = "shell:::{F874310E-B6B7-47DC-BC84-B9E6B38F5903}";
        const string QuickAccess = "shell:::{679F85CB-0220-4080-B29B-5540CC05AAB6}";
        const string ThisPC = "shell:::{20D04FE0-3AEA-1069-A2D8-08002B30309D}";

        internal static string Select(IntPtr owner, string title, string initialPath)
        {
            var type = Type.GetTypeFromCLSID(new Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7"), true);
            var dialog = (IFileDialog)Activator.CreateInstance(type);
            try
            {
                dialog.SetOptions(PickFolders | ForceFileSystem | PathMustExist);
                dialog.SetTitle(title);
                if (initialPath == null)
                {
                    object preference = Registry.GetValue(
                        @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "LaunchTo", null);
                    if ((preference is int && (int)preference == 1) || (!SetFolder(dialog, Home) && !SetFolder(dialog, QuickAccess)))
                        SetFolder(dialog, ThisPC);
                }
                else
                    SetFolder(dialog, initialPath);
                int result = dialog.Show(owner);
                if (result == Cancelled) return null;
                Marshal.ThrowExceptionForHR(result);
                IShellItem item;
                dialog.GetResult(out item);
                try
                {
                    IntPtr path;
                    item.GetDisplayName(FileSystemPath, out path);
                    try { return Marshal.PtrToStringUni(path); }
                    finally { Marshal.FreeCoTaskMem(path); }
                }
                finally { Marshal.ReleaseComObject(item); }
            }
            finally { Marshal.ReleaseComObject(dialog); }
        }

        static bool SetFolder(IFileDialog dialog, string path)
        {
            var iid = typeof(IShellItem).GUID;
            IShellItem folder;
            if (SHCreateItemFromParsingName(path, IntPtr.Zero, ref iid, out folder) < 0)
                return false;
            try { return dialog.SetFolder(folder) >= 0; }
            finally { Marshal.ReleaseComObject(folder); }
        }

        [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        static extern int SHCreateItemFromParsingName(string path, IntPtr context, ref Guid iid, out IShellItem item);

        [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IShellItem
        {
            void BindToHandler(IntPtr context, ref Guid handlerId, ref Guid interfaceId, out IntPtr result);
            void GetParent(out IShellItem parent);
            void GetDisplayName(uint displayName, out IntPtr name);
        }

        [ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IFileDialog
        {
            [PreserveSig] int Show(IntPtr owner);
            void SetFileTypes(uint count, IntPtr types);
            void SetFileTypeIndex(uint index);
            void GetFileTypeIndex(out uint index);
            void Advise(IntPtr events, out uint cookie);
            void Unadvise(uint cookie);
            void SetOptions(uint options);
            void GetOptions(out uint options);
            void SetDefaultFolder(IShellItem folder);
            [PreserveSig] int SetFolder(IShellItem folder);
            void GetFolder(out IShellItem folder);
            void GetCurrentSelection(out IShellItem item);
            void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name);
            void GetFileName(out IntPtr name);
            void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
            void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string text);
            void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
            void GetResult(out IShellItem result);
        }
    }
}
