"""Rebuild native/AuroraLayer.exe with the .NET Framework C# compiler already on Windows.

No NuGet packages, no Visual Studio, no browser runtime, no download.
Usage: python tools/build_native.py [--selftest]
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
NATIVE = ROOT / "native"
FW = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319"
CSC = FW / "csc.exe"
SOURCES = ["Theme.cs", "Win32.cs", "JsonUtil.cs", "HudWindow.cs", "OverlayWindow.cs",
           "InputWindow.cs", "ConfirmWindow.cs", "SettingsWindow.cs", "SelfTest.cs", "Preview.cs", "Program.cs"]


def main() -> int:
    if not CSC.exists():
        print("csc.exe not found:", CSC)
        return 1
    refs = []
    for name, folder in (("PresentationFramework.dll", "WPF"), ("PresentationCore.dll", "WPF"),
                         ("WindowsBase.dll", "WPF"), ("System.Xaml.dll", ""),
                         ("System.Web.Extensions.dll", "")):
        path = FW / folder / name if folder else FW / name
        refs.append("/r:" + str(path))
    icon = ROOT / "assets" / "adlp_lfcc.ico"
    icon_arg = ["/win32icon:" + str(icon)] if icon.exists() else []
    command = [str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
               "/out:" + str(NATIVE / "AuroraLayer.exe"), *icon_arg, *refs,
               *[str(NATIVE / name) for name in SOURCES]]
    result = subprocess.run(command, cwd=str(NATIVE), capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    if result.stdout:
        print(result.stdout.strip())
    if result.stderr:
        print(result.stderr.strip(), file=sys.stderr)
    if result.returncode:
        print("Build failed:", result.returncode)
        return result.returncode
    print("Built", NATIVE / "AuroraLayer.exe")
    if "--selftest" in sys.argv:
        probe = subprocess.run([str(NATIVE / "AuroraLayer.exe"), "--selftest"], cwd=str(ROOT),
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=30)
        print(probe.stdout.strip())
        if probe.returncode:
            print(probe.stderr.strip(), file=sys.stderr)
            return probe.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
