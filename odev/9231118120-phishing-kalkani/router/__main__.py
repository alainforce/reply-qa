"""CLI:  python3 -m router "Bu SMS sahte mi?"   [--rules-only] [--model ID]"""

import argparse
import json
import sys

from .core import route_with_trace


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python3 -m router")
    ap.add_argument("question", nargs="*")
    ap.add_argument("--rules-only", action="store_true", help="never call the LLM layer")
    ap.add_argument("--model", help="OpenRouter model id for the LLM layer")
    ap.add_argument("--trace", action="store_true", help="also print which layer decided")
    a = ap.parse_args()
    kw = {"llm": None} if a.rules_only else {}
    resp, trace = route_with_trace(" ".join(a.question), model=a.model, **kw)
    print(json.dumps(resp, ensure_ascii=False, indent=2))
    if a.trace:
        print(json.dumps(trace, ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    main()
