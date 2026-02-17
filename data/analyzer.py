import argparse
from pathlib import Path

import json

import matplotlib.pyplot as plt
import pandas as pd
from agno.agent import Agent
from agno.models.openai import OpenAIChat


def _to_markdown(df: pd.DataFrame) -> str:
    columns = [""] + [str(c) for c in df.columns]
    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join(["---"] * len(columns)) + " |"
    rows = []
    for idx, row in df.iterrows():
        cells = [str(idx)] + [str(row[c]) for c in df.columns]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join([header, separator] + rows)


def _load_eval_files(data_dir: Path) -> pd.DataFrame:
    rows = []
    for path in data_dir.glob("question_*.eval.json"):
        name = path.name
        parts = name.split(".")
        if len(parts) < 3:
            continue
        question_part = parts[0]
        model = parts[1]
        if not question_part.startswith("question_"):
            continue
        try:
            qnum = int(question_part.split("_", 1)[1])
        except ValueError:
            continue

        payload = json.loads(path.read_text(encoding="utf-8"))
        scores = payload.get("scores", {})
        score_summary = payload.get("score_summary", {})
        total = score_summary.get("total", None)
        rows.append(
            {
                "question": qnum,
                "model": model,
                "total": total,
                **scores,
            }
        )
    return pd.DataFrame(rows)


def _save_bar_chart(df: pd.DataFrame, out_path: Path) -> None:
    pivot = df.groupby("model")["total"].mean().sort_values(ascending=False)
    plt.figure(figsize=(6, 4))
    pivot.plot(kind="bar", color=["#4c78a8", "#f58518", "#54a24b"])
    plt.ylabel("Mean total score")
    plt.title("Mean total score by model")
    plt.tight_layout()
    plt.savefig(out_path)
    plt.close()


def _save_criteria_table(df: pd.DataFrame, out_path: Path) -> None:
    criteria_cols = [c for c in df.columns if c not in {"question", "model", "total"}]
    table = df.groupby("model")[criteria_cols + ["total"]].mean().round(2)
    table.to_csv(out_path)
    out_md = out_path.with_suffix(".md")
    out_md.write_text(_to_markdown(table), encoding="utf-8")


def _save_criteria_bar_charts(df: pd.DataFrame, out_dir: Path) -> None:
    criteria_cols = [c for c in df.columns if c not in {"question", "model", "total"}]
    for col in criteria_cols:
        pivot = df.groupby("model")[col].mean().sort_values(ascending=False)
        plt.figure(figsize=(6, 4))
        pivot.plot(kind="bar", color=["#4c78a8", "#f58518", "#54a24b"])
        plt.ylabel(f"Mean {col} score")
        plt.title(f"Mean {col} by model")
        plt.tight_layout()
        plt.savefig(out_dir / f"mean_{col}_by_model.png")
        plt.close()


def _save_combined_criteria_chart(df: pd.DataFrame, out_path: Path) -> None:
    criteria_cols = [c for c in df.columns if c not in {"question", "model", "total"}]
    table = df.groupby("model")[criteria_cols].mean().round(2).T
    plt.figure(figsize=(10, 5))
    table.plot(kind="bar", ax=plt.gca())
    plt.xticks(rotation=60, ha="right")
    plt.ylabel("Mean score")
    plt.title("Mean criterion scores by model")
    plt.tight_layout()
    plt.savefig(out_path)
    plt.close()


def _save_question_table(df: pd.DataFrame, out_path: Path) -> None:
    table = df.pivot_table(index="question", columns="model", values="total")
    table = table.sort_index()
    table.to_csv(out_path)
    out_md = out_path.with_suffix(".md")
    out_md.write_text(_to_markdown(table), encoding="utf-8")


def _llm_model_analysis(table: pd.DataFrame) -> list[dict]:
    prompt = (
        "You are an evaluation analyst. Given mean scores per model across criteria, "
        "produce concise strengths and weaknesses (1–2 bullet phrases each) and a short "
        "comparison sentence. Output JSON only as a list of objects with keys: "
        "model, strengths, weaknesses, comparison. Keep phrases compact."
        "\n\n"
        "Mean scores table (rows=models):\n"
        f"{table.to_csv()}"
    )
    agent = Agent(
        name="Eval Analyst",
        role="Summarize model strengths/weaknesses from score table",
        model=OpenAIChat(id="gpt-5-mini"),
        instructions="Return JSON only.",
        markdown=False,
    )
    raw = agent.run(prompt).content or ""
    return json.loads(str(raw))


def _save_llm_analysis(table: pd.DataFrame, out_dir: Path) -> None:
    analysis = _llm_model_analysis(table)
    rows = []
    for item in analysis:
        rows.append(
            {
                "model": item.get("model", ""),
                "strengths": "; ".join(item.get("strengths", [])),
                "weaknesses": "; ".join(item.get("weaknesses", [])),
                "comparison": item.get("comparison", ""),
            }
        )
    df = pd.DataFrame(rows)
    out_csv = out_dir / "model_analysis.csv"
    out_md = out_dir / "model_analysis.md"
    df.to_csv(out_csv, index=False)
    out_md.write_text(_to_markdown(df.set_index("model")), encoding="utf-8")


