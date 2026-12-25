using System;
using Microsoft.Win32;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;

namespace AdlpAurora
{
    internal static class Theme
    {
        public static readonly FontFamily UiFont = new FontFamily("Segoe UI Variable Text, Microsoft YaHei UI, Segoe UI");
        public static readonly FontFamily LatinFont = new FontFamily("Segoe UI Variable Display, Segoe UI");
        public static readonly FontFamily IconFont = new FontFamily("Segoe Fluent Icons, Segoe MDL2 Assets");

        // Windows 11 Fluent accent from the user's personalization (registry AccentColor is AABBGGRR).
        public static readonly Color AccentColor = ReadAccentColor();
        public static readonly SolidColorBrush AccentBrush = Frozen(AccentColor);
        public static readonly SolidColorBrush AccentText = Frozen(Mix(AccentColor, Colors.White, 0.42));

        private static Color ReadAccentColor()
        {
            try
            {
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\DWM"))
                {
                    if (key != null)
                    {
                        object value = key.GetValue("AccentColor");
                        if (value != null)
                        {
                            uint n = unchecked((uint)Convert.ToInt64(value));
                            byte r = (byte)(n & 0xFF), g = (byte)((n >> 8) & 0xFF), b = (byte)((n >> 16) & 0xFF);
                            if (r + g + b > 0) return Color.FromRgb(r, g, b);
                        }
                    }
                }
            }
            catch (Exception) { }
            return Color.FromRgb(0x60, 0xCD, 0xFF);
        }

        public static Color Mix(Color a, Color b, double t)
        {
            return Color.FromArgb((byte)(a.A + (b.A - a.A) * t), (byte)(a.R + (b.R - a.R) * t),
                                  (byte)(a.G + (b.G - a.G) * t), (byte)(a.B + (b.B - a.B) * t));
        }

        public static SolidColorBrush Frozen(Color c)
        {
            var brush = new SolidColorBrush(c); brush.Freeze(); return brush;
        }

        public static Color C(string hex)
        {
            hex = hex.TrimStart('#');
            byte a = 255, r = 0, g = 0, b = 0;
            int i = 0;
            if (hex.Length == 8)
            {
                a = Convert.ToByte(hex.Substring(0, 2), 16);
                i = 2;
            }
            r = Convert.ToByte(hex.Substring(i, 2), 16);
            g = Convert.ToByte(hex.Substring(i + 2, 2), 16);
            b = Convert.ToByte(hex.Substring(i + 4, 2), 16);
            return Color.FromArgb(a, r, g, b);
        }

        public static SolidColorBrush S(string hex)
        {
            var brush = new SolidColorBrush(C(hex));
            brush.Freeze();
            return brush;
        }

        public static LinearGradientBrush HG(Color[] colors, double[] stops)
        {
            var brush = new LinearGradientBrush();
            brush.StartPoint = new Point(0, 0.5);
            brush.EndPoint = new Point(1, 0.5);
            for (int i = 0; i < colors.Length; i++)
                brush.GradientStops.Add(new GradientStop(colors[i], stops[i]));
            brush.Freeze();
            return brush;
        }

        public static LinearGradientBrush DG(Color from, Color to)
        {
            var brush = new LinearGradientBrush();
            brush.StartPoint = new Point(0, 0);
            brush.EndPoint = new Point(0.85, 1);
            brush.GradientStops.Add(new GradientStop(from, 0));
            brush.GradientStops.Add(new GradientStop(to, 1));
            brush.Freeze();
            return brush;
        }

        public static RadialGradientBrush Radial(Color center, Color edge)
        {
            var brush = new RadialGradientBrush();
            brush.GradientStops.Add(new GradientStop(center, 0));
            brush.GradientStops.Add(new GradientStop(edge, 1));
            brush.Freeze();
            return brush;
        }

        public static DropShadowEffect Glow(Color color, double blur, double opacity)
        {
            return new DropShadowEffect { Color = color, BlurRadius = blur, ShadowDepth = 0,
                Opacity = opacity, RenderingBias = RenderingBias.Performance };
        }

        public static TextBlock T(string text, double size, Brush foreground)
        {
            var tb = new TextBlock { Text = text, FontSize = size, Foreground = foreground,
                FontFamily = UiFont, TextTrimming = TextTrimming.CharacterEllipsis };
            TextOptions.SetTextFormattingMode(tb, TextFormattingMode.Ideal);
            TextOptions.SetTextRenderingMode(tb, TextRenderingMode.Grayscale);
            return tb;
        }

