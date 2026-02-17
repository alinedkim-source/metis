# Clinical Trials — ClinicalTrials.gov OAS v2

import argparse
import json
import os
from datetime import datetime
from typing import Any, Dict, List

import requests

# ClinicalTrials.gov REST API base (v2). The OAS path returns 404.
CTG_BASE = "https://clinicaltrials.gov/api/v2"


def ctg_search_studies(expr: str, limit: int = 50) -> Dict[str, Any]:
    """Search ClinicalTrials.gov by keyword expression."""
    url = f"{CTG_BASE}/studies"
    resp = requests.get(url, params={"query.term": expr, "pageSize": limit}, timeout=20)
    resp.raise_for_status()
    return resp.json()


def ctg_get_study(nct_id: str) -> Dict[str, Any]:
    """Retrieve detailed JSON for a specific trial by its NCT number."""
    url = f"{CTG_BASE}/studies/{nct_id}"
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return resp.json()


def search_clinical_trials(
    expr: str,
    limit: int = 5,
    trim: int | None = None,
    overview_trim: int | None = None,
    include_overview: bool = True,
) -> List[Dict[str, Any]]:
    """Search trials and return normalized summaries suitable for tool use."""
    payload = ctg_search_studies(expr, limit=limit)
    summaries = _summarize_studies(payload)
    if not summaries:
        return []

    results: List[Dict[str, Any]] = []
    for study in summaries:
        summary = dict(study)
        summary["title"] = _maybe_trim(summary.get("title") or "[no title provided]", trim)
        if include_overview:
            summary["overview"] = _maybe_trim(
                summary.get("overview") or "Overview unavailable", overview_trim
            )
        else:
            summary.pop("overview", None)
        results.append(summary)
    return results


def _summarize_studies(payload: Any) -> List[Dict[str, Any]]:
    """Normalize a search payload into compact study summaries."""
    studies: List[Any] = []
    if isinstance(payload, dict):
        studies = payload.get("studies") or payload.get("data") or []
    if not isinstance(studies, list):
        return []
    return [_summarize_study(study) for study in studies if isinstance(study, dict)]


def _summarize_study(study: Dict[str, Any]) -> Dict[str, Any]:
    """Extract key trial fields for CLI display."""
    protocol = study.get("protocolSection", {})
    id_mod = protocol.get("identificationModule", {})
    status_mod = protocol.get("statusModule", {})
    cond_mod = protocol.get("conditionsModule", {})
    design_mod = protocol.get("designModule", {})
    arms_mod = protocol.get("armsInterventionsModule", {})
    desc_mod = protocol.get("descriptionModule", {})

    interventions = arms_mod.get("interventions", [])
    intervention_names = []
    if isinstance(interventions, list):
        for item in interventions:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("interventionName")
            if name:
                intervention_names.append(str(name))

    phases = design_mod.get("phases")
    phase = None
    if isinstance(phases, list):
        phase = ", ".join(str(p) for p in phases if p)
    elif phases:
        phase = str(phases)

    conditions = cond_mod.get("conditions")
    if isinstance(conditions, list):
        conditions_list = [c for c in conditions if c]
    elif conditions:
        conditions_list = [conditions]
    else:
        conditions_list = []

    last_update = status_mod.get("lastUpdatePostDateStruct", {}).get("date")
    overview = desc_mod.get("briefSummary") or desc_mod.get("detailedDescription")
    return {
        "nct_id": id_mod.get("nctId") or study.get("nctId"),
        "title": id_mod.get("officialTitle") or id_mod.get("briefTitle"),
        "status": status_mod.get("overallStatus"),
        "phase": phase,
        "conditions": conditions_list,
        "interventions": intervention_names,
        "last_update": last_update,
        "overview": overview,
    }


