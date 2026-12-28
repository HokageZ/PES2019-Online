// Plays the game for the party screen (addon/room.h): a window that is drawn on again and again, a room menu with a
// controller, and text from the helper. Each word it gets is one step; it prints what is to be seen afterwards.
#include <windows.h>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>
#include "menu.h"
#include "controls.h"
#include "room.h"

static std::vector<UINT> g_seen;
static UINT g_wide, g_high;
static int g_down[2], g_presses, g_moves, g_sounds;   // the key now and in the picture before
static MenuState* g_state;
static MenuItem* g_items[12];

static HRESULT STDMETHODCALLTYPE keep_picture(IDXGISwapChain* swap, UINT, UINT) {
    ID3D11Texture2D *back, *copy = nullptr;
    ID3D11Device* device;
    ID3D11DeviceContext* context;
    swap->GetBuffer(0, IID_PPV_ARGS(&back));
    back->GetDevice(&device);
    device->GetImmediateContext(&context);
    D3D11_TEXTURE2D_DESC d;
    back->GetDesc(&d);
    d.Usage = D3D11_USAGE_STAGING, d.BindFlags = 0, d.CPUAccessFlags = D3D11_CPU_ACCESS_READ, d.MiscFlags = 0;
    device->CreateTexture2D(&d, nullptr, &copy);
    context->CopyResource(copy, back);
    D3D11_MAPPED_SUBRESOURCE m;
    if (SUCCEEDED(context->Map(copy, 0, D3D11_MAP_READ, 0, &m))) {
        g_seen.resize(d.Width * d.Height), g_wide = d.Width, g_high = d.Height;
        for (UINT y = 0; y < d.Height; y++) memcpy(&g_seen[y * d.Width], static_cast<BYTE*>(m.pData) + y * m.RowPitch, d.Width * 4);
        context->Unmap(copy, 0);
    }
    drop(copy), drop(back), drop(context), drop(device);
    return S_OK;
}

// the game's functions
static bool held(BYTE*, int code) { return g_down[0] == code; }
static bool pressed(BYTE*, int code) { return g_down[0] == code && g_down[1] != code; }
static BYTE* pad(int* index) {
    static void* table[16];
    static void** object = table;
    table[7] = held, table[9] = pressed;
    return *index == 2 ? reinterpret_cast<BYTE*>(&object) : nullptr;
}
static BYTE* sounds() { return reinterpret_cast<BYTE*>(&g_sounds); }
static void sound_of(int* all, int) { ++*all; }
static void game_input(BYTE*) {                       // moves over the gaps, as the game does
    for (int step : {-1, 1}) {
        if (!pressed(nullptr, step < 0 ? 0x25 : 0x26)) continue;
        do g_state->chosen = (g_state->chosen + step + 12) % 12;
        while (!g_items[g_state->chosen] || !g_items[g_state->chosen]->event.length);
        g_moves++;
    }
    g_presses += pressed(nullptr, 0x24);
}

static void put_code(DWORD at, void* function) {
    BYTE code[12] = {0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    memcpy(code + 2, &function, 8);
    memcpy(static_cast<BYTE*>(VirtualAlloc(g_stand_in + at, sizeof code, MEM_COMMIT, PAGE_EXECUTE_READWRITE)), code, 0);
    memcpy(g_stand_in + at, code, sizeof code);
}

static void quiet(const char* format, ...) {
    va_list args;
    va_start(args, format);
    vprintf(format, args);
    va_end(args);
    printf("\n");
}

static UINT at(float x, float y) {                    // a place on the sheet of 1920 by 1080, as red green blue
    if (g_seen.empty()) return 0;
    float s = Painter::scale(g_wide, g_high);
    UINT p = g_seen[static_cast<UINT>(y * s + (g_high - 1080 * s) / 2) * g_wide + static_cast<UINT>(x * s + (g_wide - 1920 * s) / 2)];
    return (p & 255) << 16 | (p & 0xff00) | (p >> 16 & 255);
}

static void save(const wchar_t* path) {
    IWICImagingFactory* factory;
    IWICStream* file;
    IWICBitmapEncoder* encoder;
    IWICBitmapFrameEncode* frame;
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&factory));
    factory->CreateStream(&file);
    file->InitializeFromFilename(path, GENERIC_WRITE);
    factory->CreateEncoder(GUID_ContainerFormatPng, nullptr, &encoder);
    encoder->Initialize(file, WICBitmapEncoderNoCache);
    encoder->CreateNewFrame(&frame, nullptr);
    frame->Initialize(nullptr);
    frame->SetSize(g_wide, g_high);
    WICPixelFormatGUID format = GUID_WICPixelFormat32bppBGRA;
    frame->SetPixelFormat(&format);
    std::vector<UINT> pixels = g_seen;
    arrange(pixels, DXGI_FORMAT_R8G8B8A8_UNORM);      // swaps red and blue back
    frame->WritePixels(g_high, g_wide * 4, static_cast<UINT>(pixels.size() * 4), reinterpret_cast<BYTE*>(pixels.data()));
    frame->Commit();
    encoder->Commit();
}

