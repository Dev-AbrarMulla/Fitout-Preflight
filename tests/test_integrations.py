import types

import pytest

from api import integrations
from api.placeholders import checks_placeholder, guidance_placeholder

GOOD = {"finding_id": "mismatch:unit_number:noc.pdf", "type": "mismatch", "field": "unit_number",
        "documents": ["noc.pdf"], "values": {}, "detail": "d", "needs_review": False}


def test_placeholders_are_active_and_reported_by_health(client):
    assert (integrations.CHECKS_IMPL, integrations.GUIDANCE_IMPL) == ("placeholder", "placeholder")
    body = client.get("/health").json()
    assert (body["checks"], body["guidance"]) == ("placeholder", "placeholder")


def test_a_repo_folder_is_loaded_instead_of_the_placeholder(tmp_path, monkeypatch):
    (tmp_path / "teammate_mod").mkdir()
    (tmp_path / "teammate_mod" / "__init__.py").write_text("def run_checks(pack):\n    return []\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(integrations, "REPO_ROOT", tmp_path)
    module, impl = integrations._load("teammate_mod", checks_placeholder)
    assert impl == "teammate_mod" and module.run_checks({}) == []
    assert integrations._load("not_there", checks_placeholder) == (checks_placeholder, "placeholder")


def test_an_import_error_inside_a_teammate_folder_is_not_hidden(tmp_path, monkeypatch):
    (tmp_path / "broken_mod").mkdir()
    (tmp_path / "broken_mod" / "__init__.py").write_text("import a_package_that_does_not_exist\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(integrations, "REPO_ROOT", tmp_path)
    with pytest.raises(ModuleNotFoundError):
        integrations._load("broken_mod", checks_placeholder)


@pytest.mark.parametrize("bad", [
    [GOOD, GOOD],  # duplicate finding_id
    [{**GOOD, "finding_id": ""}],
    [{**GOOD, "finding_id": ["x"]}],
    [{**GOOD, "type": "spelling"}],
    [{**GOOD, "documents": "noc.pdf"}],
    [{**GOOD, "needs_review": "no"}],
    [{k: v for k, v in GOOD.items() if k != "detail"}],
])
def test_bad_check_results_fail_loudly(monkeypatch, bad):
    monkeypatch.setattr(integrations, "_checks", types.SimpleNamespace(run_checks=lambda pack: bad))
    with pytest.raises(integrations.ContractError):
        integrations.run_checks({"documents": []})


def test_bad_guidance_results_fail_loudly(monkeypatch):
    fake = types.SimpleNamespace(explain=lambda f: {"text": "x"}, draft_correction=lambda f, p: "not a dict")
    monkeypatch.setattr(integrations, "_guidance", fake)
    with pytest.raises(integrations.ContractError):
        integrations.explain(GOOD)
    with pytest.raises(integrations.ContractError):
        integrations.draft_correction(GOOD, {"documents": []})


def test_placeholder_guidance_is_clearly_labelled_and_cannot_be_delivered():
    explanation = integrations.explain(GOOD)
    draft = integrations.draft_correction(GOOD, {"documents": []})
    assert explanation["text"].startswith("[PLACEHOLDER]")
    assert explanation["citations"][0]["source"] == "placeholder"
    assert draft["subject"].startswith("[PLACEHOLDER]") and "not sent" in draft["body"]
    assert draft["to"].endswith(".invalid")  # reserved domain: can never receive mail
    assert guidance_placeholder.explain is integrations._guidance.explain
