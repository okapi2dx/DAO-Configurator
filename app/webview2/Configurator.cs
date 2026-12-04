using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Media;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed partial class Configurator : Form
{
    const string Page = "https://dao-configurator.local/index.html";
    readonly string root;
    readonly WebView2 web = new WebView2();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    readonly Timer deviceChange = new Timer { Interval = 250 };
    bool communicating;
    bool flashing;
    bool inspecting;
    Firmware firmware;

    public Configurator(string root)
    {
        this.root = root;
        Text = "DAO Configurator";
        ClientSize = new Size(980, 750);
        MinimumSize = new Size(720, 650);
        web.Dock = DockStyle.Fill;
        Controls.Add(web);
        deviceChange.Tick += (s, e) =>
        {
            deviceChange.Stop();
            if (!flashing) Post(new { topic = "devices" });
        };
        FormClosing += async (s, e) =>
        {
            if (flashing) { e.Cancel = true; return; }
            StopMonitors();
            if (led == null) return;
            e.Cancel = true;
            await StopLed();
            if (!IsDisposed) Close();
        };
        FormClosed += (s, e) => deviceChange.Dispose();
        Shown += Initialize;
    }

    protected override void WndProc(ref Message message)
    {
        base.WndProc(ref message);
        // WM_DEVICECHANGE / DBT_DEVNODES_CHANGED
        if (message.Msg == 0x0219 && message.WParam.ToInt64() == 7 && !flashing)
        {
            deviceChange.Stop();
            deviceChange.Start();
        }
    }

    async void Initialize(object sender, EventArgs args)
    {
        try
        {
            string profile = Path.Combine(Path.GetDirectoryName(root), "profile");
            var environment = await CoreWebView2Environment.CreateAsync(null, profile);
            await web.EnsureCoreWebView2Async(environment);
            var core = web.CoreWebView2;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.NavigationStarting += (s, e) =>
            {
                if (e.Uri == Page)
                {
                    if (!flashing) StopMonitors();
                    return;
                }
                e.Cancel = true;
                if (e.IsUserInitiated) OpenExternal(e.Uri);
            };
            core.NewWindowRequested += (s, e) =>
            {
                e.Handled = true;
                if (e.IsUserInitiated) OpenExternal(e.Uri);
            };
            core.PermissionRequested += (s, e) => { e.State = CoreWebView2PermissionState.Deny; };
            core.SetVirtualHostNameToFolderMapping("dao-configurator.local", Path.Combine(root, "ui"), CoreWebView2HostResourceAccessKind.Deny);
            core.WebMessageReceived += HandleMessage;
            await core.AddScriptToExecuteOnDocumentCreatedAsync(File.ReadAllText(Path.Combine(root, "bridge.js")));
            core.Navigate(Page);
        }
        catch (Exception error)
        {
            MessageBox.Show(this, error.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
        }
    }

    static void OpenExternal(string value)
    {
        Uri url;
        if (Uri.TryCreate(value, UriKind.Absolute, out url) && url.Scheme == "https" && url.Host == "github.com")
            Process.Start(new ProcessStartInfo(url.AbsoluteUri) { UseShellExecute = true });
    }

    void Post(object message)
    {
        if (!IsDisposed && !web.IsDisposed && web.CoreWebView2 != null)
            web.CoreWebView2.PostWebMessageAsJson(json.Serialize(message));
    }

    async void HandleMessage(object sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (args.Source != Page) return;
        Request request;
        try { request = json.Deserialize<Request>(args.WebMessageAsJson); }
        catch (ArgumentException) { return; }
        if (request == null || request.Id <= 0) return;
        try
        {
            object result = await Dispatch(request);
            Post(new { id = request.Id, result });
        }
        catch (Exception error) { Post(new { id = request.Id, error = error.Message }); }
    }

    async Task<object> Dispatch(Request request)
    {
        switch (request.Method)
        {
            case "read": return await AccessSettings(null, true);
            case "probe": return await Probe();
            case "pulses": return await AccessSettings("-Pulses " + Value(request.Value, 50));
            case "gain": return await AccessSettings("-Gain " + Value(request.Value, 20));
            case "reverse": return await AccessSettings("-ReverseDirection " + Value(request.Value, 1));
            case "usbMode": return await AccessSettings("-UsbMode " + Value(request.Value, 1), usbModeWrite: true);
            case "digital": return await AccessSettings("-DigitalMode " + Value(request.Value, 1));
            case "keyboard":
                int key = Value(request.Field, 17);
                return await AccessSettings("-KeyboardField " + key + " -KeyboardValue " + Value(request.Value, key == 0 ? 1 : key == 17 ? 100 : 231));
            case "timing":
                int field = Value(request.Field, 15);
                return await AccessSettings("-TimingField " + field + " -TimingValue " + Value(request.Value, field == 0 ? 2000 : field == 1 ? 500 : 16));
            case "monitor":
                SetMonitor(request.Topic, request.Value == 1);
                return null;
            case "ledStart":
            case "ledUpdate":
                if (flashing) throw new InvalidOperationException("ファームウェアを転送中です。");
                await SetLed(request.Method == "ledStart", Value(request.Value, 3));
                return null;
            case "ledStop":
                await StopLed();
                return null;
            case "inspect": return await Inspect(request.Language == "en");
            case "flash": return await Flash(request.Hash, request.Language == "en");
            default: throw new ArgumentException("Invalid request.");
        }
    }

    static int Value(int? value, int max)
    {
        if (!value.HasValue || value < 0 || value > max) throw new ArgumentException("設定値が範囲外です。");
        return value.Value;
    }

    async Task<Dictionary<string, object>> Probe()
    {
        if (flashing) throw new InvalidOperationException("ファームウェアを転送中です。");
        return await CallHelper("-ProbeUpdateDevice", 10000);
    }

    async Task<object> AccessSettings(string command, bool readOnly = false, bool usbModeWrite = false)
    {
        if (communicating || flashing) throw new InvalidOperationException("SS001との通信中です。");
        communicating = true;
        try
        {
            var result = await CallHelper(readOnly ? "-AllowStockStatus" : command, 15000);
            if (readOnly && result.ContainsKey("stockMode")) return result;
            object accepted;
            if (usbModeWrite && result.TryGetValue("usbModeAccepted", out accepted) && Equals(accepted, true)) return null;
            object error;
            if (result.TryGetValue("error", out error))
            {
                if (readOnly && Equals(error, "device"))
                {
                    var loader = await Probe();
                    int count = Number(loader, "matchingDevices");
                    if (count == 1 && Number(loader, "inputBytes") == 49 &&
                        Number(loader, "outputBytes") == 49 && Number(loader, "featureBytes") == 49)
                        return new { updateMode = true };
                    object normal;
                    if (count == 0 && result.TryGetValue("normalInterfacePresent", out normal) && Equals(normal, false))
                        return null;
                }
                throw new InvalidOperationException("SS001の設定を確認できませんでした (" + error + ")。");
            }
            if (!(result["persistent"] is bool) || Number(result, "pulses") < 0 ||
                Number(result, "pulses") > 50 || Number(result, "gain") < -1 || Number(result, "gain") > 20 ||
                Number(result, "sensorAB") < -1 || Number(result, "sensorAB") > 3 ||
                Number(result, "reverse") < -1 || Number(result, "reverse") > 1 ||
                Number(result, "digital") < -1 || Number(result, "digital") > 1)
                throw new InvalidDataException("SS001の読み戻しが不正です。");
            if ((result.ContainsKey("controllerMode") || result.ContainsKey("activeControllerMode")) &&
                (Number(result, "controllerMode") != 1 || Number(result, "activeControllerMode") != 1))
                throw new InvalidDataException("DAOはIIDX Entry Model固定ファームウェアに接続してください。");
            if (result.ContainsKey("delayMs") && (Number(result, "delayMs") < 0 ||
                Number(result, "delayMs") > (Number(result, "maxDelayMs") == 100 ? 100 : 50)))
                throw new InvalidDataException("入力ディレイの読み戻しが不正です。");
            if (result.ContainsKey("keyboard") && !ValidValues(result["keyboard"], 17, i => i == 0 ? 1 : 231))
                throw new InvalidDataException("キー割り当ての読み戻しに失敗しました。");
            if (result.ContainsKey("gainMilli"))
            {
                int gain = Number(result, "gainMilli");
                int hold = Number(result, "holdMs");
                object atomicHold;
                int maxHold = result.TryGetValue("atomicHold", out atomicHold) && Equals(atomicHold, true) ? 500 : 255;
                if (gain < 0 || gain > 2000 || gain / 100 != Number(result, "gain") || hold < 0 || hold > maxHold ||
                    !result.ContainsKey("debounceMs") || !ValidValues(result["debounceMs"], 7, i => 255) ||
                    (result.ContainsKey("releaseMs") && !ValidValues(result["releaseMs"], 7, i => 255)))
                    throw new InvalidDataException("タイミング設定の読み戻しが不正です。");
            }
            foreach (string key in new[] { "reverse", "digital" })
            {
                int value = Number(result, key);
                result[key] = value < 0 ? null : (object)(value != 0);
            }
            if (Number(result, "sensorAB") < 0) result["sensorAB"] = null;
            return result;
        }
        finally { communicating = false; }
    }

    static int Number(Dictionary<string, object> data, string key)
    {
        object value;
        return data.TryGetValue(key, out value) && value is int ? (int)value : int.MinValue;
    }

    static bool ValidValues(object value, int length, Func<int, int> max)
    {
        var values = value as System.Collections.IList;
        if (values == null || values.Count != length) return false;
        for (int i = 0; i < length; i++)
            if (!(values[i] is int) || (int)values[i] < 0 || (int)values[i] > max(i)) return false;
        return true;
    }

    async Task<object> Inspect(bool english)
    {
        if (flashing || inspecting) throw new InvalidOperationException("ファームウェアを処理中です。");
        inspecting = true;
        firmware = null;
        try
        {
            using (var dialog = new OpenFileDialog { Title = english ? "Inspect SS001 HEX" : "SS001用HEXを検査", Filter = "Intel HEX (*.hex)|*.hex" })
            {
                if (dialog.ShowDialog(this) != DialogResult.OK) return null;
                firmware = await Task.Run(() => Firmware.Read(dialog.FileName));
            }
            return firmware.Metadata;
        }
        finally { inspecting = false; }
    }

    async Task<object> Flash(string hash, bool english)
    {
        if (communicating || flashing) throw new InvalidOperationException("SS001との通信中です。");
        var image = firmware;
        if (image == null || !String.Equals(image.Metadata.transferSha256, hash, StringComparison.Ordinal))
            throw new InvalidOperationException("転送するHEXを選び直してください。");
        flashing = true;
        try
        {
            await StopLed();
            StopMonitors();
            var result = await CallHelper("-FlashUpdateDevice", 240000, Convert.ToBase64String(image.Bytes));
            object error;
            if (result.TryGetValue("error", out error)) throw new IOException(Convert.ToString(error));
            if (Number(result, "bytesSent") != image.Bytes.Length)
                throw new IOException(english ? "Connect exactly one SS001 in update mode." : "書き込みモードのSS001を1台接続してください。");
            SystemSounds.Beep.Play();
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            MessageBox.Show(this,
                english ? "Reconnect the USB cable, then check that the controller starts in normal mode." :
                "USBを挿し直し、通常モードで起動することを確認してください。",
                english ? "Firmware transfer complete" : "ファームウェアの転送完了");
            return result;
        }
        finally { flashing = false; }
    }

    sealed class Request
    {
        public int Id { get; set; }
        public string Method { get; set; }
        public string Topic { get; set; }
        public int? Value { get; set; }
        public int? Field { get; set; }
        public string Hash { get; set; }
        public string Language { get; set; }
    }
}
