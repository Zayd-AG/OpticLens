"""Explicit offline station identity registration; every decision is audited."""
from __future__ import annotations

import argparse
from pathlib import Path

from services.edge.collector import EdgeStore


def main():
    parser=argparse.ArgumentParser(description='Manage the exact, factory-scoped edge identity registry')
    parser.add_argument('--store',type=Path,required=True,help='collector SQLite store')
    sub=parser.add_subparsers(dest='action',required=True)
    instrument=sub.add_parser('register-instrument')
    instrument.add_argument('--factory',required=True)
    instrument.add_argument('--instrument-id',required=True)
    instrument.add_argument('--actor',required=True)
    for action in ('register-alias','resolve-conflict'):
        command=sub.add_parser(action)
        command.add_argument('--factory',required=True)
        command.add_argument('--vendor',required=True)
        command.add_argument('--alias',required=True)
        command.add_argument('--instrument-id',required=True)
        command.add_argument('--actor',required=True)
    args=parser.parse_args()
    store=EdgeStore(args.store)
    try:
        if args.action=='register-instrument':
            result=store.identity.register_instrument(args.factory,args.instrument_id,actor=args.actor)
        elif args.action=='register-alias':
            result=store.identity.register(args.factory,args.vendor,args.alias,args.instrument_id,actor=args.actor)
        else:
            store.identity.resolve_conflict(args.factory,args.vendor,args.alias,args.instrument_id,actor=args.actor)
            result='conflict_resolved'
        print(result)
    finally:
        store.close()


if __name__=='__main__':
    main()
