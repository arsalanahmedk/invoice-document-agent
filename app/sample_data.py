"""Seeded fictional vendors, purchase orders and sample invoices.

Every sample carries ground truth (what is printed on the document) and the
exception codes a correct pipeline should raise. eval.py measures against
this; the dashboard uses it only for the labelled sample-accuracy metric.
All companies, amounts and documents are fictional.
"""

KNOWN_VENDORS = [
    "Acme Cloud Services",
    "Northwind Office Supply",
    "BluePeak Logistics",
    "CedarWorks Studio",
    "Harbor IT Solutions",
    "Summit Print Co",
    "Vertex Components",
    "Lumen Facilities",
]

# PO amount = expected invoice total (incl. tax), currency must match.
PURCHASE_ORDERS = {
    "PO-1001": {"vendor": "Acme Cloud Services", "amount": 990.00, "currency": "USD"},
    "PO-1002": {"vendor": "Northwind Office Supply", "amount": 363.00, "currency": "USD"},
    "PO-1003": {"vendor": "BluePeak Logistics", "amount": 1540.00, "currency": "USD"},
    "PO-1004": {"vendor": "CedarWorks Studio", "amount": 2200.00, "currency": "USD"},
    "PO-1005": {"vendor": "Harbor IT Solutions", "amount": 825.00, "currency": "USD"},
    "PO-1006": {"vendor": "Summit Print Co", "amount": 528.00, "currency": "USD"},
    "PO-1007": {"vendor": "Vertex Components", "amount": 1320.00, "currency": "USD"},
    "PO-1008": {"vendor": "Lumen Facilities", "amount": 660.00, "currency": "USD"},
    "PO-1009": {"vendor": "Acme Cloud Services", "amount": 1100.00, "currency": "USD"},
    "PO-1010": {"vendor": "Northwind Office Supply", "amount": 440.00, "currency": "USD"},
    "PO-1011": {"vendor": "BluePeak Logistics", "amount": 935.00, "currency": "USD"},
    "PO-1012": {"vendor": "CedarWorks Studio", "amount": 1870.00, "currency": "USD"},
    "PO-1013": {"vendor": "Harbor IT Solutions", "amount": 715.00, "currency": "USD"},
    "PO-1014": {"vendor": "Summit Print Co", "amount": 594.00, "currency": "EUR"},
}


def _inv(vendor, no, issue, due, po, currency, items, subtotal, tax, tax_rate, total):
    return {
        "vendor": vendor, "invoice_no": no, "issue_date": issue, "due_date": due,
        "po_reference": po, "currency": currency,
        "line_items": [
            {"description": d, "quantity": q, "unit_price": u, "amount": a}
            for d, q, u, a in items
        ],
        "subtotal": subtotal, "tax": tax, "tax_rate": tax_rate, "total": total,
    }


