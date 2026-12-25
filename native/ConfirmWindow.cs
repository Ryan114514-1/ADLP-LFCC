using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace AdlpAurora
{
    internal sealed class ConfirmWindow : Window
    {
        private readonly Controller app;
        private readonly TextBlock reasonText;
        private string confirmId = "";

        public ConfirmWindow(Controller owner)
        {
            app = owner;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = null;
            Topmost = true;
            ShowInTaskbar = false;
            ResizeMode = ResizeMode.NoResize;
            Width = 480; Height = 300;
            Left = Math.Max(0, (SystemParameters.PrimaryScreenWidth - Width) / 2);
            Top = Math.Max(0, (SystemParameters.PrimaryScreenHeight - Height) / 2);
            Title = "ADLP-LFCC Confirmation";

            var shell = new Border
            {
                CornerRadius = new CornerRadius(8), BorderBrush = Theme.S("#3D3D3D"),
                BorderThickness = new Thickness(1), Background = Theme.S("#202020")
            };
            Content = shell;

            var grid = new Grid { Margin = new Thickness(26, 22, 26, 22) };
            shell.Child = grid;
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            var kicker = Theme.T("ADLP-LFCC", 8.5, Theme.AccentText, FontWeights.SemiBold);
            kicker.FontFamily = Theme.LatinFont;
            grid.Children.Add(kicker);

            var title = Theme.T("这一步，要现在做吗？", 20, Theme.S("#FFFFFF"), FontWeights.Bold);
            title.Margin = new Thickness(0, 7, 0, 0);
            Grid.SetRow(title, 1); grid.Children.Add(title);

            var sub = Theme.T("ADLP-LFCC 想做一个可能敏感的操作。只有你点允许，它才会继续。", 12, Theme.S("#C5C5C5"));
            sub.TextWrapping = TextWrapping.Wrap; sub.Margin = new Thickness(0, 5, 0, 10);
            Grid.SetRow(sub, 2); grid.Children.Add(sub);

            var reasonBox = new Border
            {
                CornerRadius = new CornerRadius(4), Background = Theme.S("#2B2B2B"), BorderBrush = Theme.S("#3D3D3D"),
                BorderThickness = new Thickness(1), Padding = new Thickness(14, 11, 14, 11), VerticalAlignment = VerticalAlignment.Center
            };
            reasonText = Theme.T("", 13.5, Theme.S("#E5E5E5"));
            reasonText.TextWrapping = TextWrapping.Wrap;
            reasonBox.Child = reasonText;
            Grid.SetRow(reasonBox, 3); grid.Children.Add(reasonBox);

            var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 14, 0, 0) };
            Grid.SetRow(buttons, 4); grid.Children.Add(buttons);
            var deny = Theme.MakeButton("拒绝并停下", false);
            deny.Margin = new Thickness(0, 0, 10, 0);
            deny.Click += delegate { Respond(false); };
            buttons.Children.Add(deny);
            var allow = Theme.MakeButton("允许这一次", true);
            allow.Click += delegate { Respond(true); };
            buttons.Children.Add(allow);

            PreviewKeyDown += delegate(object sender, KeyEventArgs e)
            {
                if (e.Key == Key.Escape) { Respond(false); e.Handled = true; }
            };
            SourceInitialized += delegate { Win32.ExcludeFromCapture(this); };
        }

        public void ShowConfirm(string id, string reason)
        {
            confirmId = id ?? "";
            reasonText.Text = string.IsNullOrEmpty(reason) ? "（没有说明）" : reason;
            Show();
            Topmost = true;
            Win32.ForceForeground(this);
            Activate();
            app.SendFocusWindow("ADLP-LFCC Confirmation");
        }

        public void Clear()
        {
            confirmId = "";
            if (IsVisible) Hide();
        }

        private void Respond(bool allow)
        {
            string id = confirmId;
            confirmId = "";
            Hide();
            app.SendConfirm(id, allow);
        }
    }
}
