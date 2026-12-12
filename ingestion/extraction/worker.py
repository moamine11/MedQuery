"""Isolated CPU page worker. The parent owns deadlines and checkpoint commits."""

from contextlib import redirect_stdout
import json
import math
import os
from pathlib import Path
import resource
import sys


def effective_dpi(width_pt, height_pt, requested, max_pixels):
    """Use the requested DPI when safe; otherwise choose a bounded render DPI."""
    if not (math.isfinite(width_pt) and math.isfinite(height_pt) and width_pt > 0 and height_pt > 0):
        raise ValueError("Invalid PDF page geometry")
    def fits(dpi):
        # Conservative extra pixel per dimension for raster rounding.
        return (math.ceil(width_pt * dpi / 72) + 1) * (math.ceil(height_pt * dpi / 72) + 1) <= max_pixels
    if fits(requested):
        return requested
    for dpi in range(min(requested - 1, 216), 99, -1):
        if fits(dpi):
            return dpi
    raise ValueError("Page exceeds raster pixel limit even at 100 DPI")


def main():
    # Keep the JSON protocol on a dedicated copy of fd 1. Python-level
    # redirect_stdout alone cannot capture native C-library diagnostics.
    sys.stdout.flush()
    with os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8") as protocol:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        with redirect_stdout(sys.stderr):
            request = json.load(sys.stdin)
            limit = request["profile"]["worker_memory_mib"] * 1024**2
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

            import pymupdf

            from .engines import PageEngines
            from .page import process_page
            path = Path(request["snapshot"])
            context = request["context"]
            with pymupdf.open(path) as document:
                if document.is_encrypted or document.page_count != request["expected_pages"]:
                    raise ValueError("PDF encryption or page tree does not match the validated inventory")
                page = document[context["physical_page"] - 1]
                profile = request["profile"]
                dpi = effective_dpi(page.rect.width, page.rect.height, profile["dpi"], profile["max_pixels"])
                record = process_page(PageEngines(path, context["physical_page"], page,
                                                  {**profile, "dpi": dpi}, request["tools"]), context)
                if dpi != profile["dpi"]:
                    record["adaptive_raster"] = {"requested_dpi": profile["dpi"], "effective_dpi": dpi,
                                                 "max_pixels": profile["max_pixels"],
                                                 "reason": "oversized_page_pixel_budget"}
            protocol.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            protocol.flush()


if __name__ == "__main__":
    main()
