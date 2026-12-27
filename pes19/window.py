"""The setup window. Looks and works like the game's menus: cards, tabs, arrow keys and Enter.

Before the install it is one page. After it: start the game, friends with who is online,
and the options (name, new code, uninstall).
"""
import asyncio
import ctypes
import filecmp
import logging
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, font

from PIL import Image, ImageTk

from . import VERSION, look, presence, setup, update, windows
from .friends import clean_name, my_address, read_code
from .look import AMBER, BLACK, BLUE, CYAN, GREEN, GREY, INK, LILAC, NAVY, PALE, PAPER, PURPLE, RED, WHITE

log = logging.getLogger("pes19")
W, H = 1000, 620
SHOWN = 7                         # friends on the page at once
ROW = 55                          # the height of an option
STATE_COLOR = {presence.OLDER: AMBER, presence.NEWER: AMBER, presence.HOSTING: GREEN, presence.ONLINE: GREEN, presence.PLAYING: AMBER, presence.OFFLINE: GREY}
STATE_TEXT = {presence.OLDER: "THEY NEED THE UPDATE", presence.NEWER: "YOU NEED THE UPDATE", presence.HOSTING: "HOSTING  -  JOIN THEM IN THE GAME", presence.ONLINE: "ONLINE", presence.PLAYING: "PLAYING",
              presence.OFFLINE: "OFFLINE"}


class Watch:
    """Asks friends' PCs who is online while the game is closed. With the game open its helper does that."""

    def __init__(self, friends):
        self.rows, self.friends, self._task = [], friends, None
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self._task = self._loop.create_task(self._watch())
        try:
            self._loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        except Exception as error:                            # no internet, for example: the list just shows nobody
            log.info("friends: %s", error)
        finally:
            self._loop.close()

    async def _watch(self):
        from .net import Node

        async def closed(channel):                            # we are not in the game: a caller finds nobody
            channel.close()
        node = Node(self.friends.key, closed)
        try:
            await node.start()
            self.presence = presence.Presence(self.friends, node.dial, self._changed)
            await self.presence.run()
        finally:
            await asyncio.wait_for(node.stop(), 3)

    def _changed(self):
        self.rows = self.presence.listed()

    def stop(self):
        if self._thread.is_alive():
            self._loop.call_soon_threadsafe(lambda: self._task.cancel())
            self._thread.join(4)


class Item:
    """Something the arrow keys can stand on."""

    def __init__(self, x, y, w, h, draw, action, tag):
        self.box, self.draw, self.action, self.tag = (x, y, w, h), draw, action, tag


