"""Build addon/build/winhttp.dll with the Visual Studio Build Tools: python addon/build.py

Windows looks for winhttp.dll beside a program before its own folder, so this
one loads with the game. Every real winhttp function is passed straight on.
"""
import os
import subprocess
import sys

import pefile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "build")
VCVARS = r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
SYSTEM = os.path.join(os.environ["SystemRoot"], "System32", "winhttp.dll")


def exports():
    dll = pefile.PE(SYSTEM, fast_load=True)
    dll.parse_data_directories([0])
    names = [s.name.decode() for s in dll.DIRECTORY_ENTRY_EXPORT.symbols if s.name]
    return [n for n in names if n.startswith("WinHttp")]


def write(name, text):
    with open(os.path.join(OUT, name), "w", newline="\n") as f:
        f.write(text)


def run(command):
    script = os.path.join(OUT, "run.bat")
    write("run.bat", f'@echo off\ncall "{VCVARS}" >nul\ncd /d "{OUT}"\n{command}\n')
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
              "user32.lib ws2_32.lib"))


if __name__ == "__main__":
    main()
