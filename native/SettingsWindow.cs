using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;

namespace AdlpAurora
{
    internal sealed class SettingsWindow : Window
    {
        private readonly Controller app;
        private readonly PasswordBox keyBox;
        private readonly TextBox urlBox;
        private readonly TextBox stepsBox;
        private readonly TextBlock keyNote;
        private readonly TextBlock statusText;
        private readonly ChoiceGroup modelGroup;
        private readonly ChoiceGroup effortGroup;
        private readonly ToggleSwitch voiceToggle;
        private readonly ToggleSwitch ttsToggle;
        private readonly ToggleSwitch confirmToggle;
        private readonly DispatcherTimer hideTimer;

        public SettingsWindow(Controller owner)
        {
            app = owner;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = null;
            Topmost = true;
            ShowInTaskbar = false;
            ResizeMode = ResizeMode.NoResize;
            Width = 600; Height = 640;
            Left = Math.Max(0, (SystemParameters.PrimaryScreenWidth - Width) / 2);
            Top = Math.Max(0, (SystemParameters.PrimaryScreenHeight - Height) / 2);
            Title = "ADLP-LFCC DeepSeek Settings";

            var shell = new Border
            {
                CornerRadius = new CornerRadius(8), BorderThickness = new Thickness(1),
                BorderBrush = Theme.S("#3D3D3D"), Background = Theme.S("#202020")
            };
            Content = shell;

            var root = new Grid { Margin = new Thickness(28, 21, 28, 22) };
            shell.Child = root;

            // Column 0 has the content, the outer rows hold header/status/buttons.
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            var header = new Grid();
            var headText = new StackPanel();
            var kicker = Theme.T("ADLP-LFCC   ·   SETTINGS", 9, Theme.AccentText, FontWeights.SemiBold);
            kicker.FontFamily = Theme.LatinFont;
            headText.Children.Add(kicker);
            var heading = Theme.T("DeepSeek 设置", 27, Theme.S("#FFFFFF"), FontWeights.Bold);
            heading.Margin = new Thickness(0, 2, 0, 0);
            headText.Children.Add(heading);
            var hint = Theme.T("填好 Key，我就是你的实时桌面搭子。改动会在下一句生效。", 12.2, Theme.S("#C5C5C5"));
            hint.Margin = new Thickness(0, 4, 0, 0);
            headText.Children.Add(hint);
            header.Children.Add(headText);
            var close = new Button
            {
                Width = 30, Height = 30, Content = Theme.Icon("close", 13, Theme.S("#C5C5C5")),
                Background = Theme.S("#2D2D2D"), BorderBrush = Theme.S("#3D3D3D"),
                BorderThickness = new Thickness(1), Padding = new Thickness(0),
                Template = Theme.RoundButtonTemplate(4), Focusable = false,
                IsTabStop = false, Cursor = Cursors.Hand, FocusVisualStyle = null,
                HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Top
            };
            close.Click += delegate { Hide(); };
            header.Children.Add(close);
            root.Children.Add(header);

            var content = new StackPanel { Margin = new Thickness(0, 17, 0, 0) };
            Grid.SetRow(content, 1); root.Children.Add(content);

            content.Children.Add(MakeLabel("API KEY"));
            keyBox = new PasswordBox
            {
                Height = 37, FontSize = 14, FontFamily = Theme.UiFont, Foreground = Theme.S("#FFFFFF"),
                Background = Theme.S("#2B2B2B"), BorderBrush = Theme.S("#444444"), BorderThickness = new Thickness(1),
                Padding = new Thickness(12, 7, 12, 0), VerticalContentAlignment = VerticalAlignment.Center,
                Cursor = Cursors.IBeam
            };
            keyBox.PasswordChanged += delegate { if (statusText != null) statusText.Text = ""; };
            content.Children.Add(keyBox);
            keyNote = Theme.T("Key 只保存在本机配置里，也可以由 DEEPSEEK_API_KEY 环境变量提供。", 10.2, Theme.S("#9E9E9E"));
            keyNote.Margin = new Thickness(1, 3, 0, 10);
            content.Children.Add(keyNote);

            content.Children.Add(MakeLabel("BASE URL"));
            urlBox = MakeTextBox();
            content.Children.Add(urlBox);
            var urlNote = Theme.T("默认 https://api.deepseek.com；支持 /v1 或完整 /chat/completions 地址。", 10.2, Theme.S("#9E9E9E"));
            urlNote.Margin = new Thickness(1, 3, 0, 10);
            content.Children.Add(urlNote);

            content.Children.Add(MakeLabel("模型"));
            modelGroup = new ChoiceGroup(new[] { "deepseek-flash", "deepseek-v4-pro" },
                new[] { "Flash · 快", "V4 Pro · 强" }, "deepseek-flash");
            modelGroup.Margin = new Thickness(0, 0, 0, 9);
            content.Children.Add(modelGroup);

            content.Children.Add(MakeLabel("思考强度"));
            effortGroup = new ChoiceGroup(new[] { "none", "low", "high", "max" },
                new[] { "关闭", "轻", "高", "极致" }, "low");
            effortGroup.Margin = new Thickness(0, 0, 0, 9);
            content.Children.Add(effortGroup);

            var stepsRow = new Grid { Margin = new Thickness(0, 0, 0, 6) };
            stepsRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            stepsRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(82) });
            var stepsLabel = Theme.T("单轮最多步数", 11.5, Theme.S("#C5C5C5"));
            stepsLabel.VerticalAlignment = VerticalAlignment.Center;
            stepsRow.Children.Add(stepsLabel);
            stepsBox = MakeTextBox();
            stepsBox.Width = 82; stepsBox.TextAlignment = TextAlignment.Center;
            Grid.SetColumn(stepsBox, 1); stepsRow.Children.Add(stepsBox);
            content.Children.Add(stepsRow);

