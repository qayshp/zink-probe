// Built with the Windows .NET Framework C# compiler as a windowed application.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Printing;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

internal sealed class SelectQueue
{
    public readonly string Name;
    public readonly string Label;
    public readonly string TaskStem;
    public readonly bool Live;

    private SelectQueue(bool preserve, bool live)
    {
        Live = live;
        Name = "HP Sprocket Select" + (preserve ? " (Preserve edges)" : "") + (live ? "" : " (capture)");
        Label = (preserve ? "Preserve edges" : "Borderless") + (live ? " - Print" : " - Capture only");
        TaskStem = "ZinkProbe-Select" + (preserve ? "-PreserveEdges" : "");
    }

    internal static IEnumerable<SelectQueue> Installed(IEnumerable<string> printerNames)
    {
        var names = new HashSet<string>(printerNames, StringComparer.OrdinalIgnoreCase);
        foreach (bool live in new[] { true, false })
        foreach (bool preserve in new[] { false, true })
        {
            var queue = new SelectQueue(preserve, live);
            if (names.Contains(queue.Name)) yield return queue;
        }
    }

    internal IEnumerable<string> TaskNames()
    {
        if (Live) yield return TaskStem + "-Live";
        // Early live installs reused the capture-era task name. Check its actual config argument.
        yield return TaskStem;
    }

    private static bool SamePath(string a, string b)
    {
        return String.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase);
    }

    internal bool MatchesAction(string root, string exe, string arguments)
    {
        if (String.IsNullOrEmpty(root) || !Regex.IsMatch(root, @"^[A-Za-z]:[\\/]") ||
            String.IsNullOrEmpty(exe) || !Path.IsPathRooted(exe)) return false;
        const string pathArgument = "\"([^\"]+)\" ";
        Match args = Regex.Match(arguments ?? "", "^(?:" + pathArgument + "){5}([0-9]{1,5})$");
        int port;
        if (!args.Success || !Int32.TryParse(args.Groups[2].Value, out port) || port < 1024 || port > 65535) return false;
        CaptureCollection paths = args.Groups[1].Captures;
        string data = Path.Combine(root, Live ? "live" : "capture");
        string runtime = Path.GetDirectoryName(Path.GetDirectoryName(Path.GetFullPath(exe)));
        if (String.IsNullOrEmpty(runtime)) return false;
        if (!SamePath(runtime, root))
        {
            Guid install;
            if (!Guid.TryParseExact(Path.GetFileName(runtime), "N", out install) ||
                !SamePath(Path.GetDirectoryName(runtime), Path.Combine(data, "runtime"))) return false;
        }
        return SamePath(exe, Path.Combine(runtime, @"bin\zink-ipp.exe")) &&
            SamePath(paths[0].Value, Path.Combine(runtime, @"venv\Scripts\python.exe")) &&
            SamePath(paths[1].Value, Path.Combine(data, "config.json")) &&
            SamePath(paths[2].Value, Path.Combine(data, "incoming")) &&
            SamePath(paths[3].Value, Path.Combine(data, "spool")) &&
            SamePath(paths[4].Value, Path.Combine(data, "bridge.log"));
    }

    internal dynamic FindTask(dynamic folder)
    {
        foreach (string name in TaskNames())
        {
            dynamic task;
            try { task = folder.GetTask(name); }
            catch (FileNotFoundException) { continue; }
            catch (COMException error)
            {
                if (error.ErrorCode == unchecked((int)0x80070002)) continue;
                throw;
            }
            var definition = task.Definition;
            if ((int)definition.Actions.Count != 1 || (int)definition.Principal.LogonType != 3 ||
                (int)definition.Principal.RunLevel != 0) continue;
            string user = definition.Principal.UserId;
            if (String.IsNullOrEmpty(user)) continue;
            SecurityIdentifier owner;
            try
            {
                owner = user.StartsWith("S-1-", StringComparison.OrdinalIgnoreCase)
                    ? new SecurityIdentifier(user)
                    : (SecurityIdentifier)new NTAccount(user).Translate(typeof(SecurityIdentifier));
            }
            catch (IdentityNotMappedException) { continue; }
            using (var identity = WindowsIdentity.GetCurrent())
                if (!owner.Equals(identity.User)) continue;
            var action = definition.Actions[1];
            if ((int)action.Type == 0 && MatchesAction((string)action.WorkingDirectory, (string)action.Path,
                                                       (string)action.Arguments)) return task;
        }
        return null;
    }
}

internal sealed class SelectTray : ApplicationContext
{
    private readonly ContextMenuStrip menu = new ContextMenuStrip();
    private readonly NotifyIcon tray;
    private readonly Icon icon;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct StockIconInfo
    {
        public uint Size;
        public IntPtr Handle;
        public int SystemIndex, IconIndex;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string Path;
    }
    [DllImport("shell32.dll")]
    private static extern int SHGetStockIconInfo(int id, uint flags, ref StockIconInfo info);
    [DllImport("user32.dll")]
    private static extern bool DestroyIcon(IntPtr handle);

