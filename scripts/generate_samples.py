"""Generate the seeded sample invoices as PDFs + text files.

Usage: python scripts/generate_samples.py
Writes samples/sample-XX.pdf and samples/sample-XX.txt (fictional data,
including planted errors — see app/sample_data.py).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app.sample_data import SAMPLES, render_text

OUT = Path(__file__).resolve().parent.parent / "samples"


def make_pdf(path: Path, text: str):
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    c.setFillColorRGB(0.06, 0.09, 0.16)
    c.rect(0, height - 22 * mm, width, 22 * mm, stroke=0, fill=1)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(18 * mm, height - 14 * mm, "INVOICE")
    c.setFont("Helvetica", 9)
    c.drawRightString(width - 18 * mm, height - 14 * mm,
                      "Fictional sample — Invoice Exception Agent demo")
    c.setFillColorRGB(0.1, 0.12, 0.18)
    y = height - 36 * mm
    for line in text.splitlines():
        if line.strip().upper() == "INVOICE":
            continue
        bold = any(line.startswith(k) for k in
                   ("Vendor:", "Subtotal:", "Total", "Grand Total:", "Tax", "VAT"))
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10.5)
        c.drawString(18 * mm, y, line.replace("—", "-").replace("×", "x")
                     .replace("€", "EUR "))
        y -= 7 * mm
    c.setFont("Helvetica-Oblique", 8)
    c.setFillColorRGB(0.45, 0.5, 0.58)
    c.drawString(18 * mm, 16 * mm,
                 "Generated sample data. No real company, amount or payment.")
    c.showPage()
    c.save()


def main():
    OUT.mkdir(exist_ok=True)
    for sample_id, gt, _expected, style in SAMPLES:
        text = render_text(gt, style)
        (OUT / f"{sample_id}.txt").write_text(text)
        make_pdf(OUT / f"{sample_id}.pdf", text)
    print(f"Wrote {len(SAMPLES)} PDF + {len(SAMPLES)} TXT samples to {OUT}")


if __name__ == "__main__":
    main()
