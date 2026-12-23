"""Evaluation harness: run the seeded sample set through the full pipeline
and measure against ground truth.

Usage: python eval.py   (prints a table + JSON summary)
Metrics: field-level extraction accuracy, straight-through rate,
exception precision/recall (planted errors caught, clean docs untouched),
avg processing time.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.sample_data import SAMPLES, render_text
from app.store import Store


def main():
    store = Store()
    rows = []
    field_checked = field_correct = 0
    tp = fp = fn = 0  # exception-code level
    for sample_id, gt, expected, style in SAMPLES:
        doc = store.process(render_text(gt, style), f"{sample_id}.txt",
                            sample_id=sample_id)
        got_codes = [i["code"] for i in doc["issues"]]
        tp += len(set(got_codes) & set(expected))
        fp += len(set(got_codes) - set(expected))
        fn += len(set(expected) - set(got_codes))
        for key, want in gt.items():
            if key == "line_items":
                field_checked += 1
                got_items = doc["fields"].get("line_items") or []
                field_correct += (
                    len(got_items) == len(want) and all(
                        abs((g.get("amount") or 0) - w["amount"]) <= 0.02
                        for g, w in zip(got_items, want)))
                continue
            field_checked += 1
            got = doc["fields"].get(key)
            if isinstance(want, float) and isinstance(got, (int, float)):
                field_correct += abs(want - got) <= 0.02
            else:
                field_correct += got == want
        rows.append((sample_id, doc["status"], got_codes, expected,
                     doc["processing_ms"]))

    docs = list(store.docs.values())
    auto = sum(1 for d in docs if d["status"] == "auto_approved")
    summary = {
        "documents": len(docs),
        "field_accuracy": round(field_correct / field_checked, 4),
        "fields_checked": field_checked,
        "straight_through_rate": round(auto / len(docs), 4),
        "exception_precision": round(tp / (tp + fp), 4) if tp + fp else 1.0,
        "exception_recall": round(tp / (tp + fn), 4) if tp + fn else 1.0,
        "avg_processing_ms": round(
            sum(d["processing_ms"] for d in docs) / len(docs), 2),
    }
    print(f"{'sample':<11} {'status':<15} {'raised':<45} expected")
    for sid, status, got, exp, ms in rows:
        print(f"{sid:<11} {status:<15} {','.join(got) or '-':<45} "
              f"{','.join(exp) or '-'}  ({ms} ms)")
    print("\n" + json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    main()
