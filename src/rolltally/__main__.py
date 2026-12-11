"""Run the paper-recovery intake and accounts workstation."""
import argparse
import json
from pathlib import Path
import sys

from .archives import Ledger
from .station import COMMANDS, bench, demo, fuzz, read_json, run, server


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='var/receiving.sqlite')
    actions = parser.add_subparsers(dest='command', required=True)
    for name in COMMANDS:
        action = actions.add_parser(name)
        action.add_argument('--input', type=Path)
    actions.add_parser('demo')
    measure = actions.add_parser('bench')
    measure.add_argument('--rows', type=int, default=239)
    measure.add_argument('--repeat', type=int, default=4)
    replay = actions.add_parser('fuzz')
    replay.add_argument('--rounds', type=int, default=32)
    replay.add_argument('--seed', type=int, default=1581)
    service = actions.add_parser('serve')
    service.add_argument('--host', default='127.0.0.1')
    service.add_argument('--port', type=int, default=22320)
    args = parser.parse_args(argv)
    ledger = Ledger(args.db)
    try:
        if args.command == 'serve':
            with server(args.host, args.port, ledger) as workbench:
                try:
                    workbench.serve_forever(poll_interval=.1)
                except KeyboardInterrupt:
                    pass
            return
        if args.command == 'demo':
            response = demo(ledger)
        elif args.command == 'bench':
            response = bench(ledger, args.rows, args.repeat)
        elif args.command == 'fuzz':
            response = fuzz(ledger, args.rounds, args.seed)
        else:
            text = args.input.read_text(encoding='utf-8') if args.input else sys.stdin.read()
            response = run(ledger, args.command, read_json(text))
        print(json.dumps(response, sort_keys=True))
    except (ValueError, TypeError, OSError, KeyError) as failure:
        parser.exit(2, f'rolltally: {failure}\n')


if __name__ == '__main__':
    main()
