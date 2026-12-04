using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

sealed partial class Configurator
{
    readonly Dictionary<string, Process> monitors = new Dictionary<string, Process>();
    Process led;

    Process MakeHelper(string arguments, bool redirectInput)
    {
        string system = Environment.GetFolderPath(Environment.SpecialFolder.System);
        var info = new ProcessStartInfo(Path.Combine(system, "WindowsPowerShell", "v1.0", "powershell.exe"),
            "-NoProfile -NonInteractive -File \"" + Path.Combine(root, "ss001-deadzone.ps1") + "\" " + arguments)
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
            RedirectStandardError = true, RedirectStandardInput = redirectInput,
            StandardOutputEncoding = Encoding.UTF8
        };
        return new Process { StartInfo = info, EnableRaisingEvents = true };
    }

    async Task<Dictionary<string, object>> CallHelper(string arguments, int milliseconds, string input = null)
    {
        string output = await Task.Run(() =>
        {
            using (var process = MakeHelper(arguments, input != null))
            {
                string last = null;
                process.OutputDataReceived += (s, e) =>
                {
                    if (String.IsNullOrWhiteSpace(e.Data)) return;
                    int progress;
                    if (input != null && e.Data.StartsWith("progress=", StringComparison.Ordinal) &&
                        Int32.TryParse(e.Data.Substring(9), out progress))
                    {
                        QueueUi(() => Post(new { topic = "flash", sample = progress }));
                        return;
                    }
                    last = e.Data;
                };
                process.ErrorDataReceived += (s, e) => { };
                process.Start();
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
                if (input != null)
                {
                    // The helper can exit before consuming stdin if no update device is present.
                    try { process.StandardInput.Write(input); }
                    catch (IOException) { }
                    finally { process.StandardInput.Close(); }
                }
                if (!process.WaitForExit(milliseconds))
                {
                    Kill(process);
                    throw new TimeoutException("SS001 did not respond.");
                }
                process.WaitForExit();
                if (process.ExitCode != 0 || String.IsNullOrEmpty(last))
                    throw new IOException("The SS001 helper failed.");
                return last;
            }
        });
        var data = json.DeserializeObject(output) as Dictionary<string, object>;
        if (data == null) throw new InvalidDataException("Invalid SS001 response.");
        return data;
    }

    void QueueUi(Action action)
    {
        try { if (!IsDisposed && IsHandleCreated) BeginInvoke(action); }
        catch (InvalidOperationException) { }
    }

    void SetMonitor(string topic, bool enabled)
    {
        string mode;
        switch (topic)
        {
            case "gamepad": mode = "-MonitorGamepad"; break;
            case "phases": mode = "-MonitorPhases"; break;
            case "chatter": mode = "-MonitorChatter"; break;
            default: throw new ArgumentException("Invalid monitor.");
        }
        StopMonitor(topic);
        if (!enabled || flashing) return;
        if (topic != "gamepad") StopMonitor(topic == "phases" ? "chatter" : "phases");

        var process = MakeHelper(mode, false);
        monitors[topic] = process;
        process.OutputDataReceived += (s, e) =>
        {
            object sample = DecodeSample(topic, e.Data);
            if (sample != null) QueueUi(() =>
            {
                Process current;
                if (monitors.TryGetValue(topic, out current) && current == process) Post(new { topic, sample });
            });
        };
        process.ErrorDataReceived += (s, e) => { };
        process.Exited += (s, e) => QueueUi(() =>
        {
            Process current;
            if (monitors.TryGetValue(topic, out current) && current == process)
            {
                monitors.Remove(topic);
                Post(new { topic, sample = (object)null });
                process.Dispose();
            }
        });
        try
        {
            process.Start();
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
        }
        catch
        {
            StopMonitor(topic);
            throw;
        }
    }

    static object DecodeSample(string topic, string line)
    {
        if (String.IsNullOrEmpty(line)) return null;
        if (topic == "gamepad")
        {
            string[] parts = line.Split(',');
            int axis, buttons;
            if (parts.Length == 2 && Int32.TryParse(parts[0], out axis) && Int32.TryParse(parts[1], out buttons) &&
                axis >= 0 && axis <= 255 && buttons >= 0 && buttons <= 65535)
                return new { axis, buttons };
        }
        else if (topic == "phases")
        {
            int phase;
            if (Int32.TryParse(line, out phase) && phase >= 0 && phase <= 3) return phase;
        }
        else if (line.Length == 28)
        {
            try
            {
                byte[] sample = Convert.FromBase64String(line);
                if (sample.Length == 19) return Array.ConvertAll(sample, item => (int)item);
            }
            catch (FormatException) { }
        }
        return null;
    }

    void StopMonitor(string topic)
    {
        Process process;
        if (!monitors.TryGetValue(topic, out process)) return;
        monitors.Remove(topic);
        Kill(process);
        process.Dispose();
    }

    void StopMonitors()
    {
        foreach (string key in monitors.Keys.ToArray()) StopMonitor(key);
    }

    static void Kill(Process process)
    {
        try { if (!process.HasExited) process.Kill(); }
        catch (InvalidOperationException) { }
    }

    async Task SetLed(bool start, int flags)
    {
        if (start)
        {
            await StopLed();
            led = MakeHelper("-ControlLed " + flags, true);
            var child = led;
            var ready = new TaskCompletionSource<bool>();
            child.OutputDataReceived += (s, e) =>
            {
                if (e.Data == "ready") ready.TrySetResult(true);
            };
            child.ErrorDataReceived += (s, e) => { };
            child.Exited += (s, e) =>
            {
                ready.TrySetResult(false);
                QueueUi(() =>
                {
                    if (led != child) return;
                    led = null;
                    child.Dispose();
                    Post(new { topic = "ledStopped" });
                });
            };
            Exception failure = null;
            try
            {
                child.Start();
                child.BeginOutputReadLine();
                child.BeginErrorReadLine();
                if (await Task.WhenAny(ready.Task, Task.Delay(12000)) != ready.Task || !await ready.Task)
                    throw new IOException("LED出力対応のSS001が1台必要です。");
            }
            catch (Exception error) { failure = error; }
            if (failure != null)
            {
                await StopLed();
                System.Runtime.ExceptionServices.ExceptionDispatchInfo.Capture(failure).Throw();
            }
        }
        else if (led != null) await led.StandardInput.WriteLineAsync(flags.ToString());
    }

    async Task StopLed()
    {
        var child = led;
        if (child == null) return;
        led = null;
        try
        {
            try { child.StandardInput.Close(); }
            catch (InvalidOperationException) { }
            await Task.Run(() =>
            {
                try { if (!child.WaitForExit(4000)) Kill(child); }
                catch (InvalidOperationException) { }
            });
        }
        finally { child.Dispose(); }
    }
}