# (id, ground_truth, expected_exception_codes, style)
SAMPLES = [
    ("sample-01", _inv("Acme Cloud Services", "INV-2026-001", "2026-12-01", "2026-12-31",
                       "PO-1001", "USD",
                       [("Cloud hosting — production", 2, 450.00, 900.00)],
                       900.00, 90.00, 10.0, 990.00), [], "standard"),
    ("sample-02", _inv("Northwind Office Supply", "INV-2026-002", "2026-12-02", "2026-12-30",
                       "PO-1002", "USD",
                       [("A4 paper cases", 10, 18.00, 180.00),
                        ("Toner cartridges", 3, 50.00, 150.00)],
                       330.00, 33.00, 10.0, 363.00), [], "compact"),
    ("sample-03", _inv("BluePeak Logistics", "INV-2026-003", "2026-12-03", "2027-01-02",
                       "PO-1003", "USD",
                       [("Freight — Lahore to Karachi", 1, 1200.00, 1200.00),
                        ("Warehousing (weekly)", 2, 100.00, 200.00)],
                       1400.00, 140.00, 10.0, 1540.00), [], "standard"),
    ("sample-04", _inv("CedarWorks Studio", "INV-2026-004", "2026-12-04", "2027-01-03",
                       "PO-1004", "USD",
                       [("Brand identity design", 1, 1500.00, 1500.00),
                        ("Landing page build", 1, 500.00, 500.00)],
                       2000.00, 200.00, 10.0, 2200.00), [], "compact"),
    ("sample-05", _inv("Harbor IT Solutions", "INV-2026-005", "2026-12-05", "2027-01-04",
                       "PO-1005", "USD",
                       [("Managed support hours", 15, 50.00, 750.00)],
                       750.00, 75.00, 10.0, 825.00), [], "standard"),
    ("sample-06", _inv("Summit Print Co", "INV-2026-006", "2026-12-06", "2027-01-05",
                       "PO-1006", "USD",
                       [("Event banners", 4, 90.00, 360.00),
                        ("Flyers (5,000 pcs)", 1, 120.00, 120.00)],
                       480.00, 48.00, 10.0, 528.00), [], "compact"),
    # Planted error: total does not equal subtotal + tax.
    ("sample-07", _inv("Vertex Components", "INV-2026-007", "2026-12-07", "2027-01-06",
                       "PO-1007", "USD",
                       [("Sensor modules", 40, 30.00, 1200.00)],
                       1200.00, 120.00, 10.0, 1420.00),
     ["TOTAL_MISMATCH", "PO_AMOUNT_MISMATCH"], "standard"),
    # Planted error: exact duplicate of sample-01.
    ("sample-08", _inv("Acme Cloud Services", "INV-2026-001", "2026-12-01", "2026-12-31",
                       "PO-1001", "USD",
                       [("Cloud hosting — production", 2, 450.00, 900.00)],
                       900.00, 90.00, 10.0, 990.00), ["DUPLICATE_INVOICE"], "standard"),
    # Planted error: invoice total differs from the PO amount.
    ("sample-09", _inv("Lumen Facilities", "INV-2026-009", "2026-12-08", "2027-01-07",
                       "PO-1008", "USD",
                       [("Office cleaning (monthly)", 1, 700.00, 700.00)],
                       700.00, 70.00, 10.0, 770.00), ["PO_AMOUNT_MISMATCH"], "compact"),
    # Planted error: tax line missing entirely.
    ("sample-10", _inv("Acme Cloud Services", "INV-2026-010", "2026-12-09", "2027-01-08",
                       "PO-1009", "USD",
                       [("Cloud storage overage", 1, 1000.00, 1000.00)],
                       1000.00, None, None, 1100.00),
     ["MISSING_TAX", "TOTAL_MISMATCH"], "no_tax"),
    # Planted error: vendor not on the approved list, no PO.
    ("sample-11", _inv("QuickFix Traders", "QF-8841", "2026-12-10", "2027-01-09",
                       None, "USD",
                       [("Laptop repairs", 3, 120.00, 360.00)],
                       360.00, 36.00, 10.0, 396.00),
     ["UNKNOWN_VENDOR", "MISSING_PO"], "compact"),
    # Planted error: line items do not sum to the subtotal.
    ("sample-12", _inv("Northwind Office Supply", "INV-2026-012", "2026-12-11", "2027-01-10",
                       "PO-1010", "USD",
                       [("Desk chairs", 4, 80.00, 320.00),
                        ("Monitor arms", 2, 40.00, 80.00)],
                       400.00, 40.00, 10.0, 440.00), [], "standard"),
    # Planted error: due date before issue date.
    ("sample-13", _inv("BluePeak Logistics", "INV-2026-013", "2026-12-20", "2026-12-01",
                       "PO-1011", "USD",
                       [("Last-mile delivery runs", 17, 50.00, 850.00)],
                       850.00, 85.00, 10.0, 935.00), ["DUE_BEFORE_ISSUE"], "compact"),
    # Planted error: tax amount does not match the stated 10% rate.
    ("sample-14", _inv("CedarWorks Studio", "INV-2026-014", "2026-12-12", "2027-01-11",
                       "PO-1012", "USD",
                       [("Product photography day", 2, 850.00, 1700.00)],
                       1700.00, 170.00, 10.0, 1870.00), [], "standard"),
    # Clean, EUR, different layout.
    ("sample-15", _inv("Summit Print Co", "INV-2026-015", "2026-12-13", "2027-01-12",
                       "PO-1014", "EUR",
                       [("Exhibition stand graphics", 1, 540.00, 540.00)],
                       540.00, 54.00, 10.0, 594.00), [], "euro"),
]

