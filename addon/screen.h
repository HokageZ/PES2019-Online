// Our picture on top of the game's. The game draws a picture, then asks Windows to show it. Just before that we copy
// finished pixels into it. Nothing the game has set up for its own drawing is touched, so it can't be disturbed.
#pragma once

#include <d3d11.h>
#include <dxgi.h>
#include <vector>

#include "party.h"

// A picture on its way from the painter's thread to the game's.
struct Picture {
    std::vector<UINT> pixels;
    UINT width = 0, height = 0;
    LONG number = 0;                                  // goes up with every new one, 0: there is none
};

class Overlay {
    enum { kSwipe = 170 };                            // milliseconds in which it comes in from the left
    SRWLOCK lock = SRWLOCK_INIT;
    Picture next;
    ID3D11Texture2D* texture = nullptr;
    ID3D11Device* owner = nullptr;                    // only compared, never used
    UINT width = 0, height = 0;
    DXGI_FORMAT format = DXGI_FORMAT_UNKNOWN;
    LONG number = 0;
    ULONGLONG since = 0, last = 0;

public:
    void give(Picture&& picture) {                    // from the painter
        AcquireSRWLockExclusive(&lock);
        LONG before = next.number;
        std::swap(next, picture);
        next.number = before + 1;
        ReleaseSRWLockExclusive(&lock);
    }

    void forget() {
        AcquireSRWLockExclusive(&lock);
        next.pixels.clear();
        ReleaseSRWLockExclusive(&lock);
    }

