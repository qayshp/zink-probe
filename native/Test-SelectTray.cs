// Offline checks for the menu's queue mapping and its task-start boundary.
using System;
using System.Drawing.Printing;
using System.IO;
using System.Linq;
using System.Windows.Forms;

internal static class SelectTrayTests
{
    static void Check(bool result, string label)
    {
        if (!result) throw new Exception(label);
    }

    static string Arguments(string runtime, string data)
    {
        return String.Join(" ", new[] {
            Path.Combine(runtime, @"venv\Scripts\python.exe"), Path.Combine(data, "config.json"),
            Path.Combine(data, "incoming"), Path.Combine(data, "spool"), Path.Combine(data, "bridge.log")
        }.Select(path => "\"" + path + "\"")) + " 8631";
    }

    [STAThread]
    private static void Main(string[] options)
    {
        string expectedVersion = null;
        int versionIndex = Array.IndexOf(options, "--expected-version");
        if (versionIndex >= 0 && versionIndex + 1 < options.Length) expectedVersion = options[versionIndex + 1];
        var names = new[] { "HP Sprocket Select (Preserve edges) (capture)", "Other Printer",
                            "HP Sprocket Select", "HP Sprocket Select (capture)", "HP Sprocket Select (Preserve edges)" };
        var queues = SelectQueue.Installed(names).ToArray();
        Check(queues.Length == 4 && queues[0].Live && !queues[3].Live, "Four distinct queues");
        Check(queues[0].TaskNames().SequenceEqual(new[] { "ZinkProbe-Select-Live", "ZinkProbe-Select" }),
              "Legacy live task");
        Check(queues[3].TaskNames().SequenceEqual(new[] { "ZinkProbe-Select-PreserveEdges" }),
              "Capture task");
        var root = @"C:\Users\Local User\AppData\Local\ZinkProbe";
        foreach (var queue in queues)
        {
            string data = Path.Combine(root, queue.Live ? "live" : "capture");
            string runtime = Path.Combine(data, @"runtime\af5cfc26e734441e8fdc904601f3f173");
            foreach (string installation in new[] { root, runtime })
            {
                string exe = Path.Combine(installation, @"bin\zink-ipp.exe");
                string arguments = Arguments(installation, data);
                Check(queue.MatchesAction(root, exe, arguments), "Trusted installed task");
                Check(!queue.MatchesAction(root, exe + ".old", arguments), "Unrecognized executable");
                Check(!queue.MatchesAction(root, exe, arguments.Replace("python.exe", "other.exe")), "Wrong worker");
                Check(!queue.MatchesAction(root, exe, arguments + " other"), "Extra arguments");
                Check(!queue.MatchesAction(root, exe, Arguments(installation, Path.Combine(root, queue.Live ? "capture" : "live"))),
                      "Wrong queue mode");
            }
        }
        string foreignRuntime = @"C:\Elsewhere\runtime\af5cfc26e734441e8fdc904601f3f173";
        Check(!queues[0].MatchesAction(root, Path.Combine(foreignRuntime, @"bin\zink-ipp.exe"),
              Arguments(foreignRuntime, Path.Combine(root, "live"))), "Unrelated task");
        string network = @"\\server\share";
        Check(!queues[0].MatchesAction(network, Path.Combine(network, @"bin\zink-ipp.exe"),
              Arguments(network, Path.Combine(network, "live"))), "Remote task directory");
        Check(!SelectQueue.Installed(new string[0]).Any(), "Empty queue list");
        Check(!String.IsNullOrEmpty(SelectTray.Version), "Tray version is present");
        Check(SelectTray.VersionLabel == "Version " + SelectTray.Version, "Version menu label");
        if (expectedVersion != null)
        {
            Check(SelectTray.Version == expectedVersion, "Embedded tray version");
            Check(SelectTray.IsReleaseVersion(SelectTray.Version), "Release tray version");
        }
        Check(SelectTray.IsReleaseVersion("0.1.0rc1") && SelectTray.IsReleaseVersion("1.2.3"), "Release versions");
        Check(!SelectTray.IsReleaseVersion("development build") && !SelectTray.IsReleaseVersion("0.1"),
              "Invalid versions");
        Check(SelectTray.UpdateChannel("0.1.0rc1", null) == "candidate", "Candidate default for prerelease");
        Check(SelectTray.UpdateChannel("0.1.0", null) == "stable", "Stable default");
        Check(SelectTray.UpdateChannel("0.1.0rc1", "{\"channel\":\"stable\"}") == "stable",
              "Saved stable channel");
        Check(SelectTray.UpdateChannel("0.1.0", "{\"channel\":\"candidate\"}") == "candidate",
              "Saved candidate channel");
        Check(SelectTray.UpdateChannel("0.1.0", "{\"channel\":\"other\"}") == "stable",
              "Invalid saved channel");
        Check(SelectTray.UpdateCommandArguments("0.1.0rc1", "candidate") ==
              "-I -m zink_probe.update_check --target windows-setup --installed-version 0.1.0rc1 --channel candidate",
              "Update check command");
        var legacy = SelectTray.UpdateCommandArguments("0.1.0rc2", "candidate", true);
        Check(legacy.StartsWith("-I -c \"") && legacy.Contains("updates.check('windows-setup'") &&
              legacy.EndsWith("\" 0.1.0rc2 candidate"), "RC1 worker uses check only, with separate arguments");
        var upToDate = SelectTray.InterpretUpdateCheck(
            "{\"status\":\"up_to_date\",\"installed_version\":\"0.1.0rc1\",\"latest_version\":\"0.1.0rc1\",\"ok\":true}",
            "0.1.0rc1", "candidate");
        Check(upToDate.Status == "up_to_date" && upToDate.Summary == "Up to date", "Up-to-date result");
        var available = SelectTray.InterpretUpdateCheck(
            "{\"status\":\"available\",\"latest_version\":\"0.2.0rc1\",\"release_url\":\"https://github.com/qayshp/zink-probe/releases/tag/v0.2.0rc1\",\"ok\":true}",
            "0.1.0rc1", "candidate");
        Check(available.Status == "available" && available.Summary == "Update 0.2.0rc1 available",
              "Available result");
        Check(available.Message.Contains("0.2.0rc1"), "Available message names version");
        var failed = SelectTray.InterpretUpdateCheck("{\"error\":\"UpdateError: Offline\",\"ok\":false}",
            "0.1.0rc1", "candidate");
        Check(failed.Status == "error" && failed.Summary == "Update check failed", "Failed result");
        Check(SelectTray.JsonString("{\"message\":\"quoted \\\"value\\\"\"}", "message") == "quoted \"value\"",
              "JSON string unescape");
        var labels = SelectTray.UpdateStatusLabels("{\"channel\":\"candidate\"}",
            "{\"status\":\"downloaded\",\"latest_version\":\"0.2.0rc1\"}");
        Check(labels.Length == 2 && labels[0] == "Automatic updates: downloads only (candidate)" &&
              labels[1] == "Update 0.2.0rc1 ready to install", "Update status labels");
        string capture = "{\"channel\":\"stable\", \"capture_versions\": {\"fill\":\"0.2.0\"}}";
        labels = SelectTray.UpdateStatusLabels(capture, "{\"status\":\"next_launch\",\"latest_version\":\"0.2.0\"}");
        Check(labels.Length == 2 && labels[0] == "Automatic updates: selected capture queues (stable)" &&
              labels[1] == "Capture 0.2.0 set for next launch", "Capture upgrade status");
        labels = SelectTray.UpdateStatusLabels(capture, "{\"status\":\"deferred\"}");
        Check(labels.Length == 2 && labels[1].StartsWith("Capture update deferred"), "Deferred update status");
        labels = SelectTray.UpdateStatusLabels(null, null);
        Check(labels.Length == 1 && labels[0] == "Automatic updates: off", "Disabled update status");
        labels = SelectTray.UpdateStatusLabels("not json", null);
        Check(labels.Length == 1 && labels[0] == "Automatic updates: configuration invalid",
              "Invalid update status");
        Console.WriteLine("Tray queue, version and update routing passed.");
        if (Array.IndexOf(options, "--inspect-installed") >= 0)
        {
            object folder = SelectTray.TaskFolder();
            foreach (var queue in SelectQueue.Installed(PrinterSettings.InstalledPrinters.Cast<string>()))
            {
                dynamic task = queue.FindTask(folder);
                Check(task != null, "Could not verify task for " + queue.Name);
                Console.WriteLine("{0}: {1}, scheduler state {2}", queue.Name, (string)task.Name, (int)task.State);
            }
        }
        if (Array.IndexOf(options, "--check-release") >= 0)
        {
            var result = SelectTray.RunUpdateCheck(SelectTray.Version);
            Console.WriteLine("Tray release check: {0} ({1})", result.Message, result.Status);
            Check(result.Status != "error", "Installed worker release check failed");
        }
        if (Array.IndexOf(options, "--ui-lifecycle") < 0) return;

        // Opt in only for CI or an isolated non-user desktop. No menu action is invoked.
        Application.EnableVisualStyles();
        using (var context = new SelectTray())
        using (var timer = new Timer { Interval = 200 })
        {
            var items = context.RefreshMenu().Items.Cast<ToolStripItem>().ToArray();
            var quit = items.Single(item => item.Text == "Quit tray icon");
            var versionItem = items.Single(item => item.Text == SelectTray.VersionLabel);
            Check(!versionItem.Enabled, "Version menu item is disabled");
            Check(items.Any(item => item.Text.StartsWith("Automatic updates:") && !item.Enabled),
                  "Automatic update status line is disabled");
            var checkItem = items.Single(item => item.Text == "Check for updates...");
            Check(checkItem.Enabled, "Update check menu item is enabled");
            foreach (var queue in SelectQueue.Installed(PrinterSettings.InstalledPrinters.Cast<string>()))
            {
                var entry = (ToolStripMenuItem)items.Single(item => item.Text == queue.Label);
                Check(entry.DropDownItems.Cast<ToolStripItem>().Any(item => item.Text == "Open print queue"),
                      "Missing Windows print queue action");
            }
            timer.Tick += delegate { timer.Stop(); quit.PerformClick(); };
            timer.Start();
            Application.Run(context);
        }
        Console.WriteLine("Notification icon and menu created, refreshed, and disposed.");
    }
}
