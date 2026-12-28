// The party screen: who is in the room, which friends are there, and what can be chosen. This part only draws, on
// a picture of its own. screen.h brings the picture onto the game's, room.h knows what the player does.
//
// What is to be seen comes as text from the helper (party.py), one line for each thing, its parts divided by tabs:
//   room   name, kind, "1 of 2"         player  name, what they do, colour of that, line, marks: "me", "host"
//   rule   title, value                 friend  number, name, state, colour of that, what OK does
//   random "on"/"off", who may choose   news    number, title, text
#pragma once

#include <d2d1.h>
#include <dwrite.h>
#include <wincodec.h>
#include <string>
#include <vector>

typedef std::vector<std::wstring> Line;

struct Choice { std::string event; bool can; };       // one button of the game's own room menu

struct Party {
    Line room, random, news;
    std::vector<Line> players, rules, friends;
    std::vector<Choice> choices;                      // from the game
    int chosen = 0, chosen_friend = 0;                // the friends' column starts with "random selection", if there is one
    bool at_friends = false;

    bool can_random() const { return random.size() > 2 && random[2] == L"yours"; }
    int rows() const { return static_cast<int>(friends.size()) + can_random(); }

    void read(const char* text, size_t length) {
        room.clear(), random.clear(), news.clear(), players.clear(), rules.clear(), friends.clear();
        std::wstring all(length, 0);
        all.resize(length ? MultiByteToWideChar(CP_UTF8, 0, text, static_cast<int>(length), &all[0], static_cast<int>(length)) : 0);
        for (size_t at = 0; at < all.size();) {
            size_t end = all.find(L'\n', at);
            if (end == std::wstring::npos) end = all.size();
            Line line(1);
            for (; at < end; at++) {
                if (all[at] == L'\t') line.emplace_back();
                else line.back() += all[at];
            }
            at = end + 1;
            line.resize(max(line.size(), static_cast<size_t>(6)));
            const std::wstring& what = line[0];
            if (what == L"room") room = line;
            else if (what == L"random") random = line;
            else if (what == L"news") news = line;
            else if (what == L"player") players.push_back(line);
            else if (what == L"rule") rules.push_back(line);
            else if (what == L"friend") friends.push_back(line);
        }
    }
};

template <class T> static void drop(T*& thing) {
    if (thing) thing->Release();
    thing = nullptr;
}

// Everything is placed on a sheet of 1920 by 1080, in the middle of a picture of any size.
class Painter {
    enum : UINT { BLUE = 0x0d76ec, NAVY = 0x153a66, PURPLE = 0x2b1a68, LILAC = 0x6d6a9c, CYAN = 0x3fc6f0, WHITE = 0xffffff, PAPER = 0xf1f3f4,
                  STRIPE = 0xdfe5e7, INK = 0x1c2326, GREY = 0x7b868b, PALE = 0xc9d3d8, GREEN = 0x2ecc71, RED = 0xe0263c, AMBER = 0xf2b63c,
                  BLACK = 0x0b0e10 };
    enum Side { LEFT, MIDDLE, RIGHT };

    ID2D1Factory* d2d = nullptr;
    IDWriteFactory* write = nullptr;
    IWICImagingFactory* wic = nullptr;
    IWICBitmap* sheet = nullptr;
    ID2D1RenderTarget* to = nullptr;
    ID2D1SolidColorBrush* brush = nullptr;
    const wchar_t* family = L"Segoe UI";
    UINT width = 0, height = 0;

    static D2D1_COLOR_F color(UINT rgb, float alpha = 1) { return D2D1::ColorF(rgb, alpha); }

    static UINT named(const std::wstring& name) {
        return name == L"green" ? GREEN : name == L"amber" ? AMBER : name == L"red" ? RED : name == L"blue" ? BLUE : GREY;
    }

    void box(float x, float y, float w, float h, UINT rgb, float round = 0, float alpha = 1) {
        brush->SetColor(color(rgb, alpha));
        D2D1_ROUNDED_RECT r = {{x, y, x + w, y + h}, round, round};
        round ? to->FillRoundedRectangle(r, brush) : to->FillRectangle(r.rect, brush);
    }

    void frame(float x, float y, float w, float h, UINT rgb, float round, float thick) {
        brush->SetColor(color(rgb));
        to->DrawRoundedRectangle({{x, y, x + w, y + h}, round, round}, brush, thick);
    }