            voiceToggle = MakeToggleRow(content, "持续语音监听  ·  本地 VAD + DeepSeek ASR", true);
            ttsToggle = MakeToggleRow(content, "语音播报回复", false);
            confirmToggle = MakeToggleRow(content, "敏感操作先弹窗确认", true);

            statusText = Theme.T("", 11.2, Theme.S("#C5C5C5"));
            statusText.TextWrapping = TextWrapping.Wrap;
            statusText.Margin = new Thickness(0, 8, 0, 4);
            Grid.SetRow(statusText, 2); root.Children.Add(statusText);

            var bottom = new Grid();
            bottom.Margin = new Thickness(0, 5, 0, 0);
            Grid.SetRow(bottom, 3); root.Children.Add(bottom);

            var leftButtons = new StackPanel { Orientation = Orientation.Horizontal };
            var quit = Theme.MakeButton("退出 ADLP-LFCC", false);
            quit.FontSize = 11.5; quit.Padding = new Thickness(11, 6, 11, 6);
            quit.Margin = new Thickness(0, 0, 8, 0);
            quit.Click += delegate { app.Quit(); };
            leftButtons.Children.Add(quit);
            var clear = Theme.MakeButton("新会话", false);
            clear.FontSize = 11.5; clear.Padding = new Thickness(11, 6, 11, 6);
            clear.Click += delegate { app.SendCommand("clear_conversation"); };
            leftButtons.Children.Add(clear);
            bottom.Children.Add(leftButtons);

            var rightButtons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            var test = Theme.MakeButton("测试连接", false);
            test.FontSize = 12; test.Padding = new Thickness(14, 6, 14, 6); test.Margin = new Thickness(0, 0, 8, 0);
            test.Click += delegate { Test(); };
            rightButtons.Children.Add(test);
            var save = Theme.MakeButton("保存设置", true);
            save.FontSize = 12; save.Padding = new Thickness(16, 6, 16, 6);
            save.Click += delegate { Save(); };
            rightButtons.Children.Add(save);
            bottom.Children.Add(rightButtons);

            PreviewKeyDown += delegate(object sender, KeyEventArgs e)
            {
                if (e.Key == Key.Escape) { Hide(); e.Handled = true; }
            };
            SourceInitialized += delegate { Win32.ExcludeFromCapture(this); };
            Loaded += delegate { Win32.ExcludeFromCapture(this); };

            MouseLeftButtonDown += delegate(object sender, MouseButtonEventArgs e)
            {
                if (e.ChangedButton == MouseButton.Left && e.OriginalSource is TextBlock)
                {
                    try { DragMove(); } catch (Exception) { }
                }
            };

