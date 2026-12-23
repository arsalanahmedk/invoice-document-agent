"""Validation rules. Each issue: {code, field, message}. Any issue routes
the document to the human exception queue; none auto-approves it."""
from datetime import date

from .sample_data import KNOWN_VENDORS, PURCHASE_ORDERS

TOL = 0.02


def _issue(code, field, message):
    return {"code": code, "field": field, "message": message}


def _close(a, b, tol=TOL):
    return a is not None and b is not None and abs(a - b) <= tol


def validate(fields: dict, existing: list, self_id=None) -> list:
    """existing: other documents' field dicts (for duplicate detection)."""
    issues = []
    f = fields

    for req in ("vendor", "invoice_no", "issue_date", "total", "currency"):
        if not f.get(req) and f.get(req) != 0:
            issues.append(_issue("MISSING_FIELD", req, f"Required field '{req}' not found"))

    items = f.get("line_items") or []
    if items and f.get("subtotal") is not None:
        line_sum = round(sum(i.get("amount") or 0 for i in items), 2)
        if not _close(line_sum, f["subtotal"]):
            issues.append(_issue(
                "LINE_SUM_MISMATCH", "subtotal",
                f"Line items sum to {line_sum:,.2f} but subtotal is {f['subtotal']:,.2f}"))
    for i in items:
        if i.get("quantity") is not None and i.get("unit_price") is not None \
                and not _close(round(i["quantity"] * i["unit_price"], 2), i.get("amount")):
            issues.append(_issue(
                "LINE_MATH_MISMATCH", "line_items",
                f"'{i.get('description')}' qty × unit price ≠ line amount"))
            break

    if f.get("tax") is None:
        issues.append(_issue("MISSING_TAX", "tax", "No tax/VAT line on the invoice"))
    elif f.get("tax_rate") is not None and f.get("subtotal") is not None:
        expected_tax = round(f["subtotal"] * f["tax_rate"] / 100, 2)
        if not _close(expected_tax, f["tax"]):
            issues.append(_issue(
                "TAX_CALC_MISMATCH", "tax",
                f"Tax at {f['tax_rate']:g}% of subtotal should be {expected_tax:,.2f}, "
                f"invoice shows {f['tax']:,.2f}"))

    if f.get("subtotal") is not None and f.get("total") is not None:
        expected_total = round(f["subtotal"] + (f.get("tax") or 0), 2)
        if not _close(expected_total, f["total"]):
            issues.append(_issue(
                "TOTAL_MISMATCH", "total",
                f"Subtotal + tax = {expected_total:,.2f} but total is {f['total']:,.2f}"))

    if f.get("vendor") and f["vendor"] not in KNOWN_VENDORS:
        issues.append(_issue("UNKNOWN_VENDOR", "vendor",
                             f"'{f['vendor']}' is not on the approved vendor list"))

    po_ref = f.get("po_reference")
    if not po_ref:
        issues.append(_issue("MISSING_PO", "po_reference", "No purchase order reference"))
    elif po_ref not in PURCHASE_ORDERS:
        issues.append(_issue("PO_NOT_FOUND", "po_reference",
                             f"{po_ref} does not exist in the PO register"))
    else:
        po = PURCHASE_ORDERS[po_ref]
        if f.get("vendor") and po["vendor"] != f["vendor"]:
            issues.append(_issue(
                "PO_VENDOR_MISMATCH", "po_reference",
                f"{po_ref} was issued to {po['vendor']}, invoice is from {f['vendor']}"))
        if f.get("currency") and po["currency"] != f["currency"]:
            issues.append(_issue(
                "PO_CURRENCY_MISMATCH", "currency",
                f"{po_ref} is in {po['currency']}, invoice is in {f['currency']}"))
        if f.get("total") is not None and not _close(po["amount"], f["total"], tol=0.5):
            issues.append(_issue(
                "PO_AMOUNT_MISMATCH", "total",
                f"{po_ref} amount is {po['amount']:,.2f} {po['currency']}, "
                f"invoice total is {f['total']:,.2f}"))

    for other in existing:
        if self_id is not None and other.get("_doc_id") == self_id:
            continue
        if f.get("vendor") and f.get("invoice_no") \
                and other.get("vendor") == f["vendor"] \
                and other.get("invoice_no") == f["invoice_no"]:
            issues.append(_issue(
                "DUPLICATE_INVOICE", "invoice_no",
                f"Invoice {f['invoice_no']} from {f['vendor']} was already processed"))
            break

    def _d(s):
        try:
            return date.fromisoformat(s) if s else None
        except ValueError:
            return None

    issue_d, due_d = _d(f.get("issue_date")), _d(f.get("due_date"))
    if f.get("issue_date") and issue_d is None:
        issues.append(_issue("INVALID_DATE", "issue_date", "Issue date is not a valid date"))
    if issue_d and due_d and due_d < issue_d:
        issues.append(_issue("DUE_BEFORE_ISSUE", "due_date",
                             "Due date is before the issue date"))
    if issue_d and (issue_d - date.today()).days > 30:
        issues.append(_issue("FUTURE_DATED", "issue_date",
                             "Issue date is more than 30 days in the future"))
    return issues
