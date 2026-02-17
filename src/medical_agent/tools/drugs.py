# Drug Safety — openFDA adverse events & labels

import argparse
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List

import requests

OPENFDA_BASE = "https://api.fda.gov"

_SERIOUSNESS_FIELDS = {
    "seriousnessdeath": "death",
    "seriousnesslifethreatening": "life_threatening",
    "seriousnesshospitalization": "hospitalization",
    "seriousnessdisabling": "disability",
    "seriousnesscongenitalanomali": "congenital_anomaly",
    "seriousnessother": "other_serious",
}

_DRUG_CHARACTERIZATION = {
    "1": "suspect",
    "2": "concomitant",
    "3": "interacting",
}


def openfda_search_drug_event(drug: str, limit: int = 50) -> Dict[str, Any]:
    """
    Search drug adverse events for a drug of interest.
    """
    url = f"{OPENFDA_BASE}/drug/event.json"
    resp = requests.get(
        url, params={"search": f"patient.drug.medicinalproduct:{drug}", "limit": limit}, timeout=20
    )
    resp.raise_for_status()
    return resp.json()


def openfda_drug_label(drug: str, limit: int = 10) -> Dict[str, Any]:
    """Retrieve structured labeling info for a drug."""
    url = f"{OPENFDA_BASE}/drug/label.json"
    search_fields = ("openfda.brand_name", "openfda.generic_name")

    for field in search_fields:
        try:
            resp = requests.get(
                url, params={"search": f"{field}:{drug}", "limit": limit}, timeout=20
            )
            if resp.status_code == 404:
                # Try the next search field if this one has no results.
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.HTTPError as exc:
            # Re-raise for non-404 errors so callers surface real failures.
            response = getattr(exc, "response", None)
            if response is None or response.status_code != 404:
                raise

    # If no label data is found, return an empty payload to keep callers resilient.
    return {"results": []}


def search_drug_safety(
    drug: str,
    event_limit: int = 10,
    label_limit: int = 3,
    trim: int | None = 400,
) -> Dict[str, Any]:
    """
    Query openFDA for adverse event signals (FAERS) and key label warnings for a drug.
    """
    events_payload = openfda_search_drug_event(drug, limit=event_limit)
    labels_payload = openfda_drug_label(drug, limit=label_limit) if label_limit > 0 else {}
    return {
        "drug": drug,
        "adverse_events": _summarize_events(events_payload),
        "labels": _summarize_labels(labels_payload, trim=trim) if label_limit > 0 else [],
    }


def _summarize_events(payload: Any) -> List[Dict[str, Any]]:
    """Normalize FAERS event payload into compact summaries."""
    results = payload.get("results") if isinstance(payload, dict) else []
    summaries: List[Dict[str, Any]] = []
    if not isinstance(results, list):
        return summaries

    for event in results:
        if not isinstance(event, dict):
            continue
        patient = event.get("patient") or {}
        reactions = _extract_reactions(patient)
        suspect_drugs = _extract_drugs(patient)
        seriousness = _extract_seriousness(event)
        summary = {
            "report_id": str(event.get("safetyreportid") or event.get("safetyreportversion") or ""),
            "received": event.get("receiptdate") or event.get("receivedate"),
            "seriousness": seriousness,
            "reactions": reactions,
            "suspect_drugs": suspect_drugs,
        }
        cleaned = {k: v for k, v in summary.items() if v not in (None, "", [])}
        if cleaned:
            summaries.append(cleaned)
    return summaries


