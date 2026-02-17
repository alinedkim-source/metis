# PubTator3 entity extraction for free-text biomedical queries

import argparse
import json
import os
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

import requests

PUBTATOR_BASE = "https://www.ncbi.nlm.nih.gov/research/pubtator3-api"
DEFAULT_CONCEPTS = ["DISEASE", "CHEMICAL", "GENE"]


def pubtator_annotate_text(text: str, concepts: Optional[List[str]] = None) -> Any:
    """Send free text to PubTator3 for named-entity recognition."""
    payload: Dict[str, Any] = {"text": text}
    if concepts:
        payload["concepts"] = concepts
    url = f"{PUBTATOR_BASE}/annotations/annotate/"
    return _post_json(url, payload)


def extract_entities(annotation_response: Any, dedupe: bool = True) -> List[Dict[str, Any]]:
    """Normalize the PubTator annotation payload into a compact entity list."""
    annotations = []
    if isinstance(annotation_response, dict):
        annotations = annotation_response.get("annotations", []) or annotation_response.get("data", [])
    if not isinstance(annotations, list):
        return []

    entities: List[Dict[str, Any]] = []
    for ann in annotations:
        if not isinstance(ann, dict):
            continue
        entity = {
            "mention": ann.get("text") or ann.get("mention"),
            "concept": ann.get("concept") or ann.get("type") or ann.get("category"),
            "id": ann.get("id") or ann.get("identifier"),
            "start": ann.get("start"),
            "end": ann.get("end"),
            "source": ann.get("annotator") or ann.get("resource"),
            "confidence": ann.get("confidence"),
        }
        cleaned = {k: v for k, v in entity.items() if v is not None and v != ""}
        if cleaned:
            entities.append(cleaned)

    if dedupe:
        entities = _dedupe_entities(entities)
    return entities


def _dedupe_entities(entities: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove duplicate entity mentions keyed by mention, concept, and id."""
    seen = set()
    unique: List[Dict[str, Any]] = []
    for ent in entities:
        key = (
            (ent.get("mention") or "").lower(),
            (ent.get("concept") or "").lower(),
            ent.get("id") or "",
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(ent)
    return unique


def _post_json(url: str, payload: Dict[str, Any]) -> Any:
    """Perform POST request with JSON body and error handling."""
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()
    return resp.json()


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


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract biomedical entities (diseases, drugs, genes) from free text using PubTator3."
    )
    parser.add_argument("text", help="Textual query or paragraph to annotate.")
    parser.add_argument(
        "-c",
        "--concept",
        action="append",
        dest="concepts",
        help=f"Limit annotation to specific concepts (default: {', '.join(DEFAULT_CONCEPTS)}). "
        "Repeat the flag to include multiple concepts.",
    )
    parser.add_argument(
        "--no-dedupe",
        action="store_true",
        help="Return raw entities without deduplication.",
    )
    parser.add_argument(
        "--include-raw",
        action="store_true",
        help="Include the raw PubTator response alongside normalized entities.",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Do not persist responses to the results/ folder.",
    )

    args = parser.parse_args()

    concepts = args.concepts or DEFAULT_CONCEPTS

    try:
        raw = pubtator_annotate_text(args.text, concepts=concepts)
        entities = extract_entities(raw, dedupe=not args.no_dedupe)
        payload: Dict[str, Any] = {"text": args.text, "concepts": concepts, "entities": entities}
        if args.include_raw:
            payload["raw_response"] = raw
    except requests.HTTPError as exc:
        print(f"Request failed: {exc}")
        return
    except Exception as exc:  # noqa: BLE001
        print(f"Unexpected error: {exc}")
        return

    _print_json(payload)
    if not args.no_save:
        saved_path = _save_results("annotations", payload)
        print(f"\nSaved to {saved_path}")


if __name__ == "__main__":
    main()