    // From the game: x and y may be negative, from the right or bottom edge. False if there is nothing to show.
    bool show(ID3D11DeviceContext* context, ID3D11Device* device, ID3D11Texture2D* back, const D3D11_TEXTURE2D_DESC& d, int x, int y, bool whole) {
        if (!TryAcquireSRWLockShared(&lock)) return texture && number && copy(context, back, d, x, y);
        bool there = !next.pixels.empty() && next.width <= d.Width && next.height <= d.Height && (!whole || (next.width == d.Width && next.height == d.Height));
        if (there && (!texture || owner != device || width != next.width || height != next.height || format != d.Format)) {
            drop(texture);
            D3D11_TEXTURE2D_DESC mine = {next.width, next.height, 1, 1, d.Format, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
            there = SUCCEEDED(device->CreateTexture2D(&mine, nullptr, &texture));
            owner = device, width = next.width, height = next.height, format = d.Format, number = 0;
        }
        if (there && number != next.number) {
            context->UpdateSubresource(texture, 0, nullptr, next.pixels.data(), width * 4, 0);
            number = next.number;
        }
        ReleaseSRWLockShared(&lock);
        return there && copy(context, back, d, x, y);
    }

private:
    bool copy(ID3D11DeviceContext* context, ID3D11Texture2D* back, const D3D11_TEXTURE2D_DESC& d, int x, int y) {
        if (width > d.Width || height > d.Height || format != d.Format) return false;
        ULONGLONG now = GetTickCount64();
        if (now - last > 400) since = now;
        last = now;
        double t = min(1.0, (now - since + 16) / static_cast<double>(kSwipe));
        D3D11_BOX part = {0, 0, 0, max(1u, static_cast<UINT>(width * (1 - (1 - t) * (1 - t) * (1 - t)))), height, 1};
        context->CopySubresourceRegion(back, 0, x < 0 ? d.Width - width + x : x, y < 0 ? d.Height - height + y : y, 0, texture, 0, &part);
        return true;
    }
};

// The game's picture, as last seen.
struct Target { volatile UINT width, height; volatile LONG format; };
static Target g_target;
static Overlay g_screen, g_card;
static volatile LONG g_want_screen, g_want_card;      // what should be on top now
static volatile ULONGLONG g_drawn;                    // when the party screen was last really there
static HRESULT (STDMETHODCALLTYPE* g_present)(IDXGISwapChain*, UINT, UINT);

static bool known_format(LONG format) {
    switch (format) {
    case DXGI_FORMAT_R8G8B8A8_TYPELESS: case DXGI_FORMAT_R8G8B8A8_UNORM: case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB:
    case DXGI_FORMAT_B8G8R8A8_TYPELESS: case DXGI_FORMAT_B8G8R8A8_UNORM: case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB:
    case DXGI_FORMAT_B8G8R8X8_TYPELESS: case DXGI_FORMAT_B8G8R8X8_UNORM: case DXGI_FORMAT_B8G8R8X8_UNORM_SRGB:
    case DXGI_FORMAT_R10G10B10A2_TYPELESS: case DXGI_FORMAT_R10G10B10A2_UNORM: return true;
    }
    return false;
}

// From the painter's order, blue green red, to the one of the game's picture.
static void arrange(std::vector<UINT>& pixels, LONG format) {
    bool ten = format == DXGI_FORMAT_R10G10B10A2_UNORM || format == DXGI_FORMAT_R10G10B10A2_TYPELESS;
    bool red_first = format == DXGI_FORMAT_R8G8B8A8_UNORM || format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || format == DXGI_FORMAT_R8G8B8A8_TYPELESS;
    for (UINT& p : pixels) {
        UINT r = p >> 16 & 255, g = p >> 8 & 255, b = p & 255;
        if (ten) p = 3u << 30 | (b * 1023 / 255) << 20 | (g * 1023 / 255) << 10 | r * 1023 / 255;
        else p = 0xff000000 | (red_first ? b << 16 | g << 8 | r : r << 16 | g << 8 | b);
    }
}

static void on_top(IDXGISwapChain* swap) {
    DXGI_SWAP_CHAIN_DESC chain;
    if (FAILED(swap->GetDesc(&chain)) || !IsWindowVisible(chain.OutputWindow)) return;
    ID3D11Texture2D* back = nullptr;
    if (FAILED(swap->GetBuffer(0, IID_PPV_ARGS(&back)))) return;
    D3D11_TEXTURE2D_DESC d;
    back->GetDesc(&d);
    bool possible = d.SampleDesc.Count == 1 && known_format(d.Format);
    g_target.width = d.Width, g_target.height = d.Height;
    InterlockedExchange(&g_target.format, possible ? d.Format : -static_cast<LONG>(max(1, d.Format)));
    if (possible && (g_want_screen || g_want_card)) {
        ID3D11Device* device = nullptr;
        ID3D11DeviceContext* context = nullptr;
        back->GetDevice(&device);
        device->GetImmediateContext(&context);
        if (g_want_screen && g_screen.show(context, device, back, d, 0, 0, true)) g_drawn = GetTickCount64();
        int edge = static_cast<int>(48 * Painter::scale(d.Width, d.Height));
        if (g_want_card) g_card.show(context, device, back, d, -max(1, edge), max(1, edge), false);
        drop(context), drop(device);
    }
    drop(back);
}

static HRESULT STDMETHODCALLTYPE my_present(IDXGISwapChain* swap, UINT wait, UINT flags) {
    if (!(flags & DXGI_PRESENT_TEST)) on_top(swap);
    return g_present(swap, wait, flags);
}

// All of a program's pictures are shown through the same function of Windows, whose place is in a table. A tiny
// picture of our own leads to it. The game loads its graphics by itself, some time after the add-on.
static bool graphics_started() { return GetModuleHandleW(L"d3d11.dll") != nullptr; }

static void** present_place() {
    auto make = reinterpret_cast<PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN>(
        graphics_started() ? GetProcAddress(GetModuleHandleW(L"d3d11.dll"), "D3D11CreateDeviceAndSwapChain") : nullptr);
    if (!make) return nullptr;
    HWND window = CreateWindowExW(0, L"STATIC", L"", WS_POPUP, 0, 0, 8, 8, nullptr, nullptr, nullptr, nullptr);
    DXGI_SWAP_CHAIN_DESC want{};
    want.BufferDesc = {8, 8, {60, 1}, DXGI_FORMAT_R8G8B8A8_UNORM};
    want.SampleDesc.Count = 1;
    want.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    want.BufferCount = 1;
    want.OutputWindow = window;
    want.Windowed = TRUE;
    IDXGISwapChain* swap = nullptr;
    ID3D11Device* device = nullptr;
    for (auto kind : {D3D_DRIVER_TYPE_HARDWARE, D3D_DRIVER_TYPE_WARP})
        if (!swap) make(nullptr, kind, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &want, &swap, &device, nullptr, nullptr);
    void** place = swap ? *reinterpret_cast<void***>(swap) + 8 : nullptr;
    drop(swap), drop(device);
    if (window) DestroyWindow(window);
    return place;
}

static bool draw_on_top(void** place) {
    g_present = reinterpret_cast<decltype(g_present)>(*place);
    DWORD old;
    if (!VirtualProtect(place, sizeof *place, PAGE_READWRITE, &old)) return false;
    *place = my_present;
    VirtualProtect(place, sizeof *place, old, &old);
    return true;
}
