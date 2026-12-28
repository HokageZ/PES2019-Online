# PES 2019 network protocol

Read from `PES2019.exe` 1.02.00 (image base 0x140000000) and then checked with two real
games against this server, from login to the end of a match. It was never compared with
Konami's own servers, so an answer the game accepts is not always the one they gave.
Integers are big-endian.

## Packet

| Offset | Size | Field |
|---|---|---|
| 0 | 2 | kind |
| 2 | 2 | payload length, at most 1040 |
| 4 | 4 | sequence, +1 per packet |
| 8 | 16 | MD5(bytes 0..7 + payload) |
| 24 | | payload |

The whole packet is XORed with `5B 9F 2E 64` repeating.

| | single | first | middle | last |
|---|---|---|---|---|
| plain | 0x10 | 0x20 | 0x21 | 0x22 |
| Blowfish | 0x60 | 0x70 | 0x71 | 0x72 |
| AES (not implemented) | 0x1060 | 0x1070 | 0x1071 | 0x1072 |

Payload, before encryption:

- single: `size u32, original size u32, compressed u8, data`
- first: `total size u32`, then the same as single
- middle, last: `size u32, data`

If `compressed` is non-zero the reassembled data is zlib.

Blowfish is ECB with standard tables and a 56-byte built-in key. A server can replace
the key in `CMD_SET_CURRENTPLAYER` (`key` in base64, `key_size`; 32 selects AES). We
send `key_size` 0, which should keep the built-in key.

AES kinds use another header: kind, length, 16-byte IV, then encrypted sequence,
SHA-256 and padded payload.

## Messages

MessagePack in its original form, without str8 or bin types. Each message is a map with
`msgid` and `rqid`; replies add `result`, where `NOERR` is success.
`rqid` is an integer that the client counts up per connection.
[commands.json](commands.json) lists the fields and types of 410 commands (`?` where the
type is unclear; the request of `CMD_SET_CURRENTPLAYER` is missing).
[values.json](values.json) lists the word tables in the exe, such as room states. The
words are certain; which field uses which table is mostly inferred.

### Watches: how the server notifies the game

- **Plain command:** one request, one reply.
- **`CMD_REQWATCH...`:** one request, then the reply can repeat with the same `rqid`.
- **`CMD_WATCH_...`:** never requested. The game waits for it with `rqid` 0, so the server
  sends it whenever something happens.

A watch stays open after each `NOERR` and ends on any error.

List watches (`CMD_REQWATCHL_...`) carry `list_type`, `list_num`, `list_key_name` and
`list_data`. The game keeps a table keyed by the field named in `list_key_name`, a
positive integer. `ADD` and `UPDATE` replace a row, `DEL` removes it, and any other word
removes it too. The first reply must therefore be `ADD` with every row.

## Lobby and room

Messages the server implements, in the order the simulated client uses them:

1. `CMD_GET_LOBBYLIST`, `CMD_JOIN_LOBBY`, `CMD_REQWATCHL_ROOMLIST`
2. `CMD_CHECK_CHEAT`, then `CMD_CREATEJOIN_ROOM` or `CMD_JOIN_ROOM_NTL`
3. `CMD_REQWATCHL_ROOMPLAYERLIST_NTL`, `CMD_SEND_IPANDPORT_NTL`, `CMD_GET_IPANDPORT_NTL`
4. `CMD_ENTRY_GAME` to take a side, `CMD_SET_GAMEENV` for match settings (owner only)
5. `CMD_SEND_TEXTCHAT`, delivered as `CMD_WATCH_TEXTCHAT`

**Players and spectators.** The exe has the errors `ERR_PLAYERISWATCHER` and
`ERR_PLAYERISNOTGAMER`, and room rows carry `side` and `game_no` per person. The server
reads this as: a person with a side is a player, anyone else in the room is a watcher.
Players get `game_no` 1 and 3 (home) or 2 and 4 (away). `max_players` is taken as the size
of the whole room, up to 8, because no field counts spectators apart.

Addresses (`host_addr`, `reflexive_addr`, `relayed_addr`) are maps of `address_family` and
base64 `sa_data`. Only players in the same room can read them. Team selection, ready flags
and the match itself travel directly between the two games, not through the server.

## Hosts

- Gate: `pes19-x64-gate.cs.konami.net`, TCP. The exe falls back to port 10000 when no
  other value is configured.
- STUN: `pes19-x64-stun.cs.konami.net`
- News: `http://info.service.konami.net/XME996-E1/info/`

