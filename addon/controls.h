// What a player presses in an online match arrives once, and in the order it was pressed.
//
// For each step it plays, the game reads the controller, turns that into commands such as "run", "pass" or
// "other player", and sends them. Two things get lost on the way when the line is uneven:
//  - The game keeps some steps in reserve. To have fewer again it leaves one of the player's own steps out.
//    Running is in the next step again, but "other player", a tackle or a feint is sent only once.
//  - While it waits for the friend's steps it does not look at the controller at all. A short press is never
//    seen, and a longer one goes where the stick points afterwards.
// Both happen before anything is sent, so the other players need not have this.
#pragma once

struct PadState {                  // how the game notes one look at a controller
    DWORD buttons;
    float sticks[4];               // direction and strength, left and right
};
static_assert(sizeof(PadState) == 0x14, "one entry of the game's list");

// What one controller did while the match waited. Times are in milliseconds.
class Missed {
    enum { kMost = 16, kCrowded = 3, kLongestHold = 6 };
    static constexpr double kStep = 1000.0 / 60, kTooLong = 600;      // a longer wait is a break, not the line
    struct Part { PadState state; double since; int steps; } parts[kMost];
    int count = 0;
    DWORD last = 0;                // the buttons in the step before
    double waiting = -1;           // since when

    bool add(const PadState& now, double time) {
        if (count == kMost) return false;
        if (count) {
            Part& before = parts[count - 1];
            int held = static_cast<int>((time - before.since) / kStep + 0.5);
            before.steps = before.state.buttons ? max(1, min(held, static_cast<int>(kLongestHold))) : 1;
        }
        parts[count++] = {now, time, 1};
        return true;
    }

public:
    // The match waits, and the controller looks like this. True if that is a new press.
    bool see(const PadState& now, double time) {
        if (waiting < 0) waiting = time;
        if (time - waiting > kTooLong) { count = 0; return false; }
        if (now.buttons == (count ? parts[count - 1].state.buttons : last)) {
            if (count) parts[count - 1].state = now;
            return false;
        }
        return add(now, time) && now.buttons;
    }

    // The match goes on by one step, and the controller looks like `now`: it becomes what the step should use.
    void next(PadState& now, double time) {
        if (waiting >= 0 && time - waiting > kTooLong) count = 0;
        waiting = -1;
        if (count) {
            Part& newest = parts[count - 1];
            if (now.buttons == newest.state.buttons) newest.state = now, newest.steps = 1;
            else add(now, time);
            Part& first = parts[0];
            now = first.state;
            if (count > kCrowded || --first.steps <= 0) memmove(parts, parts + 1, --count * sizeof *parts);
        }
        last = now.buttons;
    }
};

// --- the places in the game --------------------------------------------------------

enum : DWORD { kDropDoor = 0x1f44020, kReadDoor = 0x8d95c0, kIdleCall = 0x1166846b, kLookDoor = 0xa7aff0 };
struct Door { DWORD at; BYTE bytes[5]; };
static const Door kDoors[] = {
    {kDropDoor, {0xe9, 0x2b, 0xb3, 0x6e, 0x0f}},   // "may this command be left out?"
    {kReadDoor, {0xe9, 0x9b, 0xda, 0x7e, 0x05}},   // "read all controllers for this step"
    {kIdleCall, {0xe8, 0xe0, 0x9b, 0x8e, 0xf0}},   // what it does when it had to wait
    {kLookDoor, {0xe9, 0x9b, 0xa8, 0x36, 0x08}},   // "read one controller", only used, not changed
};

enum : DWORD {
    kWorth = 0x223cd20,            // a table of five numbers for each of 112 commands, the fourth says what it is worth
    kCommands = 0x70, kWorthOnce = 30,         // below 30: running, dribbling, pressing, all of them sent in every step
    kPlayer = 0x168,               // in the match's receiver: the part that makes commands
    kPadsRef = 0x8be8,             // in that part: where the controllers' lists are
    kPads = 8, kPadList = 0x7d4, kPadNewest = 0x7d0, kPadUsed = 0xbbe0, kPadButtons = 0xbbe8, kPadButtonsEach = 0x12,
};

struct Controls { volatile LONG saved, caught, waits, longest; };      // for the log, see note_speed
static Controls g_controls;

