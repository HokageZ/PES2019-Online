<div align="center">

<img src="docs/images/banner.png" alt="PES 2019 Online: play against your friends again">

<br><br>

**Konami's servers are closed. This mod puts a small one inside your own game,**<br>
**so you and your friends can play PES 2019 online again.**

<br>

<a href="https://github.com/HokageZ/PES2019-Online/releases/latest/download/PES19-Online-Setup.exe"><img src="docs/images/download.png" width="420" alt="Download the setup program for Windows 10 and 11"></a>

<br>

[![Release](https://img.shields.io/github/v/release/HokageZ/PES2019-Online?style=flat-square&label=version&color=0d76ec&labelColor=2b1a68)](https://github.com/HokageZ/PES2019-Online/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/HokageZ/PES2019-Online/total?style=flat-square&color=0d76ec&labelColor=2b1a68)](https://github.com/HokageZ/PES2019-Online/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/HokageZ/PES2019-Online/build.yml?branch=main&style=flat-square&label=build&labelColor=2b1a68)](https://github.com/HokageZ/PES2019-Online/actions/workflows/build.yml)
![Game version](https://img.shields.io/badge/PES%202019-1.02.00%20with%20Data%20Pack%202.00-0d76ec?style=flat-square&labelColor=2b1a68)

[Install](#install) &nbsp;·&nbsp; [Play](#play) &nbsp;·&nbsp; [Friends](#friends) &nbsp;·&nbsp; [Connection](#connection) &nbsp;·&nbsp; [Edited players](#edited-players) &nbsp;·&nbsp; [What works](#what-works) &nbsp;·&nbsp; [How it works](#how-it-works)

</div>

<br>

## What you get

The game's own **Online** page becomes three cards.

<div align="center">

<img src="docs/images/cards.png" alt="The three cards of the Online page: Create Match Room, Team Play Lobby, Join">

<sub>A drawing of the page. In the game the cards have the game's own pictures and your language.</sub>

</div>

<br>

<table>
<tr valign="top">
<td width="33%">
<img src="docs/images/icons/game.svg" width="44" height="44" alt=""><br><br>
<b>Inside the game</b><br>
Host and Join sit on the game's own Online page. No VPN, no IP addresses, no extra program to open.
</td>
<td width="33%">
<img src="docs/images/icons/code.svg" width="44" height="44" alt=""><br><br>
<b>One code per friend</b><br>
You send it once. It keeps working when your IP address changes, at any home and on any network.
</td>
<td width="33%">
<img src="docs/images/icons/friends.svg" width="44" height="44" alt=""><br><br>
<b>Friends list</b><br>
See who is online, hosting or playing, and go straight into their room.
</td>
</tr>
<tr valign="top">
<td width="33%">
<img src="docs/images/icons/ball.svg" width="44" height="44" alt=""><br><br>
<b>1 v 1 and team matches</b><br>
Play one against one, or open a team room for several friends in the same match.
</td>
<td width="33%">
<img src="docs/images/icons/speed.svg" width="44" height="44" alt=""><br><br>
<b>Full speed</b><br>
Online matches run at Game Speed +2, the fastest the game has, for everyone.
</td>
<td width="33%">
<img src="docs/images/icons/line.svg" width="44" height="44" alt=""><br><br>
<b>Steady line</b><br>
Lost packets are repaired, so the match does not stop for them. The setup program shows how good your line was.
</td>
</tr>
<tr valign="top">
<td width="33%">
<img src="docs/images/icons/fair.svg" width="44" height="44" alt=""><br><br>
<b>Fair players</b><br>
Everyone plays with the normal players. Your own edits are put away safely and come back.
</td>
<td width="33%">
<img src="docs/images/icons/update.svg" width="44" height="44" alt=""><br><br>
<b>Updates itself</b><br>
A new version is installed after you close the game, never during a match.
</td>
<td width="33%">
<img src="docs/images/icons/offline.svg" width="44" height="44" alt=""><br><br>
<b>Offline mode</b><br>
One switch, and the game starts without connecting. For when you play alone.
</td>
</tr>
</table>

### The room

A match room has its own screen: who is there and who is ready, everyone's delay, the rules of the match,
and your friends, who you can invite from there.

<div align="center">

<img src="docs/images/room.png" width="760" alt="The room screen: buttons on the left, players and match rules in the middle, random selection and friends on the right">

<sub>Drawn by the mod's own code in a test program, with made-up names.</sub>

</div>

## Install

1. **[Download `PES19-Online-Setup.exe`](https://github.com/HokageZ/PES2019-Online/releases/latest/download/PES19-Online-Setup.exe)**
2. Run it, type your name, check that it found your `PES2019.exe`, and press **Install**.
3. Everyone who wants to play does the same.

<div align="center">

<img src="docs/images/setup-home.png" width="760" alt="The setup program after installing: start the game, copy my friend code, add a friend, offline mode, last connection">

</div>

<br>

> [!IMPORTANT]
> **The game:** version **1.02.00 with Data Pack 2.00**, the same for all players. With another
> version the Online page stays as it was.
>
> **The mod:** **0.5.0 or newer** for everyone; older ones can't play with these. Lost packets are
> repaired only if both of you have **0.6.0 or newer**. The room screen, invitations and random selection
> need **0.7.0** on both PCs.

Windows may warn about an unknown publisher, because the program is not signed. Your antivirus may
ask as well.

<details>
<summary><b>Updates</b></summary>
<br>

The mod updates itself. While you play it looks for a new version here on GitHub and loads it, but
never during a match. When you close the game it is installed, which takes a few seconds. Your
friends and your code stay.

**You have 0.3.0 or older?** Those can't update themselves. Close the game, run the new setup program
and press **Update** once.

- To look for one yourself: setup program, **Options**, **Check for updates**. After an update, open the
  setup program with `pes19-online\PES19-Online.exe` in your game folder.
- You can switch them off: setup program, **Options**, **Automatic updates**. The setup program still
  tells you about a new version when you open it.
- The mod only asks GitHub for the newest version, once an hour while the game is open. It sends
  nothing about you or your friends.
- A file is installed only if it is exactly the one that the release describes (size and SHA-256).
- If your game is in a folder that Windows protects, like *Program Files*, updates are not installed by
  themselves. Open the setup program from time to time.
- If a friend's version is too old to play with yours, or yours with theirs, the game says who has to
  update. The friends list shows it as well.

</details>

<details>
<summary><b>Uninstall</b></summary>
<br>

Close the game, run the setup program, open **Options** and choose **Uninstall**. The mod only
ever adds `winhttp.dll` and the folder `pes19-online` next to `PES2019.exe`, and uninstalling
removes both. No file of the game is ever changed.

</details>

## Play

<table>
<tr>
<th width="50%" align="left">You host</th>
<th width="50%" align="left">Your friend joins</th>
</tr>
<tr valign="top">
<td>

1. Start the game and open **Online**.
2. Choose **Create Match Room** for 1 v 1, or **Team Play Lobby**.
3. You see who is online. Choose **HOST A MATCH**.
4. Create a match room and wait.

</td>
<td>

1. Start the game and open **Online**.
2. Choose **Join**.
3. Choose the friend who is hosting, then the room.

</td>
</tr>
<tr valign="top">
<td>

**First time with this friend?** Choose **+ NEW FRIEND: COPY MY CODE** and paste the code to them in any chat. As long as your list is empty, the card copies your code by itself.

</td>
<td>

**First time with this friend?** Copy the code from the chat, then choose **Join**. The friend is saved, and if they are hosting you go straight to them.

</td>
</tr>
</table>

When everyone is in the room, all choose **READY TO PLAY**. After the match you are back in the room
and can play again. If something is missing, for example because your friend is not there yet, the
game tells you in a box.

<details>
<summary><b>The room screen, and inviting a friend</b></summary>
<br>

The buttons on the left are the game's own and do what they always did. Press **RIGHT** to get to your
friends, and **LEFT** to get back.

- **Invite:** the host chooses a friend who is online. A card tells that friend, on any screen of the menus.
  If they then choose **Online** and **Join**, they go straight into your lobby.
- **F9** leads to the game's own room screen and back. The mod remembers what you chose.
- A guest sees this screen only if the host has 0.7.0 or newer as well. Otherwise the game's own screen stays.

</details>

<details>
<summary><b>Random selection</b></summary>
<br>

For 1 v 1 rooms, as in the offline mode of the game: both of you get 24 players, drawn from the players of
four strong squads. The mod picks the four new for each match.

1. You need a 1 v 1 room, and everyone in it needs 0.7.0 or newer.
2. The host presses **RIGHT** and switches **RANDOM SELECTION** on. Your friend sees it too.
3. Start the match as always. The team you choose gives you its name and kit. Then the game draws the players.

It stays on for the next match until the host switches it off. There are no trades between the two teams.

This is new, and nobody has tried it in a real match yet.

</details>

<details>
<summary><b>Team matches: who plays where, and who should host</b></summary>
<br>

Everyone picks a side. The game names one leader for each side, who chooses the team and the
tactics.

The host's PC passes everybody's moves on, so the one with the best connection should host. If a
friend is far away, only *their* buttons react a little later; the match keeps its speed.

Nobody can join while a match runs. Wait until it is over, then choose **Join** again.

</details>

<details>
<summary><b>Watching a match</b></summary>
<br>

Join a team room and stay in the middle when the others pick their sides. Nobody has tried this
in a real match yet.

</details>

### Playing alone

Switch on **Offline mode** on the first page of the setup program. The game then starts without
connecting, so you don't wait. It shows one message about the network: press OK. Your friends can't
join you until you switch it off again.

## Friends

A code is needed once. From then on you are in each other's list: behind **Host** and **Join** in
the game, and in the setup program, where you can also add and remove friends.

<div align="center">

<img src="docs/images/setup-friends.png" width="760" alt="The friends list in the setup program: hosting, online, playing, offline">

</div>

<br>

> [!WARNING]
> Anyone who has your code can enter your rooms while you are hosting, so give it only to friends.
> If it got into the wrong hands, make a new one under **Options** and remove strangers from your list.

The list is kept in `%APPDATA%\PES19 Online\friends.json`. That file is also your identity:
don't share it.

## Connection

When a packet gets lost on the way, a match stands still for a moment and then runs too fast to catch
up. With a direct line between two PCs, the mod sends every packet twice, and three times on a bad
line, so a lost one is rarely missed.

After an online match, the first page of the setup program shows how the line to your friend was:
the delay, how much was lost on the way, and whether the match went **straight to your friend** or
**through a relay**. Press it to see what helps.

**Why buttons react later than offline:** both games wait for the moves of the other player, so that both
show the same match. With 120 ms there and back that is about 5 frames. This is distance, and no
setting of the mod takes it away. When the delay jumps up and down, the match also stops for a moment.
From 0.6.1 on, what you press in such a moment is kept and arrives in the right order.

- **Use a cable** instead of Wi-Fi, on both PCs. This helps most when a match stops for a moment and
  then runs too fast.
- **Turn on UPnP** in your router if it says *through a relay*. A direct line is usually much
  faster, and one of you is often enough.
- **Stop downloads and videos** at home while you play.

## Edited players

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

## What works

This is a young project. Here is what has really been tried, as of version 0.7.0.

<img src="docs/images/icons/works.svg" width="18" height="18" alt="Works"> Works &nbsp;&nbsp; <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> Partly proven &nbsp;&nbsp; <img src="docs/images/icons/open.svg" width="18" height="18" alt="Not tried yet"> Not tried yet

| Status | What | How it was tried |
|:-:|:--|:--|
| <img src="docs/images/icons/works.svg" width="18" height="18" alt="Works"> | Host, friend code, Join, a full 1 v 1 match, back to the room | In the real game, two copies on one PC |
| <img src="docs/images/icons/works.svg" width="18" height="18" alt="Works"> | Full 1 v 1 matches with a friend on another network | Several matches with 0.4.1 to 0.6.0, from kick-off to the final whistle. Buttons react later than offline, see [Connection](#connection) |
| <img src="docs/images/icons/works.svg" width="18" height="18" alt="Works"> | Friends list, who is online | In the real game, two copies on one PC |
| <img src="docs/images/icons/works.svg" width="18" height="18" alt="Works"> | Edits put away and brought back, also when the game is killed | In the real game, with one edited player |
| <img src="docs/images/icons/works.svg" width="18" height="18" alt="Works"> | Install, update, uninstall | Afterwards the game folder was identical to before |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | A second match in the same room | Broke in 0.6.0: one controller moved two players. The cause is found and repaired in 0.6.1, not proven in the real game yet |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | Friends behind Host | Used to host a match with a friend; not every row tried |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | Team match | In the real game, two copies on one PC, up to the 80th minute and always the same picture. More players only in a simulation |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | Team match with friends far away | One real try with 0.6.0 broke off at the start. 0.6.1 repairs the likely cause. Full speed only in a simulation so far |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | Updates by itself | 0.5.0 updated itself to 0.6.0 from this page, in a test folder instead of a real game |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | Online matches at Game Speed +2 | 1 v 1 matches with a friend ran at 60 frames a second. Needs 0.5.0 or newer |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | No lost or mixed-up presses on an uneven line | New in 0.6.1. With the game's own code in a test program, not in a real match yet |
| <img src="docs/images/icons/partly.svg" width="18" height="18" alt="Partly"> | Lost packets repaired | With two copies of the helper on one PC and 3% thrown away on purpose. How much it helps a match is only simulated |
| <img src="docs/images/icons/open.svg" width="18" height="18" alt="Not tried yet"> | The room screen and invitations | New in 0.7.0. In a test program that plays the game's part, not in the real game yet |
| <img src="docs/images/icons/open.svg" width="18" height="18" alt="Not tried yet"> | Random selection online | New in 0.7.0. The way to the game's own draw is tested in a test program. The draw itself has not been seen online yet |
| <img src="docs/images/icons/open.svg" width="18" height="18" alt="Not tried yet"> | Offline mode | Automatic tests only, not in the real game yet |
| <img src="docs/images/icons/open.svg" width="18" height="18" alt="Not tried yet"> | Rematch in a team room, a player leaving in the middle | Not tried yet |
| <img src="docs/images/icons/open.svg" width="18" height="18" alt="Not tried yet"> | Watching a match | Not tried yet |

**Something failed, or something worked?** Please [open an issue](https://github.com/HokageZ/PES2019-Online/issues).
The files `helper.log` and `addon.log` in `pes19-online\data` help to find the cause. They can hold
player names, so read them before you post them.

## How it works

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

Windows loads the mod's `winhttp.dll` together with the game. It only changes things in memory:

- **The Online page** gets the three cards.
- **The names of Konami's closed servers** lead to your own PC, where a helper program answers in
  their place.
- **The speed of online matches** is set to +2. Your own setting for offline matches stays.
- **Your controls** in online matches: a press is no longer left out when the line is uneven.
- **The room screen** is a picture on top of the game's own, which stays at work below it.
- **Random selection** leads a 1 v 1 room to the draw that the game still has from its old online modes.

The helpers of two friends find each other by friend code and carry the match between them with
[iroh](https://www.iroh.computer): directly where the routers allow it, otherwise through iroh's
public relay servers.

In offline mode the Online page and the speed stay as the game has them, and the names of Konami's
servers lead nowhere, so the game doesn't wait for an answer.

The mod does not get anybody past a login or copy-protection check, and this repository contains
no files of the game. What is known about the protocol is in [docs/PROTOCOL.md](docs/PROTOCOL.md).

<details>
<summary><b>Build it yourself</b></summary>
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

<br>

<div align="center">
<sub>A fan project. It has nothing to do with Konami. Software inside the setup program: <a href="THIRD-PARTY.md">THIRD-PARTY.md</a></sub>
</div>