# Fix two samples so their planted errors are real, not accidental:
# sample-12: subtotal printed as 450 while lines sum to 400, tax/total follow
# the printed subtotal, PO expects the printed total.
SAMPLES[11][1].update({"subtotal": 450.00, "tax": 45.00, "total": 495.00})
PURCHASE_ORDERS["PO-1010"]["amount"] = 495.00
SAMPLES[11] = (SAMPLES[11][0], SAMPLES[11][1], ["LINE_SUM_MISMATCH"], SAMPLES[11][3])
# sample-14: tax printed as 120 at a stated 10% of 1700; total follows printed
# tax, PO expects printed total.
SAMPLES[13][1].update({"tax": 120.00, "total": 1820.00})
PURCHASE_ORDERS["PO-1012"]["amount"] = 1820.00
SAMPLES[13] = (SAMPLES[13][0], SAMPLES[13][1], ["TAX_CALC_MISMATCH"], SAMPLES[13][3])


def render_text(gt: dict, style: str) -> str:
    """Render ground truth as invoice text in one of several layouts."""
    sym = {"USD": "$", "EUR": "€"}.get(gt["currency"], "")
    lines = []
    if style == "compact":
        lines += [gt["vendor"], "INVOICE",
                  f"Invoice #: {gt['invoice_no']}",
                  f"Date: {gt['issue_date']}   Due: {gt['due_date']}"]
        if gt["po_reference"]:
            lines.append(f"PO: {gt['po_reference']}")
        lines.append(f"Currency: {gt['currency']}")
        lines.append("Items:")
        for it in gt["line_items"]:
            lines.append(
                f"{it['description']} — {it['quantity']:g} × {sym}{it['unit_price']:,.2f}"
                f" = {sym}{it['amount']:,.2f}")
        lines.append(f"Subtotal: {sym}{gt['subtotal']:,.2f}")
        if gt["tax"] is not None:
            lines.append(f"Tax ({gt['tax_rate']:g}%): {sym}{gt['tax']:,.2f}")
        lines.append(f"Grand Total: {sym}{gt['total']:,.2f}")
    elif style == "euro":
        lines += ["INVOICE", f"Vendor: {gt['vendor']}",
                  f"Invoice No: {gt['invoice_no']}",
                  f"Issue Date: {gt['issue_date']}",
                  f"Due Date: {gt['due_date']}",
                  f"PO Reference: {gt['po_reference']}",
                  f"Currency: {gt['currency']}", "Line Items:"]
        for it in gt["line_items"]:
            lines.append(
                f"- {it['description']} | Qty {it['quantity']:g} | "
                f"Unit {it['unit_price']:,.2f} | Amount {it['amount']:,.2f}")
        lines.append(f"Subtotal: {gt['subtotal']:,.2f} EUR")
        lines.append(f"VAT ({gt['tax_rate']:g}%): {gt['tax']:,.2f} EUR")
        lines.append(f"Total Due: {gt['total']:,.2f} EUR")
    else:  # standard / no_tax
        lines += ["INVOICE", f"Vendor: {gt['vendor']}",
                  f"Invoice No: {gt['invoice_no']}",
                  f"Issue Date: {gt['issue_date']}",
                  f"Due Date: {gt['due_date']}"]
        if gt["po_reference"]:
            lines.append(f"PO Reference: {gt['po_reference']}")
        lines += [f"Currency: {gt['currency']}", "Bill To: Northgate Labs (Pvt) Ltd",
                  "Line Items:"]
        for it in gt["line_items"]:
            lines.append(
                f"- {it['description']} | Qty {it['quantity']:g} | "
                f"Unit {it['unit_price']:,.2f} | Amount {it['amount']:,.2f}")
        lines.append(f"Subtotal: {sym}{gt['subtotal']:,.2f}")
        if gt["tax"] is not None:
            lines.append(f"Tax ({gt['tax_rate']:g}%): {sym}{gt['tax']:,.2f}")
        lines.append(f"Total Due: {sym}{gt['total']:,.2f}")
    return "\n".join(lines) + "\n"
