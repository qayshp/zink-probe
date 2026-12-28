// Built with the Windows .NET Framework C# compiler as a windowed application.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Printing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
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

    internal string FindWorker(dynamic folder)
    {
        dynamic task = FindTask(folder);
        if (task == null) return null;
        var action = task.Definition.Actions[1];
        const string pathArgument = "\"([^\"]+)\" ";
        Match args = Regex.Match((string)action.Arguments ?? "", "^(?:" + pathArgument + "){5}([0-9]{1,5})$");
        return args.Success ? args.Groups[1].Captures[0].Value : null;
    }
}

internal sealed class UpdateCheckResult
{
    internal readonly string Status;
    internal readonly string Summary;
    internal readonly string Message;

    internal UpdateCheckResult(string status, string summary, string message)
    {
        Status = status;
        Summary = summary;
        Message = message;
    }

    internal static UpdateCheckResult Failure(string message)
    {
        return new UpdateCheckResult("error", "Update check failed", message);
    }
}

internal static class SelectTrayVersion
{
    internal static string Current()
    {
        var attribute = (AssemblyInformationalVersionAttribute)Attribute.GetCustomAttribute(
            typeof(SelectTrayVersion).Assembly, typeof(AssemblyInformationalVersionAttribute));
        string value = attribute == null ? null : attribute.InformationalVersion;
        return String.IsNullOrWhiteSpace(value) ? "development build" : value.Trim();
    }
}

internal sealed class SelectTray : ApplicationContext
{
    private readonly ContextMenuStrip menu = new ContextMenuStrip();
    private readonly NotifyIcon tray;
    private readonly Icon icon;
    private bool checking;
    private bool disposed;
    private string lastCheckSummary;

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

    internal static string Version
    {
        get { return SelectTrayVersion.Current(); }
    }

    internal static string VersionLabel
    {
        get { return "Version " + Version; }
    }

    internal static bool IsReleaseVersion(string value)
    {
        return Regex.IsMatch(value ?? "", @"^(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})(?:rc[1-9][0-9]{0,8})?$");
    }

    internal static string UpdateCommandArguments(string version, string channel, bool legacy = false)
    {
        if (!IsReleaseVersion(version))
            throw new ArgumentException("The installed version is not a release version.");
        if (channel != "stable" && channel != "candidate")
            throw new ArgumentException("The update channel must be stable or candidate.");
        // Tray-only upgrades leave RC1 queue environments untouched. Pass values
        // as argv to fixed code and use the same read-only API as the new helper.
        if (legacy)
            return "-I -c \"import json,sys; from zink_probe import updates; " +
                "print(json.dumps(updates.check('windows-setup',installed=sys.argv[1],channel=sys.argv[2])))\" " +
                version + " " + channel;
        return "-I -m zink_probe.update_check --target windows-setup --installed-version " +
            version + " --channel " + channel;
    }

    internal static string UpdateChannel(string version, string scheduleJson)
    {
        string saved = JsonString(scheduleJson, "channel");
        if (saved == "stable" || saved == "candidate") return saved;
        return !String.IsNullOrEmpty(version) && version.IndexOf("rc", StringComparison.Ordinal) >= 0
            ? "candidate" : "stable";
    }

    internal static string[] UpdateStatusLabels(string scheduleJson, string latestJson)
    {
        var labels = new List<string>();
        string channel = JsonString(scheduleJson, "channel");
        if (channel == "stable" || channel == "candidate")
        {
            bool capture = Regex.IsMatch(scheduleJson, "\"capture_versions\"\\s*:\\s*\\{");
            string mode = capture ? "selected capture queues" : "downloads only";
            labels.Add("Automatic updates: " + mode + " (" + channel + ")");
        }
        else if (!String.IsNullOrEmpty(scheduleJson))
            labels.Add("Automatic updates: configuration invalid");
        else
            labels.Add("Automatic updates: off");
        if (!String.IsNullOrEmpty(latestJson))
        {
            string status = JsonString(latestJson, "status");
            string latest = JsonString(latestJson, "latest_version");
            if ((status == "downloaded" || status == "already_staged") && !String.IsNullOrEmpty(latest))
                labels.Add("Update " + latest + " ready to install");
            else if (status == "next_launch" && IsReleaseVersion(latest))
                labels.Add("Capture " + latest + " set for next launch");
            else if (status == "deferred")
                labels.Add("Capture update deferred - check schedule status");
            else if (status == "up_to_date" || status == "installed_newer")
                labels.Add("Last automatic check: up to date");
            else if (status == "no_release")
                labels.Add("Last automatic check: no release");
            else if (status == "asset_missing")
                labels.Add("Last automatic check: no Windows setup");
            else if (status == "error")
                labels.Add("Last automatic check failed");
        }
        return labels.ToArray();
    }