## Stock check

    player_hash = MD5(challenge_code + base64decode(player_sum)[:16])
    entry_hash  = MD5(challenge_code + base64decode(entry_sum)[:16])

Both are sent as standard base64 text.

`player_sum` adds up id and attributes of every loaded player in four 32-bit buckets,
XORs constants and prints 32 hex digits. `entry_sum` does the same for a second table,
apparently squads. `CMD_CHECK_CHEAT` sends both sums unsalted; the code that prepares
them belongs to the "pre-join room" steps.

## Way to the lobby

- The game asks for its pages on the gate with plain HTTP (`//EULA_STORE`, `//AUTH_STEAM`,
  `//FLOW`...), then talks to gate, account and menu servers. The gate names the addresses
  and ports of the other two.
- Two UDP sockets test the connection with STUN: old style (RFC 3489, change address and
  port) and new style. If the answer shows the address the game believes it has, it sees
  "no router in between" and later sends straight to the other player's address.
- Most questions on the way can be answered with an empty list. An unanswered one ends in
  an error box with a code, for example `CMD_GET_GAMERELAY_QUALITYCHECKLIST`.
- A lobby list with one row is not shown: the game enters that lobby by itself. A lobby name
  over 32 bytes is shown as nothing.
- `CMD_GET_LOBBYINFO` with `has_info` YES shows a box with `title` and `sentence_info` on the
  way into the lobby. In an Arabic game, brackets in an English text change the word order.

## A match

1. `CMD_ENTRY_GAME` gives a side. `game_no` is -1 until the player presses *Start match*.
2. The owner's game sends `CMD_SET_GAMEMEMBER` (twice). The server then pushes
   `CMD_WATCH_ROOMSTATE {"event": "StateChanged", "state": "SETENV"}` to both.
3. The games connect to each other with UDP, using the addresses from
   `CMD_GET_IPANDPORT_NTL`. Teams, line-ups and the match travel there. The server only
   sees `CMD_CHANGE_GAMEPHASE`, `CMD_SET_GAMEMEMBERENV` and `CMD_SET_GAMETEAM`.
4. At the end each game sends `CMD_CHANGE_GAMEPHASE` END, `CMD_SET_GP_ACHIEVEMENT`,
   `CMD_SEND_STATS_DATA`, `CMD_SEND_GAME_RESULT`, `CMD_REQWATCHL_ROOMLIST` and
   `CMD_LEAVE_GAME`. After the first one the server must push the room state `RESULTWAIT`, and
   after the last one `WAITING`, or nobody can start again. A game cleans up what it knows about
   the players only when it sees `WAITING` right after `RESULTWAIT` (`0xb28e0f0`). Without that the
   second match in a room starts with everybody twice: one controller moves two players, and the
   match breaks off. The games queue these states, so both may come at once.
5. If a player disappears the other game sends `CMD_SEND_ABNORMALEND` (DISCONN_P2P),
   `CMD_REQ_GAMEADDPOINT`, stats, result and `CMD_LEAVE_ROOM`.

Nobody may enter a room while its match runs: `CMD_JOIN_ROOM_NTL` gets `ERR_ROOMSTATNOTMATCH`.

`tunnel.py` carries step 3 between two PCs. Each game believes it is 127.0.0.5; the other
player appears at 127.0.0.1 or 127.0.0.9, so both games agree on who has the lower address.

## Team rooms and the relay

The Team Play Lobby (mode 48) has rooms with `match_type` `MULTI` for up to 22 people, who
all play in the same match. Room, side and start work with the commands above, except:

- `CMD_CREATEJOIN_ROOM` asks for `use_original_player: YES` unless the player changes it.
- `CMD_ENTRY_GAME` only means "ready" and always says `AWAY`. The side comes later, through
  the relay. `gameNum` 2 and 4 for the first two is accepted.
- Also asked: `CMD_GET_GAMERELAY`, `CMD_GET_ENTRY_GAME`, `CMD_GET_ROOM_BESTPLAYER`,
  `CMD_GET_POSITION_RATING`, `CMD_GET_GAMERELAY_QUALITYCHECKLIST`. Empty lists are fine.

`CMD_GET_GAMERELAY` answers `{"gamerelay": {"gamerelay_index": 0, "ip_addr": "...", "port":
..., "grid": 0}, "game_sycom": "0"}`. From then on every game talks only to that server, over
UDP, about every 19 ms. `pes19/relay.py` is one. All numbers are big-endian unless noted.