def _maybe_trim(text: str, limit: int | None = None) -> str:
    """Trim long strings for CLI output."""
    if not text or limit is None or len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _save_results(label: str, payload: Any, results_dir: str = "results") -> str:
    """Persist responses to JSON for later reuse."""
    os.makedirs(results_dir, exist_ok=True)
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    safe_label = "".join(ch for ch in label if ch.isalnum() or ch in ("-", "_", " ")).strip()
    suffix = (safe_label[:40].replace(" ", "_") or "query").rstrip("_")
    filename = f"{timestamp}_{suffix}.json"
    path = os.path.join(results_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def _print_summaries(
    summaries: List[Dict[str, Any]],
    trim: int | None,
    overview_trim: int | None,
    include_overview: bool,
) -> None:
    """Pretty-print a list of study summaries."""
    for idx, study in enumerate(summaries, 1):
        nct = study.get("nct_id") or "[no NCT id]"
        title = _maybe_trim(study.get("title") or "[no title provided]", trim)
        status = study.get("status") or "Unknown status"
        phase = study.get("phase") or "Unspecified phase"
        conds = ", ".join(study.get("conditions") or []) or "Conditions unavailable"
        interventions = ", ".join(study.get("interventions") or []) or "Interventions unavailable"
        last_update = study.get("last_update") or "Unknown update"
        print(f"{idx}. {nct} — {title}")
        print(f"   Status: {status} | Phase: {phase}")
        print(f"   Conditions: {conds}")
        print(f"   Interventions: {interventions}")
        print(f"   Last Update: {last_update}")
        if include_overview:
            overview = study.get("overview")
            overview_text = _maybe_trim(overview or "Overview unavailable", overview_trim)
            print(f"   Overview: {overview_text}")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Search and fetch clinical trials from ClinicalTrials.gov (OAS v2)."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Max studies to fetch per search query.",
    )
    parser.add_argument(
        "--query",
        help="Run a single search query (skip interactive prompt).",
    )
    parser.add_argument(
        "--nct",
        help="Fetch a single trial by NCT ID instead of searching.",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Do not persist responses to the results/ folder.",
    )
    parser.add_argument(
        "--trim",
        type=int,
        default=None,
        help="Trim titles to N characters when printing (no trim if omitted).",
    )
    parser.add_argument(
        "--overview-trim",
        type=int,
        default=None,
        help="Trim study overviews to N characters when printing (no trim if omitted).",
    )
    parser.add_argument(
        "--no-overview",
        action="store_true",
        help="Do not include study overviews in the printed summaries.",
    )
    args = parser.parse_args()

    if args.nct:
        try:
            trial = ctg_get_study(args.nct)
        except requests.HTTPError as exc:
            print(f"Request failed: {exc}")
            return
        except Exception as exc:  # noqa: BLE001
            print(f"Unexpected error: {exc}")
            return

        print(json.dumps(trial, ensure_ascii=False, indent=2))
        if not args.no_save:
            path = _save_results(args.nct, trial)
            print(f"\nSaved to {path}")
        return

    prompt = "trial search query (keywords, condition, intervention; blank to exit)> "
    while True:
        query = args.query if args.query is not None else input(prompt).strip()
        if not query:
            print("Exiting.")
            return

        print(f"\nSearching ClinicalTrials.gov for '{query}' (limit={args.limit})...")
        try:
            payload = ctg_search_studies(query, limit=args.limit)
            summaries = _summarize_studies(payload)
        except requests.HTTPError as exc:
            print(f"Request failed: {exc}\n")
            if args.query is not None:
                return
            continue
        except Exception as exc:  # noqa: BLE001
            print(f"Unexpected error: {exc}\n")
            if args.query is not None:
                return
            continue

        if not summaries:
            print("No studies returned.\n")
        else:
            _print_summaries(
                summaries,
                trim=args.trim,
                overview_trim=args.overview_trim,
                include_overview=not args.no_overview,
            )
            if not args.no_save:
                payload_to_save = {
                    "query": query,
                    "limit": args.limit,
                    "summaries": summaries,
                }
                path = _save_results("trials", payload_to_save)
                print(f"Saved results to {path}\n")

        if args.query is not None:
            return


if __name__ == "__main__":
    main()