    private static Icon PrinterIcon()
    {
        var info = new StockIconInfo { Size = (uint)Marshal.SizeOf(typeof(StockIconInfo)) };
        if (SHGetStockIconInfo(16 /* SIID_PRINTER */, 0x101 /* ICON | SMALLICON */, ref info) != 0)
            return (Icon)SystemIcons.Application.Clone();
        try { return (Icon)Icon.FromHandle(info.Handle).Clone(); }
        finally { DestroyIcon(info.Handle); }
    }

    [STAThread]
    private static void Main()
    {
        bool first;
        using (var id = WindowsIdentity.GetCurrent())
        using (var singleton = new Mutex(true, @"Local\ZinkProbe-Select-Tray-" + id.User.Value, out first))
        {
            if (!first) return;
            Application.EnableVisualStyles();
            using (var context = new SelectTray()) Application.Run(context);
        }
    }

    internal SelectTray()
    {
        icon = PrinterIcon();
        tray = new NotifyIcon { Icon = icon, Text = "HP Sprocket Select queues", ContextMenuStrip = menu };
        // WinForms checks for menu items before raising Opening.
        menu.Items.Add("Print queues");
        menu.Opening += (sender, args) => RefreshMenu();
        tray.MouseClick += (sender, args) => {
            if (args.Button == MouseButtons.Left) menu.Show(Cursor.Position);
        };
        tray.Visible = true;
    }

    internal static dynamic TaskFolder()
    {
        dynamic scheduler = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true));
        scheduler.Connect();
        return scheduler.GetFolder(@"\");
    }

    internal ContextMenuStrip RefreshMenu()
    {
        while (menu.Items.Count > 0) menu.Items[0].Dispose();
        try
        {
            var names = new List<string>();
            foreach (string name in PrinterSettings.InstalledPrinters) names.Add(name);
            dynamic folder = null;
            try { folder = TaskFolder(); }
            catch (COMException) {} // The spooler queue can still be opened.
            catch (UnauthorizedAccessException) {}
            foreach (var queue in SelectQueue.Installed(names)) AddQueue(queue, (object)folder);
            if (menu.Items.Count == 0) menu.Items.Add("No Select queues installed").Enabled = false;
        }
        catch (Exception) { menu.Items.Add("Windows print queues unavailable").Enabled = false; }
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Printers & scanners", null, (s, e) => RunMenuAction(delegate {
            Process.Start(new ProcessStartInfo("ms-settings:printers") { UseShellExecute = true });
        }));
        menu.Items.Add("Quit tray icon", null, (s, e) => ExitThread());
        return menu;
    }

    private void AddQueue(SelectQueue queue, dynamic folder)
    {
        var item = new ToolStripMenuItem(queue.Label);
        menu.Items.Add(item);
        int state = 0;
        try
        {
            if (folder != null)
            {
                dynamic task = queue.FindTask(folder);
                if (task != null) state = (int)task.State;
            }
        }
        catch (Exception) {} // Ignore failed diagnostics for this queue, keeping its spooler controls.
        string[] states = { "Bridge status unavailable", "Bridge task disabled", "Bridge start queued",
                            "Bridge stopped", "Bridge task running" };
        item.DropDownItems.Add(states[state >= 0 && state < states.Length ? state : 0]).Enabled = false;
        item.DropDownItems.Add("Open print queue", null, (s, e) => RunMenuAction(delegate {
            string system = Environment.SystemDirectory;
            string args = "\"" + Path.Combine(system, "printui.dll") + "\",PrintUIEntry /o /n \"" + queue.Name + "\"";
            Process.Start(new ProcessStartInfo(Path.Combine(system, "rundll32.exe"), args) { UseShellExecute = false });
        }));
        if (state == 3)
        {
            item.DropDownItems.Add("Start bridge and process queued jobs", null, (s, e) => RunMenuAction(delegate {
                // Re-read the task and action after the click; a queue may have been reinstalled.
                dynamic task = queue.FindTask(TaskFolder());
                if (task == null || (int)task.State != 3)
                    throw new InvalidOperationException("The bridge task changed. Reopen the menu to check its state.");
                task.Run(null);
            }));
        }
    }

    private static void RunMenuAction(Action action)
    {
        try { action(); }
        catch (Exception e) { MessageBox.Show(e.Message, "HP Sprocket Select", MessageBoxButtons.OK, MessageBoxIcon.Information); }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            tray.Visible = false;
            tray.Dispose();
            menu.Dispose();
            icon.Dispose();
        }
        base.Dispose(disposing);
    }
}
