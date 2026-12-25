using System;
using System.Collections.Generic;
using System.Windows;

namespace AdlpAurora
{
    internal static class SelfTest
    {
        public static void Run()
        {
            try
            {
                var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
                var hud = new HudWindow(null);
                hud.ApplyState(new Dictionary<string, object>
                {
                    { "phase", "thinking" }, { "caption", "正在看…" }, { "voice_level", 0.42 },
                    { "voice_enabled", true }, { "mic_status", "listening" }, { "busy", true }, { "has_key", true }
                });
                hud.ShowToast("测试");
                var overlay = new OverlayWindow();
                overlay.ShowAction(0.5, 0.5, "点一下 (720, 450)", "left_click");
                overlay.ShowChange(new object[] { new Dictionary<string, object> { { "nx", 0.4 }, { "ny", 0.4 }, { "nw", 0.1 }, { "nh", 0.1 } } });
                var input = new InputWindow(null);
                var confirm = new ConfirmWindow(null);
                var settings = new SettingsWindow(null);
                // No window is shown in selftest mode: this validates construction, templates, paths and state updates only.
                Console.WriteLine("SELFTEST OK");
            }
            catch (Exception ex)
            {
                Console.WriteLine("SELFTEST FAILED " + ex.ToString());
                Environment.ExitCode = 1;
            }
        }
    }
}
