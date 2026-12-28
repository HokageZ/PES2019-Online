// Random selection in a room for two: both players get 24 players drawn from the same few squads.
//
// The game still has all of it from the days of its own servers: the draw, the message with the result from one game to
// the other, the screens (the offline mode has the same ones) and "play with these players". A quick match led there. We
// lead a room there after both have chosen a team, which then gives the name and the kit, and back when it is done.
// Two things came from Konami's servers and are missing here: which players there are to draw from, and who draws.
#pragma once

#include <algorithm>
#include <random>
#include "room.h"

enum : DWORD {
    kStepDoor = 0x1dcd390, kStep = 0x10c98e20,        // reads the next step of the game's flow from its script
    kDrawSlot = 0x24b74f8, kDrawDoor = 0x1230ba0,     // the draw, one step for each picture
    kAssign = 0x4b2e10, kLists = 0xf195f0, kGrow = 0x5283d0,
    kMatchOf = 0xb083160, kStoreOf = 0xb054950, kDataOf = 0xd1c8d60,      // "give me the ..."
};
static const Bytes kDrawPlaces[] = {
    {kStepDoor, {0xe9, 0x8b, 0xba, 0xec, 0x0e, 0xcc, 0xcc, 0xcc}}, {kStep, {0x55, 0x56, 0x57, 0x41, 0x54, 0x41, 0x55, 0x41}},
    {kAssign, {0xe9, 0x6b, 0x8b, 0xa2, 0x04, 0xcc, 0xcc, 0xcc}},   {kLists, {0xe9, 0xcb, 0x57, 0x3e, 0x0a, 0xcc, 0xcc, 0xcc}},
    {kGrow, {0xe9, 0x2b, 0xeb, 0xc1, 0x04, 0xcc, 0xcc, 0xcc}},     {kMatchOf, {0x48, 0x8b, 0x05, 0x29, 0x4e, 0x00, 0xf8, 0xc3}},
    {kStoreOf, {0x48, 0x8b, 0x05, 0x79, 0x29, 0x03, 0xf8, 0xc3}},  {kDataOf, {0x48, 0x8b, 0x05, 0xf9, 0x40, 0xec, 0xf5, 0xc3}},
};

// --- the players the game knows --------------------------------------------------

struct GamePlayer {
    DWORD unused1, abilities[6];   // four numbers of 7 bits in each, three in the last; the position is above the first four
    BYTE unused2[0x28 - 0x1c];
    WORD copy; WORD unused3;       // 0: the player as everybody has them
    DWORD number;
    BYTE unused4[0xf4 - 0x30];
};
struct Squad {
    BYTE unused1[0x110];
    struct { WORD copy, unused; DWORD number; } players[40];
    BYTE unused2[0x3f4 - 0x250];
    DWORD count;                   // from bit 9, 7 bits
    BYTE unused3[0x5ec - 0x3f8];
};
static_assert(sizeof(GamePlayer) == 0xf4 && offsetof(GamePlayer, number) == 0x2c && sizeof(Squad) == 0x5ec && offsetof(Squad, count) == 0x3f4, "");
enum : DWORD { kSquads = 0x7724f4, kPlayerCount = 0x953dac, kSquadCount = 0x953db0, kKind = 0x145ff74 };
enum { kMostPlayers = 32001, kMostSquads = 827, kGoalkeeper = 0, kNoPosition = 13 };
enum { kStrongest = 48, kFrom = 4 };                  // from how many squads: any four of the 48 strongest

static const GamePlayer* player(const BYTE* data, DWORD number) {
    auto from = reinterpret_cast<const GamePlayer*>(data), to = from + *reinterpret_cast<const DWORD*>(data + kPlayerCount);
    auto at = std::lower_bound(from, to, number, [](const GamePlayer& p, DWORD n) { return p.copy == 0 && p.number < n; });
    return at != to && at->copy == 0 && at->number == number ? at : nullptr;
}

