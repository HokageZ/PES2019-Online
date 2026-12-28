// PES19 Online, the part that runs inside the game.
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <cstdarg>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <utility>

#include "menu.h"
#include "controls.h"
#include "drawn.h"

static const char* const kNames[] = {
#include "names.inc"
};
extern "C" { FARPROC g_real[sizeof(kNames) / sizeof(kNames[0])]; }

static HMODULE g_self;
static std::wstring g_folder;                      // <game>\pes19-online
static bool g_offline;                             // chosen in the setup program: play without the online part
static CRITICAL_SECTION g_log_lock;

static void say(const char* format, ...) {
    char line[600];
    va_list args;
    va_start(args, format);
    vsnprintf(line, sizeof line, format, args);
    va_end(args);
    EnterCriticalSection(&g_log_lock);
    FILE* f = nullptr;
    if (!_wfopen_s(&f, (g_folder + L"\\data\\addon.log").c_str(), L"a") && f) {
        SYSTEMTIME t;
        GetLocalTime(&t);
        fprintf(f, "%02d:%02d:%02d.%03d %s\n", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds, line);
        fclose(f);
    }
    LeaveCriticalSection(&g_log_lock);
}

// --- the game's server name leads to this PC -------------------------------

static const char kHere[] = "127.0.0.1";
static const char* const kServers[] = {"pes19-x64-gate.cs.konami.net", "pes19-x64-stun.cs.konami.net"};

static bool is_ours(const char* name) {
    for (auto server : kServers)
        if (name && !_stricmp(name, server)) return true;
    return false;
}

static int WSAAPI my_getaddrinfo(PCSTR name, PCSTR service, const ADDRINFOA* hints, PADDRINFOA* found) {
    bool ours = is_ours(name);
    if (ours && g_offline) {                       // nobody there, known at once: the game goes on without
        say("offline: no server for the game");
        WSASetLastError(WSAHOST_NOT_FOUND);
        return EAI_NONAME;
    }
    int result = getaddrinfo(ours ? kHere : name, service, hints, found);
    say("getaddrinfo %s port %s (family %d, type %d, flags %x) -> %s %d", name ? name : "-", service ? service : "-",
        hints ? hints->ai_family : -1, hints ? hints->ai_socktype : -1, hints ? hints->ai_flags : 0, ours ? "here" : "dns", result);
    return result;
}

static hostent* WSAAPI my_gethostbyname(const char* name) {
    bool ours = is_ours(name);
    if (ours && g_offline) {
        WSASetLastError(WSAHOST_NOT_FOUND);
        return nullptr;
    }
#pragma warning(suppress : 4996)
    hostent* result = gethostbyname(ours ? kHere : name);
    say("gethostbyname %s -> %s %s", name ? name : "-", ours ? "here" : "dns", result ? "found" : "none");
    return result;
}

static int WSAAPI my_connect(SOCKET s, const sockaddr* to, int size) {
    int result = connect(s, to, size), error = WSAGetLastError();
    if (to && to->sa_family == AF_INET) {
        auto in = reinterpret_cast<const sockaddr_in*>(to);
        char ip[32] = "";
        inet_ntop(AF_INET, const_cast<in_addr*>(&in->sin_addr), ip, sizeof ip);
        say("connect %s:%d -> %d (%d)", ip, ntohs(in->sin_port), result, result ? error : 0);
    }
    WSASetLastError(error);
    return result;
}