            hideTimer = new DispatcherTimer();
            hideTimer.Interval = TimeSpan.FromMilliseconds(700);
            hideTimer.Tick += delegate { hideTimer.Stop(); Hide(); };
        }

        private static TextBlock MakeLabel(string text)
        {
            var label = Theme.T(text, 9.6, Theme.S("#C5C5C5"), FontWeights.SemiBold);
            label.FontFamily = Theme.LatinFont;
            label.Margin = new Thickness(1, 0, 0, 5);
            return label;
        }

        private static TextBox MakeTextBox()
        {
            return new TextBox
            {
                Height = 35, FontSize = 13.5, FontFamily = Theme.UiFont, Foreground = Theme.S("#FFFFFF"),
                Background = Theme.S("#2B2B2B"), BorderBrush = Theme.S("#444444"), BorderThickness = new Thickness(1),
                Padding = new Thickness(10, 5, 10, 0), VerticalContentAlignment = VerticalAlignment.Center,
                CaretBrush = Theme.S("#FFFFFF"), SelectionBrush = Theme.AccentBrush
            };
        }

        private ToggleSwitch MakeToggleRow(StackPanel host, string label, bool initial)
        {
            var row = new Grid { Margin = new Thickness(0, 5, 0, 0), Height = 28 };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var text = Theme.T(label, 12, Theme.S("#C5C5C5"));
            text.VerticalAlignment = VerticalAlignment.Center;
            text.TextWrapping = TextWrapping.NoWrap;
            row.Children.Add(text);
            var toggle = new ToggleSwitch(initial);
            Grid.SetColumn(toggle, 1);
            row.Children.Add(toggle);
            host.Children.Add(row);
            return toggle;
        }

        public void ShowSettings(Dictionary<string, object> data)
        {
            keyBox.Password = JsonUtil.Str(data, "api_key", "");
            urlBox.Text = JsonUtil.Str(data, "base_url", "https://api.deepseek.com");
            stepsBox.Text = ((int)JsonUtil.Num(data, "max_steps", 24)).ToString();
            modelGroup.Select(JsonUtil.Str(data, "model", "deepseek-flash"));
            effortGroup.Select(JsonUtil.Str(data, "reasoning_effort", "low"));
            voiceToggle.SetValue(JsonUtil.Bool(data, "voice_enabled", true), false);
            ttsToggle.SetValue(JsonUtil.Bool(data, "tts_enabled", false), false);
            confirmToggle.SetValue(JsonUtil.Bool(data, "confirm_sensitive", true), false);
            string source = JsonUtil.Str(data, "key_source", "");
            keyNote.Text = source == "config" ? "Key 只保存在本机配置里；也可以 DEEPSEEK_API_KEY 环境变量提供。"
                : (source == "missing" ? "还没有设置 Key。填一个 DeepSeek API Key 后才能听你。"
                : "当前 Key 来自环境变量 " + source + "；这里留空保存不会覆盖它。");
            statusText.Text = "";
            statusText.Foreground = Theme.S("#C5C5C5");
            if (!IsVisible) Show();
            Topmost = true;
            Win32.ForceForeground(this);
            Activate();
            keyBox.Focus();
            keyBox.SelectAll();
            app.SendFocusWindow("ADLP-LFCC DeepSeek Settings");
        }

        public void OnTestResult(bool ok, string text)
        {
            statusText.Text = text ?? "";
            statusText.Foreground = Theme.S(ok ? "#6CCB5F" : "#FF99A4");
        }

        public void OnSaved()
        {
            statusText.Text = "已保存，下一句就生效。";
            statusText.Foreground = Theme.S("#6CCB5F");
            hideTimer.Stop(); hideTimer.Start();
        }

        public void OnError(string text)
        {
            statusText.Text = text ?? "";
            statusText.Foreground = Theme.S("#FF99A4");
        }

        private Dictionary<string, object> Payload()
        {
            int steps = 24;
            try { steps = Convert.ToInt32(stepsBox.Text.Trim()); } catch (Exception) { }
            return new Dictionary<string, object>
            {
                { "api_key", keyBox.Password }, { "base_url", urlBox.Text.Trim() },
                { "model", modelGroup.Value }, { "reasoning_effort", effortGroup.Value },
                { "max_steps", steps }, { "confirm_sensitive", confirmToggle.Value },
                { "voice_enabled", voiceToggle.Value }, { "tts_enabled", ttsToggle.Value }
            };
        }

        private void Test()
        {
            statusText.Text = "正在连接 DeepSeek…";
            statusText.Foreground = Theme.S("#C5C5C5");
            app.SendTestConnection(Payload());
        }

        private void Save()
        {
            int steps;
            if (!int.TryParse(stepsBox.Text.Trim(), out steps) || steps < 1 || steps > 60)
            {
                statusText.Text = "单轮步数请填 1 到 60 的整数。";
                statusText.Foreground = Theme.S("#FF99A4");
                return;
            }
            string url = urlBox.Text.Trim();
            if (!url.StartsWith("http://", StringComparison.OrdinalIgnoreCase) && !url.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
            {
                statusText.Text = "Base URL 需要 http:// 或 https:// 开头。";
                statusText.Foreground = Theme.S("#FF99A4");
                return;
            }
            statusText.Text = "正在保存…";
            statusText.Foreground = Theme.S("#C5C5C5");
            app.SendSaveSettings(Payload());
        }
    }

    internal sealed class ChoiceGroup : StackPanel
    {
        private readonly string[] values;
        private readonly Border[] boxes;
        private readonly TextBlock[] labels;
        public string Value;

        public ChoiceGroup(string[] values, string[] labels, string selected)
        {
            this.values = values;
            this.boxes = new Border[values.Length];
            this.labels = new TextBlock[values.Length];
            Orientation = Orientation.Horizontal;
            for (int i = 0; i < values.Length; i++)
            {
                string value = values[i];
                var border = new Border
                {
                    CornerRadius = new CornerRadius(4), BorderThickness = new Thickness(1),
                    Padding = new Thickness(12, 5, 12, 5), Margin = new Thickness(0, 0, 6, 0),
                    Cursor = Cursors.Hand, Background = Theme.S("#2D2D2D"), BorderBrush = Theme.S("#3D3D3D")
                };
                var text = Theme.T(labels[i], 12, Theme.S("#C5C5C5"), FontWeights.SemiBold);
                border.Child = text;
                int captured = i;
                border.MouseLeftButtonDown += delegate { Select(values[captured]); };
                boxes[i] = border; this.labels[i] = text;
                Children.Add(border);
            }
            Select(selected);
        }

        public void Select(string value)
        {
            bool found = false;
            for (int i = 0; i < values.Length; i++)
            {
                if (values[i] == value) found = true;
            }
            if (!found) value = values[0];
            Value = value;
            for (int i = 0; i < values.Length; i++)
            {
                bool on = values[i] == value;
                boxes[i].Background = on ? Theme.AccentBrush : Theme.S("#2D2D2D");
                boxes[i].BorderBrush = on ? Theme.AccentText : Theme.S("#444444");
                labels[i].Foreground = on ? Theme.S("#FFFFFF") : Theme.S("#C5C5C5");
            }
        }
    }

    internal sealed class ToggleSwitch : Border
    {
        private readonly Ellipse knob;
        public bool Value;
        public event Action<bool> Changed;

        public ToggleSwitch(bool initial)
        {
            Width = 44; Height = 26; CornerRadius = new CornerRadius(13);
            BorderThickness = new Thickness(1); Cursor = Cursors.Hand;
            var track = new Canvas { Width = 44, Height = 26, Background = Brushes.Transparent };
            knob = new Ellipse { Width = 18, Height = 18, Fill = Theme.S("#C5C5C5") };
            Canvas.SetTop(knob, 3);
            track.Children.Add(knob);
            Child = track;
            MouseLeftButtonDown += delegate(object sender, MouseButtonEventArgs e)
            {
                SetValue(!Value, true); e.Handled = true;
            };
            SetValue(initial, false);
        }

        public void SetValue(bool value, bool notify)
        {
            Value = value;
            Background = value ? Theme.AccentBrush : Theme.S("#2D2D2D");
            BorderBrush = value ? Theme.AccentText : Theme.S("#6B6B6B");
            knob.Fill = value ? Theme.S("#FFFFFF") : Theme.S("#C5C5C5");
            Canvas.SetLeft(knob, value ? 23 : 3);
            if (notify && Changed != null) Changed(value);
        }
    }
}
