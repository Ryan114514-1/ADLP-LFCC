using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using Path = System.Windows.Shapes.Path;

namespace AdlpAurora
{
    internal sealed class HudWindow : Window
    {
        private readonly Controller app;
        private readonly Canvas root;
        private readonly Canvas panel;
        private readonly TranslateTransform panelShift;
        private readonly Border horizonBar;
        private readonly Border horizonMark;
        private readonly Border stateBar;
        private readonly TextBlock statusText;
        private readonly TextBlock captionText;
        private readonly Button micButton;
        private readonly Button stopButton;
        private readonly Path micIconShape;
        private readonly Border preloadTrack;
        private readonly Border preloadFill;
        private readonly TranslateTransform preloadFillShift;
        private readonly DispatcherTimer timer;
        private DateTime preloadStartedAt = DateTime.Now;

        private string phase = "idle";
        private string caption = "说一句，或者按 Ctrl+Alt+Space 打字。";
        private string toastText = "";
        private DateTime toastUntil = DateTime.MinValue;
        private DateTime activeUntil = DateTime.MinValue;
        private bool busy = false;
        private bool voiceEnabled = true;
        private string micStatus = "starting";
        private double voiceLevel = 0;
        private bool hasKey = false;
        private int frameCount = 0;
        private bool loggedActive = false;
        private bool loggedTickError = false;

        public HudWindow(Controller owner)
        {
            app = owner;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = null;
            Topmost = true;
            ShowInTaskbar = false;
            ShowActivated = false;
            ResizeMode = ResizeMode.NoResize;
            Width = 620;
            Height = 136;
            Left = Math.Max(0, (SystemParameters.PrimaryScreenWidth - Width) / 2);
            Top = 8;
            Title = "ADLP-LFCC";

            SourceInitialized += delegate
            {
                Win32.AddExStyle(this, Win32.WS_EX_TOOLWINDOW | Win32.WS_EX_NOACTIVATE);
                Win32.ExcludeFromCapture(this);
            };
            Loaded += delegate { Win32.AddExStyle(this, Win32.WS_EX_TOOLWINDOW | Win32.WS_EX_NOACTIVATE); Win32.ExcludeFromCapture(this); };

            root = new Canvas { Width = 620, Height = 136, Background = null };
            Content = root;

            // ---- Idle mark: a flat short hairline and a small accent square. No glow, no orb.
            horizonBar = new Border
            {
                Width = 54, Height = 2, CornerRadius = new CornerRadius(1),
                Background = Theme.S("#5A5A5A"), IsHitTestVisible = false
            };
            Canvas.SetLeft(horizonBar, 280); Canvas.SetTop(horizonBar, 12); root.Children.Add(horizonBar);
            horizonMark = new Border
            {
                Width = 6, Height = 6, CornerRadius = new CornerRadius(1),
                Background = Theme.AccentBrush, IsHitTestVisible = false
            };
            Canvas.SetLeft(horizonMark, 346); Canvas.SetTop(horizonMark, 10); root.Children.Add(horizonMark);

            // Invisible 130×30 hit target around the idle mark: click it to open settings without talking first.
            var idleHitTarget = new Border
            {
                Width = 130, Height = 30, Background = Theme.S("#01FFFFFF"),
                Cursor = System.Windows.Input.Cursors.Hand, ToolTip = "ADLP-LFCC · 设置"
            };
            Canvas.SetLeft(idleHitTarget, 285); Canvas.SetTop(idleHitTarget, 0); root.Children.Add(idleHitTarget);
            idleHitTarget.MouseLeftButtonDown += delegate { app.RequestSettings(); };

            // ---- Expanded statement: a flat matte typographic strip. No glass, no depth, no blur.
            panelShift = new TranslateTransform(0, -5);
            panel = new Canvas { Width = 600, Height = 82, Opacity = 0, RenderTransform = panelShift };
            Canvas.SetLeft(panel, 10); Canvas.SetTop(panel, 31); root.Children.Add(panel);

            panel.Children.Add(new Border
            {
                Width = 600, Height = 82, CornerRadius = new CornerRadius(8),
                BorderThickness = new Thickness(1), BorderBrush = Theme.S("#3A3A3A"),
                Background = Theme.S("#F2202020"), IsHitTestVisible = false
            });

            stateBar = new Border
            {
                Width = 3, Height = 18, CornerRadius = new CornerRadius(1.5),
                Background = Theme.AccentBrush, IsHitTestVisible = false
            };
            Canvas.SetLeft(stateBar, 20); Canvas.SetTop(stateBar, 13); panel.Children.Add(stateBar);

            var wordmark = Theme.T("ADLP-LFCC", 12.2, Theme.S("#FFFFFF"), FontWeights.SemiBold);
            wordmark.FontFamily = Theme.LatinFont;
            Canvas.SetLeft(wordmark, 32); Canvas.SetTop(wordmark, 13); panel.Children.Add(wordmark);
            statusText = Theme.T("正在看你", 9.6, Theme.S("#C5C5C5"));
            Canvas.SetLeft(statusText, 32); Canvas.SetTop(statusText, 34); panel.Children.Add(statusText);

            var divider = new Border { Width = 1, Height = 48, Background = Theme.S("#3D3D3D") };
            Canvas.SetLeft(divider, 144); Canvas.SetTop(divider, 17); panel.Children.Add(divider);

            captionText = new TextBlock
            {
                Width = 285, MaxHeight = 58, FontSize = 14.2, FontFamily = Theme.UiFont,
                Foreground = Theme.S("#FFFFFF"), TextWrapping = TextWrapping.Wrap,
                TextTrimming = TextTrimming.CharacterEllipsis, LineHeight = 21.5,
                VerticalAlignment = VerticalAlignment.Center
            };
            TextOptions.SetTextFormattingMode(captionText, TextFormattingMode.Ideal);
            TextOptions.SetTextRenderingMode(captionText, TextRenderingMode.Grayscale);
            Canvas.SetLeft(captionText, 156); Canvas.SetTop(captionText, 12); panel.Children.Add(captionText);

            // Fluent / WinUI-style thin progress bar: 3px track, accent pill sliding while the voice loads.
            preloadTrack = new Border
            {
                Width = 285, Height = 3, CornerRadius = new CornerRadius(1.5),
                Background = Theme.S("#3A3A3A"), Visibility = Visibility.Collapsed, IsHitTestVisible = false
            };
            Canvas.SetLeft(preloadTrack, 156); Canvas.SetTop(preloadTrack, 50); panel.Children.Add(preloadTrack);
            preloadFillShift = new TranslateTransform(0, 0);
            preloadFill = new Border
            {
                Width = 96, Height = 3, CornerRadius = new CornerRadius(1.5),
                Background = Theme.AccentBrush, Visibility = Visibility.Collapsed,
                RenderTransform = preloadFillShift, IsHitTestVisible = false
            };
            Canvas.SetLeft(preloadFill, 156); Canvas.SetTop(preloadFill, 50); panel.Children.Add(preloadFill);

            micIconShape = null;
            micButton = IconButton("mic", 462, 27, "麦克风 · 语音聆听", out micIconShape);
            micButton.Click += delegate { app.SendCommand("toggle_voice"); };
            panel.Children.Add(micButton);

            var typeButton = RoundButton(Theme.Icon("keyboard", 15, Theme.S("#FFFFFF")), 494, 27,
                                         "打字说 · Ctrl+Alt+Space");
            typeButton.Click += delegate { app.ShowInput(); };
            panel.Children.Add(typeButton);

            stopButton = RoundButton(Theme.Icon("stop", 13, Theme.S("#FFB4AB")), 526, 27,
                                     "停 · 交还控制权");
            stopButton.Background = Theme.S("#26FF99A4");
            stopButton.BorderBrush = Theme.S("#00FFFFFF");
            stopButton.Click += delegate { app.SendCommand("takeover"); };
            stopButton.IsEnabled = false;
            panel.Children.Add(stopButton);

            var settingsButton = RoundButton(Theme.Icon("menu", 16, Theme.S("#FFFFFF")), 558, 27,
                                             "DeepSeek 设置");
            settingsButton.Click += delegate { app.RequestSettings(); };
            panel.Children.Add(settingsButton);

            timer = new DispatcherTimer(DispatcherPriority.Render);
            timer.Interval = TimeSpan.FromMilliseconds(33);
            timer.Tick += delegate { OnFrame(); };
            timer.Start();
        }

