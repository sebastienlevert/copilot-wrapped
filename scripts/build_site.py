"""Generate the static, data-free Pages entry point from the shared renderer."""

import argparse
import importlib.util
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "wrapped", ROOT / "skills" / "copilot-wrapped" / "scripts" / "wrapped.py")
wrapped = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wrapped)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the generated entry point is stale")
    args = parser.parse_args()
    outputs = {"index.html": wrapped.render(None), "demo.html": wrapped.render(wrapped.demo(2026), shareable=True)}
    for name, expected in outputs.items():
        destination = ROOT / "docs" / name
        if args.check:
            if not destination.exists() or destination.read_text(encoding="utf-8") != expected:
                print("Static site is stale. Run python scripts/build_site.py.", file=sys.stderr)
                return 1
        else:
            destination.parent.mkdir(exist_ok=True)
            destination.write_text(expected, encoding="utf-8")
    print("Static site matches the shared renderer." if args.check else "Generated static site and synthetic demo (no user data).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
