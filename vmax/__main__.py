from __future__ import annotations

import argparse

from . import backtest


def main() -> int:
    parser = argparse.ArgumentParser(prog="vmax-theta")
    subparsers = parser.add_subparsers(dest="command", required=True)
    replay = subparsers.add_parser("backtest", help="run the historical constellation replay")
    for action in backtest.build_parser()._actions:
        if action.dest == "help":
            continue
        kwargs = {
            "dest": action.dest,
            "default": action.default,
            "required": action.required,
            "help": action.help,
        }
        if action.option_strings:
            if action.type is not None:
                kwargs["type"] = action.type
            if action.choices is not None:
                kwargs["choices"] = action.choices
            replay.add_argument(*action.option_strings, **kwargs)
    subparsers.add_parser("live", help="reserved until a reviewed paper-live adapter exists")
    args = parser.parse_args()
    if args.command == "live":
        parser.error("live execution is intentionally disabled in VMAX v0.1")
    argv = []
    for key, value in vars(args).items():
        if key == "command" or value is None:
            continue
        flag = "--" + key.replace("_", "-")
        argv.extend((flag, str(value)))
    return backtest.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