// A program or library reaches only what is close to it, so a small jump to our function goes close behind it.
static BYTE* jump_to(BYTE* base, void* mine) {
    auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + reinterpret_cast<IMAGE_DOS_HEADER*>(base)->e_lfanew);
    BYTE* jump = nullptr;
    for (ULONGLONG p = (reinterpret_cast<ULONGLONG>(base) + nt->OptionalHeader.SizeOfImage + 0xffff) & ~0xffffull;
         !jump && p < reinterpret_cast<ULONGLONG>(base) + 0x7fff0000ull; p += 0x10000)
        jump = static_cast<BYTE*>(VirtualAlloc(reinterpret_cast<void*>(p), 4096, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
    if (!jump) return nullptr;
    const BYTE code[] = {0xff, 0x25, 0, 0, 0, 0};          // jmp [the address that follows]
    memcpy(jump, code, sizeof code);
    memcpy(jump + sizeof code, &mine, sizeof mine);
    DWORD old;
    VirtualProtect(jump, 4096, PAGE_EXECUTE_READ, &old);
    return jump;
}

// Whoever asks Windows for this function from now on, in this program, gets ours.
static bool swap_export(HMODULE dll, const char* name, void* mine) {
    auto base = reinterpret_cast<BYTE*>(dll);
    auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + reinterpret_cast<IMAGE_DOS_HEADER*>(base)->e_lfanew);
    auto dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    auto list = reinterpret_cast<IMAGE_EXPORT_DIRECTORY*>(base + dir.VirtualAddress);
    auto names = reinterpret_cast<DWORD*>(base + list->AddressOfNames), at = reinterpret_cast<DWORD*>(base + list->AddressOfFunctions);
    auto numbers = reinterpret_cast<WORD*>(base + list->AddressOfNameOrdinals);
    for (DWORD i = 0; i < list->NumberOfNames; i++) {
        if (strcmp(reinterpret_cast<char*>(base + names[i]), name)) continue;
        BYTE* jump = jump_to(base, mine);
        if (!jump) return false;
        DWORD old, *slot = at + numbers[i];
        if (!VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &old)) return false;
        *slot = static_cast<DWORD>(jump - base);
        VirtualProtect(slot, sizeof *slot, old, &old);
        return true;
    }
    return false;
}

// The program fills in its own table of system functions while it unpacks, apart from
// the import list Windows knows. So look for the pointers themselves, in its data only.
static int swap_pointers(void* theirs, void* mine) {
    auto base = reinterpret_cast<BYTE*>(GetModuleHandle(nullptr));
    auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + reinterpret_cast<IMAGE_DOS_HEADER*>(base)->e_lfanew);
    auto section = IMAGE_FIRST_SECTION(nt);
    int changed = 0;
    for (int i = 0; i < nt->FileHeader.NumberOfSections; i++, section++) {
        if (section->Characteristics & IMAGE_SCN_MEM_EXECUTE) continue;
        BYTE *at = base + section->VirtualAddress, *end = at + section->Misc.VirtualSize;
        while (at < end) {
            MEMORY_BASIC_INFORMATION page;
            if (!VirtualQuery(at, &page, sizeof page)) break;
            BYTE* stop = min(end, static_cast<BYTE*>(page.BaseAddress) + page.RegionSize);
            const DWORD readable = PAGE_READONLY | PAGE_READWRITE | PAGE_WRITECOPY;
            if (page.State == MEM_COMMIT && (page.Protect & readable) && !(page.Protect & PAGE_GUARD))
                for (auto p = reinterpret_cast<void**>(at); p + 1 <= reinterpret_cast<void**>(stop); p++)
                    if (*p == theirs) {
                        DWORD old;
                        if (!VirtualProtect(p, sizeof *p, PAGE_READWRITE, &old)) continue;
                        *p = mine;
                        VirtualProtect(p, sizeof *p, old, &old);
                        changed++;
                    }
            at = stop;
        }
    }
    return changed;
}

// The game ties its UDP ports to a network card. Its traffic is meant for the helper on this PC,
// so the port goes on the internal address instead; the game still sees the address it asked for.
static CRITICAL_SECTION g_ports_lock;
static std::map<SOCKET, in_addr> g_ports;

