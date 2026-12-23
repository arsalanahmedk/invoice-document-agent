"""Invoice extraction to a strict schema.

Local mode (default, no key): PDF text via pypdf + labelled-field rules.
This is honest rule-based parsing, not OCR and not an LLM.
Optional: if a Gemini key is available (Settings panel, held in server
memory only, or the GEMINI_API_KEY environment variable), extraction is
sent to Gemini and the result is schema-checked; any failure falls back
to local parsing and the method is labelled on the document.
"""
import io
import json
import re

import httpx

from .settings import GEMINI_MODEL_URL

FIELDS = ["vendor", "invoice_no", "issue_date", "due_date", "po_reference",
          "currency", "subtotal", "tax", "tax_rate", "total"]

_NUM = r"[-+]?[\d,]+(?:\.\d{1,2})?"


def _num(s):
    if s is None:
        return None
    try:
        return round(float(str(s).replace(",", "").replace("$", "").replace("€", "").strip()), 2)
    except ValueError:
        return None


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _search(patterns, text, flags=re.IGNORECASE):
    for pat in patterns:
        m = re.search(pat, text, flags)
        if m:
            return m.group(1).strip()
    return None


def extract_local(text: str) -> dict:
    """Rule-based extraction. Returns fields + per-field confidence."""
    conf = {}
    out = {}

    out["vendor"] = _search([r"Vendor:\s*(.+)"], text)
    if out["vendor"]:
        conf["vendor"] = 0.98
    else:  # compact layout: vendor is the first non-empty line
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), None)
        if first and first.upper() != "INVOICE":
            out["vendor"] = first
            conf["vendor"] = 0.85

    out["invoice_no"] = _search(
        [r"Invoice\s*(?:No\.?|#|Number)\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9\-/]*)"], text)
    conf["invoice_no"] = 0.98 if out["invoice_no"] else 0.0

    out["issue_date"] = _search(
        [r"Issue Date:\s*(\d{4}-\d{2}-\d{2})",
         r"(?<!Due )(?:^|\n)Date:\s*(\d{4}-\d{2}-\d{2})"], text)
    out["due_date"] = _search(
        [r"Due Date:\s*(\d{4}-\d{2}-\d{2})", r"Due:\s*(\d{4}-\d{2}-\d{2})"], text)
    conf["issue_date"] = 0.97 if out["issue_date"] else 0.0
    conf["due_date"] = 0.97 if out["due_date"] else 0.0

    out["po_reference"] = _search(
        [r"PO Reference:\s*(PO-[A-Za-z0-9\-]+)", r"\bPO:\s*(PO-[A-Za-z0-9\-]+)"], text)
    conf["po_reference"] = 0.97 if out["po_reference"] else 0.0

    cur = _search([r"Currency:\s*([A-Z]{3})"], text)
    if not cur:
        cur = "EUR" if "€" in text or re.search(r"\bEUR\b", text) else \
              "USD" if "$" in text else None
        conf["currency"] = 0.8 if cur else 0.0
    else:
        conf["currency"] = 0.98
    out["currency"] = cur

    out["subtotal"] = _num(_search([rf"Subtotal:\s*[$€]?\s*({_NUM})"], text))
    conf["subtotal"] = 0.98 if out["subtotal"] is not None else 0.0

    tax_m = re.search(rf"(?:Tax|VAT)\s*(?:\(([\d.]+)%\))?\s*:\s*[$€]?\s*({_NUM})",
                      text, re.IGNORECASE)
    if tax_m:
        out["tax_rate"] = float(tax_m.group(1)) if tax_m.group(1) else None
        out["tax"] = _num(tax_m.group(2))
        conf["tax"] = 0.98
        conf["tax_rate"] = 0.98 if out["tax_rate"] is not None else 0.0
    else:
        out["tax"] = None
        out["tax_rate"] = None
        conf["tax"] = 0.0
        conf["tax_rate"] = 0.0

    out["total"] = _num(_search(
        [rf"^\s*(?:Total Due|Grand Total|Total)\s*:\s*[$€]?\s*({_NUM})"],
        text, flags=re.IGNORECASE | re.MULTILINE))
    conf["total"] = 0.98 if out["total"] is not None else 0.0

    items = []
    for m in re.finditer(
            rf"^[-•]?\s*(.+?)\s*\|\s*Qty\s*([\d.]+)\s*\|\s*Unit\s*[$€]?\s*({_NUM})"
            rf"\s*\|\s*Amount\s*[$€]?\s*({_NUM})", text, re.IGNORECASE | re.MULTILINE):
        items.append({"description": m.group(1).strip(),
                      "quantity": float(m.group(2)),
                      "unit_price": _num(m.group(3)), "amount": _num(m.group(4))})
    if not items:
        for m in re.finditer(
                rf"^(.+?)\s*[—-]\s*([\d.]+)\s*[×x]\s*[$€]?\s*({_NUM})\s*=\s*[$€]?\s*({_NUM})",
                text, re.MULTILINE):
            desc = m.group(1).strip()
            if desc.lower() in ("items", "line items"):
                continue
            items.append({"description": desc, "quantity": float(m.group(2)),
                          "unit_price": _num(m.group(3)), "amount": _num(m.group(4))})
    out["line_items"] = items
    conf["line_items"] = 0.95 if items else 0.0

    out["_confidence"] = conf
    out["_method"] = "local-rules"
    return out


def extract_gemini(text: str, api_key: str) -> dict:
    """Optional Gemini extraction. Raises on any failure; caller falls back."""
    prompt = (
        "Extract this invoice to JSON with keys: vendor, invoice_no, issue_date "
        "(YYYY-MM-DD), due_date, po_reference, currency, subtotal, tax, tax_rate, "
        "total, line_items (list of {description, quantity, unit_price, amount}). "
        "Use null for missing values. Return JSON only.\n\n" + text)
    resp = httpx.post(
        GEMINI_MODEL_URL,
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json"}},
        headers={"x-goog-api-key": api_key}, timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    raw = payload["candidates"][0]["content"]["parts"][0]["text"]
    data = json.loads(raw)
    out = {f: data.get(f) for f in FIELDS}
    for f in ("subtotal", "tax", "tax_rate", "total"):
        out[f] = _num(out[f]) if out[f] is not None else None
    out["line_items"] = data.get("line_items") or []
    out["_confidence"] = {f: 0.9 for f in FIELDS}
    out["_method"] = "gemini"
    return out


def extract(text: str, api_key=None) -> dict:
    """Gemini when a key is supplied, local rules otherwise. Any Gemini
    failure falls back to local parsing, labelled on the document."""
    if api_key:
        try:
            return extract_gemini(text, api_key)
        except Exception:
            result = extract_local(text)
            result["_method"] = "local-rules (gemini fallback)"
            return result
    return extract_local(text)
