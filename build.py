"""Build dist/PES19-Online-Setup.exe and update.json: python build.py  (first: python addon/build.py)"""
import os
import sys

import PyInstaller.__main__

from pes19 import VERSION, look, update

HERE = os.path.dirname(os.path.abspath(__file__))
WORK, DIST = os.path.join(HERE, "build"), os.path.join(HERE, "dist")
# What Windows shows under Properties, Details. setup.py reads the version there.
PROPERTIES = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable("040904B0", [StringStruct("FileDescription", "PES 2019 Online"),
    StringStruct("ProductName", "PES 2019 Online"), StringStruct("FileVersion", "{n}"), StringStruct("ProductVersion", "{n}"),
    StringStruct("OriginalFilename", "PES19-Online-Setup.exe")])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])])
"""


def main():
    os.makedirs(WORK, exist_ok=True)
    look.shield(256).save(os.path.join(WORK, "icon.ico"), sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    properties = os.path.join(WORK, "properties.txt")
    with open(properties, "w", encoding="utf-8") as f:
        f.write(PROPERTIES.format(v=(*update.numbers(VERSION), 0), n=VERSION))
    addon = os.path.join(HERE, "addon", "build", "winhttp.dll")
    PyInstaller.__main__.run([
        os.path.join(HERE, "pes19", "__main__.py"), "--name", "PES19-Online-Setup", "--onefile", "--windowed", "--noconfirm",
        "--icon", os.path.join(WORK, "icon.ico"), "--version-file", properties, "--paths", HERE, "--add-binary", f"{addon}{os.pathsep}.",
        "--collect-all", "iroh",
        "--distpath", DIST, "--workpath", WORK, "--specpath", WORK, "--log-level", "WARN",
        "--exclude-module", "numpy", "--exclude-module", "unittest",
    ])
    with open(os.path.join(DIST, update.DETAILS), "w", encoding="utf-8") as f:
        f.write(update.describe(os.path.join(DIST, update.PROGRAM)))


if __name__ == "__main__":
    sys.exit(main())