int wmain(int count, wchar_t** words) {
    g_stand_in = static_cast<BYTE*>(VirtualAlloc(nullptr, 0x12000000, MEM_RESERVE, PAGE_NOACCESS));
    put_code(kPad, pad), put_code(kSounds, sounds), put_code(kSound, sound_of);
    VirtualAlloc(g_stand_in + kDirections, 64, MEM_COMMIT, PAGE_READWRITE);
    const int codes[] = {0x25, 0x26, 0x27, 0x28, 0x1f, 0x20, 0x21, 0x22, 0x24, 0x23};
    memcpy(g_stand_in + kDirections, codes, sizeof codes);

    static BYTE menu[0x200], state[0x600];
    static struct { BYTE unused[16]; MenuItem **from, **to; } list = {{}, g_items, g_items + 12};
    const char* events[12] = {"", "match", "userdataload", "gameplan", "squad_edit", "", "", "roomsettings", "generalsettings", "", "leave", ""};
    for (int i = 0; i < 12; i++) {
        g_items[i] = new MenuItem();
        g_items[i]->event.length = strlen(events[i]), g_items[i]->event.room = 15, g_items[i]->can = i != 2;
        strcpy_s(g_items[i]->event.here, events[i]);
    }
    *reinterpret_cast<BYTE**>(menu) = g_stand_in + kRoomMenu;
    *reinterpret_cast<BYTE**>(menu + 0x88) = state;
    *reinterpret_cast<void**>(menu + 0xa0) = &list;
    g_state = reinterpret_cast<MenuState*>(state);
    g_state->awake = 3, g_state->chosen = 1, g_state->controller = 2;
    g_input = game_input;

    int width = _wtoi(words[1]), height = _wtoi(words[2]);
    HWND window = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, L"STATIC", L"", WS_POPUP, -5000, -5000, 64, 64, nullptr, nullptr, nullptr, nullptr);
    ShowWindow(window, SW_SHOWNOACTIVATE);
    DXGI_SWAP_CHAIN_DESC want{};
    want.BufferDesc.Width = width, want.BufferDesc.Height = height, want.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    want.SampleDesc.Count = 1, want.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT, want.BufferCount = 1, want.OutputWindow = window, want.Windowed = TRUE;
    IDXGISwapChain* swap = nullptr;
    ID3D11Device* device;
    ID3D11DeviceContext* context;
    if (graphics_started() || present_place()) return 5;       // the game loads them later than the add-on
    if (FAILED(D3D11CreateDeviceAndSwapChain(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &want, &swap, &device, nullptr, &context))) return 2;
    void** place = present_place();
    if (!place || !draw_on_top(place)) return 3;
    g_present = keep_picture;
    ID3D11Texture2D* back;
    ID3D11RenderTargetView* view;
    swap->GetBuffer(0, IID_PPV_ARGS(&back));
    device->CreateRenderTargetView(back, nullptr, &view);

    share_party();
    g_changed = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    static std::wstring plain = words[3];
    CloseHandle(CreateThread(nullptr, 0, [](void*) -> DWORD { paint_forever(plain, quiet); }, nullptr, 0, nullptr));

    auto run = [&](int pictures, int code, bool in_room) {
        for (int i = 0; i < pictures; i++) {
            g_down[1] = g_down[0], g_down[0] = code;
            if (in_room) my_input(menu);
            const float green[] = {0, 0.5f, 0, 1};    // the game's own picture
            context->ClearRenderTargetView(view, green);
            swap->Present(0, 0);
            Sleep(8);
        }
    };
    bool in_room = true;
    for (int i = 4; i < count; i++) {
        std::wstring word = words[i];
        if (word.rfind(L"text=", 0) == 0) {           // from the helper
            FILE* f = nullptr;
            if (_wfopen_s(&f, word.c_str() + 5, L"rb") || !f) return 4;
            InterlockedIncrement(&g_shared->told);
            g_shared->length = static_cast<LONG>(fread(g_shared->text, 1, sizeof g_shared->text, f));
            InterlockedIncrement(&g_shared->told);
            fclose(f);
        } else if (word.rfind(L"save=", 0) == 0) save(word.c_str() + 5);
        else if (word == L"out") in_room = false;
        else if (word == L"in") in_room = true;
        else if (word == L"covered") g_state->awake = 1;
        else if (word == L"free") g_state->awake = 3;
        else if (word == L"wait") run(40, 0, in_room);
        else if (word == L"shown") {                  // the first picture can take long on a busy PC
            ULONGLONG begin = GetTickCount64();
            while (!there(g_drawn, 100) && !g_want_card && GetTickCount64() - begin < 20000) run(1, 0, in_room);
            run(40, 0, in_room);                      // and it moves in
        }
        else if (word == L"look") {
            printf("menu %d, presses %d, moves %d, friends %d row %d, button %06x, friend %06x, back %06x, card %06x, orders", g_state->chosen,
                   g_presses, g_moves, g_party.at_friends, g_party.chosen_friend, at(110, 230), at(1800, 300), at(960, 20), at(1500, 70));
            for (LONG n = 0; n < g_shared->asked; n++) printf(" %ld:%ld", g_shared->orders[n % 8].what, g_shared->orders[n % 8].which);
            printf("\n");
        } else {
            const struct { const wchar_t* name; int code; } keys[] = {{L"up", 0x25}, {L"down", 0x26}, {L"left", 0x27}, {L"right", 0x28}, {L"ok", 0x24}, {L"back", 0x23}};
            for (auto& k : keys)
                if (word == k.name) run(3, k.code, in_room), run(12, 0, in_room);
        }
    }
    fflush(stdout);
    TerminateProcess(GetCurrentProcess(), 0);
}