static int WSAAPI my_bind(SOCKET s, const sockaddr* at, int size) {
    sockaddr_in here{};
    int kind = 0, length = sizeof kind;
    bool udp = at && at->sa_family == AF_INET && size >= static_cast<int>(sizeof here) &&
               !getsockopt(s, SOL_SOCKET, SO_TYPE, reinterpret_cast<char*>(&kind), &length) && kind == SOCK_DGRAM;
    if (udp) {
        memcpy(&here, at, sizeof here);
        here.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    }
    int result = bind(s, udp ? reinterpret_cast<sockaddr*>(&here) : at, udp ? sizeof here : size), error = WSAGetLastError();
    if (udp) {
        in_addr asked = reinterpret_cast<const sockaddr_in*>(at)->sin_addr;
        char ip[32] = "";
        inet_ntop(AF_INET, &asked, ip, sizeof ip);
        say("bind %s:%d -> %d (%d)", ip, ntohs(here.sin_port), result, result ? error : 0);
        EnterCriticalSection(&g_ports_lock);
        if (!result) g_ports[s] = asked;
        LeaveCriticalSection(&g_ports_lock);
    }
    WSASetLastError(error);
    return result;
}

// Of two games, the one with the lower address calls the other. The helper gives a friend's game
// an address below or above this one, so on every PC the same side calls (see tunnel.py).
static in_addr my_place() {
    in_addr place;
    inet_pton(AF_INET, "127.0.0.5", &place);
    return place;
}

static int WSAAPI my_getsockname(SOCKET s, sockaddr* at, int* size) {
    int result = getsockname(s, at, size), error = WSAGetLastError();
    EnterCriticalSection(&g_ports_lock);
    auto port = g_ports.find(s);
    if (!result && port != g_ports.end() && at->sa_family == AF_INET)
        reinterpret_cast<sockaddr_in*>(at)->sin_addr = my_place();
    LeaveCriticalSection(&g_ports_lock);
    WSASetLastError(error);
    return result;
}

static int WSAAPI my_closesocket(SOCKET s) {
    EnterCriticalSection(&g_ports_lock);           // Windows may hand out the same number again
    g_ports.erase(s);
    LeaveCriticalSection(&g_ports_lock);
    return closesocket(s);
}

// In some copies the game's entry for bind is a stand-in that always fails, so no port can be
// opened. It sits between getsockopt and connect; make it lead to Windows' own bind again.
static int supply_bind(void* mine) {
    auto base = reinterpret_cast<BYTE*>(GetModuleHandle(nullptr));
    auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + reinterpret_cast<IMAGE_DOS_HEADER*>(base)->e_lfanew);
    auto section = IMAGE_FIRST_SECTION(nt);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; i++, section++) {
        auto p = reinterpret_cast<void**>(base + section->VirtualAddress), end = p + min(section->Misc.VirtualSize / 8, 0x4000u);
        MEMORY_BASIC_INFORMATION page;
        if (section->Characteristics & IMAGE_SCN_MEM_EXECUTE || !VirtualQuery(p, &page, sizeof page) ||
            page.State != MEM_COMMIT || page.Protect & (PAGE_NOACCESS | PAGE_GUARD)) continue;
        end = min(end, reinterpret_cast<void**>(static_cast<BYTE*>(page.BaseAddress) + page.RegionSize));
        for (; p + 2 < end; p++)
            if (p[0] == getsockopt && p[1] != mine && (p[2] == connect || p[2] == my_connect)) {
                DWORD old;
                if (!VirtualProtect(p + 1, sizeof *p, PAGE_READWRITE, &old)) return 0;
                p[1] = mine;
                VirtualProtect(p + 1, sizeof *p, old, &old);
                return 1;
            }
    }
    return 0;
}

static int hook_network() {
#pragma warning(suppress : 4996)
    int names = swap_pointers(getaddrinfo, my_getaddrinfo) + swap_pointers(gethostbyname, my_gethostbyname);
    if (g_offline) return names;
    return names + supply_bind(my_bind) + swap_pointers(connect, my_connect) + swap_pointers(getsockname, my_getsockname) +
           swap_pointers(closesocket, my_closesocket);
}

// --- when the game crashes, note where ----------------------------------------