        private Button IconButton(string kind, double x, double y, string tip, out Path iconShape)
        {
            var icon = Theme.Icon(kind, 15, Theme.S("#FFFFFF"));
            iconShape = (Path)((Viewbox)icon).Child;
            return RoundButton(icon, x, y, tip);
        }

        private Button RoundButton(FrameworkElement content, double x, double y, string tip)
        {
            var b = new Button
            {
                Width = 28, Height = 28, Content = content, ToolTip = tip,
                Background = Theme.S("#00FFFFFF"), BorderBrush = Theme.S("#00FFFFFF"),
                BorderThickness = new Thickness(0), Padding = new Thickness(0),
                Template = Theme.RoundButtonTemplate(4), Focusable = false,
                IsTabStop = false, Cursor = System.Windows.Input.Cursors.Hand,
                FocusVisualStyle = null
            };
            b.MouseEnter += delegate { if (b.Background == null || b.Background.Equals(Theme.S("#00FFFFFF")))
                b.Background = Theme.S("#16FFFFFF"); };
            b.MouseLeave += delegate { b.Background = Theme.S("#00FFFFFF"); };
            Canvas.SetLeft(b, x); Canvas.SetTop(b, y);
            return b;
        }

        public void ApplyState(Dictionary<string, object> msg)
        {
            string oldPhase = phase;
            phase = JsonUtil.Str(msg, "phase", "idle");
            string newCaption = JsonUtil.Str(msg, "caption", "");
            if (!string.IsNullOrWhiteSpace(newCaption)) caption = newCaption.Replace("\r", " ").Replace("\n", " ");
            busy = JsonUtil.Bool(msg, "busy", false);
            voiceEnabled = JsonUtil.Bool(msg, "voice_enabled", true);
            micStatus = JsonUtil.Str(msg, "mic_status", micStatus);
            voiceLevel = JsonUtil.Num(msg, "voice_level", 0);
            hasKey = JsonUtil.Bool(msg, "has_key", hasKey);
            DateTime now = DateTime.Now;
            if (oldPhase != phase)
            {
                Console.Error.WriteLine("HUD phase " + oldPhase + " -> " + phase);
                if (phase == "idle") activeUntil = now.AddSeconds(8);
                else if (phase == "error" || phase == "takeover") activeUntil = now.AddSeconds(12);
                if (phase == "preloading") preloadStartedAt = now;
            }
            if (voiceLevel > 0.06) activeUntil = now.AddSeconds(1.1);

            string text;
            if (phase == "preloading") text = "请稍候";
            else if (phase == "thinking") text = "正在想…";
            else if (phase == "acting") text = "正在动手…";
            else if (phase == "transcribing") text = "正在听清你的话…";
            else if (phase == "confirming") text = "等你确认";
            else if (phase == "preempting") text = "收到新的话";
            else if (phase == "takeover") text = "已交还给你";
            else if (phase == "error") text = "出错了";
            else if (JsonUtil.Bool(msg, "tts_speaking", false)) text = "正在说…";
            else if (!voiceEnabled || JsonUtil.Bool(msg, "mic_muted", false)) text = "已静音 · 可打字";
            else if (micStatus == "error") text = "麦克风不可用 · 可打字";
            else text = "正在看你 · 等你开口";
            if (statusText.Text != text) statusText.Text = text;

            stateBar.Background = phase == "error" ? Theme.S("#FF99A4") : Theme.AccentBrush;

            if (DateTime.Now >= toastUntil) captionText.Text = caption;
            stopButton.IsEnabled = busy;
            stopButton.Visibility = busy ? Visibility.Visible : Visibility.Hidden;
            if (micIconShape != null)
                micIconShape.Fill = voiceEnabled ? Theme.S("#FFFFFF") : Theme.S("#8A8A8A");
        }