class Window:
    def __init__(self, game="", program=None, watch=True, update_now=False):
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        self.root = root = tk.Tk()
        root.withdraw()
        root.title("PES 2019 Online")
        self.scale = max(1.0, min(root.winfo_fpixels("1i") / 96, (root.winfo_screenheight() - 90) / H, root.winfo_screenwidth() / W))
        self.program, self.watching = program or sys.executable, watch
        self.game, self.name, self.watch, self.book, self.typed = game, "", None, None, ""
        self.later = {}                               # timers
        self.news, self.updater = None, None          # a newer version on the project's page; what loads it
        self.keep = tk.BooleanVar(value=True)
        self.images, self.items, self.at, self.page, self.layers, self.first = {}, [], 0, "", [], 0
        self.done, self.busy, self.running, self.entry = queue.Queue(), False, windows.game_running(), None
        families = set(font.families())
        self.families = {b: next((f for f in names if f in families), "Segoe UI") for b, names in {
            "bold": ("Bahnschrift SemiBold", "Bahnschrift"), "normal": ("Bahnschrift",), "narrow": ("Bahnschrift SemiBold SemiConden", "Bahnschrift SemiBold")}.items()}
        self.canvas = tk.Canvas(root, width=self.px(W), height=self.px(H), highlightthickness=0, bd=0, bg="#3a474c")
        self.canvas.pack()
        self.backdrop = look.background(self.px(W), self.px(H))
        root.resizable(False, False)
        for keys, step in ((("<Left>",), (-1, 0)), (("<Right>",), (1, 0)), (("<Up>",), (0, -1)), (("<Down>",), (0, 1))):
            for key in keys:
                root.bind(key, lambda e, s=step: self.move(*s))
        root.bind("<Return>", lambda e: self.press())
        root.bind("<Escape>", lambda e: self.back())
        root.bind("<Next>", lambda e: self.turn(1))
        root.bind("<Prior>", lambda e: self.turn(-1))
        root.bind("<Delete>", lambda e: self.remove_chosen())
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<MouseWheel>", lambda e: self.move(0, -1 if e.delta > 0 else 1) if self.page == "friends" else None)
        root.protocol("WM_DELETE_WINDOW", self.close)
        if self.game and setup.installed(self.game):
            self.enter(show=not update_now)
            if update_now:                            # an older version has loaded us for this
                self.update()
        else:
            self.welcome()
        if watch and not update_now:
            threading.Thread(target=self.look_for_news, daemon=True).start()
        x, y = (root.winfo_screenwidth() - self.px(W)) // 2, (root.winfo_screenheight() - self.px(H)) // 2 - self.px(24)
        root.geometry(f"+{max(0, x)}+{max(0, y)}")
        root.iconphoto(True, *(self.picture(("icon", n), lambda n=n: look.shield(n)) for n in (64, 32, 16)))
        root.deiconify()
        self._dark_title()
        self.later["tick"] = root.after(100, self.tick)

    # --- drawing --------------------------------------------------------

    def px(self, value):
        return round(value * self.scale)

    def _dark_title(self):
        """Windows 10 can make the title bar dark, Windows 11 can give it our colour. Others ignore it."""
        self.root.update_idletasks()
        handle = ctypes.c_void_p(int(self.root.wm_frame(), 16))
        for what, value in ((20, 1), (35, 0x4C4139), (36, 0xFFFFFF)):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, what, ctypes.byref(ctypes.c_int(value)), 4)

    def picture(self, key, make):
        """Pictures are drawn once and kept, because Tk only borrows them."""
        if key not in self.images:
            self.images[key] = ImageTk.PhotoImage(make())
        return self.images[key]

    def put(self, x, y, key, make, tag="page"):
        self.canvas.create_image(self.px(x), self.px(y), image=self.picture(key, make), anchor="nw", tags=tag)

    def panel(self, x, y, w, h, color, radius=0, alpha=1.0, corners=(True,) * 4, tag="page"):
        size = self.px(w), self.px(h)
        self.put(x, y, ("box", size, color, radius, alpha, corners), lambda: look.box(size, color, self.px(radius), alpha, corners), tag)

    def text(self, x, y, content, size=16, color=WHITE, weight="normal", anchor="nw", width=None, tag="page", justify="left"):
        return self.canvas.create_text(self.px(x), self.px(y), text=content, fill=color, anchor=anchor, tags=tag, justify=justify,
                                       font=(self.families[weight], -self.px(size)), width=self.px(width) if width else 0)

    def wide(self, content, size, weight="bold"):
        """How wide this text will be."""
        return font.Font(family=self.families[weight], size=-self.px(size)).measure(content) / self.scale

    def clear(self):
        self.canvas.delete("all")
        self.items, self.layers, self.at = [], [], 0
        if self.entry:
            self.entry.destroy()
            self.entry = None
        self.canvas.create_image(0, 0, image=self.picture("backdrop", lambda: self.backdrop), anchor="nw")

    def add(self, x, y, w, h, draw, action):
        item = Item(x, y, w, h, draw, action, f"item{len(self.items)}-{len(self.layers)}")
        self.items.append(item)
        item.draw(False, item.tag)
        return item

    def choose(self, index):
        if not self.items or not 0 <= index < len(self.items):
            return
        old, self.at = self.at, index
        for i in {old, index}:
            if i < len(self.items):
                item = self.items[i]
                self.canvas.delete(item.tag)
                item.draw(i == index, item.tag)

    def bar(self, x, y, w, h, content, action, size=20, color=BLUE, round_=(False, False, True, True)):
        """The game's wide button."""
        def draw(chosen, tag):
            self.panel(x, y, w, h, color if chosen else PAPER, 8, corners=round_, tag=tag)
            self.text(x + w / 2, y + h / 2, content, size, WHITE if chosen else INK, "bold", "center", tag=tag)
        return self.add(x, y, w, h, draw, action)

    def frame(self, status=None, tabs=True):
        """What every page has: title, state of the mod, tabs, and the bar with the keys."""
        self.text(48, 26, "PES 2019", 34, WHITE, "bold")
        self.text(202, 26, "ONLINE", 34, CYAN)
        status = status or (("PES 2019 IS RUNNING", GREEN) if self.running else ("OFFLINE MODE", AMBER) if setup.offline(self.game) else
                            (f"INSTALLED  {self.version()}", GREEN))
        width = 50 + self.wide(status[0], 14)
        self.panel(952 - width, 28, width, 32, BLACK, 16, 0.8)
        self.put(952 - width + 14, 38, ("dot", status[1]), lambda: look.box((self.px(12), self.px(12)), status[1], self.px(6)))
        self.text(952 - width + 34, 44, status[0], 14, WHITE, "bold", "w")
        self.panel(40, 572, 920, 30, BLACK, 15, 0.8)
        keys = [("ENTER", "Select"), ("ARROWS", "Move")] + ([("PG UP / PG DN", "Change page")] if tabs else [])
        x = 64
        for key, what in keys:
            wide = 16 + self.wide(key, 12)
            self.panel(x, 577, wide, 20, "#3b4448", 5)
            self.text(x + wide / 2, 587, key, 12, WHITE, "bold", "center")
            x += wide + 8
            self.text(x, 587, what, 14, CYAN, anchor="w")
            x += 26 + self.wide(what, 14, "normal")
        if tabs:
            for i, name in enumerate(("home", "friends", "options")):
                here, x = name == self.page, 200 + i * 205
                self.panel(x, 88, 190, 34, PURPLE if here else LILAC, 12, 1 if here else 0.75)
                self.text(x + 95, 105, name.upper(), 16, CYAN if here else "#c4c1e6", "bold", "center")

    def notice(self, title, content, buttons=(("OK", None),), kind="info", extra=None, entry=None):
        """A box on top of the page, like the game's own. The first button is the chosen one."""
        self.layers.append((self.items, self.at))
        self.items, self.at, tag = [], 0, "notice"
        if self.entry:
            self.entry.configure(state="disabled")
        self.panel(0, 0, W, H, BLACK, 0, 0.6, tag=tag)
        x, y, w = 200, 150, 600
        self.panel(x, y, w, 46, NAVY, 8, corners=(True, True, False, False), tag=tag)
        self.text(x + w / 2, y + 23, title, 22, "#8fb6e6", "bold", "center", tag=tag)
        self.put(x, y + 46, ("dots", w), lambda: look.dots(self.px(w), self.px(64)), tag)
        self.put(x + w / 2 - 25, y + 53, ("badge", kind), lambda: look.badge(kind, self.px(50), GREEN if kind == "done" else NAVY), tag)
        self.panel(x, y + 110, w, 150, "#2c3032", tag=tag)
        self.text(x + w / 2, y + 128, content, 17, WHITE, anchor="n", width=w - 60, tag=tag, justify="center")
        if entry is not None:
            self.field(x + 150, y + 196, 300, entry, tag)
        if extra:
            self.tick_box(x + 60, y + 216, extra)
        self.panel(x, y + 260, w, 50, "#2c3032", 8, corners=(False, False, True, True), tag=tag)
        first, each = len(self.items), (w - 4 * (len(buttons) - 1)) / len(buttons)
        for i, (label, action) in enumerate(buttons):
            corners = False, False, i == len(buttons) - 1, i == 0
            self.bar(x + i * (each + 4), y + 260, each, 50, label, lambda a=action: self.answer(a),
                     color=RED if label in ("UNINSTALL", "REMOVE") else BLUE, round_=corners)
        self.choose(first)

    def answer(self, action):
        if self.entry and self.entry.on_top:
            self.typed = clean_name(self.entry.get(), "")
        self.shut()
        if action:
            action()

    def shut(self):
        """Close the box on top."""
        for item in self.items:
            self.canvas.delete(item.tag)
        self.canvas.delete("notice")
        self.items, self.at = self.layers.pop()
        if self.entry:
            if self.entry.on_top:
                self.entry.destroy()
                self.entry = None
            else:
                self.entry.configure(state="normal")

    def tick_box(self, x, y, label):
        def draw(chosen, tag):
            self.panel(x, y, 24, 24, BLUE if self.keep.get() else PAPER, 5, tag=tag)
            if self.keep.get():
                self.put(x, y, "tick", self._tick, tag)
            self.text(x + 36, y + 12, label, 16, CYAN if chosen else WHITE, anchor="w", tag=tag)

        def flip():
            self.keep.set(not self.keep.get())
            self.choose(self.at)
        self.add(x, y, 480, 24, draw, flip)

    def _tick(self):
        from PIL import ImageDraw
        n = self.px(24) * 4
        image = Image.new("RGBA", (n, n))
        ImageDraw.Draw(image).line([(n * 0.24, n * 0.52), (n * 0.43, n * 0.7), (n * 0.77, n * 0.31)], fill=WHITE, width=n // 9, joint="curve")
        return image.resize((n // 4, n // 4), Image.LANCZOS)

    def field(self, x, y, w, value, tag="page"):
        self.panel(x, y, w, 36, WHITE, 6, tag=tag)
        self.entry = tk.Entry(self.root, font=(self.families["bold"], -self.px(18)), relief="flat", bd=0, fg=INK, bg=WHITE,
                              insertbackground=BLUE, disabledbackground=WHITE, justify="center")
        self.entry.on_top = tag == "notice"
        self.entry.insert(0, value)
        self.canvas.create_window(self.px(x + 10), self.px(y + 5), window=self.entry, anchor="nw", width=self.px(w - 20), height=self.px(26), tags=tag)
        self.entry.focus_set()
        self.entry.icursor("end")

    # --- moving around --------------------------------------------------

    def move(self, dx, dy):
        """To the nearest item in that direction, first of all in the same row or column."""
        if not self.items or self.busy:
            return
        x, y, w, h = self.items[self.at].box
        best, found = None, None
        for i, item in enumerate(self.items):
            a, b, c, d = item.box
            ahead, aside = ((a + c / 2) - (x + w / 2), (b + d / 2) - (y + h / 2))[::1 if dx else -1]
            ahead *= dx or dy
            beside = (y >= b + d or b >= y + h) if dx else (x >= a + c or a >= x + w)
            if i != self.at and ahead > 4 and (best is None or (beside, ahead + 2.5 * abs(aside)) < best):
                best, found = (beside, ahead + 2.5 * abs(aside)), i
        if found is not None:
            self.choose(found)
        elif self.page == "friends" and dy and not self.layers:
            self.scroll(dy)

    def find(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next((i for i, item in enumerate(self.items) if item.box[0] <= x <= item.box[0] + item.box[2]
                     and item.box[1] <= y <= item.box[1] + item.box[3]), None)

    def hover(self, event):
        index = self.find(event)
        self.canvas.configure(cursor="hand2" if index is not None and not self.busy else "")
        if index is not None and index != self.at and not self.busy:
            self.choose(index)

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        if self.book and not self.layers and 88 <= y <= 122:
            for i, name in enumerate(("home", "friends", "options")):
                if 200 + i * 205 <= x <= 390 + i * 205:
                    return self.show(name)
        index = self.find(event)
        if index is not None and not self.busy:
            self.choose(index)
            self.press()

    def press(self):
        if self.items and not self.busy:
            self.items[self.at].action()

    def back(self):
        if self.layers and not self.busy:
            self.shut()
        elif self.book and self.page != "home":
            self.show("home")

    def turn(self, step):
        if self.book and not self.layers and not self.busy:
            pages = "home", "friends", "options"
            self.show(pages[(pages.index(self.page) + step) % 3])

    def show(self, page):
        if not self.busy:
            getattr(self, page)()

    # --- before the install ---------------------------------------------

    def welcome(self):
        self.page = "welcome"
        self.clear()
        self.frame(("NOT INSTALLED YET", AMBER), tabs=False)
        x, y, w = 200, 96, 600
        self.panel(x, y, w, 46, NAVY, 8, corners=(True, True, False, False))
        self.text(x + w / 2, y + 23, "PLAY PES 2019 WITH YOUR FRIENDS AGAIN", 21, "#8fb6e6", "bold", "center")
        self.panel(x, y + 46, w, 330, "#2c3032")
        self.text(x + 40, y + 68, "YOUR NAME", 14, CYAN, "bold")
        self.field(x + 40, y + 90, 520, self.name or self.known_name())
        self.entry.configure(justify="left")
        self.text(x + 40, y + 130, "Your friends see this name in the game.", 14, PALE)
        self.text(x + 40, y + 164, "YOUR GAME", 14, CYAN, "bold")
        self.panel(x + 40, y + 186, 400, 44, "#202426", 6)
        self.game_line()

        def draw(chosen, tag):
            self.panel(x + 450, y + 186, 110, 44, BLUE if chosen else "#4a5357", 6, tag=tag)
            self.text(x + 505, y + 208, "CHANGE", 15, WHITE, "bold", "center", tag=tag)
        for i, line in enumerate(("Host and Join appear on the game's own Online page", "No file of the game is changed, and uninstalling is one click",
                                  "Edited players are kept safe while you play online")):
            self.put(x + 40, y + 252 + i * 34, ("badge small",), lambda: look.badge("done", self.px(22), GREEN))
            self.text(x + 74, y + 263 + i * 34, line, 16, WHITE, anchor="w")
        self.bar(x, y + 376, w, 56, "INSTALL", self.install, 24)
        self.add(x + 450, y + 186, 110, 44, draw, self.browse)
        self.choose(0)
        if not self.game:
            self.work(windows.search_game, self.found)

    def known_name(self):
        return setup.known_name(self.game)

    def game_line(self):
        self.canvas.delete("game")
        if self.game:
            good = setup.game_version(self.game) == setup.GAME_VERSION
            title, color = ("FOUND  -  VERSION 1.02.00", GREEN) if good else ("ANOTHER VERSION: 1.02.00 IS NEEDED", AMBER)
            where = os.path.dirname(self.game)
        else:
            title, color, where = ("LOOKING FOR YOUR GAME...", CYAN, "One moment") if self.busy or self.page == "welcome" and not hasattr(self, "looked") \
                else ("NOT FOUND", AMBER, "Press CHANGE and choose PES2019.exe")
        self.text(256, 292, title, 14, color, "bold", "w", tag="game")
        self.text(256, 312, where if len(where) < 58 else where[:22] + "..." + where[-32:], 13, PALE, anchor="w", tag="game")

    def found(self, game):
        self.looked = True
        if not self.game and isinstance(game, str):
            self.game = game
            if game and setup.installed(game):
                return self.enter()
            if game and not self.entry.get():
                self.entry.insert(0, self.known_name())
        self.game_line()

    def browse(self):
        chosen = filedialog.askopenfilename(parent=self.root, title=f"Where is {windows.GAME_EXE}?", filetypes=[(windows.GAME_EXE, windows.GAME_EXE)])
        if chosen:
            self.game, self.looked = os.path.normpath(chosen), True
            if setup.installed(self.game):
                return self.enter()
            self.game_line()

    def install(self):
        self.name = clean_name(self.entry.get(), "")
        if not self.name:
            return self.notice("WHAT IS YOUR NAME?", "Type the name your friends should see in the game.", (("OK", self.entry.focus_set),))
        if not self.game:
            return self.notice("WHERE IS YOUR GAME?", "Choose PES2019.exe in the folder of your game.", (("CHOOSE", self.browse), ("BACK", None)))
        self.progress("INSTALLING")
        self.work(lambda: setup.install(self.game, self.name, self.program), self.installed)

    def installed(self, result):
        if self.failed(result, self.welcome):
            return
        self.enter(show=False)
        self.clear()
        self.page = "home"
        self.frame()
        self.notice("THE MOD IS INSTALLED", "Send your friend code to your friends, then start the game and open the Online page.\n\n"
                    "HOST: you open a room.   JOIN: you go to a friend.",
                    (("COPY MY CODE", lambda: (self.home(), self.copy_code())), ("LATER", self.home)), "done")

    def progress(self, title, share=None):
        """A box with a bar that fills while something works. share() says how much is done, if that is known."""
        self.clear()
        self.frame(("ONE MOMENT", CYAN), tabs=False)
        self.panel(250, 230, 500, 46, NAVY, 8, corners=(True, True, False, False))
        self.text(500, 253, title, 22, "#8fb6e6", "bold", "center")
        self.panel(250, 276, 500, 90, "#2c3032", 8, corners=(False, False, True, True))
        self.panel(290, 312, 420, 14, "#14181a", 7)
        self.bar_value = 0.0

        def grow():
            if self.busy and self.canvas.find_withtag("progress") or self.bar_value == 0:
                self.bar_value = max(self.bar_value, share(), 0.001) if share else self.bar_value + (0.96 - self.bar_value) * 0.12
                self.canvas.delete("progress")
                width = max(14, 420 * self.bar_value)
                self.canvas.create_rectangle(self.px(290), self.px(312), self.px(290 + width), self.px(326), fill=BLUE, outline="", tags="progress")
                self.later["grow"] = self.root.after(40, grow)
        self.busy = True
        grow()

    def failed(self, result, again):
        """Show what went wrong and return True, or return False."""
        if not isinstance(result, Exception):
            return False
        log.info("setup: %r", result)
        again()
        if isinstance(result, PermissionError):
            self.notice("WINDOWS NEEDS YOUR OK", "This folder is protected. The setup has to start again as administrator.",
                        (("RESTART AS ADMINISTRATOR", self.as_administrator), ("BACK", None)))
        else:
            self.notice("THAT DID NOT WORK", str(result))
        return True

    def as_administrator(self):
        windows.start_as_administrator(self.program, f'--setup "{self.game}"' if self.game else "")
        self.close()

    # --- after it --------------------------------------------------------

    def enter(self, show=True):
        """The mod is in this game."""
        self.book = setup.friends_of(self.game)
        self.start_watch()
        if show:
            self.home()
            if self.newer() and not self.running:
                self.notice("UPDATE THE MOD?", f"Another version is installed in your game. This is version {VERSION}. "
                            "Your friends and your code stay.", (("UPDATE", self.update), ("NOT NOW", None)))

    def version(self):
        """The version in the game. It may have updated itself since this program was loaded."""
        return ".".join(map(str, setup.installed_version(self.game))) or VERSION

    def newer(self):
        there = os.path.join(os.path.dirname(self.game), setup.FOLDER, setup.PROGRAM)
        try:
            if filecmp.cmp(self.program, there, shallow=False):
                return False
        except OSError:
            return True
        return windows.file_version(self.program) >= setup.installed_version(self.game)  # an old setup program is no update

    def look_for_news(self):
        try:
            release = update.latest()
            self.news = release if release.newer() else None
        except update.ERRORS as error:
            log.info("updates: %s", error)

    def check_updates(self):
        """The player asks. The mod also looks by itself while the game is open."""
        def look():
            try:
                return update.latest()
            except update.ERRORS as error:
                log.info("updates: %s", error)
                raise setup.Problem("The page with the new versions does not answer. Is this PC online? Try again later.") from error

        def answer(result):
            if self.failed(result, self.options):
                return
            self.options()
            if result.newer(self.version()):
                self.news = result
                self.tell_news()
            else:
                self.notice("YOU HAVE THE NEWEST VERSION", f"Version {self.version()} is in your game.", kind="done")
        self.progress("LOOKING FOR UPDATES")
        self.work(look, answer)

    def tell_news(self):
        release, self.news = self.news, None
        if self.running and self.book:
            return self.notice("A NEW VERSION IS OUT", f"Version {release.version} is out, you have {self.version()}. " + (
                "It is installed by itself after you close the game." if self.book.updates else "Close the game, then open this program again."))
        self.notice("A NEW VERSION IS OUT", f"Version {release.version} is out, you have {self.version()}. To play together, you and your friends "
                    "need the same one.", (("UPDATE", self.load_update), ("NOT NOW", None)))

    def load_update(self):
        self.updater = loader = update.Updater(tempfile.mkdtemp(prefix="pes19-setup-"))

        def load():
            try:
                return loader.load()
            except update.ERRORS as error:
                log.info("updates: %s", error)
                raise setup.Problem("The new version could not be loaded. Is this PC online? Try again later.") from error
        self.progress("LOADING THE UPDATE", lambda: loader.share)
        self.work(load, self.loaded)

    def loaded(self, result):
        back = self.home if self.book else self.welcome
        if self.failed(result, back):
            return
        if not result:
            return back()
        subprocess.Popen([self.updater.path] + (["--setup-update" if self.book else "--setup", self.game] if self.game else []),
                         env=windows._clean_start())
        self.close()

    def update(self):
        self.stop_watch()
        self.progress("UPDATING")
        self.work(lambda: setup.install(self.game, self.book.name, self.program),
                  lambda result: self.failed(result, self.enter) or (self.enter(), self.notice("UPDATED", f"Version {VERSION} is in your game now.", kind="done")))

    def home(self):
        self.page = "home"
        self.clear()
        self.frame()
        offline, line = setup.offline(self.game), setup.last_line(self.game)
        high = 306 if line else 344
        start = "Offline mode is on: the game starts faster, without the online part." if offline else \
            "Then open the Online page to host a match, host a team match or join a friend."
        cards = (("play", "START THE GAME", start, self.start_game),
                 ("code", "COPY MY FRIEND CODE", "Send it to your friends in any chat. It never changes.", self.copy_code),
                 ("add", "ADD A FRIEND", "Copy the code your friend sent you, then press here.", self.add_friend))
        for i, (kind, title, what, action) in enumerate(cards):
            self.card(65 + i * 300, 142, kind, title, what, action, high)
        self.switch(65, 142 + high + (12 if line else 16), 870, "OFFLINE MODE", offline, "The game starts faster, without the online part" if offline else
                    "Switch on when you want to play alone", self.switch_offline)
        if line:
            self.line(65, 518, 870, line)
        self.choose(0)

    def line(self, x, y, w, line):
        """How the connection was in the last online match."""
        h, good = 46, line["direct"] and line["delay"] <= 100 and line["left"] < 0.5
        what = f"{'Straight to your friend' if line['direct'] else 'Through a relay'}:  {line['delay']} ms,  {line['lost']:g}% lost"
        if line["direct"] and line["lost"] and line["left"] < 0.1:
            what += " and repaired"

        def draw(chosen, tag):
            self.panel(x, y, w, h, BLUE if chosen else PAPER, 12, tag=tag)
            self.text(x + 24, y + h / 2, "LAST CONNECTION", 19, WHITE if chosen else INK, "bold", "w", tag=tag)
            self.text(x + w - 56, y + h / 2, what, 16, WHITE if chosen else GREY, anchor="e", tag=tag)
            color = GREEN if good else AMBER
            self.put(x + w - 38, y + h / 2 - 8, ("dot16", color), lambda: look.box((self.px(16), self.px(16)), color, self.px(8)), tag)
        self.add(x, y, w, h, draw, lambda: self.about_line(line))

    def about_line(self, line):
        if not line["direct"]:
            what = (f"Your routers did not let the two PCs connect directly. The match went through a relay far away: {line['delay']} ms there and back."
                    "\n\nTurn on UPnP in the settings of your router, or your friend in theirs. One of you is often enough.")
        elif line["lost"] >= 1:
            what = (f"The match went straight to your friend's PC: {line['delay']} ms there and back. {line['lost']:g}% of the packets were lost or late."
                    "\n\nUse a cable instead of Wi-Fi on both PCs, and stop downloads and videos at home.")
        else:
            what = (f"The match went straight to your friend's PC: {line['delay']} ms there and back, and hardly anything was lost."
                    "\n\nThat is as good as this line gets.")
        self.notice("YOUR LAST CONNECTION", what)

    def card(self, x, y, kind, title, what, action, h=344):
        w, edge = 270, 16

        def draw(chosen, tag):
            self.put(x - edge, y - edge, ("card", kind, chosen, h),
                     lambda: look.shadow(look.card(kind, self.px(w), self.px(h), self.px(14), chosen), self.px(edge)), tag)
            self.text(x + w / 2, y + h * 0.5 + 40, title, 21, WHITE if chosen else INK, "narrow", "n", tag=tag)
            self.canvas.create_line(self.px(x + 16), self.px(y + h * 0.5 + 74), self.px(x + w - 16), self.px(y + h * 0.5 + 74),
                                    fill="#5aa8f7" if chosen else "#cdd4d8", tags=tag)
            self.text(x + w / 2, y + h * 0.5 + 86, what, 16, WHITE if chosen else GREY, anchor="n", width=w - 40, tag=tag, justify="center")
        self.add(x, y, w, h, draw, action)

    def switch(self, x, y, w, label, on, what, action):
        """A row with a knob that is left or right."""
        h = 52

        def draw(chosen, tag):
            self.panel(x, y, w, h, BLUE if chosen else PAPER, 12, tag=tag)
            self.text(x + 24, y + h / 2, label, 19, WHITE if chosen else INK, "bold", "w", tag=tag)
            self.text(x + w - 142, y + h / 2, what, 16, WHITE if chosen else GREY, anchor="e", tag=tag)
            self.text(x + w - 92, y + h / 2, "ON" if on else "OFF", 16, WHITE if chosen else INK, "bold", "center", tag=tag)
            self.panel(x + w - 70, y + 14, 48, 24, AMBER if on else "#9aa4a8", 12, tag=tag)
            self.panel(x + w - (44 if on else 67), y + 17, 19, 18, WHITE, 9, tag=tag)
        self.add(x, y, w, h, draw, action)

    def switch_offline(self):
        if self.newer():                                      # the add-on in the game may not know this yet
            return self.notice("UPDATE THE MOD FIRST", "The version in your game can't do this yet.", (("UPDATE", self.update), ("BACK", None)))
        on = not setup.offline(self.game)
        try:
            setup.play_offline(self.game, on)
        except OSError as error:
            log.warning("offline mode: %s", error)
            return self.notice("NOT CHANGED", "Windows does not let this program write into your game folder. Start it as administrator.")
        self.home()
        self.choose(3)
        if self.running:
            self.notice("OFFLINE MODE IS " + ("ON" if on else "OFF"), "The game is open now. This counts from the next time you start it.")
        elif on:
            self.notice("OFFLINE MODE IS ON", "The game does not connect any more, so you don't wait for it. It shows one message about the network "
                        "when it starts: press OK.\n\nYour friends can't join you until you switch this off again.", kind="done")

    def start_game(self):
        if self.running:
            return self.notice("PES 2019 IS RUNNING", "The game is already open. Go to its Online page.")
        self.stop_watch()                                     # its helper takes over our place on the friend network
        windows.start_game(self.game)
        self.root.iconify()

    def code(self):
        return self.book.code(my_address(self.book.key))

    def copy_code(self):
        if windows.Clipboard().copy(self.code()):
            self.notice("YOUR FRIEND CODE IS COPIED", "Paste it to your friends in any chat.\nThey copy it and choose Join in the game.", kind="done")
        else:
            self.notice("NOT COPIED", "Another program is using the clipboard. Try again.")

    def add_friend(self):
        if self.running:
            return self.notice("ADD THEM IN THE GAME", "The game is open: copy your friend's code and choose Join on the Online page. It is saved there.")
        code = read_code(windows.Clipboard().paste())
        if not code:
            return self.notice("NO FRIEND CODE COPIED", "Copy the code your friend sent you. It starts with PES19- and may be inside a longer message. "
                               "Then press here again.")
        if code[0] == my_address(self.book.key):
            return self.notice("THAT IS YOUR OWN CODE", "Send it to your friend, and copy the one they send you.")
        new = self.book.add(*code)
        self.show_friend(new)

    def show_friend(self, new):
        self.first = 0
        self.show("friends")
        if new:
            self.notice("FRIEND SAVED", "Their name appears as soon as they are online for the first time.", kind="done")
        else:
            self.notice("ALREADY IN YOUR LIST", "You have this friend. Choose Join in the game to play with them.")

    def listed(self):
        known = {address: at for address, _, at in (self.watch.rows if self.watch else [])}
        rows = [(a, n, known.get(a) or presence.State()) for a, n in self.book.known.items()]
        return sorted(rows, key=lambda row: (presence.ORDER.index(row[2].state), row[1].casefold()))

    def friends(self):
        self.page = "friends"
        self.clear()
        self.frame()
        rows = self.rows = self.listed()
        self.first = max(0, min(self.first, len(rows) - SHOWN))
        x, y, w = 60, 140, 880
        online = sum(at.state != presence.OFFLINE for _, _, at in rows)
        self.panel(x, y, w, 40, NAVY, 8, corners=(True, True, False, False))
        self.text(x + 24, y + 20, "FRIENDS", 19, "#8fb6e6", "bold", "w")
        self.text(x + w - 24, y + 20, f"{len(rows)} SAVED" + ("" if self.running else f"   {online} ONLINE"), 15, PALE, "bold", "e")
        self.panel(x, y + 40, w, SHOWN * 44, "#2c3032")
        if not rows:
            self.text(x + w / 2, y + 150, "NO FRIENDS YET", 24, WHITE, "bold", "center")
            self.text(x + w / 2, y + 190, "Copy the code a friend sent you, then press the button below.\n"
                      "Friends who join you in the game are saved here by themselves.", 17, PALE, anchor="center", justify="center")
        for i, row in enumerate(rows[self.first:self.first + SHOWN]):
            self.friend_row(x, y + 40 + i * 44, w, i, *row)
        if len(rows) > SHOWN:
            length = SHOWN * 44 * SHOWN / len(rows)
            self.panel(x + w - 6, y + 40 + self.first * 44 * SHOWN / len(rows), 6, length, CYAN, 3)
        self.bar(x, y + 40 + SHOWN * 44, w, 48, "+  ADD A FRIEND: PASTE THEIR CODE", self.add_friend)
        self.choose(0)

    def friend_row(self, x, y, w, i, address, name, at):
        def draw(chosen, tag):
            self.panel(x, y, w - 8, 43, BLUE if chosen else PAPER if i % 2 == 0 else "#dfe4e6", tag=tag)
            color = GREY if self.running else STATE_COLOR[at.state]
            self.put(x + 22, y + 15, ("dot", color, chosen), lambda: look.box((self.px(14), self.px(14)), WHITE if chosen and color == GREY else color, self.px(7)), tag)
            self.text(x + 52, y + 22, name, 19, WHITE if chosen else INK, "bold", "w", tag=tag)
            state = "SEE JOIN IN THE GAME" if self.running else STATE_TEXT[at.state]
            self.text(x + w - 32, y + 22, state, 15, WHITE if chosen else INK if at.state != presence.OFFLINE else GREY, "bold", "e", tag=tag)
        self.add(x, y, w - 8, 43, draw, lambda: self.friend(address, name))

    def friend(self, address, name):
        self.notice(name, "Join this friend in the game: Online, then Join.\n\nRemoved friends can't enter your rooms any more, "
                    "until you add them again.", (("BACK", None), ("REMOVE", lambda: self.remove(address))))

    def remove(self, address):
        if self.running:
            return self.notice("CLOSE THE GAME FIRST", "While PES 2019 is running, the list can't be changed here.")
        self.book.forget(address)
        self.show("friends")

    def remove_chosen(self):
        if self.page == "friends" and not self.layers and self.at < len(self.items) - 1:
            self.press()

    def scroll(self, step):
        if 0 <= self.first + step <= len(self.book.known) - SHOWN:
            self.first += step
            at = self.at
            self.friends()
            self.choose(at)

    def options(self):
        self.page = "options"
        self.clear()
        self.frame()
        rows = (("YOUR NAME", self.book.name, self.rename),
                ("AUTOMATIC UPDATES", "ON: installed after you close the game" if self.book.updates else "OFF", self.switch_updates),
                ("CHECK FOR UPDATES", f"You have version {self.version()}", self.check_updates),
                ("NEW FRIEND CODE", "For when strangers have your code", self.new_code),
                ("GAME FOLDER", os.path.dirname(self.game), lambda: os.startfile(os.path.dirname(self.game))),
                ("UNINSTALL", "Your game becomes exactly as it was", self.ask_uninstall))
        x, y, w = 160, 160, 680
        self.panel(x, y, w, 44, NAVY, 8, corners=(True, True, False, False))
        self.text(x + 24, y + 22, "OPTIONS", 19, "#8fb6e6", "bold", "w")
        for i, (label, value, action) in enumerate(rows):
            self.option(x, y + 44 + i * ROW, w, label, value, action, i, i == len(rows) - 1)
        self.choose(0)

    def option(self, x, y, w, label, value, action, i, last):
        value = value if len(value) < 46 else value[:14] + "..." + value[-28:]

        def draw(chosen, tag):
            color = (RED if label == "UNINSTALL" else BLUE) if chosen else PAPER if i % 2 == 0 else "#dfe4e6"
            self.panel(x, y, w, ROW - 1, color, 8 if last else 0, corners=(False, False, True, True), tag=tag)
            self.text(x + 24, y + ROW / 2, label, 19, WHITE if chosen else INK, "bold", "w", tag=tag)
            self.text(x + w - 24, y + ROW / 2, value, 16, WHITE if chosen else GREY, anchor="e", tag=tag)
        self.add(x, y, w, ROW - 1, draw, action)

    def closed_game(self):
        """These need the game closed, because its helper uses the same files."""
        if self.running:
            self.notice("CLOSE THE GAME FIRST", "PES 2019 is running. Close it, then try again.")
        return not self.running

    def switch_updates(self):
        if self.closed_game():
            self.book.allow_updates(not self.book.updates)
            self.options()
            self.choose(1)

    def rename(self):
        if self.closed_game():
            def save():
                self.book.rename(self.typed or self.book.name)
                self.options()
            self.notice("YOUR NAME", "Your friends see this name in the game.", (("SAVE", save), ("BACK", None)), entry=self.book.name)

    def new_code(self):
        if self.closed_game():
            self.notice("MAKE A NEW FRIEND CODE?", "The old code stops working for everyone who is not in your list yet. Your saved friends can still join you.",
                        (("BACK", None), ("NEW CODE", lambda: (self.book.new_code(), self.copy_code()))))

    def ask_uninstall(self):
        if self.closed_game():
            self.keep.set(True)
            self.notice("UNINSTALL THE MOD?", "The Online page becomes Konami's old one again, and your game folder is exactly as before.",
                        (("BACK", None), ("UNINSTALL", self.uninstall)), extra="Keep my friends and my code for next time")

    def uninstall(self):
        self.stop_watch()
        self.progress("UNINSTALLING")
        keep = self.keep.get()                                # Tk may only be asked from here, not from the worker
        self.work(lambda: setup.uninstall(self.game, keep), self.uninstalled)

    def uninstalled(self, result):
        if self.failed(result, self.enter):
            return
        self.book = None
        self.clear()
        self.page = "gone"
        self.frame(("NOT INSTALLED", GREY), tabs=False)
        self.notice("THE MOD IS REMOVED", "Your game is as it was before." + (f"\n\nSafety copies of your edited players are still in:\n{result}" if result else ""),
                    (("CLOSE", self.close), ("INSTALL AGAIN", self.welcome)), "done")

    # --- in the background ----------------------------------------------

    def work(self, job, then):
        """Run job beside the window, then hand its result (or the exception) to then."""
        self.busy = self.busy or then != self.found

        end = time.monotonic() + (0.9 if self.canvas.find_withtag("progress") else 0)              # long enough to be seen

        def run():
            try:
                result = job()
            except Exception as error:
                result = error
            time.sleep(max(0, end - time.monotonic()))
            self.done.put((then, result))
        threading.Thread(target=run, daemon=True).start()

    def tick(self):
        try:
            then, result = self.done.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            then(result)
        self.beat = getattr(self, "beat", 0) + 1
        if self.beat % 15 == 0 and not self.busy:
            self.look_around()
        self.later["tick"] = self.root.after(100, self.tick)

    def look_around(self):
        """The game may have started or ended, and friends come and go."""
        if self.news and not self.layers and self.page != "gone":
            return self.tell_news()
        running = windows.game_running()
        if running != self.running:
            self.running = running
            if self.book:
                self.stop_watch()
                if not running:
                    self.book = setup.friends_of(self.game)          # the game may have added some
                    self.start_watch()
                if not self.layers:
                    self.show(self.page)
        elif self.page == "friends" and not self.layers and self.listed() != self.rows:
            at = self.at
            self.friends()
            self.choose(at)

    def start_watch(self):
        self.stop_watch()
        if self.watching and not self.running:
            self.watch = Watch(self.book)

    def stop_watch(self):
        if self.watch:
            self.watch.stop()
            self.watch = None

    def close(self):
        self.root.withdraw()
        for timer in self.later.values():
            self.root.after_cancel(timer)
        self.stop_watch()
        self.root.destroy()


def main(game="", update=False):
    game = game or windows.find_game(os.path.dirname(sys.executable)) or windows.find_game(os.getcwd())
    if windows.FROZEN and setup.installed_version(game) > windows.file_version(sys.executable):
        # The mod has updated itself since this file was loaded: open that one, it knows more.
        return subprocess.Popen([os.path.join(os.path.dirname(game), setup.FOLDER, setup.PROGRAM)], env=windows._clean_start())
    window = Window(game, update_now=update)
    window.root.mainloop()
