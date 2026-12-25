using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace AdlpAurora
{
    internal static class Preview
    {
        public static void Run(string outDir)
        {
            try
            {
                Directory.CreateDirectory(outDir);
                var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
                var hud = new HudWindow(null);
                hud.ApplyState(new Dictionary<string, object>
                {
                    { "phase", "idle" }, { "caption", "我一直在看屏幕。说一句就行。" },
                    { "voice_level", 0.0 }, { "voice_enabled", true }, { "mic_status", "listening" },
                    { "busy", false }, { "has_key", true }
                });
                Pump(hud, 5);
                Render(hud, Path.Combine(outDir, "wpf_hud_idle.png"));

                hud.ApplyState(new Dictionary<string, object>
                {
                    { "phase", "thinking" }, { "caption", "我来帮你把记事本打开，输入测试文字。" },
                    { "voice_level", 0.42 }, { "voice_enabled", true }, { "mic_status", "listening" },
                    { "busy", true }, { "has_key", true }
                });
                Pump(hud, 32);
                Render(hud, Path.Combine(outDir, "wpf_hud_active.png"));

                hud.ApplyState(new Dictionary<string, object>
                {
                    { "phase", "preloading" }, { "caption", "语音预载中…" },
                    { "voice_level", 0.0 }, { "voice_enabled", true }, { "mic_status", "listening" },
                    { "busy", false }, { "has_key", true }
                });
                System.Threading.Thread.Sleep(600);
                Pump(hud, 3);
                Render(hud, Path.Combine(outDir, "wpf_hud_preloading.png"));

                var overlay = new OverlayWindow();
                overlay.ShowAction(0.63, 0.48, "点一下 浏览器", "left_click");
                RenderElement((FrameworkElement)overlay.Content, 1440, 900, 1.0,
                              Path.Combine(outDir, "wpf_overlay_action.png"));
                var overlay2 = new OverlayWindow();
                overlay2.ShowChange(new object[] { new Dictionary<string, object> {
                    { "nx", 0.38 }, { "ny", 0.45 }, { "nw", 0.24 }, { "nh", 0.17 } } });
                RenderElement((FrameworkElement)overlay2.Content, 1440, 900, 1.0,
                              Path.Combine(outDir, "wpf_overlay_change.png"));
                Console.WriteLine("PREVIEW OK " + outDir);
            }
            catch (Exception ex)
            {
                Console.WriteLine("PREVIEW FAILED " + ex.ToString());
                Environment.ExitCode = 1;
            }
        }

        private static void Pump(HudWindow hud, int frames)
        {
            MethodInfo method = typeof(HudWindow).GetMethod("OnFrame", BindingFlags.Instance | BindingFlags.NonPublic);
            for (int i = 0; i < frames; i++) method.Invoke(hud, null);
        }

        private static void Render(HudWindow hud, string path)
        {
            RenderElement((FrameworkElement)hud.Content, hud.Width, hud.Height, 2.0, path);
        }

        private static void RenderElement(FrameworkElement element, double width, double height,
                                          double scale, string path)
        {
            element.Measure(new Size(width, height));
            element.Arrange(new Rect(0, 0, width, height));
            element.UpdateLayout();
            var bitmap = new RenderTargetBitmap((int)(width * scale), (int)(height * scale),
                                                96.0 * scale, 96.0 * scale, PixelFormats.Pbgra32);
            bitmap.Render(element);
            var encoder = new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(bitmap));
            using (FileStream fs = File.Create(path)) encoder.Save(fs);
        }
    }
}
