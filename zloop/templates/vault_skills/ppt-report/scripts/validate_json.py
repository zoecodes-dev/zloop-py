"""report-data JSON을 report-schema.json으로 검증. 실패 시 exit 1.

사용: python validate_json.py <data.json> [<data2.json> ...]
"""
import json
import sys
from pathlib import Path

import jsonschema

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "report-schema.json"


def main(paths):
    if not paths:
        print("usage: python validate_json.py <data.json> [...]", file=sys.stderr)
        return 2
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft7Validator(schema)
    failed = False
    for p in paths:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
        if errors:
            failed = True
            print(f"FAIL {p}")
            for e in errors:
                loc = "/".join(str(x) for x in e.absolute_path) or "(root)"
                print(f"  - {loc}: {e.message}")
        else:
            print(f"OK   {p}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