        public void ShowToast(string text)
        {
            toastText = (text ?? "").Replace("\n", " ");
            toastUntil = DateTime.Now.AddSeconds(3.2);
            activeUntil = DateTime.Now.AddSeconds(3.5);
        }

        private void OnFrame()
        {
            try
            {
                DateTime now = DateTime.Now;
                bool busyPhase = phase == "preloading" || phase == "thinking" || phase == "acting" ||
                                 phase == "transcribing" || phase == "confirming" || phase == "preempting";
                bool wantActive = busyPhase || now < activeUntil || voiceLevel > 0.06;
                bool preloading = phase == "preloading";
                preloadTrack.Visibility = preloading ? Visibility.Visible : Visibility.Collapsed;
                preloadFill.Visibility = preloading ? Visibility.Visible : Visibility.Collapsed;
                if (preloading)
                {
                    double cycle = ((now - preloadStartedAt).TotalSeconds % 1.9) / 1.9;
                    double eased = cycle < 0.5 ? 2 * cycle * cycle : 1 - Math.Pow(-2 * cycle + 2, 2) / 2;
                    preloadFillShift.X = eased * (preloadTrack.Width - preloadFill.Width);
                }
                double target = wantActive ? 1.0 : 0.0;
                double op = panel.Opacity + (target - panel.Opacity) * 0.23;
                if (Math.Abs(op - target) < 0.004) op = target;
                panel.Opacity = op;
                panelShift.Y = -5.0 * (1.0 - op);
                panel.IsHitTestVisible = op > 0.35;
                if (frameCount < 5)
                    Console.Error.WriteLine("HUD tick " + frameCount + " phase=" + phase + " op=" + panel.Opacity + " activeUntilIn=" + (activeUntil - now).TotalSeconds);
                frameCount++;
                if (!loggedActive && op > 0.1)
                {
                    loggedActive = true;
                    Console.Error.WriteLine("HUD became active phase=" + phase + " op=" + panel.Opacity);
                }

                horizonBar.Opacity = 0.5 + 0.08 * Math.Sin(now.Ticks / 9000000.0);
                horizonMark.Opacity = 0.65 + 0.20 * Math.Sin(now.Ticks / 7200000.0);
                double level = Math.Max(0.0, Math.Min(1.0, voiceLevel));
                double h = 16.0 + 18.0 * level;
                stateBar.Height = h;
                Canvas.SetTop(stateBar, 41.0 - h / 2.0);

                if (now < toastUntil)
                {
                    if (captionText.Text != toastText) captionText.Text = toastText;
                }
                else if (captionText.Text != caption)
                {
                    captionText.Text = caption;
                }
            }
            catch (Exception ex)
            {
                if (!loggedTickError)
                {
                    loggedTickError = true;
                    Console.Error.WriteLine("HUD tick error: " + ex);
                }
            }
        }
    }
}