    void dot(float x, float y, float r, UINT rgb, float alpha = 1) {
        brush->SetColor(color(rgb, alpha));
        to->FillEllipse({{x, y}, r, r}, brush);
    }

    // One line of text, its middle at y. It ends with "..." where the room does. Returns its width.
    float text(const std::wstring& words, float x, float y, float w, float size, UINT rgb, Side side = LEFT, bool strong = true, float alpha = 1) {
        IDWriteTextFormat* format = nullptr;
        IDWriteTextLayout* layout = nullptr;
        IDWriteInlineObject* dots = nullptr;
        float used = 0;
        write->CreateTextFormat(family, nullptr, strong ? DWRITE_FONT_WEIGHT_SEMI_BOLD : DWRITE_FONT_WEIGHT_NORMAL, DWRITE_FONT_STYLE_NORMAL,
                                DWRITE_FONT_STRETCH_NORMAL, size, L"", &format);
        if (format) {
            format->SetWordWrapping(DWRITE_WORD_WRAPPING_NO_WRAP);
            format->SetParagraphAlignment(DWRITE_PARAGRAPH_ALIGNMENT_CENTER);
            format->SetTextAlignment(side == LEFT ? DWRITE_TEXT_ALIGNMENT_LEADING : side == RIGHT ? DWRITE_TEXT_ALIGNMENT_TRAILING : DWRITE_TEXT_ALIGNMENT_CENTER);
            write->CreateEllipsisTrimmingSign(format, &dots);
            DWRITE_TRIMMING trim = {DWRITE_TRIMMING_GRANULARITY_CHARACTER, 0, 0};
            format->SetTrimming(&trim, dots);
            write->CreateTextLayout(words.c_str(), static_cast<UINT32>(words.size()), format, w, size * 2, &layout);
        }
        if (layout) {
            DWRITE_TEXT_METRICS m;
            if (SUCCEEDED(layout->GetMetrics(&m))) used = m.width;
            brush->SetColor(color(rgb, alpha));
            to->DrawTextLayout({x, y - size}, layout, brush, D2D1_DRAW_TEXT_OPTIONS_CLIP);
        }
        drop(dots), drop(layout), drop(format);
        return used;
    }

    // Several lines of text from the top at y.
    void paragraph(const std::wstring& words, float x, float y, float w, float h, float size, UINT rgb) {
        IDWriteTextFormat* format = nullptr;
        write->CreateTextFormat(family, nullptr, DWRITE_FONT_WEIGHT_NORMAL, DWRITE_FONT_STYLE_NORMAL, DWRITE_FONT_STRETCH_NORMAL, size, L"", &format);
        if (!format) return;
        brush->SetColor(color(rgb));
        to->DrawText(words.c_str(), static_cast<UINT32>(words.size()), format, {x, y, x + w, y + h}, brush, D2D1_DRAW_TEXT_OPTIONS_CLIP);
        drop(format);
    }

    void gradient(D2D1_POINT_2F from, D2D1_POINT_2F until, UINT a, UINT b, D2D1_RECT_F area) {
        D2D1_GRADIENT_STOP stops[] = {{0, color(a)}, {1, color(b)}};
        ID2D1GradientStopCollection* list = nullptr;
        ID2D1LinearGradientBrush* wash = nullptr;
        to->CreateGradientStopCollection(stops, 2, &list);
        if (list) to->CreateLinearGradientBrush({from, until}, list, &wash);
        if (wash) to->FillRectangle(area, wash);
        drop(wash), drop(list);
    }

    void glow(float x, float y, float r, UINT rgb, float alpha) {
        D2D1_GRADIENT_STOP stops[] = {{0, color(rgb, alpha)}, {1, color(rgb, 0)}};
        ID2D1GradientStopCollection* list = nullptr;
        ID2D1RadialGradientBrush* light = nullptr;
        to->CreateGradientStopCollection(stops, 2, &list);
        if (list) to->CreateRadialGradientBrush({{x, y}, {0, 0}, r, r}, list, &light);
        if (light) to->FillEllipse({{x, y}, r, r}, light);
        drop(light), drop(list);
    }

