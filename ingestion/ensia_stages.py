"""Expose the V1 extraction, chunking and embedding commands on ENSIA."""

import argparse
import sys

from ingestion import chunking, embeddings
from ingestion.extraction import cli as extraction


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for module in (extraction, chunking, embeddings):
        module.add_command(commands).set_defaults(handler=module.main)
    args = parser.parse_args()
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
