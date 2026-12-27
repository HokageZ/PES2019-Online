# PES 2019 Online

Play PES 2019 (PC) against your friends again. Konami's servers are closed; this mod
puts a small one inside your own game. The game's **Online** page becomes two cards:

- **Host** (إنشاء غرفة مباراة): copies your friend code, then you create a match room.
- **Join** (انضمام): opens the room of the friend whose code you copied.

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
2. Choose **Host**. Your friend code is now copied: paste it to your friend in any chat.
3. Create a match room and wait.

**The friend**

1. Copy the code from the chat.
2. On the **Online** page choose **Join**, then choose the room.

If something is missing (no code copied, your friend is not there yet), the game tells you
in a box.

When both are in the room, both choose *Start match*. After the match you are back in the
room and can play again.

The code belongs to your PC and stays the same, so your friend needs it only once: from
then on **Join** lists you by name. Anyone who has your code can enter your rooms while you are
hosting, so give it only to friends.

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
| Two PCs on two different networks | **Not tested yet.** The line itself works directly and over the relay; the relay is slower (about 0.2 s there and back in our test), so expect more lag when it is needed |
| Edited players put away for the match and brought back, also when the game is killed | Works in the real game, tested with one edited player |
| Install, update, uninstall | Works; after uninstalling, the game folder was identical to before |
| 3 or 4 players in one match, watching a match | Not built |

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
