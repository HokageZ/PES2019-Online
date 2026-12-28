// The game's Online page: only Host, Host a team match and Join.
//
// The page is a table of seven tiles in the game's memory, never in its files. A small
// routine copies the table each time the page opens. We put our three tiles first and make
// the routine copy three. They lead to the game's Friendly Match Lobby and Team Play Lobby,
// whose list of lobbies the helper fills; it asks which tile was pressed. All of this is for
// one version of the game, and every place is checked before anything changes.
#pragma once

struct GameText {                  // how the game stores a short text
    union { char here[16]; char* elsewhere; };
    ULONGLONG length, room;
};

struct Tile {
    DWORD number, unused1, picture, unused2;
    GameText name, name_over, unused3;
    DWORD mode, title, about, unused4;        // title and about: text group << 16 | text number
    GameText event;
    DWORD unused5[4];
};
static_assert(sizeof(Tile) == 0xb0, "one tile of the game's table");

static const DWORD kVersion = 0x5bad5408;      // PES2019.exe 1.02.00, by the time it was made
enum : DWORD { kTable = 0x2f30560, kCopyCount = 0x99a4d72, kToldCount = 0x99a4e30, kPress = 0x22ffd30, kPressCode = 0xdb6640 };

// In every language the game has: "Create Match Room", "Create a Match Room and play a non-ranked
// online match", "Join", "Choose which Match Room you want to join". "Team Play Lobby" keeps its own.
enum : DWORD { kHost = 505 << 16 | 50, kAboutHost = 200 << 16 | 386, kJoin = 103 << 16 | 74, kAboutJoin = 120 << 16 | 303 };
enum : DWORD { kFriendlyLobby = 47, kTeamLobby = 48 };        // where a tile leads

static bool same(const GameText& text, const char* wanted) {
    return text.length == strlen(wanted) && text.room == 15 && !memcmp(text.here, wanted, text.length);
}

template <class T> static void put(void* at, const T& value) {
    DWORD old;
    if (!VirtualProtect(at, sizeof value, PAGE_EXECUTE_READWRITE, &old)) return;
    memcpy(at, &value, sizeof value);
    VirtualProtect(at, sizeof value, old, &old);
    FlushInstructionCache(GetCurrentProcess(), at, sizeof value);
}

static BYTE* g_stand_in;            // the tests have no game, only the few places they need
static BYTE* game() { return g_stand_in ? g_stand_in : reinterpret_cast<BYTE*>(GetModuleHandle(nullptr)); }

static bool right_version() {
    auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(game() + reinterpret_cast<IMAGE_DOS_HEADER*>(game())->e_lfanew);
    return nt->FileHeader.TimeDateStamp == kVersion;
}

// Shared with the helper. g_choice is for it: 1 after Host, 2 after Join, 3 and 4 the same for the
// Team Play Lobby. g_join_team is from it: whether Join should lead to the Team Play Lobby.
static volatile LONG *g_choice, *g_join_team;

static bool (*g_press)(BYTE*);

static bool my_press(BYTE* action) {
    // The action points at the event text inside its tile.
    auto event = *reinterpret_cast<BYTE**>(action + 0x18);
    auto tile = reinterpret_cast<const Tile*>(event - offsetof(Tile, event));
    if (event && !strcmp(reinterpret_cast<char*>(event), "freelobby") && same(tile->event, "freelobby")) {
        bool join = tile->title == kJoin;
        auto& mode = *reinterpret_cast<DWORD*>(action + 0x24);
        if (join) mode = *g_join_team ? kTeamLobby : kFriendlyLobby;
        *g_choice = (join ? 2 : 1) + (mode == kTeamLobby ? 2 : 0);
    }
    return g_press(action);
}

// Whoever has chosen no side when a team match starts would be put on one by the game. All its
// later steps can do without: they pass over a person with no side. So we leave that step out,
// and that person watches the match.
enum : DWORD { kNobodyLeft = 0xb44ad7a };      // "if everybody has a side, skip the next step"

static bool let_people_watch() {
    BYTE* at = game() + kNobodyLeft;
    if (memcmp(at, "\x0f\x84\xcd\0\0\0\x31\xff", 8)) return false;
    put<WORD>(at, 0xe990);                     // the same jump, but always
    return true;
}

// How fast matches run: the game has five levels, 0 to 4, shown as -2 to +2. They mean 48, 51, 54, 57 and 60
// steps of the match a second. Offline it takes the player's own level. An online match takes 2 at its start, and
// then puts itself back to 54 after every step, or to up to three times that while it catches up. We make all of
// that +2. Each PC works the match out by itself, so all players need the same: if one place looks different from
// what we know, the Online page does not change either.
enum : DWORD { kFastest = 60 };
struct Change { DWORD at; BYTE before[5], after[5]; };
static const Change kSpeed[] = {
    {0x1de0bb0, {0xb9, 2, 0, 0, 0}, {0xb9, 4, 0, 0, 0}},                       // the start: the level
    {0x1153d4cb, {0xe8, 0xc0, 0x31, 0x75, 0xf0}, {0xb8, kFastest, 0, 0, 0}},   // each step: "ask for the usual number"
    {0x1153e06d, {0xe8, 0x1e, 0x26, 0x75, 0xf0}, {0xb8, kFastest, 0, 0, 0}},   // the same, before it takes 1 to 3 times that
    {0x10d140b2, {0xe8, 0xd9, 0xc5, 0xf7, 0xf0}, {0xb8, kFastest, 0, 0, 0}},   // after a scene, such as the line-ups
};

static bool speed_is_known() {
    for (auto& c : kSpeed)
        if (memcmp(game() + c.at, c.before, sizeof c.before)) return false;
    return true;
}

static void speed_up() {
    for (auto& c : kSpeed) put(game() + c.at, c.after);
}

// False while the game has not built its table yet.
static bool change_online_page() {
    static const char* const events[] = {"myclub", "compeonline", "rankmatch", "online_coop", "quick", "freelobby", "multilobby"};
    auto tiles = reinterpret_cast<Tile*>(game() + kTable);
    for (int i = 0; i < 7; i++)
        if (!same(tiles[i].event, events[i])) return false;
    BYTE *copy = game() + kCopyCount, *told = game() + kToldCount;
    auto press = reinterpret_cast<BYTE**>(game() + kPress);
    if (copy[-1] != 0xbd || *copy != 7 || told[-1] != 0x45 || *told != 7 || *press != game() + kPressCode) return false;
    if (tiles[5].mode != kFriendlyLobby || tiles[6].mode != kTeamLobby) return false;
    if (!speed_is_known()) return false;
    speed_up();

    std::swap(tiles[0], tiles[5]);
    std::swap(tiles[1], tiles[6]);
    tiles[0].title = kHost;
    tiles[0].about = kAboutHost;
    tiles[1].event = tiles[0].event;               // the tile's effect on the page, the same for all three
    tiles[2].title = kJoin;
    tiles[2].about = kAboutJoin;
    tiles[2].event = tiles[0].event;
    tiles[2].mode = tiles[0].mode;
    g_press = reinterpret_cast<bool (*)(BYTE*)>(*press);
    put(press, reinterpret_cast<BYTE*>(my_press));
    put<BYTE>(copy, 3);
    put<BYTE>(told, 3);
    return true;
}
