"""Build addon/build/winhttp.dll with the Visual Studio Build Tools: python addon/build.py

Windows looks for winhttp.dll beside a program before its own folder, so this
one loads with the game. Every real winhttp function is passed straight on.
exports.txt lists them (Windows 11), so the result is the same wherever it is built.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "build")
VSWHERE = os.path.join(os.environ["ProgramFiles(x86)"], "Microsoft Visual Studio", "Installer", "vswhere.exe")


def exports():
    with open(os.path.join(HERE, "exports.txt")) as f:
        return f.read().split()


def compiler():
    """The script that sets up the newest Visual Studio or Build Tools with a C++ compiler."""
    found = subprocess.run([VSWHERE, "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                            "-property", "installationPath"], capture_output=True, text=True).stdout.strip()
    if not found:
        sys.exit("The Visual Studio C++ build tools are missing.")
    return os.path.join(found, "VC", "Auxiliary", "Build", "vcvars64.bat")


def write(name, text):
    with open(os.path.join(OUT, name), "w", newline="\n") as f:
        f.write(text)


def run(command):
    script = os.path.join(OUT, "run.bat")
    write("run.bat", f'@echo off\ncall "{compiler()}" >nul\ncd /d "{OUT}"\n{command}\n')
    done = subprocess.run(["cmd", "/c", script], capture_output=True, text=True, errors="replace")
    if done.returncode:
        sys.exit(done.stdout + done.stderr)
    return done.stdout


def main():
    os.makedirs(OUT, exist_ok=True)
    names = exports()
    write("names.inc", "".join(f'"{n}",\n' for n in names))
    write("forward.asm", "extern g_real:qword\n.code\n" + "".join(
        f"p{i} proc\n jmp qword ptr [g_real+{8 * i}]\np{i} endp\n" for i in range(len(names))) + "end\n")
    write("forward.def", "LIBRARY winhttp\nEXPORTS\n" + "".join(f" {n}=p{i}\n" for i, n in enumerate(names)))
    print(run("ml64 /nologo /c forward.asm && cl /nologo /std:c++17 /utf-8 /EHsc /O2 /MT /W3 /LD /DUNICODE /D_UNICODE "
              f'/I. "{HERE}\\addon.cpp" forward.obj /Fe:winhttp.dll /link /DEF:forward.def '
              "user32.lib ws2_32.lib windowscodecs.lib d2d1.lib dwrite.lib ole32.lib delayimp.lib "
              "/DELAYLOAD:d2d1.dll /DELAYLOAD:dwrite.dll /DELAYLOAD:ole32.dll"))      # only for the party screen


if __name__ == "__main__":
    main()
