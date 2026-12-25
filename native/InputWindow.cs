using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

namespace AdlpAurora
{
    internal sealed class InputWindow : Window
    {
        private readonly Controller app;
        private readonly TextBox box;
        private readonly TextBlock hint;
        private readonly Button sendButton;
        private bool hasBeenShown = false;

        public InputWindow(Controller owner)
        {
            app = owner;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = null;
            Topmost = true;
            ShowInTaskbar = false;
            ShowActivated = true;
            ResizeMode = ResizeMode.NoResize;
            Width = 640; Height = 68;
            Left = Math.Max(0, (SystemParameters.PrimaryScreenWidth - Width) / 2);
            Top = 163;
            Title = "ADLP-LFCC Type";

            var root = new Canvas { Width = 640, Height = 68, Background = null };
            Content = root;

            var bg = new Border
            {
                Width = 640, Height = 68, CornerRadius = new CornerRadius(8),
                BorderThickness = new Thickness(1), BorderBrush = Theme.S("#3A3A3A"),
                Background = Theme.S("#202020"), IsHitTestVisible = false
            };
            root.Children.Add(bg);

            box = new TextBox
            {
                Width = 548, Height = 38, FontSize = 15, FontFamily = Theme.UiFont,
                Foreground = Theme.S("#FFFFFF"), Background = Brushes.Transparent,
                BorderThickness = new Thickness(0), Padding = new Thickness(0, 7, 0, 0),
                CaretBrush = Theme.S("#FFFFFF"), SelectionBrush = Theme.AccentBrush,
                VerticalContentAlignment = VerticalAlignment.Center, AcceptsReturn = false
            };
            Canvas.SetLeft(box, 25); Canvas.SetTop(box, 17); root.Children.Add(box);

            hint = Theme.T("说一句，或打一行字…    Enter 发送 · Esc 关闭", 13, Theme.S("#9E9E9E"));
            hint.IsHitTestVisible = false;
            Canvas.SetLeft(hint, 26); Canvas.SetTop(hint, 25); root.Children.Add(hint);

            sendButton = new Button
            {
                Width = 34, Height = 34, Content = Theme.Icon("send", 16, Theme.S("#FFFFFF")),
                Background = Theme.AccentBrush, BorderBrush = Theme.AccentText,
                BorderThickness = new Thickness(1), Padding = new Thickness(0),
                Template = Theme.RoundButtonTemplate(4), Focusable = false, IsTabStop = false,
                Cursor = Cursors.Hand, FocusVisualStyle = null, ToolTip = "发送"
            };
            Canvas.SetLeft(sendButton, 593); Canvas.SetTop(sendButton, 17); root.Children.Add(sendButton);
            sendButton.Click += delegate { Submit(); };

            box.TextChanged += delegate
            {
                hint.Visibility = string.IsNullOrEmpty(box.Text) ? Visibility.Visible : Visibility.Collapsed;
            };
            PreviewKeyDown += delegate(object sender, KeyEventArgs e)
            {
                if (e.Key == Key.Escape) { Hide(); e.Handled = true; }
                else if (e.Key == Key.Enter) { Submit(); e.Handled = true; }
            };
            SourceInitialized += delegate { Win32.ExcludeFromCapture(this); };
            Loaded += delegate { Win32.ExcludeFromCapture(this); };
            box.Text = "";
        }

        public void ShowInput()
        {
            if (!hasBeenShown)
            {
                Show();
                hasBeenShown = true;
            }
            else if (!IsVisible)
            {
                Show();
            }
            Topmost = true;
            bool fgOK = Win32.ForceForeground(this);
            Console.Error.WriteLine("ShowInput foreground=" + (fgOK ? "1" : "0") + " fgHwnd=" + Win32.ForegroundWindowHandle() + " self=" + Win32.Handle(this));
            Activate();
            box.Focus();
            Keyboard.Focus(box);
            box.CaretIndex = box.Text.Length;
            // Show() posts WPF's own activation. AttachThreadInput from the WPF dispatcher thread
            // returned false in real testing, so let a plain worker make the foreground request.
            Win32.TryForegroundAsync(this, delegate { Activate(); box.Focus(); Keyboard.Focus(box); box.CaretIndex = box.Text.Length; });
            app.SendFocusWindow("ADLP-LFCC Type");
        }

        private void RetryForeground()
        {
            if (!IsVisible) return;
            bool ok = Win32.ForceForeground(this);
            Console.Error.WriteLine("ShowInput retry foreground=" + (ok ? "1" : "0") + " fgHwnd=" + Win32.ForegroundWindowHandle());
            if (ok)
            {
                Activate(); box.Focus(); Keyboard.Focus(box); box.CaretIndex = box.Text.Length;
            }
        }

        public void HideInput()
        {
            Hide();
        }

        private void Submit()
        {
            string text = box.Text.Trim();
            if (text.Length == 0) return;
            app.SendSubmit(text);
            box.Text = "";
            Hide();
        }
    }
}
