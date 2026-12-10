# TEMPORARY – replace with Person 3's module (guidance/). Returns fixed text, clearly labelled placeholder.
"""Placeholder guidance: no Azure AI Search or Azure OpenAI, no real DDA citation."""


def explain(finding: dict) -> dict:
    return {
        "text": f"[PLACEHOLDER] {finding['detail']}. The real explanation with a DDA guideline citation "
        "comes from Person 3's guidance module.",
        "citations": [{"source": "placeholder", "section": None, "text": "No DDA guideline retrieved (placeholder)."}],
    }


def draft_correction(finding: dict, pack: dict) -> dict:
    files = ", ".join(finding["documents"]) or "the pack"
    return {
        "subject": f"[PLACEHOLDER] Correction needed: {finding['type']} ({finding['field']})",
        "body": f"[PLACEHOLDER DRAFT – for review, not sent]\n\nPlease check {files}: {finding['detail']}.\n\n"
        "The real draft comes from Person 3's guidance module.",
        "to": "placeholder@example.invalid",
    }
