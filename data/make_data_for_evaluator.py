import json
from pathlib import Path


def main() -> int:
    src_root = Path("data/self-discover")
    out_path = Path("data/questions-10.self-discover.txt")

    lines: list[str] = []
    for i in range(1, 11):
        final_path = src_root / f"question-{i}" / "final_result.json"
        if not final_path.exists():
            continue
        payload = json.loads(final_path.read_text(encoding="utf-8"))
        request = str(payload.get("request", "")).strip()
        response = str(payload.get("response", "")).strip()
        if not request or not response:
            continue
        single_path = Path("data") / f"question_{i}.self-discover.json"
        single_path.write_text(
            json.dumps(
                {"request": request, "response": response},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        lines.append(f"{i}. {request}\\n```\\n{response}\\n```")

    out_path.write_text("\\n\\n".join(lines), encoding="utf-8")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
