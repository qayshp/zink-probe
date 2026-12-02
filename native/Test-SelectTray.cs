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
        Console.WriteLine("Tray queue and task routing passed.");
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
        if (Array.IndexOf(options, "--ui-lifecycle") < 0) return;

        // Opt in only for CI or an isolated non-user desktop. No menu action is invoked.
        Application.EnableVisualStyles();
        using (var context = new SelectTray())
        using (var timer = new Timer { Interval = 200 })
        {
            var items = context.RefreshMenu().Items.Cast<ToolStripItem>().ToArray();
            var quit = items.Single(item => item.Text == "Quit tray icon");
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
