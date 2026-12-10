"""Teammates' modules: the real one when its folder exists in the repo, otherwise the placeholder.

    checks/   (Person 2): from checks import run_checks
    guidance/ (Person 3): from guidance import explain, draft_correction

Only a folder in this repo counts, so an unrelated installed package with the same name (e.g. PyPI `guidance`)
is never picked up. An import error inside a teammate's folder is raised, not hidden behind a placeholder.
"""
import importlib

from api.config import REPO_ROOT
from api.placeholders import checks_placeholder, guidance_placeholder

FINDING_TYPES = ("missing_document", "mismatch", "outdated_revision")
FINDING_KEYS = ("finding_id", "type", "field", "documents", "values", "detail", "needs_review")


def _load(name: str, placeholder):
    if (REPO_ROOT / name).is_dir() or (REPO_ROOT / f"{name}.py").is_file():
        return importlib.import_module(name), name
    return placeholder, "placeholder"


_checks, CHECKS_IMPL = _load("checks", checks_placeholder)
_guidance, GUIDANCE_IMPL = _load("guidance", guidance_placeholder)


class ContractError(RuntimeError):
    """A teammate's module returned something that doesn't match the interface in api/README.md."""


def _require(result, keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if not isinstance(result, dict) or k not in result]
    if missing:
        raise ContractError(f"{where} returned {result!r}, missing {missing}")


def run_checks(pack: dict) -> list[dict]:
    findings = _checks.run_checks(pack)
    ids = set()
    for finding in findings:
        _require(finding, FINDING_KEYS, f"{CHECKS_IMPL}.run_checks")
        fid = finding["finding_id"]
        problems = [
            msg for bad, msg in (
                (not isinstance(fid, str) or not fid, "finding_id must be a non-empty string"),
                (isinstance(fid, str) and fid in ids, "finding_id must be unique within one run (the re-check compares findings by it)"),
                (finding["type"] not in FINDING_TYPES, f"type must be one of {FINDING_TYPES}"),
                (not isinstance(finding["documents"], list), "documents must be a list"),
                (not isinstance(finding["values"], dict), "values must be a dict"),
                (not isinstance(finding["needs_review"], bool), "needs_review must be true or false"),
            ) if bad
        ]
        if problems:
            raise ContractError(f"{CHECKS_IMPL}.run_checks returned {finding!r}: {'; '.join(problems)}")
        ids.add(fid)
    return findings


def explain(finding: dict) -> dict:
    result = _guidance.explain(finding)
    _require(result, ("text", "citations"), f"{GUIDANCE_IMPL}.explain")
    return result


def draft_correction(finding: dict, pack: dict) -> dict:
    result = _guidance.draft_correction(finding, pack)
    _require(result, ("subject", "body", "to"), f"{GUIDANCE_IMPL}.draft_correction")
    return result
