using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;

namespace AdlpAurora
{
    internal static class Win32
    {
        public const int GWL_EXSTYLE = -20;
        public const int WS_EX_TRANSPARENT = 0x00000020;
        public const int WS_EX_TOOLWINDOW = 0x00000080;
        public const int WS_EX_NOACTIVATE = 0x08000000;
        public const uint WDA_EXCLUDEFROMCAPTURE = 0x00000011;

        [DllImport("user32.dll", EntryPoint = "GetWindowLongW")]
        public static extern int GetWindowLong(IntPtr hWnd, int nIndex);

        [DllImport("user32.dll", EntryPoint = "SetWindowLongW")]
        public static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);

        [DllImport("user32.dll")]
        public static extern bool SetWindowDisplayAffinity(IntPtr hWnd, uint dwAffinity);

        [DllImport("user32.dll")]
        public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int x, int y, int cx, int cy, uint flags);

        [DllImport("user32.dll")]
        private static extern bool SetProcessDpiAwarenessContext(IntPtr value);

        [DllImport("shcore.dll")]
        private static extern int SetProcessDpiAwareness(int value);

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hWnd);
        [DllImport("user32.dll")] private static extern bool BringWindowToTop(IntPtr hWnd);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, [MarshalAs(UnmanagedType.Bool)] bool fAttach);
        [DllImport("kernel32.dll")] private static extern uint GetCurrentThreadId();
        [DllImport("user32.dll")] private static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);

        // Windows forbids a background process from calling SetForegroundWindow directly.
        // Attach to the foreground input queue and do a harmless ALT tap as the fallback
        // (both are the same approaches WinUI apps such as PowerToys use for a global hotkey).
        public static bool ForceForeground(Window window) { return ForceForeground(Handle(window)); }

        public static bool ForceForeground(IntPtr hwnd)
        {
            if (hwnd == IntPtr.Zero) return false;
            if (GetForegroundWindow() == hwnd) return true;
            for (int attempt = 0; attempt < 2; attempt++)
            {
                IntPtr fg = GetForegroundWindow();
                uint pid;
                uint fgThread = fg == IntPtr.Zero ? 0 : GetWindowThreadProcessId(fg, out pid);
                uint curThread = GetCurrentThreadId();
                bool attached = false;
                bool setResult = false;
                try
                {
                    Console.Error.WriteLine("FF ids cur=" + curThread + " fgThread=" + fgThread + " fg=" + fg + " self=" + hwnd);
                    if (fgThread != 0 && fgThread != curThread)
                        attached = AttachThreadInput(curThread, fgThread, true);
                    SetWindowPos(hwnd, new IntPtr(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040 | 0x0010);
                    BringWindowToTop(hwnd);
                    setResult = SetForegroundWindow(hwnd);
                    if (setResult) SetFocus(hwnd);
                }
                finally
                {
                    if (attached) AttachThreadInput(curThread, fgThread, false);
                }
                Console.Error.WriteLine("FF attempt=" + attempt + " attach=" + attached + " set=" + setResult + " fg=" + GetForegroundWindow() + " self=" + hwnd);
                if (GetForegroundWindow() == hwnd) return true;
                // The foreground-lock refuses SetForegroundWindow from a background process.
                // A small ALT tap makes the OS reconsider; retry once, then give up cleanly.
                keybd_event(0x12, 0, 0, UIntPtr.Zero);
                System.Threading.Thread.Sleep(25);
                keybd_event(0x12, 0, 2, UIntPtr.Zero);
                System.Threading.Thread.Sleep(25);
                SetForegroundWindow(hwnd);
                if (GetForegroundWindow() == hwnd) return true;
                System.Threading.Thread.Sleep(30);
            }
            return GetForegroundWindow() == hwnd;
        }

        [DllImport("user32.dll")] private static extern IntPtr SetFocus(IntPtr hWnd);

        public static IntPtr ForegroundWindowHandle() { return GetForegroundWindow(); }

        // AttachThreadInput can fail when called from a WPF UI thread. A plain worker thread
        // can still do it (as verified during testing), so queue the foreground request there.
        public static void TryForegroundAsync(Window window, Action onSuccess)
        {
            IntPtr hwnd = Handle(window);
            if (hwnd == IntPtr.Zero) return;
            var dispatcher = window.Dispatcher;
            var worker = new System.Threading.Thread((System.Threading.ThreadStart)delegate
            {
                System.Threading.Thread.Sleep(40);
                bool ok = ForceForeground(hwnd);
                Console.Error.WriteLine("BG foreground=" + (ok ? "1" : "0") + " fg=" + GetForegroundWindow() + " self=" + hwnd);
                if (ok) dispatcher.BeginInvoke(new Action(delegate { if (onSuccess != null) onSuccess(); }));
            });
            worker.IsBackground = true;
            worker.Start();
        }

        public static void EnableDpiAwareness()
        {
            try { if (SetProcessDpiAwarenessContext(new IntPtr(-4))) return; } catch (Exception) { }
            try { if (SetProcessDpiAwareness(2) == 0) return; } catch (Exception) { }
            try { SetProcessDPIAware(); } catch (Exception) { }
        }

        public static IntPtr Handle(Window window)
        {
            try { return new WindowInteropHelper(window).Handle; } catch (Exception) { return IntPtr.Zero; }
        }

        public static void AddExStyle(Window window, int styles)
        {
            IntPtr hwnd = Handle(window);
            if (hwnd == IntPtr.Zero) return;
            int old = GetWindowLong(hwnd, GWL_EXSTYLE);
            SetWindowLong(hwnd, GWL_EXSTYLE, old | styles);
            SetWindowPos(hwnd, IntPtr.Zero, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020);
        }

        public static void ExcludeFromCapture(Window window)
        {
            IntPtr hwnd = Handle(window);
            if (hwnd != IntPtr.Zero) SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE);
        }
    }
}
