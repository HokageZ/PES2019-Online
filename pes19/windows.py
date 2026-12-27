"""The Windows side: finding, watching and starting the game, names that processes share, the clipboard."""
import contextlib
import ctypes
import itertools
import os
import subprocess
import sys
import time
import uuid
import winreg
from ctypes import wintypes

GAME_EXE = os.environ.get("PES19_GAME_EXE") or "PES2019.exe"       # the variable is for tests
FROZEN = getattr(sys, "frozen", False)
NO_WINDOW = subprocess.CREATE_NO_WINDOW
RUN_ONCE, RUN_ONCE_NAME = r"Software\Microsoft\Windows\CurrentVersion\RunOnce", "PES19OnlineEditedPlayers"

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
WAIT_TIMEOUT, WAIT_FAILED, SYNCHRONIZE = 0x102, 0xFFFFFFFF, 0x100000
for _make in (kernel32.CreateEventW, kernel32.CreateMutexW, kernel32.OpenEventW, kernel32.CreateToolhelp32Snapshot):
    _make.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
kernel32.WaitForSingleObject.restype = wintypes.DWORD


# --- starting programs ---------------------------------------------------

def self_command():
    """How to start this program again: (program, first arguments, folder)."""
    if FROZEN:
        return sys.executable, [], os.path.dirname(sys.executable)
    return sys.executable, ["-m", "pes19"], os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _clean_start():
    """Child programs must not look for their DLLs in our unpacked files."""
    if FROZEN:
        kernel32.SetDllDirectoryW(None)
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]


def game_running():
    snapshot = kernel32.CreateToolhelp32Snapshot(2, 0)
    if snapshot in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())         # not knowing is not the same as "no"
    try:
        entry = _ProcessEntry(dwSize=ctypes.sizeof(_ProcessEntry))
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.szExeFile.lower() == GAME_EXE.lower():
                return True
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return False
    finally:
        kernel32.CloseHandle(snapshot)


def wait_for_end(pid):
    """Returns once that program has ended."""
    if handle := kernel32.OpenProcess(SYNCHRONIZE, False, pid):
        kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        kernel32.CloseHandle(handle)


def end_program(pid):
    """Close it at once. Only for the game, while it is in its menus and has nothing unsaved."""
    if handle := kernel32.OpenProcess(1, False, pid):
        kernel32.TerminateProcess(handle, 0)
        kernel32.CloseHandle(handle)


def start_game(path):
    if not game_running():
        os.environ.update(_clean_start())                      # the game starts this program again
        os.startfile(path, cwd=os.path.dirname(path))


def file_version(path):
    """(0, 4, 0) from a program's properties, or () where there is none, like in ours before 0.4.0."""
    api, info, length = ctypes.WinDLL("version"), ctypes.c_void_p(), wintypes.UINT()
    size = api.GetFileVersionInfoSizeW(ctypes.c_wchar_p(path), None)
    data = ctypes.create_string_buffer(size or 1)
    if not size or not api.GetFileVersionInfoW(ctypes.c_wchar_p(path), 0, size, data) or \
            not api.VerQueryValueW(data, ctypes.c_wchar_p("\\"), ctypes.byref(info), ctypes.byref(length)) or length.value < 16:
        return ()
    _, _, high, low = (ctypes.c_uint32 * 4).from_address(info.value)
    return high >> 16, high & 0xFFFF, low >> 16


# --- looking after the edited players (see edits.py) ----------------------

def documents():
    if os.environ.get("PES19_DOCUMENTS"):                      # for tests: stay away from the real saves
        return os.environ["PES19_DOCUMENTS"]
    folder_id = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le)
    found, shell32 = ctypes.c_wchar_p(), ctypes.WinDLL("shell32")
    failed = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(found))
    try:
        if failed or not found.value:
            raise OSError("Windows did not say where the Documents folder is")
        return found.value
    finally:
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree(found)


class Signal:
    """A name that exists for as long as some process holds it."""

    def __init__(self, name):
        ctypes.set_last_error(0)
        self._handle = kernel32.CreateEventW(None, True, False, name)
        self.existed = ctypes.get_last_error() == 183
        if not self._handle:
            raise ctypes.WinError(ctypes.get_last_error())

    @property
    def open(self):
        return self._handle is not None

    def close(self):
        if self._handle:
            kernel32.CloseHandle(self._handle)
        self._handle = None


def signalled(name):
    handle = kernel32.OpenEventW(SYNCHRONIZE, False, name)
    if handle:
        kernel32.CloseHandle(handle)
    return bool(handle)


@contextlib.contextmanager
def exclusive(name):
    """One process at a time. Windows frees it if the holder dies."""
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if kernel32.WaitForSingleObject(handle, 60000) in (WAIT_TIMEOUT, WAIT_FAILED):
            raise OSError("another copy of PES19 Online is busy with your edited players")
        try:
            yield
        finally:
            kernel32.ReleaseMutex(handle)
    finally:
        kernel32.CloseHandle(handle)


def _guard_command(program):
    return [program, "--guard-edits"] if FROZEN else [sys.executable, "-m", "pes19", "--guard-edits"]