static int position(const GamePlayer& p) { return p.abilities[0] >> 28; }

// How good somebody is at what they are best at: their ten highest numbers.
static int quality(const GamePlayer& p) {
    int all[23], sum = 0;
    for (int i = 0; i < 23; i++) all[i] = p.abilities[i / 4] >> i % 4 * 7 & 0x7f;
    std::partial_sort(all, all + 10, all + 23, [](int a, int b) { return a > b; });
    for (int i = 0; i < 10; i++) sum += all[i];
    return sum;
}

// The players of four strong squads, each player once. Empty if the game's tables are not what we know.
static std::vector<DWORD> to_draw_from(const BYTE* data, std::mt19937& chance) {
    DWORD players = *reinterpret_cast<const DWORD*>(data + kPlayerCount), squads = *reinterpret_cast<const DWORD*>(data + kSquadCount);
    if (*reinterpret_cast<const DWORD*>(data + kKind) == 2 || players > kMostPlayers || squads > kMostSquads) return {};
    std::vector<std::pair<int, std::vector<DWORD>>> strong;
    for (DWORD i = 0; i < squads; i++) {
        auto& squad = reinterpret_cast<const Squad*>(data + kSquads)[i];
        std::vector<DWORD> members;
        std::vector<int> good;
        for (DWORD k = 0, n = min(squad.count >> 9 & 0x7f, 40ul); k < n; k++) {
            auto p = squad.players[k].copy ? nullptr : player(data, squad.players[k].number);
            if (!p || position(*p) >= kNoPosition) continue;
            members.push_back(p->number);
            good.push_back(quality(*p));
        }
        if (good.size() < 18) continue;
        std::sort(good.rbegin(), good.rend());
        int sum = 0;
        for (int k = 0; k < 16; k++) sum += good[k];
        strong.push_back({sum, std::move(members)});
    }
    std::stable_sort(strong.begin(), strong.end(), [](auto& a, auto& b) { return a.first > b.first; });
    if (strong.size() > kStrongest) strong.resize(kStrongest);
    std::shuffle(strong.begin(), strong.end(), chance);

    std::vector<DWORD> all;                           // a national team and a club may share players: then a fifth squad helps
    int taken = 0, goalkeepers = 0;
    for (auto& squad : strong) {
        if (taken >= kFrom && all.size() >= 64 && goalkeepers >= 6) return all;
        for (DWORD number : squad.second) {
            if (std::find(all.begin(), all.end(), number) != all.end()) continue;
            all.push_back(number);
            goalkeepers += position(*player(data, number)) == kGoalkeeper;
        }
        taken++;
    }
    return taken >= kFrom && all.size() >= 64 && goalkeepers >= 6 ? all : std::vector<DWORD>();
}

// --- the way there and back ------------------------------------------------------

static void (*g_tell)(const char*, ...);
static BYTE* (*g_step)(BYTE*, int, void*, const char*);
static bool (*g_draw)(BYTE*, bool*);
static bool g_drawing;                                // on the way from the room and back

static const char kRoomSync[] = "Online/Lobby/LobbyProcessTeamDataSync", kQuickSync[] = "Online/Quick/QuickProcessTeamDataSync",
                  kDraw[] = "Online/RandomSelection/OnRsProcLottery";

static BYTE* get(DWORD what) { return reinterpret_cast<BYTE* (*)()>(game() + what)(); }

static bool is(const GameText& text, const char* wanted) {
    size_t length = strlen(wanted);
    return text.length == length && !memcmp(text.room > 15 ? text.elsewhere : text.here, wanted, length);
}

struct NextStep { DWORD kind, unused; GameText to; BYTE unused2[0x90 - 0x28]; GameText again; };
static_assert(offsetof(NextStep, to) == 8 && offsetof(NextStep, again) == 0x90, "");

