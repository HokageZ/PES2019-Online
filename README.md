# PES 2019 Online

Play PES 2019 (PC) against your friends again. Konami's servers are closed; this mod
puts a small one inside your own game. The game's **Online** page becomes three cards:

- **Create Match Room** (إنشاء غرفة مباراة): host a match, 1 against 1.
- **Team Play Lobby**: host a match in which several friends play, together or against each other.
- **Join** (انضمام): your friends list. It shows who is online and who is hosting, and leads
  to their room.

No extra app, no IP addresses, no VPN, no router settings. Friends can be on different
networks, and a friend code never changes, even when your IP address does.

## Install

1. Download `PES19-Online-Setup.exe` from [Releases](../../releases/latest).
2. Run it, type your name, check that it found your `PES2019.exe`, press **Install**.
3. Everyone who wants to play does the same.

Windows may warn that the program is from an unknown publisher, because it is not signed.
Your antivirus may ask as well.

You need game version **1.02.00 with Data Pack 2.00**. With another version nothing in
the game changes and the mod stays off. All players need the same version.

## Play

**The one who hosts**

1. Start the game as always and open the **Online** page.
2. Choose **Create Match Room** (1 v 1) or **Team Play Lobby**. Your friend code is now
   copied: paste it to a new friend in any chat. Friends you already have need no code.
3. Create a match room and wait.

**The friend**

1. The first time only: copy the code from the chat.
2. On the **Online** page choose **Join**, then your friend, then the room.

If something is missing (no code copied, your friend is not there yet), the game tells you
in a box.

When everyone is in the room, all choose *Start match*. After the match you are back in the
room and can play again.

**In a team match** everyone then picks a side. The game names one leader for each side, who
chooses the team and the tactics. The host's PC passes everybody's moves on, so the one with the best connection should host. If
a friend is far away, only *their* buttons react a little later; the match keeps its speed.

**To watch**, join a team room and stay in the middle when the others pick their sides. This is
new and nobody has tried it yet: please tell us what you see.

### Friends

A code is needed once. From then on you are in each other's list, and **Join** shows each
friend as *hosting*, *online*, *playing* or *offline*. You find the same list in
the setup program, where you can also copy your code and add or remove friends.

Your code belongs to your PC and never changes. Anyone who has it can enter your rooms while
you are hosting, so give it only to friends. The list is kept in
`%APPDATA%\PES19 Online\friends.json`. That file is also your identity: don't share it.

## Edited players

Every match is played with the normal players. If you edited yours, choosing Host or Join
first shows **Restart with normal players**: the game closes, opens again without your
edits, and you choose Host or Join once more. Your edits wait in a safe place while you play
and come back when you close the game.

- Your edit file is only renamed, never rewritten, and a checked copy is made first. The
  five newest copies stay in `Documents\KONAMI\PRO EVOLUTION SOCCER 2019\<number>\Edited
  players (PES19 Online)\Safety copies`, also after you uninstall.
- If the game crashes, a small guard program puts the file back. After a power cut,
  Windows runs that guard the next time you sign in.
- If you save new edits while online, both versions are kept.
- By hand: close the game and move `EDIT00000000` from that folder back into `save`.

The mod compares both players' databases before a match. If only one of you has patched
game files (an option file, a gameplay patch), that person can enter the room but not
play. It can't tell when both of you have the same patch.

## Uninstall

Close the game, run the setup program again and press **Uninstall**. The mod only ever
adds `winhttp.dll` and the folder `pes19-online` next to `PES2019.exe`; uninstalling
removes both. No file of the game is changed at any time.

## What works, and what is not proven

| | |
|---|---|
| Host, friend code, Join, room, a full 1 v 1 match, back to the room | Works in the real game, tested with **two copies on one PC** |
| Friends list, who is online | Works in the real game, tested the same way |
| Two PCs on two different networks | **Not tested yet.** The line itself works directly and over the relay; the relay is slower (about 0.2 s there and back in our test), so expect more lag when it is needed |
| Edited players put away for the match and brought back, also when the game is killed | Works in the real game, tested with one edited player |
| Install, update, uninstall | Works; after uninstalling, the game folder was identical to before |
| Team matches | Two copies on one PC played one up to the 80th minute, always showing the same picture. **More than two players only in a simulation** (4 and 10 players, up to 290 ms there and back, 3% of the packets lost: full speed) |
| Two friends who live far apart in a team match | Full speed in the simulation, **not tried in the real game with the final version** |
| Rematch in a team room, a player leaving in the middle | **Not tried yet** |
| Watching a match | New and **not tried yet** |

If something fails, look in `pes19-online\data\helper.log`, or open an issue. That file
holds player names, so read it before you post it.

## How it works

Windows loads `winhttp.dll` together with the game. It changes the Online page in memory,
points the names of Konami's closed servers to your own PC and starts a helper program
that answers in their place. The helpers of two friends find each other by friend code
and carry the match between them, encrypted, with [iroh](https://www.iroh.computer):
directly where the routers allow it, otherwise through iroh's public relay servers.

The mod does not get anybody past a login or copy-protection check, and this repository
contains no files of the game. What is known about the protocol is in
[docs/PROTOCOL.md](docs/PROTOCOL.md).

**Build it yourself** (Python 3.12, Visual Studio C++ build tools):

```powershell
python -m pip install -r requirements.txt
```
```powershell
python addon/build.py
```
```powershell
python build.py
```

**Run the tests:**

```powershell
python -m unittest discover -s tests -t .
```

This is a fan project. It has nothing to do with Konami. See
[THIRD-PARTY.md](THIRD-PARTY.md) for the software inside the setup program.
