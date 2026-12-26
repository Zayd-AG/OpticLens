"""CLI for offline collection, replay and status."""

import argparse
import json
import logging
from pathlib import Path

from .collector import EdgeStore, ingest_file, publish_due
from .vendors import VENDOR_A, VENDOR_B, VENDOR_REFERENCE


def main() -> None:
    parser = argparse.ArgumentParser(description="OptiTrace durable edge collector")
    parser.add_argument("--db", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest")
    ingest.add_argument("--vendor", choices=[VENDOR_A, VENDOR_B, VENDOR_REFERENCE], required=True)
    ingest.add_argument("--file", type=Path, required=True)
    publish = sub.add_parser("publish")
    publish.add_argument("--bootstrap", default="localhost:19092")
    publish.add_argument("--topic", default="measurements.raw.v1")
    publish.add_argument("--batch-size", type=int, default=100)
    publish.add_argument("--timeout", type=float, default=10.0)
    publish.add_argument("--test-crash-after-ack", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("status")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "publish" and (args.batch_size < 1 or args.timeout <= 0):
        parser.error("batch-size and timeout must be positive")
    store = EdgeStore(args.db)
    try:
        if args.command == "ingest":
            result = ingest_file(store, args.file, args.vendor)
        elif args.command == "publish":
            result = publish_due(store, args.bootstrap, args.batch_size, args.timeout,
                                 args.test_crash_after_ack, args.topic)
        else:
            result = store.counts()
        print(json.dumps(result, sort_keys=True))
    finally:
        store.close()


if __name__ == "__main__":
    main()