    internal static UpdateCheckResult InterpretUpdateCheck(string json, string version, string channel)
    {
        string error = JsonString(json, "error");
        if (!String.IsNullOrEmpty(error))
            return UpdateCheckResult.Failure("Could not check for updates: " + error);
        string status = JsonString(json, "status");
        if (String.IsNullOrEmpty(status))
            return UpdateCheckResult.Failure("The update check did not return a status.");
        string latest = JsonString(json, "latest_version");
        switch (status)
        {
            case "up_to_date":
                return new UpdateCheckResult(status, "Up to date", "Zink Probe " + version + " is up to date.");
            case "installed_newer":
                return new UpdateCheckResult(status, "Installed version is newer than the latest release",
                    "Zink Probe " + version + " is newer than the latest published release" +
                    (String.IsNullOrEmpty(latest) ? "" : " (" + latest + ")") + ".");
            case "available":
                if (String.IsNullOrEmpty(latest))
                    return UpdateCheckResult.Failure("The update check reported an update without a version.");
                string message = "Zink Probe " + version + " is installed. Version " + latest + " is available.";
                string release = JsonString(json, "release_url");
                if (!String.IsNullOrEmpty(release)) message += "\n\nRelease: " + release;
                message += "\n\nApply a downloaded setup bundle while the queue is idle.";
                return new UpdateCheckResult(status, "Update " + latest + " available", message);
            case "no_release":
                return new UpdateCheckResult(status, "No release on the " + channel + " channel",
                    "No published release was found on the " + channel + " channel.");
            case "asset_missing":
                return new UpdateCheckResult(status,
                    "No Windows setup bundle" + (String.IsNullOrEmpty(latest) ? "" : " for " + latest),
                    "Release " + (latest ?? "unknown") + " does not include a Windows setup bundle.");
            default:
                return UpdateCheckResult.Failure("Unexpected update check result: " + status);
        }
    }

