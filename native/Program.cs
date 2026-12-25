using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Threading;

namespace AdlpAurora
{
    internal sealed class Controller
    {
        private readonly Application app;
        private readonly JavaScriptSerializer js = new JavaScriptSerializer();
        private StreamWriter stdout;
        private StreamReader stdinReader;
        private readonly object writeLock = new object();
        private HudWindow hud;
        private OverlayWindow overlay;
        private InputWindow input;
        private SettingsWindow settings;
        private ConfirmWindow confirm;

        public Controller(Application application)
        {
            app = application;
        }

        public void Start()
        {
            js.MaxJsonLength = 1024 * 1024 * 16;
            stdout = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
            stdout.AutoFlush = true;
            // Console.In was still decoding UTF-8 state lines (Chinese captions) with the OEM
            // code page in real testing, so state messages failed JSON parsing. Use an explicit
            // UTF-8 StreamReader over the redirected stdin instead of relying on Console.InputEncoding.
            stdinReader = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false), false, 8192);

            app.DispatcherUnhandledException += delegate(object sender, DispatcherUnhandledExceptionEventArgs e)
            {
                try { Console.Error.WriteLine("Dispatcher exception: " + e.Exception); } catch (Exception) { }
                e.Handled = true;
            };

            overlay = new OverlayWindow();
            hud = new HudWindow(this);
            overlay.Show();
            hud.Show();
            input = new InputWindow(this);
            settings = new SettingsWindow(this);
            confirm = new ConfirmWindow(this);

            var thread = new Thread(ReadLoop);
            thread.IsBackground = true;
            thread.Name = "ADLP-LFCC stdin reader";
            thread.Start();

            app.Dispatcher.BeginInvoke(DispatcherPriority.ApplicationIdle, new Action(delegate
            {
                SendRaw(new Dictionary<string, object> { { "t", "ready" } });
            }));
        }

        private void ReadLoop()
        {
            try
            {
                while (true)
                {
                    string line = stdinReader.ReadLine();
                    if (line == null) break;
                    if (line.Trim().Length == 0) continue;
                    Dictionary<string, object> message;
                    try { message = js.Deserialize<Dictionary<string, object>>(line); }
                    catch (Exception) { continue; }
                    if (message == null) continue;
                    app.Dispatcher.BeginInvoke(new Action(delegate { Handle(message); }));
                }
            }
            catch (Exception ex)
            {
                try { Console.Error.WriteLine("stdin reader: " + ex); } catch (Exception) { }
            }
            try { app.Dispatcher.BeginInvoke(new Action(delegate { app.Shutdown(); })); } catch (Exception) { }
        }

        private void Handle(Dictionary<string, object> msg)
        {
            try
            {
                string t = JsonUtil.Str(msg, "t", "");
                if (t == "state") hud.ApplyState(msg);
                else if (t == "action")
                    overlay.ShowAction(JsonUtil.Num(msg, "nx", 0), JsonUtil.Num(msg, "ny", 0),
                                       JsonUtil.Str(msg, "label", ""), JsonUtil.Str(msg, "kind", ""));
                else if (t == "change")
                    overlay.ShowChange(msg.ContainsKey("boxes") ? msg["boxes"] as object[] : null);
                else if (t == "confirm")
                    confirm.ShowConfirm(JsonUtil.Str(msg, "id", ""), JsonUtil.Str(msg, "reason", ""));
                else if (t == "confirm_clear")
                    confirm.Clear();
                else if (t == "settings_data")
                {
                    var cfg = JsonUtil.Dict(msg, "config");
                    if (cfg != null) settings.ShowSettings(cfg);
                }
                else if (t == "test_result")
                    settings.OnTestResult(JsonUtil.Bool(msg, "ok", false), JsonUtil.Str(msg, "text", ""));
                else if (t == "settings_saved") settings.OnSaved();
                else if (t == "settings_error") settings.OnError(JsonUtil.Str(msg, "text", ""));
                else if (t == "toast") hud.ShowToast(JsonUtil.Str(msg, "text", ""));
                else if (t == "hotkey")
                {
                    if (input.IsVisible) input.HideInput(); else ShowInput();
                }
                else if (t == "quit") app.Shutdown();
            }
            catch (Exception ex)
            {
                try { Console.Error.WriteLine("Handle: " + ex); } catch (Exception) { }
            }
        }

        public void SendRaw(Dictionary<string, object> message)
        {
            try
            {
                string json = js.Serialize(message);
                lock (writeLock)
                {
                    stdout.Write(json);
                    stdout.Write("\n");
                    stdout.Flush();
                }
            }
            catch (Exception ex)
            {
                try { Console.Error.WriteLine("stdout: " + ex); } catch (Exception) { }
            }
        }

        public void SendCommand(string kind)
        {
            SendRaw(new Dictionary<string, object> { { "t", kind } });
        }

        public void SendFocusWindow(string title)
        {
            SendRaw(new Dictionary<string, object> { { "t", "focus_window" }, { "title", title } });
        }

        public void SendSubmit(string text)
        {
            SendRaw(new Dictionary<string, object> { { "t", "submit_text" }, { "text", text } });
        }

        public void SendConfirm(string id, bool allow)
        {
            SendRaw(new Dictionary<string, object> { { "t", "confirm" }, { "id", id }, { "allow", allow } });
        }

        public void SendTestConnection(Dictionary<string, object> cfg)
        {
            SendRaw(new Dictionary<string, object> { { "t", "test_connection" }, { "config", cfg } });
        }

        public void SendSaveSettings(Dictionary<string, object> cfg)
        {
            SendRaw(new Dictionary<string, object> { { "t", "save_settings" }, { "config", cfg } });
        }

        public void RequestSettings()
        {
            SendCommand("settings_request");
        }

        public void ShowInput()
        {
            if (settings != null && settings.IsVisible) settings.Hide();
            input.ShowInput();
        }

        public void Quit()
        {
            SendCommand("quit");
            app.Dispatcher.BeginInvoke(new Action(delegate { app.Shutdown(); }));
        }
    }

    internal static class Program
    {
        [STAThread]
        private static void Main(string[] args)
        {
            Win32.EnableDpiAwareness();
            try
            {
                Console.OutputEncoding = new UTF8Encoding(false);
                Console.InputEncoding = new UTF8Encoding(false);
            }
            catch (Exception) { }
            if (args != null && args.Length > 0 && args[0] == "--selftest")
            {
                SelfTest.Run();
                return;
            }
            if (args != null && args.Length > 1 && args[0] == "--preview")
            {
                Preview.Run(args[1]);
                return;
            }

            var app = new Application();
            app.ShutdownMode = ShutdownMode.OnExplicitShutdown;
            var controller = new Controller(app);
            app.Startup += delegate(object sender, StartupEventArgs e)
            {
                try { controller.Start(); }
                catch (Exception ex)
                {
                    try { Console.Error.WriteLine("Startup failed: " + ex); } catch (Exception) { }
                    app.Shutdown(2);
                }
            };
            app.Run();
        }
    }
}
