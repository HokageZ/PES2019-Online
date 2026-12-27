"""Build dist/PES19-Online-Setup.exe: python build.py  (first: python addon/build.py)"""
import os
import sys

import PyInstaller.__main__

from pes19 import look

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "build")


def main():
    os.makedirs(WORK, exist_ok=True)
    look.shield(256).save(os.path.join(WORK, "icon.ico"), sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    addon = os.path.join(HERE, "addon", "build", "winhttp.dll")
    PyInstaller.__main__.run([
        os.path.join(HERE, "pes19", "__main__.py"), "--name", "PES19-Online-Setup", "--onefile", "--windowed", "--noconfirm",
        "--icon", os.path.join(WORK, "icon.ico"), "--paths", HERE, "--add-binary", f"{addon}{os.pathsep}.",
        "--collect-all", "iroh",
        "--distpath", os.path.join(HERE, "dist"), "--workpath", WORK, "--specpath", WORK, "--log-level", "WARN",
        "--exclude-module", "numpy", "--exclude-module", "unittest",
    ])


if __name__ == "__main__":
    sys.exit(main())
