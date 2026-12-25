"""Build the ADLP-LFCC app icon (ICO) from the source PNG.
Run: python tools/make_icon.py

The app icon uses the black/white white-background design in assets/adlp_lfcc.png;
this script only downscales it into the multi-size Windows ICO used by the .exe.
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image


def main() -> None:
    assets = Path(__file__).resolve().parents[1] / "assets"
    source = assets / "adlp_lfcc.png"
    out = assets / "adlp_lfcc.ico"
    master = Image.open(source).convert("RGBA")
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    master.save(out, format="ICO", sizes=sizes)
    print(out)


if __name__ == "__main__":
    main()
