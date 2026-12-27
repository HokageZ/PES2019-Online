"""One program, five jobs: setup window, helper beside the game, guard of the edited players,
putting itself in the place of an older version, and installing without a window (for tests)."""
import logging
import os
import sys


def main():
    args = sys.argv[1:]
    program = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(sys.argv[0])
    if args[:1] == ["--helper"] and args[2:] in ([], ["offline"]) and args[1:] and args[1].isdigit():
        from pes19 import helper
        return helper.main(program, int(args[1]), args[2:] == ["offline"])
    if args == ["--guard-edits"]:
        from pes19.edits import Edits
        data = os.path.join(os.path.dirname(program), "data")
        if os.path.isdir(data):
            logging.basicConfig(filename=os.path.join(data, "edits.log"), encoding="utf-8", level=logging.INFO,
                                format="%(asctime)s %(levelname)-7s %(message)s")
        return Edits(program).guard()
    from pes19 import setup
    if args[:1] == ["--update"] and len(args) == 2:
        logging.basicConfig(filename=os.path.join(os.path.dirname(args[1]), setup.FOLDER, "data", "update.log"), encoding="utf-8",
                            level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
        try:
            logging.info("updated" if setup.update(args[1]) else "nothing to update")
            return 0
        except (setup.Problem, OSError, ValueError) as error:
            logging.warning("not updated: %s", error)
            return 1
    try:
        if args[:1] == ["--install"] and len(args) == 3:
            setup.install(args[1], args[2])
            return 0
        if args[:1] == ["--uninstall"] and len(args) == 2:
            setup.uninstall(args[1])
            return 0
    except setup.Problem:
        return 1                                    # there is no window to show it in
    return setup.start()


if __name__ == "__main__":
    sys.exit(main())
