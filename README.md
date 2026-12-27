<div align="center">

![PES 2019 Online: play against your friends again](docs/images/banner.png)

[![Release](https://img.shields.io/github/v/release/HokageZ/pes2019-online?style=for-the-badge&color=0d76ec&labelColor=2b1a68)](https://github.com/HokageZ/pes2019-online/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/HokageZ/pes2019-online/total?style=for-the-badge&color=3fc6f0&labelColor=2b1a68)](https://github.com/HokageZ/pes2019-online/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/HokageZ/pes2019-online/build.yml?branch=main&style=for-the-badge&label=build&labelColor=2b1a68)](https://github.com/HokageZ/pes2019-online/actions/workflows/build.yml)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0d76ec?style=for-the-badge&labelColor=2b1a68)
![Game version](https://img.shields.io/badge/PES%202019-1.02.00%20%2B%20DP%202.00-e0263c?style=for-the-badge&labelColor=2b1a68)
![Python and C++](https://img.shields.io/badge/Python%20%2B%20C%2B%2B-153a66?style=for-the-badge)

**Konami's servers are closed. This mod puts a small one inside your own game.**

### [⬇️ Download the setup program](https://github.com/HokageZ/pes2019-online/releases/latest/download/PES19-Online-Setup.exe)

[Install](#-install) · [Play](#-play) · [Friends](#-friends) · [Edited players](#-edited-players) · [What works](#-what-works) · [How it works](#-how-it-works)

</div>

## ✨ What you get

The game's own **Online** page becomes three cards. Nothing else to open, nothing to set up.

![The three cards of the Online page: Create Match Room, Team Play Lobby, Join](docs/images/cards.png)

<sub>A drawing of the page. In the game the cards have the game's own pictures and your language.</sub>

| | |
|---|---|
| 🎮 **Inside the game** | No extra app, no VPN, no router settings, no IP addresses |
| 🔑 **One code per friend** | It keeps working when your IP address changes. Different homes, different networks: fine |
| 👥 **Friends list** | Behind **Host** and **Join** you see who is online, hosting or playing |
| ⚽ **1 v 1 and team matches** | Team rooms let several friends play in the same match |
| ⏩ **Fast matches** | Every online match runs at Game Speed +2, the fastest the game has, for everyone |
| 📶 **Steady line** | Every packet of a match is sent twice, so a lost one does not stop the match. The setup program shows how good your line was |
| 🔒 **Fair players** | Every match uses the normal players. Your own edits are put away safely and come back |
| 🔄 **Updates itself** | A new version is installed by itself after you close the game |
| ✈️ **Offline mode** | One switch in the setup program: the game starts without connecting, for when you play alone |
| ↩️ **Clean uninstall** | No file of the game is ever changed |

## 📥 Install

1. **[Download `PES19-Online-Setup.exe`](https://github.com/HokageZ/pes2019-online/releases/latest/download/PES19-Online-Setup.exe)**
2. Run it, type your name, check that it found your `PES2019.exe`, press **Install**.
3. Everyone who wants to play does the same.

<div align="center">

![The setup program after installing: start the game, copy my friend code, add a friend, offline mode](docs/images/setup-home.png)

</div>

> [!IMPORTANT]
> You need game version **1.02.00 with Data Pack 2.00**, and all players need the same version and
> the same version of this mod. With another game version the Online page stays as it was.

> [!NOTE]
> Windows may warn about an unknown publisher, because the program is not signed. Your
> antivirus may ask as well.

**Updating:** the mod does it by itself. While you play it looks for a new version here on GitHub and
loads it, but never during a match. When you close the game it is installed, which takes a few
seconds. Your friends and your code stay. Versions before 0.4.0 can't do this: run the new setup
program once.

<details>
<summary><b>🔄 More about updates</b></summary>
<br>

- To look for one yourself: setup program, **Options**, **Check for updates**. After an update, open the
  setup program with `pes19-online\PES19-Online.exe` in your game folder.
- You can switch them off: setup program, **Options**, **Automatic updates**. The setup program still
  tells you about a new version when you open it.
- The mod only asks GitHub for the newest version, once an hour while the game is open. It sends
  nothing about you or your friends.
- A file is installed only if it is exactly the one that the release describes (size and SHA-256).
- If your game is in a folder that Windows protects, like *Program Files*, updates are not installed by
  themselves. Open the setup program from time to time.
- You and your friends need versions that play together. If one of you has an older one that doesn't,
  the game says so.

</details>

## 🎮 Play

| | You host | Your friend joins |
|---|---|---|
| **1** | Start the game and open **Online** | The first time only: copy the code from the chat |
| **2** | Choose **Create Match Room** (1 v 1) or **Team Play Lobby**. You see your friends: choose **HOST A MATCH** or one of them | Start the game, open **Online**, choose **Join** |
| **3** | New friend? Choose **+ NEW FRIEND: COPY MY CODE** and paste the code to them in any chat | Choose the friend, then the room |
| **4** | Create a match room and wait | |

When everyone is in the room, all choose *Start match*. After the match you are back in the
room and can play again. If something is missing, for example because your friend is not there
yet, the game tells you in a box.

<details>
<summary><b>👥 Team matches: who plays where, and who should host</b></summary>
<br>

Everyone picks a side. The game names one leader for each side, who chooses the team and the
tactics.

The host's PC passes everybody's moves on, so the one with the best connection should host. If a
friend is far away, only *their* buttons react a little later; the match keeps its speed.

</details>

<details>
<summary><b>👀 Watching a match (new, please tell us what you see)</b></summary>
<br>

Join a team room and stay in the middle when the others pick their sides. Nobody has tried this
in a real match yet.

</details>

## 👥 Friends

A code is needed once. From then on you are in each other's list: behind **Host** and **Join** in
the game, and in the setup program, where you can also add and remove friends.

<div align="center">

![The friends list in the setup program: hosting, online, playing, offline](docs/images/setup-friends.png)

</div>

> [!WARNING]
> Anyone who has your code can enter your rooms while you are hosting, so give it only to friends.
> If it got into the wrong hands, make a new one under **Options** and remove strangers from your list.

The list is kept in `%APPDATA%\PES19 Online\friends.json`. That file is also your identity:
don't share it.

## 🔒 Edited players

Every match is played with the normal players. If you edited yours, choosing a card first shows
**Restart with normal players**: the game closes, opens again without your edits, and you
choose the card once more. Your edits wait in a safe place while you play and come back when you
close the game.

<details>
<summary><b>What happens to your edits, also after a crash</b></summary>
<br>

- Your edit file is only renamed, never rewritten, and a checked copy is made first. The five
  newest copies stay in `Documents\KONAMI\PRO EVOLUTION SOCCER 2019\<number>\Edited players
  (PES19 Online)\Safety copies`, also after you uninstall.
- If the game crashes, a small guard program puts the file back. After a power cut, Windows
  runs that guard the next time you sign in.
- If you save new edits while online, both versions are kept.
- By hand: close the game and move `EDIT00000000` from that folder back into `save`.

The mod compares both players' databases before a match. If only one of you has patched game
files (an option file, a gameplay patch), that person can enter the room but not play. It can't
tell when both of you have the same patch.

</details>

## 🧹 Uninstall

Close the game, run the setup program, open **Options** and choose **Uninstall**. The mod only
ever adds `winhttp.dll` and the folder `pes19-online` next to `PES2019.exe`, and uninstalling
removes both.

## 🧪 What works

This is a young project. Here is what has really been tried:

| | | |
|:-:|---|---|
| ✅ | Host, friend code, Join, a full 1 v 1 match, back to the room | In the real game, two copies on one PC |
| ✅ | A full 1 v 1 match with a friend on another network | With 0.4.1, from kick-off to the final whistle |
| 🟡 | Friends behind Host | Used to host that match; not every row tried |
| ✅ | Friends list, who is online | In the real game, two copies on one PC |
| ✅ | Edits put away and brought back, also when the game is killed | In the real game, with one edited player |
| ✅ | Install, update, uninstall | Afterwards the game folder was identical to before |
| 🟡 | Team match | In the real game, two copies on one PC, up to the 80th minute and always the same picture. More players only in a simulation |
| 🟡 | Team match with friends far away | Full speed in a simulation with up to 290 ms there and back and 3% of the packets lost. Not in the real game yet |
| 🟡 | Updates by itself | The public 0.4.1 updated itself to 0.5.0 from GitHub, in a folder that only looks like the game's |
| 🟡 | Online matches at Game Speed +2 | 0.3.0 to 0.4.1 changed only the start of a match, so it still ran at 0. Fixed in 0.5.0 and checked with the game's own speed code, outside of a match |
| 🟡 | Lost packets repaired (new in 0.6.0) | With two copies of the helper on one PC and 3% thrown away on purpose. How much it helps a match is only simulated |
| ⬜ | Offline mode (new in 0.5.0) | Automatic tests only, not in the real game yet |
| ⬜ | Rematch in a team room, a player leaving in the middle | Not tried yet |
| ⬜ | Watching a match | Not tried yet |

**Something failed, or something worked?** Please [open an issue](https://github.com/HokageZ/pes2019-online/issues).
The file `pes19-online\data\helper.log` helps to find the cause. It holds player names, so read
it before you post it.

## 🔌 How it works

```mermaid
flowchart LR
    subgraph You
        A[PES 2019] <--> B[Helper]
    end
    subgraph Friend
        C[Helper] <--> D[PES 2019]
    end
    B <== "encrypted, straight or over a relay" ==> C
```

Windows loads `winhttp.dll` together with the game. It changes the Online page in memory,
points the names of Konami's closed servers to your own PC and starts a helper program that
answers in their place. The helpers of two friends find each other by friend code and carry the
match between them with [iroh](https://www.iroh.computer): directly where the routers
allow it, otherwise through iroh's public relay servers.

The mod does not get anybody past a login or copy-protection check, and this repository contains
no files of the game. What is known about the protocol is in [docs/PROTOCOL.md](docs/PROTOCOL.md).

<details>
<summary><b>🔧 Build it yourself</b></summary>
<br>

GitHub does it for every change, and the released setup program comes straight from there: see
[build.yml](.github/workflows/build.yml). On your own PC you need Python 3.12 and the Visual Studio
C++ build tools.

```powershell
python -m pip install -r requirements.txt
```
```powershell
python addon/build.py
```
```powershell
python build.py
```

Run the tests:

```powershell
python -m unittest discover -s tests -t .
```

</details>

---

<div align="center">
<sub>A fan project. It has nothing to do with Konami. Software inside the setup program: <a href="THIRD-PARTY.md">THIRD-PARTY.md</a></sub>
</div>