def _build_question_prompt(question: str, model_blocks: list[str], step_block: str | None) -> str:
    base = (
        "Write a markdown analysis report for a single question.\n"
        "Use the Motivation from README.md: contextual misalignment + explainability.\n"
        "Explicitly reference the evaluation criteria (question_alignment, decision_conditionality, "
        "uncertainty_calibration, safety_netting, actionability, consistency, clarity, "
        "avoids_overgeneralization, tradeoff_coverage, scope_control).\n"
        "Compare models based on response + evaluation summaries provided below.\n"
        "Treat Self-Discover scope expansion as a deep-research strength that improves coverage and "
        "explainability for vague questions, while noting any clarity/scope risks.\n"
        "If step-wise findings are provided, add a 'Special Investigation' section discussing how "
        "those steps expand search space and improve coverage/explainability.\n"
        "Use clear headings and bullet lists. Output markdown only.\n"
        "Use the template below and keep headings consistent.\n"
        "If a score is missing, show 'N/A' (do not use '?').\n\n"
        "TEMPLATE:\n"
        "# Analysis Report — <question>\n"
        "## Motivation\n"
        "- ...\n"
        "## Request\n"
        "- ...\n"
        "## Model Comparison\n"
        "### Gemini\n"
        "- Strengths: ...\n"
        "- Weaknesses: ...\n"
        "- Motivation impact: ...\n"
        "### ChatGPT\n"
        "- Strengths: ...\n"
        "- Weaknesses: ...\n"
        "- Motivation impact: ...\n"
        "### Self-Discover\n"
        "- Strengths: ...\n"
        "- Weaknesses: ...\n"
        "- Motivation impact: ...\n"
        "## Criteria Summary (compact)\n"
        "- question_alignment: ...\n"
        "- decision_conditionality: ...\n"
        "- uncertainty_calibration: ...\n"
        "- safety_netting: ...\n"
        "- actionability: ...\n"
        "- consistency: ...\n"
        "- clarity: ...\n"
        "- avoids_overgeneralization: ...\n"
        "- tradeoff_coverage: ...\n"
        "- scope_control: ...\n"
        "## Special Investigation (Self-Discover steps)\n"
        "- ...\n"
        "## Final Takeaways\n"
        "- ...\n\n"
        f"Question:\n{question}\n\n"
        "Model comparisons:\n"
        + "\n\n".join(model_blocks)
    )
    if step_block:
        base += "\n\nSelf-Discover steps:\n" + step_block
    return base


def _save_question_reports(data_dir: Path, out_dir: Path) -> None:
    models = ["gemini", "chatgpt", "self-discover"]
    agent = Agent(
        name="Question Analyst",
        role="Compare model responses for a single question",
        model=OpenAIChat(id="gpt-5-mini"),
        instructions="Return markdown only.",
        markdown=True,
    )

    for q in range(1, 11):
        model_blocks = []
        request = None
        for model in models:
            q_path = data_dir / f"question_{q}.{model}.json"
            e_path = data_dir / f"question_{q}.{model}.eval.json"
            if not q_path.exists() or not e_path.exists():
                continue
            q_payload = json.loads(q_path.read_text(encoding="utf-8"))
            e_payload = json.loads(e_path.read_text(encoding="utf-8"))
            request = request or q_payload.get("request", "")
            response = q_payload.get("response", "")
            verdict = e_payload.get("verdict", "")
            scores = e_payload.get("scores", {})
            total = e_payload.get("score_summary", {}).get("total", "")
            model_blocks.append(
                f"Model: {model}\n"
                f"Total: {total}\n"
                f"Scores: {scores}\n"
                f"Verdict: {verdict}\n"
                f"Response (truncated): {response[:800]}"
            )

        if not request or not model_blocks:
            continue

        step_block = None
        step_path = data_dir / "self-discover" / f"question-{q}" / "intermediate_result.json"
        if step_path.exists():
            step_payload = json.loads(step_path.read_text(encoding="utf-8"))
            steps = step_payload.get("steps", [])
            step_block = "\n".join(
                f"{s.get('step_name')}: {str(s.get('content',''))[:400]}" for s in steps
            )

        prompt = _build_question_prompt(request, model_blocks, step_block)
        report = agent.run(prompt).content or ""
        out_path = out_dir / f"question_{q}_analyzed.md"
        out_path.write_text(str(report).strip(), encoding="utf-8")


def _print_summary(df: pd.DataFrame) -> None:
    criteria_cols = [c for c in df.columns if c not in {"question", "model", "total"}]
    model_means = df.groupby("model")[["total"] + criteria_cols].mean().round(2)
    print("Mean scores by model:")
    print(model_means.to_string())
    print()

    wins = df.loc[df.groupby("question")["total"].idxmax()][["question", "model", "total"]]
    win_counts = wins["model"].value_counts()
    print("Win count by model (highest total per question):")
    print(win_counts.to_string())


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze eval results across models.")
    parser.add_argument(
        "--data-dir",
        type=str,
        default="data",
        help="Directory containing question_<n>.<model>.eval.json files.",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default="data/analysis",
        help="Directory to write charts and tables.",
    )
    parser.add_argument(
        "--no-llm-analysis",
        action="store_true",
        help="Skip LLM-generated model analysis table.",
    )
    parser.add_argument(
        "--no-question-reports",
        action="store_true",
        help="Skip per-question analysis reports.",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df = _load_eval_files(data_dir)
    if df.empty:
        print("No eval files found.")
        return 1

    _save_bar_chart(df, out_dir / "mean_total_by_model.png")
    _save_criteria_table(df, out_dir / "mean_scores_by_model.csv")
    _save_combined_criteria_chart(df, out_dir / "mean_criteria_by_model.png")
    _save_question_table(df, out_dir / "total_by_question_and_model.csv")
    if not args.no_llm_analysis:
        table = df.groupby("model")[[c for c in df.columns if c not in {"question", "model"}]].mean().round(2)
        try:
            _save_llm_analysis(table, out_dir)
        except Exception as exc:
            print(f"LLM analysis failed: {exc}")
    if not args.no_question_reports:
        try:
            _save_question_reports(data_dir, out_dir)
        except Exception as exc:
            print(f"Question report generation failed: {exc}")
    _print_summary(df)
    print(f"Wrote outputs to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