    void background(float w, float h) {
        gradient({0, 0}, {w * 0.45f, h}, 0x6f8b99, 0x20292e, {0, 0, w, h});
        glow(w * 0.12f, h * 0.05f, w * 0.5f, 0xb9d3de, 0.45f);
        glow(w * 0.95f, h * 0.9f, w * 0.45f, 0x5d7680, 0.45f);
        unsigned lights = 2019;                                                        // always the same picture
        auto next = [&](float least, float most) {
            lights = lights * 1103515245u + 12345u;
            return least + (most - least) * ((lights >> 16) & 0x7fff) / 32767.0f;
        };
        for (int i = 0; i < 26; i++) {
            float r = next(0.012f, 0.075f) * w, x = next(-0.02f, 1.02f) * w, y = next(-0.02f, 1.02f) * h;
            dot(x, y, r, 0xd6ebf4, next(0.03f, 0.08f));
        }
    }

    static std::wstring label(const std::string& event, bool ready) {
        static const struct { const char* event; const wchar_t* words; } known[] = {
            {"userdataload", L"LOAD USER DATA"}, {"gameplan", L"GAME PLAN"}, {"squad_edit", L"SQUAD"}, {"roomsettings", L"ROOM SETTINGS"},
            {"generalsettings", L"MATCH SETTINGS"}, {"roominfo", L"ROOM DETAILS"}, {"leave", L"LEAVE"}, {"invitation", L"INVITATIONS"}};
        if (event == "match") return ready ? L"CANCEL READY" : L"READY TO PLAY";
        for (auto& k : known)
            if (event == k.event) return k.words;
        std::wstring words;                            // a button we don't know still gets its place
        for (char c : event) words += c == '_' ? L' ' : static_cast<wchar_t>(toupper(static_cast<unsigned char>(c)));
        return words;
    }

    void header(float x, float y, float w, const wchar_t* title, const std::wstring& more) {
        box(x, y, w, 60, NAVY, 14);
        box(x, y + 30, w, 30, NAVY);
        text(title, x + 28, y + 31, w / 2, 27, 0x8fc4f5);
        text(more, x + w / 2, y + 31, w / 2 - 28, 22, PALE, RIGHT);
    }

    void choices(const Party& party, bool ready) {
        const float x = 96, w = 420;
        float y = 214;
        for (size_t i = 0; i < party.choices.size(); i++) {
            const Choice& c = party.choices[i];
            bool first = c.event == "match", on = !party.at_friends && static_cast<int>(i) == party.chosen;
            float h = first ? 112.0f : 68.0f, alpha = c.can ? 1.0f : 0.45f;
            UINT back = on ? BLUE : first ? (ready ? PURPLE : GREEN) : PAPER, ink = on || first ? WHITE : INK;
            box(x, y, w, h, back, 14, on ? 1.0f : alpha * (first ? 1.0f : 0.95f));
            text(label(c.event, ready), x + 28, y + h / 2 + 1, w - 56, first ? 38.0f : 28.0f, ink, LEFT, true, alpha);
            if (on) frame(x - 5, y - 5, w + 10, h + 10, CYAN, 18, 4);
            y += h + (first ? 22 : 10);
        }
    }

    void players(const Party& party) {
        const float x = 556, w = 780, row = 76;
        const size_t most = 7;
        header(x, 214, w, L"PLAYERS", party.room[3]);
        float y = 274;
        for (size_t i = 0; i < most; i++, y += row) {
            bool someone = i < party.players.size();
            box(x, y, w, row, someone ? (i % 2 ? STRIPE : PAPER) : 0x23292d, 0, someone ? 1.0f : i % 2 ? 0.80f : 0.88f);
            if (!someone) continue;
            const Line& p = party.players[i];
            bool more = i == most - 1 && party.players.size() > most;
            if (more) {
                text(L"+ " + std::to_wstring(party.players.size() - most + 1) + L" MORE", x + 74, y + row / 2, 400, 26, GREY);
                continue;
            }
            float at = x + 74;
            dot(x + 42, y + row / 2, 11, named(p[3]));
            at += text(p[1], at, y + row / 2, 330, 32, INK) + 18;
            for (auto mark : {L"host", L"me"}) {
                if (p[5].find(mark) == std::wstring::npos) continue;
                bool me = *mark == L'm';
                float size = me ? 60.0f : 74.0f;
                box(at, y + row / 2 - 16, size, 32, me ? CYAN : NAVY, 8);
                text(me ? L"YOU" : L"HOST", at, y + row / 2 + 1, size, 20, me ? INK : WHITE, MIDDLE);
                at += size + 10;
            }
            text(p[4], x + w - 330, y + row / 2, 110, 22, GREY, RIGHT);
            text(p[2], x + w - 210, y + row / 2, 182, 25, p[3] == L"green" ? 0x1a8f4c : INK, RIGHT);
        }
        rules(party, x, y + 18, w);
    }

