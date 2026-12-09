"""Run the rules from the repo root.

    python -m rules                      check every pack, write data/findings*/
    python -m rules data/extracted/pack_02_unit_mismatch.json   check one file, print it
"""

import json
import sys
from pathlib import Path

from .engine import check_pack, diff_results, replace_document

ROOT = Path(__file__).resolve().parent.parent
EXTRACTED = ROOT / "data" / "extracted"
EXTRACTED_REPLACEMENTS = ROOT / "data" / "extracted_replacements"
FINDINGS = ROOT / "data" / "findings"
FINDINGS_REPLACEMENTS = ROOT / "data" / "findings_replacements"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _summary(result) -> str:
    lines = [f"{result.pack_id}: {result.status.upper()} "
             f"({result.blocker_count} blocker, {result.warning_count} warning, "
             f"{len(result.review_items)} to confirm)"]
    for f in result.findings:
        flag = " [confirm]" if f.needs_review else ""
        lines.append(f"  {f.rule_id:<3} {f.severity:<7} {f.detail}{flag}")
    return "\n".join(lines)


def run_all() -> None:
    for path in sorted(EXTRACTED.glob("*.json")):
        pack = _load(path)
        result = check_pack(pack)
        _write(FINDINGS / path.name, result.model_dump())
        print(_summary(result))

        replacement = EXTRACTED_REPLACEMENTS / path.name
        if replacement.exists():
            new_pack = pack
            for doc in _load(replacement)["documents"]:
                new_pack = replace_document(new_pack, doc)
            after = check_pack(new_pack)
            diff = diff_results(result, after)
            _write(FINDINGS_REPLACEMENTS / path.name,
                   {"result": after.model_dump(), "diff": diff.model_dump()})
            print(f"  after replacement -> {after.status.upper()}; "
                  f"cleared {diff.cleared or '-'}; opened {diff.opened or '-'}")
            for f in after.findings:
                print(f"    {f.rule_id:<3} {f.severity:<7} {f.detail}")
    print(f"\nWrote {FINDINGS.relative_to(ROOT)} and {FINDINGS_REPLACEMENTS.relative_to(ROOT)}")


def main(argv) -> None:
    if not argv:
        run_all()
        return
    for arg in argv:
        print(_summary(check_pack(_load(Path(arg)))))


if __name__ == "__main__":
    main(sys.argv[1:])
