"""Build dist/PES19-Online-Setup.exe: python build.py  (first: python addon/build.py)"""
import os
import sys

import PyInstaller.__main__
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "build")


def icon(path):
    """The blue shield from the menus, drawn at 4x and scaled down."""
    big = Image.new("RGBA", (1024, 1024))
    draw = ImageDraw.Draw(big)
    outline = [(512, 40), (930, 170), (930, 560), (860, 740), (720, 880), (512, 984),
               (304, 880), (164, 740), (94, 560), (94, 170)]
    draw.polygon(outline, fill="#0d76ec")
    draw.polygon([(512, 40), (930, 170), (930, 480), (512, 480)], fill="#2d2068")
    draw.polygon([(512, 480), (512, 984), (304, 880), (164, 740), (94, 560), (94, 480)], fill="#2d2068")
    draw.line(outline + outline[:2], fill="white", width=44, joint="curve")
    big.save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


def main():
    os.makedirs(WORK, exist_ok=True)
    icon(os.path.join(WORK, "icon.ico"))
    addon = os.path.join(HERE, "addon", "build", "winhttp.dll")
    PyInstaller.__main__.run([
        os.path.join(HERE, "pes19", "__main__.py"), "--name", "PES19-Online-Setup", "--onefile", "--windowed", "--noconfirm",
        "--icon", os.path.join(WORK, "icon.ico"), "--paths", HERE, "--add-binary", f"{addon}{os.pathsep}.",
        "--collect-all", "iroh",
        "--distpath", os.path.join(HERE, "dist"), "--workpath", WORK, "--specpath", WORK, "--log-level", "WARN",
        "--exclude-module", "PIL", "--exclude-module", "numpy", "--exclude-module", "unittest",
    ])


if __name__ == "__main__":
    sys.exit(main())
