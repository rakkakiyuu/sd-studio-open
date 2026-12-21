"""Compatibility entry point. The online installer no longer uses Inno or a local runtime."""
import argparse
import sys

from build_setup import main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--runtime-root")
    parser.add_argument("--iscc")
    legacy, args = parser.parse_known_args()
    if legacy.runtime_root or legacy.iscc:
        print("Deprecated --runtime-root and --iscc ignored. Building the online installer.", file=sys.stderr)
    sys.argv[1:] = args
    raise SystemExit(main())
