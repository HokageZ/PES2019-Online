// The party screen in the game: it stands in for the game's own room screen, for two and for teams alike.
//
// The game's room menu stays at work underneath. It still reads the controller, moves, presses and makes its sounds,
// and we show what it holds. So a button does exactly what it did before. Only the column with the friends is ours:
// while the player is in it, the menu below gets nothing. Where our picture is not on the screen, for whatever reason,
// everything is as the game made it.
#pragma once

#include "screen.h"

// Shared with the helper (party.py). It writes the text and counts up `told`, which is odd meanwhile.
struct Shared {
    volatile LONG told, length;
    char text[6136];
    volatile LONG asked;                              // how many orders the player gave so far
    struct { volatile LONG what, which; } orders[8];  // the newest ones, by number modulo 8
    volatile LONG able;                               // what this add-on can do: 1 party screen, 2 random selection
    volatile LONG random;                             // from the helper: is the next match with drawn players?
};
static_assert(sizeof(Shared) <= 8192 && offsetof(Shared, asked) == 6144, "as in party.py");
enum : LONG { kInvite = 1, kRandom = 2 };             // orders: a friend's number; 1 for on, 0 for off
enum : LONG { kHasScreen = 1, kHasRandom = 2 };
static Shared* g_shared;

static void share_party() {
    char name[40];
    sprintf_s(name, "PES19-Party-%lu", GetCurrentProcessId());
    HANDLE memory = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, 8192, name);
    g_shared = memory ? static_cast<Shared*>(MapViewOfFile(memory, FILE_MAP_WRITE, 0, 0, 8192)) : nullptr;
}

static void order(LONG what, LONG which) {
    LONG number = g_shared->asked;
    g_shared->orders[number % 8].what = what;
    g_shared->orders[number % 8].which = which;
    InterlockedIncrement(&g_shared->asked);
}

// False while the helper writes.
static bool told(std::string& text) {
    LONG before = g_shared->told, length = g_shared->length;
    if (before & 1 || length < 0 || length > static_cast<LONG>(sizeof g_shared->text)) return false;
    MemoryBarrier();
    text.assign(g_shared->text, length);
    MemoryBarrier();
    return g_shared->told == before;
}

// --- the game's menus ------------------------------------------------------------

enum : DWORD {
    kInputDoor = 0xe10380,         // leads to "a menu looks at the controller", once for each picture
    kInput = 0xa65ff60, kPad = 0x19c4cb0, kSounds = 0xa7ccf30, kSound = 0xa7cd6b0,
    kRoomMenu = 0x23249d0, kTeamRoomMenu = 0x2392278,          // the buttons of the two room screens
    kDirections = 0x239bd10, kButtons = 0x239bd30,
};
struct Bytes { DWORD at; BYTE bytes[8]; };
static const Bytes kMenuPlaces[] = {
    {kInputDoor, {0xe9, 0xdb, 0xfb, 0x84, 0x09, 0xcc, 0xcc, 0xcc}}, {kInput, {0x53, 0x48, 0x83, 0xec, 0x20, 0x48, 0x89, 0xcb}},
    {kPad, {0x48, 0x8b, 0xd1, 0x48, 0x8b, 0x0d, 0x6e, 0x39}},       {kSounds, {0x53, 0x48, 0x83, 0xec, 0x30, 0x48, 0xc7, 0x44}},
    {kSound, {0x81, 0xfa, 0xa3, 0, 0, 0, 0x73, 0x0a}},              {kDirections, {0x25, 0, 0, 0, 0x26, 0, 0, 0}},
    {kDirections + 8, {0x27, 0, 0, 0, 0x28, 0, 0, 0}},              {kButtons, {0x24, 0, 0, 0, 0x23, 0, 0, 0}},
};

struct MenuState {                 // what a menu keeps, only the parts we need
    BYTE unused1[9], awake;        // 1 and 2: it is on top and may be used
    BYTE unused2[0x24 - 10], pause, unused3, closed;
    BYTE unused4[0x44 - 0x27], own_keys, other_set, no_keys;
    BYTE unused5[0xd8 - 0x47];
    int chosen;
    BYTE unused6[0x110 - 0xdc];
    int pressed, controller;
    BYTE unused7[0x4e4 - 0x118];
    int move_sound;
};
static_assert(offsetof(MenuState, awake) == 9 && offsetof(MenuState, closed) == 0x26 && offsetof(MenuState, no_keys) == 0x46 &&
              offsetof(MenuState, chosen) == 0xd8 && offsetof(MenuState, controller) == 0x114 && offsetof(MenuState, move_sound) == 0x4e4, "");

struct MenuItem { BYTE unused1[0x38]; GameText event; BYTE unused2[0x79 - 0x58]; BYTE can; };
static_assert(offsetof(MenuItem, can) == 0x79, "");