def _extract_reactions(patient: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract reaction terms and outcomes from a patient block."""
    reactions_raw = patient.get("reaction") or []
    reactions: List[Dict[str, Any]] = []
    if not isinstance(reactions_raw, list):
        return reactions

    for reaction in reactions_raw:
        if not isinstance(reaction, dict):
            continue
        term = reaction.get("reactionmeddrapt") or reaction.get("reactionmeddraversionpt")
        outcome = reaction.get("reactionoutcome")
        if not term:
            continue
        item = {"term": term}
        if outcome:
            item["outcome"] = outcome
        reactions.append(item)
    return reactions


def _extract_drugs(patient: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract suspect drugs from a patient block."""
    drugs_raw = patient.get("drug") or []
    drugs: List[Dict[str, Any]] = []
    if not isinstance(drugs_raw, list):
        return drugs

    for drug in drugs_raw:
        if not isinstance(drug, dict):
            continue
        name = drug.get("medicinalproduct") or drug.get("drugname")
        if not name:
            continue
        role_code = str(drug.get("drugcharacterization") or "")
        role = _DRUG_CHARACTERIZATION.get(role_code)
        entry = {"name": name}
        if role:
            entry["role"] = role
        route = drug.get("drugadministrationroute")
        if route:
            entry["route"] = route
        drugs.append(entry)

    suspect_drugs = [d for d in drugs if d.get("role") == "suspect"]
    return suspect_drugs or drugs


def _extract_seriousness(event: Dict[str, Any]) -> List[str]:
    """Map seriousness flags to readable labels."""
    seriousness: List[str] = []
    for key, label in _SERIOUSNESS_FIELDS.items():
        value = event.get(key)
        if value and str(value) == "1":
            seriousness.append(label)
    return seriousness


def _summarize_labels(payload: Any, trim: int | None) -> List[Dict[str, Any]]:
    """Normalize label payload into concise highlights."""
    results = payload.get("results") if isinstance(payload, dict) else []
    labels: List[Dict[str, Any]] = []
    if not isinstance(results, list):
        return labels

    for record in results:
        if not isinstance(record, dict):
            continue
        openfda_fields = record.get("openfda") or {}
        summary = {
            "set_id": record.get("set_id"),
            "brand_name": _first(openfda_fields.get("brand_name")),
            "generic_name": _first(openfda_fields.get("generic_name")),
            "effective_time": record.get("effective_time"),
            "indications": _maybe_trim(_first(record.get("indications_and_usage")), trim),
            "boxed_warning": _maybe_trim(_first(record.get("boxed_warning")), trim),
            "warnings_and_precautions": _maybe_trim(
                _first(record.get("warnings_and_cautions") or record.get("warnings")), trim
            ),
        }
        cleaned = {k: v for k, v in summary.items() if v not in (None, "", [])}
        if cleaned:
            labels.append(cleaned)
    return labels


def _first(value: Any) -> str | None:
    """Return the first value if list-like, else the value itself."""
    if isinstance(value, list) and value:
        return str(value[0])
    if value is None:
        return None
    return str(value)


def _maybe_trim(text: str | None, limit: int | None = None) -> str | None:
    """Trim long strings for CLI or tool output."""
    if text is None or limit is None or len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _save_results(label: str, payload: Any, results_dir: str = "results") -> str:
    """Persist responses to JSON for later reuse."""
    os.makedirs(results_dir, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_label = "".join(ch for ch in label if ch.isalnum() or ch in ("-", "_", " ")).strip()
    suffix = (safe_label[:40].replace(" ", "_") or "query").rstrip("_")
    filename = f"{timestamp}_{suffix}.json"
    path = os.path.join(results_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Search openFDA for drug adverse events and label warnings."
    )
    parser.add_argument("drug", help="Drug name (brand or generic).")
    parser.add_argument(
        "--event-limit",
        type=int,
        default=10,
        help="Number of FAERS adverse event records to fetch.",
    )
    parser.add_argument(
        "--label-limit",
        type=int,
        default=3,
        help="Number of drug label records to fetch (0 to skip labels).",
    )
    parser.add_argument(
        "--trim",
        type=int,
        default=400,
        help="Trim long label sections to N characters (omit to disable).",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Do not persist responses to the results/ folder.",
    )
    args = parser.parse_args()

    try:
        payload = search_drug_safety(
            args.drug,
            event_limit=args.event_limit,
            label_limit=args.label_limit,
            trim=args.trim,
        )
    except requests.HTTPError as exc:
        print(f"Request failed: {exc}")
        return
    except Exception as exc:  # noqa: BLE001
        print(f"Unexpected error: {exc}")
        return

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if not args.no_save:
        path = _save_results(args.drug, payload)
        print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
