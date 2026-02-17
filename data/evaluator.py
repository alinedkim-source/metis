import argparse
from pathlib import Path

from medical_agent.agents.llm_as_a_judge import judge_file


def main() -> int:
    parser = argparse.ArgumentParser(description="Run LLM-as-a-judge over a set of QA files.")
    parser.add_argument(
        "model",
        choices=["gemini", "chatgpt", "self-discover"],
        help="Which model outputs to evaluate.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=10,
        help="How many numbered questions to evaluate (default: 10).",
    )
    args = parser.parse_args()

    data_dir = Path(__file__).resolve().parent
    missing: list[str] = []
    for i in range(1, args.count + 1):
        path = data_dir / f"question_{i}.{args.model}.json"
        if not path.exists():
            missing.append(str(path))
            continue
        judge_file(str(path))

    if missing:
        print("Missing files:")
        for item in missing:
            print(item)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