static void lead(NextStep* step, const char* to) {
    auto assign = reinterpret_cast<void (*)(GameText*, const char*, size_t)>(game() + kAssign);
    assign(&step->to, to, strlen(to));
    assign(&step->again, to, strlen(to));
}

// Puts the players into the list where the game expects those from the server. No trades: nobody's match waits for one.
static bool prepare() {
    BYTE *match = get(kMatchOf), *store = get(kStoreOf), *data = get(kDataOf);
    if (!match || !store || !data || !*reinterpret_cast<BYTE**>(data + 0x40)) return false;
    int side = *reinterpret_cast<int*>(match + 0xa4);
    if (side != 0 && side != 1) return false;         // somebody who watches
    LARGE_INTEGER now;
    QueryPerformanceCounter(&now);
    std::mt19937 chance(now.LowPart ^ GetCurrentProcessId() << 12);
    auto players = to_draw_from(*reinterpret_cast<BYTE**>(data + 0x40), chance);
    BYTE *lists = *reinterpret_cast<BYTE**>(store + 0x128), *trades = *reinterpret_cast<BYTE**>(store + 0x120);
    if (players.empty() || !lists || !trades || !(lists = reinterpret_cast<BYTE* (*)(BYTE*)>(game() + kLists)(lists))) return false;
    struct List { DWORD *from, *to, *end; }* list = reinterpret_cast<List*>(lists + 0xe8);
    list->to = list->from;
    for (DWORD number : players) {
        if (list->to == list->end) reinterpret_cast<void (*)(List*, size_t)>(game() + kGrow)(list, 1);
        if (!list->to || list->to == list->end) return false;
        *list->to++ = number;
    }
    *reinterpret_cast<DWORD*>(trades + 0x48) = *reinterpret_cast<DWORD*>(trades + 0x4c) = 0;
    g_tell("random selection: %zu players to draw from, we are side %d", players.size(), side);
    return true;
}

static BYTE* my_step(BYTE* event, int kind, void* script, const char* name) {
    BYTE* made = g_step(event, kind, script, name);
    auto next = reinterpret_cast<NextStep*>(event);
    if (is(next->to, kRoomSync)) {
        g_drawing = g_shared->random && prepare();
        if (g_drawing) lead(next, kDraw);
        else if (g_shared->random) g_tell("random selection: this match goes without");
    } else if (g_drawing && is(next->to, kQuickSync)) {
        g_drawing = false;
        lead(next, kRoomSync);
        g_tell("random selection: the squads are drawn");
    }
    return made;
}

// The game asks its list of quick match players who draws. In a room that list is empty and both would wait: side 0 draws.
static bool my_draw(BYTE* draw, bool* done) {
    auto& stage = *reinterpret_cast<int*>(draw + 0x90);
    enum { START = 0, DRAW = 1, WAIT = 5 };
    bool start = stage == START, over = g_draw(draw, done);
    if (g_drawing && start && (stage == DRAW || stage == WAIT)) {
        bool ours = *reinterpret_cast<int*>(draw + 0xa0) == 0;
        draw[0x96] = ours;
        stage = ours ? DRAW : WAIT;
    }
    return over;
}

static bool draw_players(BYTE* (*jump_to)(BYTE*, void*), void (*tell)(const char*, ...)) {
    for (auto& place : kDrawPlaces)
        if (memcmp(game() + place.at, place.bytes, sizeof place.bytes)) return false;
    auto slot = reinterpret_cast<BYTE**>(game() + kDrawSlot);
    BYTE* step = *slot == game() + kDrawDoor ? jump_to(game(), my_step) : nullptr;
    if (!step) return false;
    g_tell = tell;
    g_draw = reinterpret_cast<decltype(g_draw)>(*slot);
    g_step = reinterpret_cast<decltype(g_step)>(leads_to(kStepDoor));
    put(slot, reinterpret_cast<BYTE*>(my_draw));
    put(game() + kStepDoor + 1, static_cast<int>(step - (game() + kStepDoor + 5)));
    return true;
}