        public static TextBlock T(string text, double size, Brush foreground, FontWeight weight)
        {
            var tb = T(text, size, foreground);
            tb.FontWeight = weight;
            return tb;
        }

        public static FrameworkElement Icon(string kind, double size, Brush color)
        {
            string data;
            if (kind == "mic")
                data = "M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.3-3c0 3-2.54 5.1-5.3 5.1S6.7 14 6.7 11H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c3.28-.48 6-3.3 6-6.72h-1.7z";
            else if (kind == "keyboard")
                data = "M20 5H4c-1.1 0-1.99.9-1.99 2L2 17c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm-9 3h2v2h-2V8zm0 3h2v2h-2v-2zM8 8h2v2H8V8zm0 3h2v2H8v-2zm-1 2H5v-2h2v2zm0-3H5V8h2v2zm9 7H8v-2h8v2zm0-4h-2v-2h2v2zm0-3h-2V8h2v2zm3 3h-2v-2h2v2zm0-3h-2V8h2v2z";
            else if (kind == "stop")
                data = "M7 6h10a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1z";
            else if (kind == "menu")
                data = "M12 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm0 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm0 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4z";
            else if (kind == "send")
                data = "M3.4 20.4l17.45-7.48a1 1 0 0 0 0-1.84L3.4 3.6a.993.993 0 0 0-1.39.91L2 9.12c0 .5.37.93.87.99L17 12 2.87 13.88c-.5.07-.87.5-.87 1l.01 4.61c0 .71.73 1.2 1.39.91z";
            else if (kind == "close")
                data = "M18.3 5.71a1 1 0 0 0-1.42 0L12 10.59 7.12 5.7a1 1 0 0 0-1.42 1.42L10.59 12l-4.89 4.88a1 1 0 1 0 1.42 1.42L12 13.41l4.88 4.89a1 1 0 0 0 1.42-1.42L13.41 12l4.89-4.89a1 1 0 0 0 0-1.4z";
            else
                data = "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z";

            var path = new Path { Data = Geometry.Parse(data), Fill = color, Stretch = Stretch.Uniform };
            var view = new Viewbox { Width = size, Height = size, Child = path, Stretch = Stretch.Uniform,
                HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
                IsHitTestVisible = false };
            return view;
        }

        public static ControlTemplate RoundButtonTemplate(double radius)
        {
            var border = new System.Windows.FrameworkElementFactory(typeof(Border));
            border.Name = "bd";
            border.SetValue(Border.CornerRadiusProperty, new CornerRadius(radius));
            border.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Control.BackgroundProperty));
            border.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Control.BorderBrushProperty));
            border.SetValue(Border.BorderThicknessProperty, new TemplateBindingExtension(Control.BorderThicknessProperty));
            border.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Control.PaddingProperty));
            var presenter = new System.Windows.FrameworkElementFactory(typeof(ContentPresenter));
            presenter.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            presenter.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
            presenter.SetValue(ContentPresenter.RecognizesAccessKeyProperty, false);
            border.AppendChild(presenter);
            var template = new ControlTemplate(typeof(Button));
            template.VisualTree = border;
            var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            var hoverSetter = new Setter(UIElement.OpacityProperty, 0.82);
            hoverSetter.TargetName = "bd";
            hover.Setters.Add(hoverSetter);
            template.Triggers.Add(hover);
            var pressed = new Trigger { Property = Button.IsPressedProperty, Value = true };
            var pressedSetter = new Setter(UIElement.OpacityProperty, 0.58);
            pressedSetter.TargetName = "bd";
            pressed.Setters.Add(pressedSetter);
            template.Triggers.Add(pressed);
            var disabled = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
            var disSetter = new Setter(UIElement.OpacityProperty, 0.3);
            disSetter.TargetName = "bd";
            disabled.Setters.Add(disSetter);
            template.Triggers.Add(disabled);
            return template;
        }

        public static Button MakeButton(string text, bool primary)
        {
            var btn = new Button
            {
                Content = text,
                FontFamily = UiFont,
                FontSize = 13,
                Foreground = primary ? S("#FFFFFF") : S("#F3F3F3"),
                Background = primary ? AccentBrush : S("#2D2D2D"),
                BorderBrush = primary ? AccentText : S("#444444"),
                BorderThickness = new Thickness(1),
                Padding = new Thickness(18, 8, 18, 8),
                Cursor = System.Windows.Input.Cursors.Hand,
                Template = RoundButtonTemplate(4),
                FocusVisualStyle = null
            };
            return btn;
        }
    }
}
