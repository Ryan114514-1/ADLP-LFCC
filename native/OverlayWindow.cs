using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;

namespace AdlpAurora
{
    internal sealed class OverlayWindow : Window
    {
        private readonly Canvas canvas;
        private double screenW;
        private double screenH;

        public OverlayWindow()
        {
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = null;
            Topmost = true;
            ShowInTaskbar = false;
            ShowActivated = false;
            ResizeMode = ResizeMode.NoResize;
            IsHitTestVisible = false;
            Focusable = false;
            Title = "ADLP-LFCC Overlay";
            screenW = SystemParameters.PrimaryScreenWidth;
            screenH = SystemParameters.PrimaryScreenHeight;
            Width = screenW; Height = screenH;
            Left = 0; Top = 0;
            canvas = new Canvas { Width = screenW, Height = screenH, Background = null, IsHitTestVisible = false };
            Content = canvas;
            SourceInitialized += delegate
            {
                Win32.AddExStyle(this, Win32.WS_EX_TRANSPARENT | Win32.WS_EX_NOACTIVATE | Win32.WS_EX_TOOLWINDOW);
                Win32.ExcludeFromCapture(this);
            };
            Loaded += delegate
            {
                screenW = ActualWidth; screenH = ActualHeight;
                Win32.AddExStyle(this, Win32.WS_EX_TRANSPARENT | Win32.WS_EX_NOACTIVATE | Win32.WS_EX_TOOLWINDOW);
                Win32.ExcludeFromCapture(this);
            };
        }

        // Flat corner brackets around the point where the next action will land. No glow, no crosshair, no label, no animation scale.
        public void ShowAction(double nx, double ny, string label, string kind)
        {
            try
            {
                double x = Math.Max(0, Math.Min(screenW, nx * screenW));
                double y = Math.Max(0, Math.Min(screenH, ny * screenH));
                var g = new Canvas { Width = screenW, Height = screenH, IsHitTestVisible = false };
                double half = 20.0, arm = 7.5;

                var fill = new Border
                {
                    Width = half * 2, Height = half * 2, CornerRadius = new CornerRadius(3),
                    Background = Theme.S("#0AFFFFFF"), IsHitTestVisible = false
                };
                Canvas.SetLeft(fill, x - half); Canvas.SetTop(fill, y - half); g.Children.Add(fill);

                for (int i = 0; i < 4; i++)
                {
                    double ex = (i == 0 || i == 3) ? x + half : x - half;
                    double ey = i < 2 ? y - half : y + half;
                    double dx = (i == 0 || i == 3) ? -arm : arm;
                    double dy = i < 2 ? arm : -arm;
                    g.Children.Add(Tick(ex, ey, ex + dx, ey));
                    g.Children.Add(Tick(ex, ey, ex, ey + dy));
                }

                var dot = new Border
                {
                    Width = 4, Height = 4, CornerRadius = new CornerRadius(1),
                    Background = Theme.AccentBrush, IsHitTestVisible = false
                };
                Canvas.SetLeft(dot, x - 2); Canvas.SetTop(dot, y - 2); g.Children.Add(dot);

                canvas.Children.Add(g);
                DateTime born = DateTime.Now;
                var watcher = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(33) };
                watcher.Tick += delegate
                {
                    double age = (DateTime.Now - born).TotalSeconds;
                    if (age > 1.25) { watcher.Stop(); canvas.Children.Remove(g); return; }
                    double fade = age < 0.10 ? age / 0.10 : (age > 0.72 ? Math.Max(0.0, 1.0 - (age - 0.72) / 0.53) : 1.0);
                    g.Opacity = Math.Max(0.0, Math.Min(1.0, fade));
                };
                watcher.Start();
            }
            catch (Exception) { }
        }

        private static Line Tick(double x1, double y1, double x2, double y2)
        {
            return new Line
            {
                X1 = x1, Y1 = y1, X2 = x2, Y2 = y2, Stroke = Theme.S("#FFFFFF"),
                StrokeThickness = 1.4, IsHitTestVisible = false
            };
        }

        // Flat low-contrast outline on the region that changed.
        public void ShowChange(object[] boxes)
        {
            try
            {
                if (boxes == null || boxes.Length == 0) return;
                var g = new Canvas { Width = screenW, Height = screenH, IsHitTestVisible = false };
                int shown = 0;
                foreach (object item in boxes)
                {
                    var box = item as Dictionary<string, object>;
                    if (box == null) continue;
                    double bx = JsonUtil.Num(box, "nx", 0) * screenW;
                    double by = JsonUtil.Num(box, "ny", 0) * screenH;
                    double bw = JsonUtil.Num(box, "nw", 0) * screenW;
                    double bh = JsonUtil.Num(box, "nh", 0) * screenH;
                    if (bw < 4 || bh < 4) continue;
                    if (bx < -20) { bw += bx; bx = 0; }
                    if (by < -20) { bh += by; by = 0; }
                    if (bx + bw > screenW) bw = screenW - bx;
                    if (by + bh > screenH) bh = screenH - by;
                    if (bw < 4 || bh < 4) continue;
                    var mark = new Border
                    {
                        Width = bw, Height = bh, CornerRadius = new CornerRadius(4),
                        BorderBrush = Theme.S("#A8FFFFFF"), BorderThickness = new Thickness(1.1),
                        Background = Theme.S("#07FFFFFF"), IsHitTestVisible = false
                    };
                    Canvas.SetLeft(mark, bx); Canvas.SetTop(mark, by); g.Children.Add(mark);
                    shown++;
                    if (shown >= 5) break;
                }
                if (shown == 0) return;
                canvas.Children.Add(g);
                DateTime born = DateTime.Now;
                var watcher = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(40) };
                watcher.Tick += delegate
                {
                    double age = (DateTime.Now - born).TotalSeconds;
                    if (age > 1.5) { watcher.Stop(); canvas.Children.Remove(g); return; }
                    double fade = age < 0.15 ? age / 0.15 : (age > 0.8 ? Math.Max(0.0, 1.0 - (age - 0.8) / 0.70) : 1.0);
                    g.Opacity = fade;
                };
                watcher.Start();
            }
            catch (Exception) { }
        }
    }
}