**1. Encryption.** Packet = `head:u8 | checksum:u16 | content`. In `head`, bit 7 marks a key,
bit 6 says that everything after it is zlib-compressed, the rest is random. The checksum is the
internet checksum (RFC 1071) of the packet with a zero checksum and without bit 6. The whole
packet is then encrypted: `c[i] = p[i] ^ c[i-1] ^ k[i]`, `c[-1] = 0xEA`, `k` = RC4 started anew
for each packet.

- The game first sends a key packet with 4 random bytes, encrypted with a 256 byte key that
  is the same in every copy (`FIRST_KEY`). It repeats it until answered.
- The server answers with a key packet: 256 bytes, a key of its choice XOR the RC4 stream of
  `a977d392db0e55b99d1641c2d4f82739`. Both use that key afterwards.

**2. Packets.** `number:u32 | flags:u8`, then sections. Flag `0x80`: please send a receipt.
Flag `0x40`: a receipt follows, `number:u32 | milliseconds it waited:u8`.

**3. Sections**, one per stream: `stream << 4 | (stream << 4 | flags) | expected:u32`.
`expected` is the first unit the sender has not received yet, so it confirms all before it.

- Flag 2, units that must arrive: `count-1:u8`, then runs of `first unit:u32 | size-1:u16 |
  data`, where the data is units of `length:u8 | bytes`. What is not confirmed within about
  110 ms is sent again.
- Flag 1, sent once: `0x80 and/or 0x40` for two groups, each `count-1:u8`, then
  `size-1:u16 | data`.

**4. Opening.** Stream 0 is the line: the game sends `80`, the server `90`; closing is `40`
and `50`. Stream 1 opens channels: `80 <channel>` is answered with `90 <channel>`, `40` with
`50`. A channel has the same number as its stream.

**5. Channels.**

| Channel | From a game | What the server does |
|---|---|---|
| 5 | - | Sends who is here, one byte each, starting with its own `00`: number (5 bits), `0x40` that is you, `0x80` a player. Needed within 10 s, and again after each change |
| 9 | Input for one frame of the match, see below | Puts `number << 3` in front and sends it to everyone, **also back to the sender**. The match waits until it has everybody's |
| 10, 12, 15 | Pieces for all others | Puts `0x4000 \| number << 4` (2 bytes) in front and passes them on |
| 14 | Pieces for one player, after `0x8000 \| receiver << 9` (2 bytes) | Takes that off, puts the same as above in front |
| 11 | Settings for the server | Nothing; the games do not miss an answer |
| 13 | How many frames it played in the last quarter of a second | Tells it how many inputs the server added for its players, see below |

The games do not open their channels at the same moment. What arrives on 9, 10 and 12 for a game that
has not opened them yet must be kept for it: inputs are only counted, so one that is missing makes
all later ones count for the wrong frame.

10 is the big exchange while the match loads. 12 is `frame:u32 | checksum:u32` (little-endian)
about every second: equal numbers from all games mean they show the same match. Messages on 14
and 15 are zlib(msgpack) in pieces: `total length:u16 | 14 bytes`, then `0x80 | n | n bytes`.
They choose sides, teams and positions among the games; the server need not understand them.

**6. Inputs and distance.** An input has no frame number: each player's first is for the first
frame, and so on. Most are one byte, `fa`: as in the frame before. Others hold what changed.

A game sends its first two inputs and then one for each frame it plays. So only two of its
inputs are ever under way, and a game with 100 ms to the relay and back holds the match at 20
frames a second (measured: 16 to 20; without delay the same PC made 46 to 56). The game does
measure the delay and works out how many it would need, but it does not send more by itself.
Our relay therefore repeats a `fa` of a player who is far away as often as needed. All
games see the same, and from then on that player's inputs arrive this many frames earlier.

