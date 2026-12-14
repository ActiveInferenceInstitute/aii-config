"""Inspect a profile or discover manuscript sources in explicit Git checkouts."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from jsonschema import ValidationError

from .audit import audit
from .index import index
from .profile import read, schema, validate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("schema", help="emit the installed JSON Schema")
    for name in ("check", "verify", "audit", "index"):
        cmd = commands.add_parser(name)
        if name in ("check", "verify"):
            cmd.add_argument("profile", type=Path)
        if name != "check":
            cmd.add_argument("roots", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        if args.command == "index":
            result = index(args.roots)
        elif args.command == "audit":
            result = audit(args.roots)
        elif args.command == "schema":
            result = schema()
        else:
            result = validate(read(args.profile.read_bytes()), getattr(args, "roots", None))
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except ValidationError as e:
        print(f"aii-config: {e.json_path} violates {e.validator}", file=sys.stderr)
        return 2
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        AttributeError,
        subprocess.CalledProcessError,
    ) as e:
        print(f"aii-config: {e}", file=sys.stderr)
        return 2
    return 0