enum Key { UP, DOWN, LEFT_KEY, RIGHT_KEY, OK_KEY, BACK_KEY };

// What the player does in the room, shared between the game's thread and the painter's.
static SRWLOCK g_room_lock = SRWLOCK_INIT;
static Party g_party;                                 // as last told by the helper, with the player's place in it
static std::vector<int> g_places;                     // which of the game's buttons each of ours is: it has gaps
static ULONGLONG g_awake;                             // when the room menu was last on top
static volatile LONG g_plain;                         // the player wants the game's own screen
static HANDLE g_changed;
static void (*g_input)(BYTE*);

static void sound(int number) {
    if (BYTE* sounds = reinterpret_cast<BYTE* (*)()>(game() + kSounds)()) reinterpret_cast<void (*)(BYTE*, int)>(game() + kSound)(sounds, number);
}

static bool key(const MenuState& state, Key wanted, bool held) {
    int index = state.controller;
    BYTE* pad = reinterpret_cast<BYTE* (*)(int*)>(game() + kPad)(&index);
    if (!pad) return false;
    bool other = state.own_keys && state.other_set;
    int code = wanted < OK_KEY ? reinterpret_cast<int*>(game() + kDirections)[wanted + 4 * other] : reinterpret_cast<int*>(game() + kButtons)[wanted - OK_KEY];
    auto ask = reinterpret_cast<bool (**)(BYTE*, int)>(*reinterpret_cast<void**>(pad))[held ? 0x38 / 8 : 0x48 / 8];
    return ask(pad, code);
}

// Up and down go on while they are held.
static int steps(const MenuState& state) {
    static ULONGLONG next;
    ULONGLONG now = GetTickCount64();
    for (Key k : {UP, DOWN}) {
        if (key(state, k, false)) return next = now + 420, k == UP ? -1 : 1;
        if (key(state, k, true) && now >= next) return next = now + 110, k == UP ? -1 : 1;
    }
    return 0;
}

static void at_friends(const MenuState& state) {      // g_room_lock is held
    int rows = g_party.rows(), number = g_party.can_random();
    if (int step = rows ? steps(state) : 0) {
        g_party.chosen_friend = (g_party.chosen_friend + step + rows) % rows;
        sound(state.move_sound);
    } else if (!rows || key(state, BACK_KEY, false) || key(state, LEFT_KEY, false)) {
        g_party.at_friends = false;
        sound(state.move_sound);
    } else if (key(state, OK_KEY, false)) {
        int row = g_party.chosen_friend - number;
        if (row < 0) order(kRandom, g_party.random[1] != L"on");
        else if (!g_party.friends[row][5].empty()) order(kInvite, _wtoi(g_party.friends[row][1].c_str()));
        sound(row >= 0 && g_party.friends[row][5].empty() ? 0 : 1);
    }
}

// The game's buttons, without the gaps between them.
static void note_buttons(BYTE* menu, const MenuState& state) {
    auto list = *reinterpret_cast<BYTE**>(menu + 0xa0);
    if (!list) return;
    auto from = *reinterpret_cast<MenuItem***>(list + 0x10), to = *reinterpret_cast<MenuItem***>(list + 0x18);
    std::vector<Choice> choices;
    std::vector<int> places;
    int chosen = -1;
    for (auto at = from; at && at < to && at < from + 32; at++) {
        const GameText& event = (*at)->event;
        if (!event.length || event.length > 40) continue;
        if (at - from == state.chosen) chosen = static_cast<int>(choices.size());
        choices.push_back({std::string(event.room > 15 ? event.elsewhere : event.here, event.length), (*at)->can != 0});
        places.push_back(static_cast<int>(at - from));
    }
    g_party.choices.swap(choices);
    g_places.swap(places);
    if (chosen >= 0) g_party.chosen = chosen;
}

static bool there(ULONGLONG when, ULONGLONG most = 250) { return when && GetTickCount64() - when < most; }

static void my_input(BYTE* menu) {
    BYTE* kind = *reinterpret_cast<BYTE**>(menu);
    auto state = *reinterpret_cast<MenuState**>(menu + 0x88);
    bool room = (kind == game() + kRoomMenu || kind == game() + kTeamRoomMenu) && state;
    if (!room || (state->awake & 3) != 3 || state->pause || state->closed || state->pressed) return g_input(menu);

    bool ours = there(g_drawn), right = false, mine = false;
    int before = state->chosen;
    AcquireSRWLockExclusive(&g_room_lock);
    if (!there(g_awake, 1000)) g_party.at_friends = false;
    g_awake = GetTickCount64();
    if (!ours) g_party.at_friends = false;
    if ((mine = g_party.at_friends)) at_friends(*state);
    else right = ours && g_party.rows() && key(*state, RIGHT_KEY, false);
    ReleaseSRWLockExclusive(&g_room_lock);
    if (!mine) g_input(menu);                         // without the lock: a press may do anything

    state = *reinterpret_cast<MenuState**>(menu + 0x88);
    AcquireSRWLockExclusive(&g_room_lock);
    if (right && state->chosen == before && !state->pressed) {
        g_party.at_friends = true;
        g_party.chosen_friend = 0;
        sound(state->move_sound);
    }
    note_buttons(menu, *state);
    ReleaseSRWLockExclusive(&g_room_lock);
    SetEvent(g_changed);
}