static LONG CALLBACK on_exception(EXCEPTION_POINTERS* info) {
    static LONG noted;
    auto record = info->ExceptionRecord;
    if (record->ExceptionCode != EXCEPTION_ACCESS_VIOLATION || InterlockedIncrement(&noted) > 5) return EXCEPTION_CONTINUE_SEARCH;
    auto place = [](void* at) {
        HMODULE module = nullptr;
        wchar_t path[MAX_PATH] = L"?";
        GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, static_cast<LPCWSTR>(at), &module);
        if (module) GetModuleFileNameW(module, path, MAX_PATH);
        const wchar_t* name = wcsrchr(path, L'\\');
        char text[200];
        sprintf_s(text, "%ls+%llx", name ? name + 1 : path, reinterpret_cast<ULONGLONG>(at) - reinterpret_cast<ULONGLONG>(module));
        return std::string(text);
    };
    CONTEXT c = *info->ContextRecord;
    say("access violation at %s, address %llx, rax %llx rcx %llx rdx %llx r8 %llx", place(record->ExceptionAddress).c_str(),
        record->NumberParameters > 1 ? record->ExceptionInformation[1] : 0, c.Rax, c.Rcx, c.Rdx, c.R8);
    std::string steps;
    for (int i = 0; i < 24 && c.Rip; i++) {
        DWORD64 base = 0;
        PVOID data = nullptr;
        DWORD64 frame = 0;
        auto entry = RtlLookupFunctionEntry(c.Rip, &base, nullptr);
        if (entry) RtlVirtualUnwind(UNW_FLAG_NHANDLER, base, c.Rip, entry, &c, &data, &frame, nullptr);
        else { c.Rip = *reinterpret_cast<DWORD64*>(c.Rsp); c.Rsp += 8; }
        steps += place(reinterpret_cast<void*>(c.Rip)) + " < ";
    }
    for (size_t at = 0; at < steps.size(); at += 500) say("  %s", steps.substr(at, 500).c_str());
    return EXCEPTION_CONTINUE_SEARCH;
}

// --- the helper ---------------------------------------------------------------

// It runs this PC's own server and the line to friends, and ends when the game does. Offline it does neither, but
// still looks after edited players that a crash left away, and after updates.
static void start_helper() {
    DWORD me = GetCurrentProcessId();
    char name[40];
    sprintf_s(name, "PES19-Online-%lu", me);
    HANDLE shared = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, 64, name);      // both sides keep it open
    g_choice = shared ? static_cast<volatile LONG*>(MapViewOfFile(shared, FILE_MAP_WRITE, 0, 0, 64)) : nullptr;
    static LONG nowhere[2];
    if (!g_choice) g_choice = nowhere;
    g_join_team = g_choice + 1;
    std::wstring program = g_folder + L"\\PES19-Online.exe", command = L"\"" + program + L"\" --helper " + std::to_wstring(me) + (g_offline ? L" offline" : L"");
    STARTUPINFOW how{sizeof how};
    PROCESS_INFORMATION made{};
    if (CreateProcessW(program.c_str(), &command[0], nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, g_folder.c_str(), &how, &made)) {
        say("helper started: process %lu", made.dwProcessId);
        CloseHandle(made.hThread);
        CloseHandle(made.hProcess);
    } else say("the helper did not start (%lu)", GetLastError());
}

// --- how fast online matches really run, for the log ----------------------------

enum : DWORD { kGame = 0x308bf28, kSteps = 0x34, kMatch = 0x2f1d0b0, kOnlineMatch = 0x278fbd8 };

template <class T> static bool look(const void* at, T& value) {       // the match may be gone the next moment
    return at && ReadProcessMemory(GetCurrentProcess(), at, &value, sizeof value, nullptr);
}

// Once a second. A line for each minute of an online match, and one at its end.
static void note_speed() {
    static int seconds, slower;
    static DWORD lowest;
    BYTE *match = nullptr, *kind = nullptr, *main = nullptr;
    DWORD steps = 0;
    bool online = look(game() + kMatch, match) && look(match, kind) && kind == game() + kOnlineMatch &&
                  look(game() + kGame, main) && main && look(main + kSteps, steps);
    if (online) {
        lowest = seconds++ ? min(lowest, steps) : steps;
        slower += steps < kFastest;
    }
    if (seconds < 60 && (online || !seconds)) return;
    say("online match: %d of %d seconds at +2 (%lu steps a second), the slowest had %lu", seconds - slower, seconds,
        static_cast<DWORD>(kFastest), lowest);
    seconds = slower = 0;
    auto taken = [](volatile LONG& count) { return InterlockedExchange(&count, 0); };
    LONG waits = taken(g_controls.waits), longest = taken(g_controls.longest), caught = taken(g_controls.caught), saved = taken(g_controls.saved);
    say("controls: the match waited %ld times, at most %ld ms, with %ld presses in that time; %ld presses kept that the game would have left out",
        waits, longest, caught, saved);
}

