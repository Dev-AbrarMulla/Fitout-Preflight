r"""One call for the backend: PDF in, handover document out.

From code:      from extraction.extract import extract_file
                doc = extract_file("uploads/noc.pdf")
                raw = {}
                doc = extract_file("uploads/noc.pdf", raw_out=raw)   # raw["raw"] = Azure's full answer
Command line:   python -m extraction.extract samples\packs\pack_01_clean\noc.pdf
"""
import json
import sys
from pathlib import Path

from extraction.analyze_one import analyze_file
from extraction.build_handover import convert_result


def extract_file(pdf_path, raw_out=None):
    """Send one PDF to Azure and return it in the handover format (same as one entry in "documents").

    Pass a dict as raw_out to also get Azure's full, unconverted answer in raw_out["raw"]
    (useful for checking what Azure actually returned when a value looks wrong).
    """
    raw = analyze_file(pdf_path)
    if raw_out is not None:
        raw_out["raw"] = raw
    return convert_result(raw, Path(pdf_path).name)


if __name__ == "__main__":
    print(json.dumps(extract_file(sys.argv[1]), indent=2))