static bool enter_room_menu(BYTE* (*jump_to)(BYTE*, void*)) {
    for (auto& place : kMenuPlaces)
        if (memcmp(game() + place.at, place.bytes, sizeof place.bytes)) return false;
    BYTE* input = jump_to(game(), my_input);
    if (!input || !g_shared) return false;
    g_input = reinterpret_cast<decltype(g_input)>(leads_to(kInputDoor));
    put(game() + kInputDoor + 1, static_cast<int>(input - (game() + kInputDoor + 5)));
    return true;
}

// --- the painter -----------------------------------------------------------------

struct Show {                      // everything a picture depends on
    std::string text;
    std::vector<std::string> buttons;
    UINT width = 0, height = 0;
    LONG format = 0;
    int chosen = 0, chosen_friend = 0;
    bool at_friends = false;

    bool operator==(const Show& other) const {
        return text == other.text && buttons == other.buttons && width == other.width && height == other.height && format == other.format &&
               chosen == other.chosen && chosen_friend == other.chosen_friend && at_friends == other.at_friends;
    }
};

static void paint_forever(const std::wstring& plain_file, void (*say)(const char*, ...)) {
    enum { kNewsTime = 9000 };
    Painter painter;
    Show done;
    std::string text, newest;
    std::wstring news;
    ULONGLONG news_since = 0;
    bool f9 = false, noted = false, card = false;
    LONG format = 0;
    g_plain = GetFileAttributesW(plain_file.c_str()) != INVALID_FILE_ATTRIBUTES;
    for (;;) {
        WaitForSingleObject(g_changed, 50);
        if (told(newest)) text = newest;

        DWORD owner = 0;                              // F9 goes to the game's own screen and back
        GetWindowThreadProcessId(GetForegroundWindow(), &owner);
        bool down = GetAsyncKeyState(VK_F9) < 0 && owner == GetCurrentProcessId();
        if (down && !f9 && there(g_awake)) {
            g_plain = !g_plain;
            if (g_plain) CloseHandle(CreateFileW(plain_file.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr));
            else DeleteFileW(plain_file.c_str());
            say("party screen: the player chose %s", g_plain ? "the game's own" : "ours");
        }
        f9 = down;

        Show now;
        now.width = g_target.width, now.height = g_target.height, now.format = g_target.format;
        if (now.format != format) {
            format = now.format;
            say("party screen: the game's picture is %u x %u, format %ld%s", now.width, now.height, labs(format), format < 0 ? ", which we can't draw on" : "");
        }
        AcquireSRWLockExclusive(&g_room_lock);
        static std::string read;
        if (read != text) {
            read = text;
            g_party.read(text.data(), text.size());
            g_party.chosen_friend = max(0, min(g_party.chosen_friend, g_party.rows() - 1));
        }
        bool room = there(g_awake) && !g_plain && !g_party.room.empty() && !g_party.choices.empty() && now.format > 0;
        Party party = g_party;
        ReleaseSRWLockExclusive(&g_room_lock);

        if (room) {
            now.text = text;
            for (auto& c : party.choices) now.buttons.push_back(c.event + (c.can ? "+" : "-"));
            now.chosen = party.chosen, now.chosen_friend = party.chosen_friend, now.at_friends = party.at_friends;
            if (!(now == done)) {
                Picture picture;
                picture.width = now.width, picture.height = now.height;
                if (painter.screen(party, now.width, now.height, picture.pixels)) {
                    arrange(picture.pixels, now.format);
                    g_screen.give(std::move(picture));
                    if (!noted) {
                        std::string list;
                        for (auto& b : now.buttons) list += " " + b;
                        say("party screen: first picture, the buttons are%s", list.c_str());
                        noted = true;
                    }
                }
                done = now;
            }
        } else if (!there(g_awake, 1500) && done.width) {
            g_screen.forget();                        // next time begins with a new picture, not with this one
            done = Show();
        }
        g_want_screen = room;

        if (party.news.size() > 3 && party.news[1] != news && now.format > 0) {
            news = party.news[1];
            news_since = GetTickCount64();
            Picture picture;
            card = painter.card(party, Painter::scale(now.width, now.height), picture.width, picture.height, picture.pixels);
            if (card) {
                arrange(picture.pixels, now.format);
                g_card.give(std::move(picture));
            }
        }
        g_want_card = card && !party.news.empty() && there(news_since, kNewsTime);
    }
}