That game has to know before they arrive. On channel 13 it takes one byte for each of its players,
`which << 4 | how many` with `0x80` set for the first one (`0x10c49e0`), and adds them up. It compares
its own inputs plus these with those that came back (`0xbbee7d0`). If more come back than it knows
of, it leaves out every command of its player except kicks, see [What a player presses](#what-a-player-presses).
It can't be told that some are left out again, so what was added stays until the match is over, and
a line that is slow only for a moment gets none.

## The Online page

`addon/menu.h` changes it in memory, only in the exe with timestamp `0x5BAD5408`:

- The table of tiles is at RVA `0x2F30560`: 7 rows of `0xB0` bytes. Two bytes hold the
  number 7 and both must change: one for copying the rows, one for the returned count.
- A tile's mode decides where it leads: 47 friendly match lobby, 48 team play lobby, 46 team
  selection. When a card is pressed, the mode is at `+0x24` of the action, so the add-on can
  still change it for Join, which has to open the kind of lobby the friend is in.
- The add-on recognises the pressed card by its title and tells the helper through shared
  memory named `PES19-Online-<process id>`; the helper says there which lobby Join should open.

## Distance in a 1 v 1 match

Read from the code of the game, not measured in a match. Each PC plays a frame when it has the inputs of
both, and the newest inputs wait in a buffer (`MatchCommandP2pFullMeshSessionBufferingControl`, there are
four versions; the settings of the fourth are made in `0xbc1f3a0`).

- **Size.** Delay of the line plus four times its unevenness (`0xbc76160`), from 1 frame up to half a second.
  It is also the time until the player's own button does something. Above 5 frames the two PCs share the rest.
  Each game measures how long it waits for the other. The two numbers together are the way there and back, and
  half of the sum is used (`0xbc20130`). So it already waits for one way only. Measured with two copies on
  one PC and 40 to 55 ms added each way: 89 and 3 ms, 8.6 and 1.0 frames, which makes 4.8 for both.
- **Too small.** When an input is missing, the match stands still. The buffer grows at once if that happens
  within half a second again, and shrinks slowly after 10 seconds without it.
- **Catching up.** With more inputs waiting than planned, the match runs at 1 to 3 times its speed
  (`0xbc20930`). So after a gap it is too fast for a moment.

`steady.py` therefore sends every packet of a match twice, 8 ms apart, and three times, the third after 25 ms,
while some are still missing. A receiver that knows this says `"copies": true` in its `HELLO`. In a simulation
with these rules, 60 ms there and back and 2% of the packets lost, the match stopped 148 times a minute with
one copy and ran at 84% of its speed; with copies it stopped 15 times, for 29 instead of 96 ms, at full speed.

Through iroh's public relay everything is sent once. That way is a TCP connection: nothing gets lost, but it
is slow with many small packets. Measured on one home line, there and back: 175 ms with 60 packets
a second, 355 with 120, 630 with 180.

## What a player presses

Read from the code of the game. An input is not a list of buttons but of commands for the players on the pitch.
There are 112 (names at `0x2f1f800`): `MOVE_DASH`, `CURSOR_CHANGE`, `SHORT_PASS` and so on. For each frame it plays,
an online match looks at the controller once, makes commands of it and sends them (`0x116682c0`, `0x1f51d30`).

- **Left out.** To have fewer frames in reserve again, a game doesn't send some of its own. Each command has a worth
  from 0 to 100 (`0x223cd20`, the fourth of five numbers), which the game's data can change (`0x11683e90`).
  The buffer says how much room there is, from 1 to 0 (`0xbc206d0`, in team rooms `0xbbee7d0`), and
  `0x1162f350` leaves out what is worth less than the missing part. A frame goes missing if that is true for all its
  commands (`0x1168a0c0`). Running is worth 1, dribbling and pressing 20: they come again in the next frame. A
  player change, tackle, slide or feint is worth 90, a request for a pass 70. They are sent once, and at 0 they
  are gone. Kicks are worth 100 and always stay.
- **Not seen.** While a frame of another player is missing, nothing is sent and the controller is not looked at. A press
  that begins and ends in that time never happened. A longer one is taken with the stick as it is afterwards.

`addon/controls.h` changes both, before anything is sent, so the others need not have it. Commands worth 30 or more
are never left out. While the match waits, the add-on looks at the controllers itself, with the game's own function
(`0x8de5890`), and gives what was pressed to the next frames, in that order, with the stick of that moment and for up
to 6 frames. After a wait of more than 0.6 seconds it forgets them: that is a break, not the line.

This was tried with the game's own functions, loaded from its file into a test program, not in a match. How often it
happens in a match is not known yet. `addon.log` counts it for each minute.

## The room screen

`addon/room.h` draws on top of the finished picture, just before it goes to the monitor. The game's own menu stays at
work below: the add-on only reads what it holds.

- **A menu looks at the controller** at `0xa65ff60`, through the jump at `0xe10380`, once for each picture. The two room
  menus are recognised by their function tables: `0x23249d0` (1 v 1) and `0x2392278` (team).
- What a menu holds begins at `*(menu + 0x88)`: `+9` bits 1 and 2 when it is on top, `+0xd8` the chosen item, `+0x110`
  the pressed one, `+0x114` the controller. The items are at `*(menu + 0xa0) + 0x10`, each with the name of its event at
  `+0x38` (`match`, `gameplan`, `leave`...) and at `+0x79` whether it can be used.
- Add-on and helper share the memory `PES19-Party-<process id>`: text from the helper, one line for each thing, and
  orders from the player as two numbers. The layout is in `room.h` and `party.py`.

Between the helpers there are two more messages. An older version ignores or refuses them.

- `PARTY`, from the host's PC to each guest's, when something in the room changed: name, kind, size, players with their
  delay, rules, `random`. Without players: the guest has left the room.
- `INVITE`, on a line of its own, with the caller's name and the secret of the friend's code. Only a friend from the list
  can call. The answer is `NOERR`, `ERR_ROOMSTATNOTMATCH` (in a match) or `ERR_NOTREGISTERED`.
- `able` in `HELLO` says what the guest's add-on can do: 1 room screen, 2 random selection.

## Random selection

The game has it for quick matches of old competitions, and nothing leads there any more. All of it is still in the exe. Read
from its code; **not seen in a match yet.**

- **The way.** A script names the next step for each event (`0x10c98e20` reads it). After the draw comes the team data, as in
  a room. So with random selection on, the add-on changes two names: `Online/Lobby/LobbyProcessTeamDataSync`, the step
  after both have chosen a team, becomes `Online/RandomSelection/OnRsProcLottery`. And `Online/Quick/QuickProcessTeamDataSync`,
  the step after the draw, becomes the first of these two again.
- **Who draws.** The draw (`0xc4a6c60`, its stage at `+0x90`) asks the list of quick match players, which is empty in a room.
  Then both would wait. The add-on says that side 0 draws.
- **From whom.** The numbers of the players came from the server with `CMD_GET_RANDOMSELECTION_LOTTERY_LIST` and are kept in a
  list (`0xb790830` fills it). The add-on fills it instead. The draw needs 48 players or more, with 4 goalkeepers.
- **The result** goes straight from one game to the other (`CMD_RESULT_RANDOMSELECTION_LOTTERY`), like the choice of the team.
  The server does not see it. With a trade number of 0 the game leaves the trades out.
- **The tables.** Players at the start of the data, `0xf4` bytes each, sorted by number (`+0x2c`): 23 abilities of 7 bits from
  `+4`, the position in the highest 4 bits of `+4`. Squads at `+0x7724f4`, `0x5ec` bytes each: up to 40 players at `+0x110`,
  how many in bits 9 to 15 of `+0x3f4`. The add-on takes four of the 48 squads whose best 16 players are the strongest.

## Speed of a match

Game Speed is a number from 0 to 4, shown as -2 to +2. It is not in any message. The game turns it into
steps of the match a second, `54 + 3 * (number - 2)`: 48, 51, 54, 57 or 60 (`0x8f28390`). The main loop
reads that from `+0x34` of the object at `0x308bf28` (`0xd0ae1b0` writes it).

At the start of a match the code at RVA `0x1de0b70` takes the player's own setting, but 2 in every online
mode. That alone does not decide it: an online match (`match::Online`, functions table at `0x278fbd8`) sets
the speed again after every step. Function 60 (`0x1153d4b0`) sets 54. Function 59 (`0x1153e030`) sets
one to three times 54 while this PC catches up, see below. `0x10d140b2` sets 54 after a scene. The add-on puts 60 in all of them.

The number 54 itself (`0x2f7e730`) must stay: more than a thousand places in the match count with it.

Each game works the match out by itself, so all of them need the same speed: the helpers tell each other a
number, `rules`, that goes up when matches run differently than before, and a PC with another number is not
let in. For each minute of an online match the add-on writes to `addon.log` how long it was set to 60. That is
not how fast it really ran. In a 1 v 1 match `helper.log` shows that: a game sends one packet for each
frame, so 3600 packets in 60 s mean full speed.

## Without the online part

While `pes19-online\data\offline` exists, the add-on leaves the Online page and the speed alone and answers
the game's questions for its servers with "no such host". The game shows one message (`FDDN580`) and goes
on to its menu, as it does without the mod. The helper is started with `offline` as its last word: no
server and no line to friends, but it still brings back edited players and installs updates.

## Still open

- `CMD_SEND_TAMPER_DATA` is not answered on purpose.
- what a person without a side sees of a team match. When the match starts, each game puts everyone
  who is still in the middle (side 2) on the smaller side, at RVA `0xb44a940`. The add-on skips
  that; the step after it passes over people with side 2.
- whether `use_original_player` really means "allow edited players"; only `NO` is accepted
- AES packets