    void rules(const Party& party, float x, float y, float w) {
        const size_t across = 3, most = 6;
        const float gap = 10, h = 74, each = (w - gap * (across - 1)) / across;
        for (size_t i = 0; i < min(party.rules.size(), most); i++) {
            float left = x + (each + gap) * (i % across), top = y + (h + gap) * (i / across);
            box(left, top, each, h, BLACK, 12, 0.72f);
            text(party.rules[i][1], left + 20, top + 24, each - 40, 19, CYAN);
            text(party.rules[i][2], left + 20, top + 51, each - 40, 25, WHITE);
        }
    }

    void friends(const Party& party) {
        const float x = 1376, w = 448;
        float y = 214;
        int number = 0;
        if (party.random.size() > 2) {
            bool on = party.random[1] == L"on", here = party.can_random() && party.at_friends && party.chosen_friend == 0;
            box(x, y, w, 112, here ? BLUE : PURPLE, 14);
            text(L"RANDOM SELECTION", x + 28, y + 37, w - 56, 29, WHITE);
            text(party.random[3], x + 28, y + 76, w - 170, 21, here ? WHITE : PALE, LEFT, false);
            box(x + w - 122, y + 57, 94, 38, on ? GREEN : LILAC, 19);
            dot(x + w - 122 + (on ? 75.0f : 19.0f), y + 76, 14, WHITE);
            text(on ? L"ON" : L"OFF", x + w - 122 + (on ? 8.0f : 36.0f), y + 77, 50, 20, WHITE, MIDDLE);
            if (here) frame(x - 5, y - 5, w + 10, 122, CYAN, 18, 4);
            number = party.can_random();
            y += 134;
        }
        int there = 0;
        for (auto& f : party.friends) there += f[4] != L"grey";
        header(x, y, w, L"FRIENDS", std::to_wstring(there) + L" ONLINE");
        y += 60;
        const float row = 76, bottom = 978;
        int fit = static_cast<int>((bottom - y) / row), all = static_cast<int>(party.friends.size()), here = party.chosen_friend - number;
        int from = max(0, min(all - fit, here - fit / 2));                              // the chosen one stays in sight
        for (int i = 0; i < fit; i++, y += row) {
            bool someone = from + i < all;
            box(x, y, w, row, someone ? (i % 2 ? STRIPE : PAPER) : 0x23292d, 0, someone ? 1.0f : i % 2 ? 0.80f : 0.88f);
            if (!someone) {
                if (!all && i == 0) text(L"Your friends appear here.", x + 28, y + row / 2, w - 56, 24, PALE, LEFT, false);
                continue;
            }
            const Line& f = party.friends[from + i];
            bool on = party.at_friends && from + i == here, away = f[4] == L"grey";
            if (on) box(x, y, w, row, BLUE);
            dot(x + 34, y + row / 2, 10, named(f[4]));
            text(f[2], x + 60, y + 27, w - 84, 28, on ? WHITE : away ? GREY : INK);
            text(on && !f[5].empty() ? f[5] : f[3], x + 60, y + 55, w - 84, 20, on ? 0xd9ecff : GREY, LEFT, false);
        }
        if (all > fit) text(std::to_wstring(max(1, here + 1)) + L" / " + std::to_wstring(all), x, 994, w, 20, PALE, RIGHT);
    }

    void help(const Party& party) {
        const float y = 1036;
        box(96, y - 27, 1728, 54, BLACK, 27, 0.72f);
        float x = 126;
        auto key = [&](const wchar_t* name, const wchar_t* what) {
            float w = 34 + 13.0f * wcslen(name);
            box(x, y - 17, w, 34, 0x3b444a, 8);
            text(name, x, y + 1, w, 20, WHITE, MIDDLE);
            x += w + 12;
            x += text(what, x, y + 1, 500, 22, CYAN, LEFT, false) + 34;
        };
        key(L"OK", L"Select");
        key(L"UP / DOWN", L"Move");
        key(party.at_friends ? L"LEFT" : L"RIGHT", party.at_friends ? L"Back to the room" : L"Friends");
        if (!party.at_friends) key(L"BACK", L"Leave");
        key(L"F9", L"The game's own screen");
    }

