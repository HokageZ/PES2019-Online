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
   `CMD_LEAVE_GAME`. After the last one the server must push the room back to `WAITING`,
   or nobody can start again.
5. If a player disappears the other game sends `CMD_SEND_ABNORMALEND` (DISCONN_P2P),
   `CMD_REQ_GAMEADDPOINT`, stats, result and `CMD_LEAVE_ROOM`.

`tunnel.py` carries step 3 between two PCs. Each game believes it is 127.0.0.5; the other
player appears at 127.0.0.1 or 127.0.0.9, so both games agree on who has the lower address.

## The Online page

`addon/menu.h` changes it in memory, only in the exe with timestamp `0x5BAD5408`:

- The table of tiles is at RVA `0x2F30560`: 7 rows of `0xB0` bytes. Two bytes hold the
  number 7 and both must change: one for copying the rows, one for the returned count.
- Both cards keep mode 47 (friendly match lobby). 46 leads to team selection, 48 to the
  team play lobby.
- The add-on recognises the pressed card by its title and tells the helper through shared
  memory named `PES19-Online-<process id>`.

## Still open

- `CMD_SEND_TAMPER_DATA` is not answered on purpose.
- how the game numbers players 3 and 4, and whether 2 v 2 needs the team play lobby
- how, or whether, the game shows a running match to people in the room without a side
- whether `use_original_player` really means "allow edited players"; only `NO` is accepted
- AES packets