def start_guard(program):
    folder = os.path.dirname(program) if FROZEN else self_command()[2]
    subprocess.Popen(_guard_command(program), cwd=folder, env=_clean_start(), creationflags=NO_WINDOW,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def at_next_sign_in(program):
    """Have Windows run the guard once at the next sign-in, in case the PC goes down; None cancels."""
    if not FROZEN:
        return
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_ONCE, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            if program:
                command = subprocess.list2cmdline(_guard_command(program))
                if len(command) > 260:                         # Windows ignores longer ones
                    raise OSError("the path to PES19-Online.exe is too long for Windows to start it at sign-in")
                winreg.SetValueEx(key, RUN_ONCE_NAME, 0, winreg.REG_SZ, command)
            else:
                winreg.DeleteValue(key, RUN_ONCE_NAME)
    except FileNotFoundError:
        pass


# --- the clipboard: how a friend code gets from one player to the other ----

_user32 = ctypes.WinDLL("user32", use_last_error=True)
for _name, _result, *_arguments in (
        ("GlobalAlloc", ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t), ("GlobalLock", ctypes.c_void_p, ctypes.c_void_p),
        ("GlobalUnlock", wintypes.BOOL, ctypes.c_void_p), ("GlobalFree", ctypes.c_void_p, ctypes.c_void_p),
        ("GlobalSize", ctypes.c_size_t, ctypes.c_void_p)):
    getattr(kernel32, _name).restype, getattr(kernel32, _name).argtypes = _result, _arguments
_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.GetClipboardData.restype, _user32.GetClipboardData.argtypes = ctypes.c_void_p, [wintypes.UINT]
_user32.SetClipboardData.restype, _user32.SetClipboardData.argtypes = ctypes.c_void_p, [wintypes.UINT, ctypes.c_void_p]
CF_UNICODETEXT = 13


@contextlib.contextmanager
def _clipboard():
    for _ in range(20):                       # another program may be using it for a moment
        if _user32.OpenClipboard(None):
            break
        time.sleep(0.01)
    else:
        raise OSError("the clipboard is busy")
    try:
        yield
    finally:
        _user32.CloseClipboard()


class Clipboard:
    @staticmethod
    def paste():
        """The text on the clipboard, or "". Only ever searched for a friend code; never kept."""
        try:
            with _clipboard():
                data = _user32.GetClipboardData(CF_UNICODETEXT)
                at = kernel32.GlobalLock(data) if data else None
                if not at:
                    return ""
                try:
                    size = min(kernel32.GlobalSize(data), 1 << 20) // 2
                    return ctypes.wstring_at(at, size).split("\0")[0]
                finally:
                    kernel32.GlobalUnlock(data)
        except OSError:
            return ""

    @staticmethod
    def copy(text):
        """True when the text is on the clipboard now."""
        raw = (text + "\0").encode("utf-16-le")
        try:
            with _clipboard():
                block = kernel32.GlobalAlloc(2, len(raw))
                ctypes.memmove(kernel32.GlobalLock(block), raw, len(raw))
                kernel32.GlobalUnlock(block)
                _user32.EmptyClipboard()
                if _user32.SetClipboardData(CF_UNICODETEXT, block):       # Windows owns the block from here
                    return True
                kernel32.GlobalFree(block)
        except OSError:
            pass
        return False


# --- finding the game ----------------------------------------------------

def valid_game(path):
    return isinstance(path, str) and os.path.basename(path).lower() == GAME_EXE.lower() and os.path.isfile(path)


def find_game(near):
    """Look beside this program, then in every folder above it."""
    folders = [near]
    while os.path.dirname(folders[-1]) != folders[-1]:
        folders.append(os.path.dirname(folders[-1]))
    return next((os.path.normpath(p) for f in folders if valid_game(p := os.path.join(f, GAME_EXE))), "")


def _said_by_windows():
    """Folders in Windows' own list of installed programs whose name fits the game."""
    for root in winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER:
        for view in winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY:
            with contextlib.suppress(OSError), winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\Uninstall", 0,
                                                              winreg.KEY_READ | view) as programs:
                for i in range(winreg.QueryInfoKey(programs)[0]):
                    with contextlib.suppress(OSError), winreg.OpenKey(programs, winreg.EnumKey(programs, i)) as program:
                        if "2019" in winreg.QueryValueEx(program, "DisplayName")[0]:
                            yield winreg.QueryValueEx(program, "InstallLocation")[0]


def _usual_places():
    """Folders with 2019 in their name, in the usual places of every hard disk."""
    letters = ctypes.windll.kernel32.GetLogicalDrives()
    for drive in (f"{chr(65 + i)}:\\" for i in range(26) if letters >> i & 1):
        if ctypes.windll.kernel32.GetDriveTypeW(drive) != 3:          # a hard disk
            continue
        for place in "", "Games", "Program Files (x86)", "Program Files":
            folders = [os.path.join(drive, place)]
            for _ in range(2 if place == "Games" else 1):
                below = []
                for folder in folders:
                    with contextlib.suppress(OSError):
                        below += [entry.path for entry in os.scandir(folder) if entry.is_dir()]
                yield from (f for f in below if "2019" in os.path.basename(f))
                folders = below


def search_game():
    """The game, wherever it is, or ""."""
    for folder in itertools.chain(_said_by_windows(), _usual_places()):
        if folder and valid_game(path := os.path.join(folder, GAME_EXE)):
            return os.path.normpath(path)
    return ""


def start_as_administrator(program, arguments):
    ctypes.windll.shell32.ShellExecuteW(None, "runas", program, arguments, None, 1)


def country():
    """The region set in Windows: its two letters and its name."""
    code, name = ctypes.create_unicode_buffer(16), ctypes.create_unicode_buffer(128)
    try:
        ctypes.windll.kernel32.GetUserDefaultGeoName(code, 16)
        ctypes.windll.kernel32.GetGeoInfoEx(code, 8, name, 128)          # GEO_FRIENDLYNAME
    except (AttributeError, OSError):                                   # Windows before 2017
        pass
    return (code.value, name.value) if len(code.value) == 2 and name.value else ("US", "United States")