    void news_card(const Party& party, float x, float y) {
        box(x, y, kNewsWide, kNewsHigh, NAVY, 0);
        box(x, y, 10, kNewsHigh, CYAN);
        text(party.news[2], x + 34, y + 36, kNewsWide - 60, 27, WHITE);
        paragraph(party.news[3], x + 34, y + 58, kNewsWide - 60, kNewsHigh - 64, 22, PALE);
    }

    bool ready_for(UINT w, UINT h) {
        if (!d2d) {
            CoInitializeEx(nullptr, COINIT_MULTITHREADED);
            D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, &d2d);
            DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED, __uuidof(IDWriteFactory), reinterpret_cast<IUnknown**>(&write));
            CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&wic));
            IDWriteFontCollection* fonts = nullptr;
            UINT32 at;
            BOOL there = FALSE;
            if (write && SUCCEEDED(write->GetSystemFontCollection(&fonts))) fonts->FindFamilyName(L"Bahnschrift", &at, &there);
            if (there) family = L"Bahnschrift";
            drop(fonts);
        }
        if (!d2d || !write || !wic) return false;
        if (to && w == width && h == height) return true;
        drop(brush), drop(to), drop(sheet);
        width = w, height = h;
        wic->CreateBitmap(w, h, GUID_WICPixelFormat32bppPBGRA, WICBitmapCacheOnLoad, &sheet);
        if (sheet) d2d->CreateWicBitmapRenderTarget(sheet, D2D1::RenderTargetProperties(D2D1_RENDER_TARGET_TYPE_SOFTWARE,
            D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED), 96, 96), &to);
        if (to) to->CreateSolidColorBrush(color(0), &brush);
        if (brush) return true;
        drop(to);
        return false;
    }

    bool copy(std::vector<UINT>& pixels) {
        if (FAILED(to->EndDraw())) return drop(brush), drop(to), false;
        pixels.resize(static_cast<size_t>(width) * height);
        return SUCCEEDED(sheet->CopyPixels(nullptr, width * 4, static_cast<UINT>(pixels.size() * 4), reinterpret_cast<BYTE*>(pixels.data())));
    }

public:
    enum : UINT { kNewsWide = 620, kNewsHigh = 128 };

    static float scale(UINT w, UINT h) { return min(w / 1920.0f, h / 1080.0f); }

    // The whole screen, for a picture of w by h: pixels are blue, green, red, nothing.
    bool screen(const Party& party, UINT w, UINT h, std::vector<UINT>& pixels) {
        if (party.room.empty() || !ready_for(w, h)) return false;
        float s = scale(w, h);
        to->BeginDraw();
        to->SetTransform(D2D1::Matrix3x2F::Identity());
        background(static_cast<float>(w), static_cast<float>(h));
        to->SetTransform(D2D1::Matrix3x2F::Scale(s, s) * D2D1::Matrix3x2F::Translation((w - 1920 * s) / 2, (h - 1080 * s) / 2));
        bool ready = false;
        for (auto& p : party.players) ready |= p[5].find(L"me") != std::wstring::npos && p[3] == L"green";
        float after = text(L"PES 2019", 96, 74, 600, 46, WHITE);
        text(L"ONLINE", 96 + after + 16, 74, 600, 46, CYAN, LEFT, false);
        text(party.room[1], 96, 146, 1200, 54, WHITE);
        box(1484, 48, 340, 54, BLACK, 27, 0.8f);
        dot(1516, 75, 10, GREEN);
        text(party.room[2], 1540, 76, 264, 25, WHITE, MIDDLE);
        choices(party, ready);
        players(party);
        friends(party);
        help(party);
        return copy(pixels);
    }

    // A small card with news, for any other screen of the game. Its size comes back in w and h.
    bool card(const Party& party, float s, UINT& w, UINT& h, std::vector<UINT>& pixels) {
        w = static_cast<UINT>(kNewsWide * s), h = static_cast<UINT>(kNewsHigh * s);
        if (party.news.empty() || !w || !h || !ready_for(w, h)) return false;
        to->BeginDraw();
        to->SetTransform(D2D1::Matrix3x2F::Scale(s, s));
        news_card(party, 0, 0);
        return copy(pixels);
    }
};
