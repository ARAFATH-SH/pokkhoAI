"""Measure the peak memory of page-by-page OCR on a synthetic scanned PDF (dense pages: 24 lines of text each) (no database).

  uv run python scripts/measure_ocr_memory.py --pages 100 [--dpi 200]

Builds the PDF in one process, then reads it in a fresh process through PageSource and reports
the peak resident set size (VmHWM) of the process, of the Tesseract child, and their sum. Render's free plan has 512 MB
in total, so the budget for this step is 400 MB. Page text is never printed.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CHILD = r"""
import json, sys, time
sys.path.insert(0, sys.argv[1])
from app.documents.extraction import PageSource

def rss_mb():
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
def peak_mb():
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024

start, begin = rss_mb(), time.time()
samples, ocr_pages, chars = [], 0, 0
with PageSource(sys.argv[2], "application/pdf", sys.argv[4], int(sys.argv[3])) as source:
    total = source.page_count
    for number in range(1, total + 1):
        page = source.extract(number)
        ocr_pages += page.source_method == "ocr"
        chars += len(page.text)
        samples.append(rss_mb())
print(json.dumps({"pages": total, "ocr_pages": ocr_pages, "chars": chars, "start_rss_mb": round(start, 1),
                  "peak_rss_mb": round(peak_mb(), 1), "final_rss_mb": round(samples[-1], 1),
                  "growth_first_to_last_quarter_mb": round(samples[-1] - samples[total // 4], 1),
                  "seconds": round(time.time() - begin, 1)}))
"""


def tesseract_peak_mb(pdf: Path, dpi: int, languages: str) -> float:
    """Peak RSS of one Tesseract run on page 1 rendered at `dpi` (GNU time -v), 0.0 if unavailable."""
    import pymupdf

    with pymupdf.open(pdf) as document:
        image = pdf.with_suffix(".png")
        document[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False).save(image)
    run = subprocess.run(["/usr/bin/time", "-v", "tesseract", str(image), "stdout", "-l", languages],
                         capture_output=True, text=True)
    for line in run.stderr.splitlines():
        if "Maximum resident set size" in line:
            return round(int(line.split(":")[1]) / 1024, 1)
    return 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pages", type=int, default=100)
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--dense", type=int, default=22, help="filler text lines per scanned page")
    parser.add_argument("--languages", default="ben+eng", help="Tesseract languages (production: ben+eng)")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from tests.large_pdf import build_pdf

    with tempfile.TemporaryDirectory() as folder:
        pdf = Path(folder) / "scan.pdf"
        pdf.write_bytes(build_pdf(args.pages, scanned=set(range(1, args.pages + 1)), dense=args.dense))
        print(f"pdf: {pdf.stat().st_size / 1024 / 1024:.1f} MB", file=sys.stderr)
        result = subprocess.run([sys.executable, "-I", "-c", CHILD, str(ROOT), str(pdf), str(args.dpi), args.languages],
                                capture_output=True, text=True, check=True)
        report = json.loads(result.stdout)
        report["tesseract_peak_mb"] = tesseract_peak_mb(pdf, args.dpi, args.languages)
    # Tesseract runs as a child process, so its memory adds to the Python process's peak.
    report["combined_peak_mb"] = round(report["peak_rss_mb"] + report["tesseract_peak_mb"], 1)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
