using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;
using System.Windows.Forms;

static class Program
{
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr LoadLibrary(string name);
    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")]
    private static extern bool ShowWindowAsync(IntPtr window, int command);

    [STAThread]
    static void Main()
    {
        bool firstInstance;
        using (var instance = new Mutex(true, @"Local\DAO-Configurator-WebView2", out firstInstance))
        {
            if (firstInstance)
            {
                try { Start(); }
                finally { instance.ReleaseMutex(); }
            }
            else
            {
                using (var current = Process.GetCurrentProcess())
                    foreach (var other in Process.GetProcessesByName(current.ProcessName))
                        using (other)
                        {
                            if (other.Id == current.Id || other.MainWindowHandle == IntPtr.Zero) continue;
                            ShowWindowAsync(other.MainWindowHandle, 9);
                            SetForegroundWindow(other.MainWindowHandle);
                            break;
                        }
            }
        }
    }

    static void Start()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try
        {
            string root = InstallPayload();
            AppDomain.CurrentDomain.AssemblyResolve += (sender, args) =>
            {
                string name = new AssemblyName(args.Name).Name;
                if (name != "Microsoft.Web.WebView2.Core" && name != "Microsoft.Web.WebView2.WinForms") return null;
                return Assembly.LoadFrom(Path.Combine(root, name + ".dll"));
            };
            if (LoadLibrary(Path.Combine(root, "WebView2Loader.dll")) == IntPtr.Zero)
                throw new System.ComponentModel.Win32Exception();
            RunConfigurator(root);
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "DAO Configurator", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
    static void RunConfigurator(string root) { Application.Run(new Configurator(root)); }

    static string InstallPayload()
    {
        using (var bundle = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
        using (var sha = SHA256.Create())
        {
            string hash = BitConverter.ToString(sha.ComputeHash(bundle)).Replace("-", "");
            string parent = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DAO-Configurator-WebView2");
            Directory.CreateDirectory(parent);
            string root = Path.Combine(parent, hash);
            if (Directory.Exists(root)) return root;
            string stage = root + "-" + Guid.NewGuid().ToString("N");
            try
            {
                bundle.Position = 0;
                Directory.CreateDirectory(stage);
                using (var archive = new ZipArchive(bundle, ZipArchiveMode.Read))
                    archive.ExtractToDirectory(stage);
                try { Directory.Move(stage, root); }
                catch (IOException) { if (!Directory.Exists(root)) throw; }
            }
            finally
            {
                if (Directory.Exists(stage)) Directory.Delete(stage, true);
            }
            return root;
        }
    }
}
