// Plays the game for random selection (addon/drawn.h): its tables of players and squads, the steps of its flow and the
// draw. Each word it gets is one thing that happens; it prints what the game would do next.
#include <windows.h>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>
#include "menu.h"
#include "controls.h"
#include "drawn.h"

static BYTE *g_tables, g_match[0x300], g_store[0x200], g_data[0x80], g_lists[0x200], g_trades[0x80];
static BYTE *g_no_match;                              // what the game has while nobody is connected
static const char* g_next;
static int g_grown;
static BYTE* match_of() { return g_no_match ? nullptr : g_match; }
static BYTE* store_of() { return g_store; }
static BYTE* data_of() { return g_data; }
static BYTE* lists_of(BYTE* from) { return from == g_store + 1 ? g_lists : nullptr; }
static void grow(DWORD** list, size_t more) {         // the list's place for more
    size_t size = list[1] - list[0], room = (size + more) * 3 / 2 + 1;
    auto bigger = new DWORD[room];
    memcpy(bigger, list[0], size * 4);
    list[0] = bigger, list[1] = bigger + size, list[2] = bigger + room;
    g_grown++;
}
static void assign(GameText* text, const char* to, size_t length) {
    if (length > 15) {
        text->elsewhere = static_cast<char*>(malloc(length + 1));
        text->room = length;
    }
    memcpy(length > 15 ? text->elsewhere : text->here, to, length + 1);
    text->length = length;
}
static BYTE* step(BYTE* event, int, void*, const char*) {
    auto next = reinterpret_cast<NextStep*>(event);
    memset(event, 0, 0xb0);
    next->to.room = next->again.room = 15;
    assign(&next->to, g_next, strlen(g_next));
    assign(&next->again, g_next, strlen(g_next));
    return event;
}
static bool draw(BYTE* self, bool*) {                 // its first step, in a room: nobody seems to draw
    if (*reinterpret_cast<int*>(self + 0x90) == 0) *reinterpret_cast<int*>(self + 0xa0) = *reinterpret_cast<int*>(g_match + 0xa4), *reinterpret_cast<int*>(self + 0x90) = 5;
    return false;
}

static void* room_for(DWORD at, size_t size) { return VirtualAlloc(g_stand_in + at, size, MEM_COMMIT, PAGE_EXECUTE_READWRITE); }
static void put_code(DWORD at, void* function) {
    BYTE code[12] = {0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    memcpy(code + 2, &function, 8);
    room_for(at, sizeof code);
    memcpy(g_stand_in + at, code, sizeof code);
}

static void tell(const char* format, ...) {
    va_list args;
    va_start(args, format);
    vprintf(format, args);
    va_end(args);
    printf("\n");
}

// 60 squads of 25: number 0 is the best, each next one a little worse. Squad 60 is a national team with players of the first four.
static void make_tables() {
    g_tables = static_cast<BYTE*>(VirtualAlloc(nullptr, 0x1480000, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
    auto players = reinterpret_cast<GamePlayer*>(g_tables);
    auto squads = reinterpret_cast<Squad*>(g_tables + kSquads);
    *reinterpret_cast<DWORD*>(g_tables + kPlayerCount) = 1500;
    *reinterpret_cast<DWORD*>(g_tables + kSquadCount) = 62;
    for (DWORD s = 0; s < 60; s++) {
        for (DWORD k = 0; k < 25; k++) {
            auto& p = players[s * 25 + k];
            p.number = 1000 + (s * 25 + k) * 3;
            for (int i = 0; i < 23; i++) p.abilities[i / 4] |= (99 - s / 2 - (i % 5) * 3) << i % 4 * 7;
            p.abilities[0] |= (k < 3 ? 0 : 1 + k % 12) << 28;
            squads[s].players[k].number = p.number;
        }
        squads[s].count = 25 << 9 | 77;
    }
    for (DWORD k = 0; k < 24; k++) squads[60].players[k].number = players[k % 4 * 25 + k / 4].number;
    squads[60].count = 24 << 9;
    squads[61].count = 25 << 9;                       // an empty one: its numbers belong to nobody
}

static void show(const std::vector<DWORD>& all) {
    std::vector<int> from(62);
    int goalkeepers = 0;
    for (DWORD n : all) from[(n - 1000) / 75]++, goalkeepers += position(*player(g_tables, n)) == 0;
    printf("%zu players, %d goalkeepers, squads", all.size(), goalkeepers);
    for (int s = 0; s < 62; s++)
        if (from[s]) printf(" %d:%d", s, from[s]);
    printf("\n");
}

int main(int count, char** words) {
    make_tables();
    g_stand_in = static_cast<BYTE*>(VirtualAlloc(nullptr, 0x12000000, MEM_RESERVE, PAGE_NOACCESS));
    put_code(kMatchOf, match_of), put_code(kStoreOf, store_of), put_code(kDataOf, data_of), put_code(kLists, lists_of), put_code(kGrow, grow), put_code(kAssign, assign);
    *reinterpret_cast<BYTE**>(g_store + 0x128) = g_store + 1, *reinterpret_cast<BYTE**>(g_store + 0x120) = g_trades, *reinterpret_cast<BYTE**>(g_data + 0x40) = g_tables;
    *reinterpret_cast<DWORD*>(g_trades + 0x48) = 3;
    share_party();
    g_step = step, g_draw = draw, g_tell = tell;

    static BYTE event[0xb0], self[0x100];
    for (int i = 1; i < count; i++) {
        std::string word = words[i];
        if (word == "on" || word == "off") g_shared->random = word == "on";
        else if (word.rfind("side=", 0) == 0) *reinterpret_cast<int*>(g_match + 0xa4) = atoi(word.c_str() + 5);
        else if (word == "alone") g_no_match = g_match;
        else if (word == "career") *reinterpret_cast<DWORD*>(g_tables + kKind) = 2;
        else if (word == "few") *reinterpret_cast<DWORD*>(g_tables + kSquadCount) = 3;
        else if (word.rfind("pick=", 0) == 0) {
            std::mt19937 chance(atoi(word.c_str() + 5));
            show(to_draw_from(g_tables, chance));
        } else if (word == "draw") {
            memset(self, 0, sizeof self);
            bool done = false;
            my_draw(self, &done);
            printf("stage %d, draws %d\n", *reinterpret_cast<int*>(self + 0x90), self[0x96]);
        } else if (word == "list") {
            auto list = reinterpret_cast<DWORD**>(g_lists + 0xe8);
            show(std::vector<DWORD>(list[0], list[1]));
            printf("trades %lu\n", *reinterpret_cast<DWORD*>(g_trades + 0x48));
        } else {
            g_next = words[i];
            auto next = reinterpret_cast<NextStep*>(my_step(event, 0, nullptr, "proceed"));
            printf("%s | %s\n", next->to.room > 15 ? next->to.elsewhere : next->to.here, next->again.room > 15 ? next->again.elsewhere : next->again.here);
        }
    }
}