// --- the party screen -----------------------------------------------------------

static DWORD WINAPI paint(void*) {
    paint_forever(g_folder + L"\\data\\game-screen", say);
    return 0;
}

// False: ask again, the game has not started its graphics yet.
static bool start_party_screen() {
    static int tries;
    if (!graphics_started()) return false;
    void** place = present_place();
    if (!place && ++tries < 20) return false;
    g_changed = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!place || !g_changed || !enter_room_menu(jump_to) || !draw_on_top(place)) {
        say("the room screen stays as the game has it%s", place ? "" : ": nothing can be drawn on top");
        return true;
    }
    bool drawn = draw_players(jump_to, say);
    g_shared->able = drawn ? kHasScreen | kHasRandom : kHasScreen;
    CloseHandle(CreateThread(nullptr, 0, paint, nullptr, 0, nullptr));
    say("the room has its own screen%s; F9 leads to the game's", drawn ? ", with random selection" : ", without random selection");
    return true;
}

static DWORD WINAPI work(void*) {
    say("add-on loaded in process %lu", GetCurrentProcessId());
    share_party();
    start_helper();
    bool known = right_version(), menu = !known || g_offline, screen = menu;
    if (g_offline) say("offline mode: the game runs as if the mod were not there");
    else if (!known) say("this is another version of the game; the Online page stays as it is");
    for (int i = 0;; i++) {
        if (i < 600) {                             // the program may still be unpacking itself
            if (!menu && (menu = change_online_page())) {
                say("the Online page now has Host, Team and Join; online matches run at +2");
                say(let_people_watch() ? "whoever picks no side watches" : "watching is not possible");
                say(change_controls(jump_to) ? "no press gets lost when the line is uneven" : "the controls stay as the game has them");
            }
            if (menu && !screen) screen = start_party_screen();
            if (int n = hook_network()) say("network functions hooked: %d", n);
        } else if (!known || g_offline) return 0;
        Sleep(i < 100 ? 100 : 1000);
        if (i >= 100 && known && !g_offline) note_speed();
    }
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, void*) {
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    g_self = self;
    DisableThreadLibraryCalls(self);
    InitializeCriticalSection(&g_log_lock);
    InitializeCriticalSection(&g_ports_lock);
    wchar_t path[MAX_PATH * 4];
    GetSystemDirectoryW(path, MAX_PATH);
    HMODULE real = LoadLibraryW((std::wstring(path) + L"\\winhttp.dll").c_str());
    if (!real) return FALSE;
    for (size_t i = 0; i < sizeof(kNames) / sizeof(kNames[0]); i++) g_real[i] = GetProcAddress(real, kNames[i]);
    GetModuleFileNameW(self, path, _countof(path));
    g_folder = path;
    g_folder = g_folder.substr(0, g_folder.rfind(L'\\')) + L"\\pes19-online";
    GetModuleFileNameW(nullptr, path, _countof(path));
    const wchar_t* exe = wcsrchr(path, L'\\');
    if (exe && !_wcsicmp(exe + 1, L"PES2019.exe")) {   // Settings.exe and others only get the pass-through
        g_offline = GetFileAttributesW((g_folder + L"\\data\\offline").c_str()) != INVALID_FILE_ATTRIBUTES;
        AddVectoredExceptionHandler(0, on_exception);
        swap_export(GetModuleHandleW(L"ws2_32.dll"), "getaddrinfo", my_getaddrinfo);
        hook_network();
        CloseHandle(CreateThread(nullptr, 0, work, nullptr, 0, nullptr));
    }
    return TRUE;
}