static bool (*g_drop)(void*, BYTE*, const DWORD*, DWORD);
static void (*g_read)(BYTE*);
static void* (*g_idle)(BYTE*, void*);
static void (*g_look)(BYTE*, DWORD, const BYTE*, void*);
static Missed g_missed[kPads];
static double g_waits_since = -1;

static double now_ms() {
    static LARGE_INTEGER every;
    LARGE_INTEGER t;
    if (!every.QuadPart) QueryPerformanceFrequency(&every);
    QueryPerformanceCounter(&t);
    return 1000.0 * t.QuadPart / every.QuadPart;
}

static int worth(DWORD command) {
    return command < kCommands ? reinterpret_cast<const int*>(game() + kWorth)[command * 5 + 3] : 0;
}

static bool my_drop(void* match, BYTE* told, const DWORD* command, DWORD player) {
    bool drop = g_drop(match, told, command, player);
    if (!drop || worth(*command) < kWorthOnce) return drop;
    if (told) *told = 0;
    g_controls.saved++;
    return false;
}

static BYTE* pads_of(BYTE* player) {
    BYTE *ref = player + kPadsRef, *holder = ref[8] ? *reinterpret_cast<BYTE**>(ref + 0x10) : nullptr;
    BYTE* data = holder ? *reinterpret_cast<BYTE**>(holder + 0x10) : nullptr;
    return data ? data + 4 : nullptr;
}

static void* my_idle(BYTE* receiver, void* match) {
    BYTE *player = *reinterpret_cast<BYTE**>(receiver + kPlayer), *pads = player ? pads_of(player) : nullptr;
    double time = now_ms();
    if (g_waits_since < 0) g_waits_since = time;
    for (DWORD i = 0; pads && i < kPads; i++) {
        if (!pads[kPadUsed + i]) continue;
        alignas(8) static BYTE list[kPadList + 4];
        *reinterpret_cast<int*>(list + kPadNewest) = -1;            // the game writes its note to the start
        g_look(list, i, pads + kPadButtons + i * kPadButtonsEach, nullptr);
        if (g_missed[i].see(*reinterpret_cast<PadState*>(list), time)) g_controls.caught++;
    }
    return g_idle(receiver, match);
}

static void my_read(BYTE* player) {
    g_read(player);
    double time = now_ms();
    if (g_waits_since >= 0) {
        LONG waited = static_cast<LONG>(time - g_waits_since);
        if (waited < 600) g_controls.waits++, g_controls.longest = max(g_controls.longest, waited);
        g_waits_since = -1;
    }
    BYTE* pads = pads_of(player);
    for (DWORD i = 0; pads && i < kPads; i++) {
        BYTE* list = pads + i * kPadList;
        int newest = *reinterpret_cast<int*>(list + kPadNewest);
        if (pads[kPadUsed + i] && newest >= 0 && newest < 100) g_missed[i].next(reinterpret_cast<PadState*>(list)[newest], time);
    }
}

// Both kinds of door hold the distance to where they lead, from their own end.
static BYTE* leads_to(DWORD door) {
    int distance;
    memcpy(&distance, game() + door + 1, sizeof distance);
    return game() + door + 5 + distance;
}

static bool change_controls(BYTE* (*jump_to)(BYTE*, void*)) {
    for (auto& door : kDoors)
        if (memcmp(game() + door.at, door.bytes, sizeof door.bytes)) return false;
    if (worth(0x34) != 1 || worth(0x4d) != 90 || worth(0x53) != 100) return false;      // run, other player, shoot
    BYTE *drop = jump_to(game(), my_drop), *read = jump_to(game(), my_read), *idle = jump_to(game(), my_idle);
    if (!drop || !read || !idle) return false;
    g_drop = reinterpret_cast<decltype(g_drop)>(leads_to(kDropDoor));
    g_read = reinterpret_cast<decltype(g_read)>(leads_to(kReadDoor));
    g_idle = reinterpret_cast<decltype(g_idle)>(leads_to(kIdleCall));
    g_look = reinterpret_cast<decltype(g_look)>(leads_to(kLookDoor));
    auto lead = [](DWORD door, BYTE* to) { put(game() + door + 1, static_cast<int>(to - (game() + door + 5))); };
    lead(kDropDoor, drop);
    lead(kReadDoor, read);
    lead(kIdleCall, idle);
    return true;
}