    internal static string JsonString(string json, string name)
    {
        if (String.IsNullOrEmpty(json)) return null;
        Match match = Regex.Match(json, "\"" + Regex.Escape(name) + "\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
        if (!match.Success) return null;
        string value = match.Groups[1].Value;
        var output = new StringBuilder();
        for (int index = 0; index < value.Length; index++)
        {
            char character = value[index];
            if (character != '\\' || index + 1 >= value.Length)
            {
                output.Append(character);
                continue;
            }
            char escaped = value[++index];
            switch (escaped)
            {
                case 'n': output.Append('\n'); break;
                case 'r': output.Append('\r'); break;
                case 't': output.Append('\t'); break;
                case 'b': output.Append('\b'); break;
                case 'f': output.Append('\f'); break;
                case 'u':
                    {
                        int code;
                        if (index + 4 < value.Length &&
                            Int32.TryParse(value.Substring(index + 1, 4), System.Globalization.NumberStyles.HexNumber,
                                System.Globalization.CultureInfo.InvariantCulture, out code))
                        {
                            output.Append((char)code);
                            index += 4;
                        }
                        else output.Append("\\u");
                        break;
                    }
                default: output.Append(escaped); break;
            }
        }
        return output.ToString();
    }

    private static string ReadUpdateFile(string name)
    {
        try
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (String.IsNullOrEmpty(local)) return null;
            string path = Path.Combine(local, "ZinkProbe", "queue-updates", name);
            return File.Exists(path) ? File.ReadAllText(path) : null;
        }
        catch (Exception) { return null; }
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
        menu.Items.Add(VersionLabel).Enabled = false;
        foreach (string label in UpdateStatusLabels(ReadUpdateFile("schedule.json"), ReadUpdateFile("latest.json")))
            menu.Items.Add(label).Enabled = false;
        var check = new ToolStripMenuItem(checking ? "Checking for updates..." : "Check for updates...");
        check.Enabled = !checking;
        check.Click += (s, e) => BeginUpdateCheck();
        menu.Items.Add(check);
        if (!String.IsNullOrEmpty(lastCheckSummary)) menu.Items.Add(lastCheckSummary).Enabled = false;
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Printers & scanners", null, (s, e) => RunMenuAction(delegate {
            Process.Start(new ProcessStartInfo("ms-settings:printers") { UseShellExecute = true });
        }));
        menu.Items.Add("Quit tray icon", null, (s, e) => ExitThread());
        return menu;
    }

    private void BeginUpdateCheck()
    {
        if (checking) return;
        string version = Version;
        if (!IsReleaseVersion(version))
        {
            MessageBox.Show("This build does not record a numbered release version, so it cannot check for updates.",
                "HP Sprocket Select", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return;
        }
        checking = true;
        lastCheckSummary = null;
        var worker = new BackgroundWorker();
        worker.DoWork += delegate(object sender, DoWorkEventArgs args) {
            args.Result = RunUpdateCheck(version);
        };
        worker.RunWorkerCompleted += delegate(object sender, RunWorkerCompletedEventArgs args) {
            checking = false;
            UpdateCheckResult result = args.Error != null
                ? UpdateCheckResult.Failure("The update check failed: " + args.Error.Message)
                : args.Result as UpdateCheckResult;
            if (result == null) result = UpdateCheckResult.Failure("The update check returned no result.");
            lastCheckSummary = result.Summary;
            ((BackgroundWorker)sender).Dispose();
            if (disposed) return;
            MessageBox.Show(result.Message, "HP Sprocket Select", MessageBoxButtons.OK,
                result.Status == "error" ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
        };
        worker.RunWorkerAsync();
    }

    private static string FindWorkerPython()
    {
        var names = new List<string>();
        foreach (string name in PrinterSettings.InstalledPrinters) names.Add(name);
        dynamic folder;
        try { folder = TaskFolder(); }
        catch (COMException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
        foreach (var queue in SelectQueue.Installed(names))
        {
            string worker = queue.FindWorker(folder);
            if (!String.IsNullOrEmpty(worker) && File.Exists(worker)) return worker;
        }
        return null;
    }

    internal static UpdateCheckResult RunUpdateCheck(string version)
    {
        try
        {
            string channel = UpdateChannel(version, ReadUpdateFile("schedule.json"));
            string worker = FindWorkerPython();
            if (String.IsNullOrEmpty(worker))
                return UpdateCheckResult.Failure(
                    "No installed Select queue was found to run the update check. Install a queue with the current setup bundle and try again.");
            string environment = Path.GetDirectoryName(Path.GetDirectoryName(worker));
            bool legacy = !File.Exists(Path.Combine(environment, @"Lib\site-packages\zink_probe\update_check.py"));
            var start = new ProcessStartInfo(worker, UpdateCommandArguments(version, channel, legacy))
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                WorkingDirectory = Path.GetTempPath(),
            };
            using (var process = Process.Start(start))
            {
                if (process == null) return UpdateCheckResult.Failure("The update check could not start.");
                Task<string> output = process.StandardOutput.ReadToEndAsync();
                Task<string> errors = process.StandardError.ReadToEndAsync();
                if (!process.WaitForExit(90000))
                {
                    try { process.Kill(); } catch (Exception) {}
                    return UpdateCheckResult.Failure("The update check timed out.");
                }
                UpdateCheckResult result = InterpretUpdateCheck(output.Result, version, channel);
                if (result.Status == "error" && process.ExitCode != 0 && !String.IsNullOrEmpty(errors.Result))
                    return UpdateCheckResult.Failure("The update check failed: " + errors.Result.Trim());
                return result;
            }
        }
        catch (Exception error)
        {
            return UpdateCheckResult.Failure("The update check failed: " + error.Message);
        }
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
        disposed = true;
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
