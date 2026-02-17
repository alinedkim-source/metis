import asyncio
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from medical_agent.agents.self_discover import (
    _dedupe_tool_calls,
    _execute_plan_sequential,
    _init_run_dir,
    _serialize_step_outputs,
    _stream_agent_response,
    _summarize_step_outputs,
    build_final_prompt,
    self_discover_agent,
    _run_self_discover_planning,
)


def _load_questions(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.strip()]
    line_pattern = re.compile(r"^\s*(\d+)\.\s*(.+)$")
    line_matches = [line_pattern.match(line) for line in lines]
    if lines and all(match is not None for match in line_matches):
        questions: list[tuple[int, str]] = []
        for match in line_matches:
            num = int(match.group(1))
            q = match.group(2).strip()
            questions.append((num, q))
        return questions

    multi_pattern = re.compile(
        r"^\s*(\d+)\.\s*(.*?)\n(.*?)(?=\n\s*\d+\.|\Z)",
        re.S | re.M,
    )
    matches = list(multi_pattern.finditer(text))
    questions: list[tuple[int, str]] = []
    if matches:
        for match in matches:
            num = int(match.group(1))
            q = match.group(2).strip()
            questions.append((num, q))
        return questions

    line_matches = list(re.finditer(r"^\s*(\d+)\.\s*(.+)$", text, re.M))
    if not line_matches:
        raise ValueError("No numbered questions found.")
    for match in line_matches:
        num = int(match.group(1))
        q = match.group(2).strip()
        questions.append((num, q))
    return questions


def _copy_results(run_dir: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(run_dir, dest_dir, dirs_exist_ok=True)


def _run_single_question(question: str, *, user: str) -> Path:
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    run_id = uuid4().hex
    session_id = f"{user}_self_discover_session"
    run_dir = _init_run_dir(run_id, timestamp)

    structure, iterations = asyncio.run(_run_self_discover_planning(question))
    run_dir.joinpath("planning_result.json").write_text(
        json.dumps(
            {
                "timestamp": timestamp,
                "run_id": run_id,
                "user": user,
                "session_id": session_id,
                "request": question,
                "structure": structure,
                "iterations": iterations,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    workflow_output, step_tool_calls = _execute_plan_sequential(
        structure,
        user_message=question,
        session_id=session_id,
        user_id=user,
    )
    run_dir.joinpath("intermediate_result.json").write_text(
        json.dumps(
            {
                "timestamp": timestamp,
                "run_id": run_id,
                "user": user,
                "session_id": session_id,
                "request": question,
                "steps": _serialize_step_outputs(
                    workflow_output,
                    step_tool_calls=step_tool_calls,
                ),
                "step_tool_calls": step_tool_calls,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    findings_summary = _summarize_step_outputs(workflow_output)
    final_prompt = build_final_prompt(question, findings_summary)
    final_response, final_tool_calls = _stream_agent_response(
        self_discover_agent,
        final_prompt,
        session_id=session_id,
        user_id=user,
        stream_to_console=False,
    )
    combined_tool_calls = _dedupe_tool_calls(
        [tc for entry in step_tool_calls for tc in entry.get("tool_calls", [])]
        + final_tool_calls
    )
    run_dir.joinpath("final_result.json").write_text(
        json.dumps(
            {
                "timestamp": timestamp,
                "run_id": run_id,
                "user": user,
                "session_id": session_id,
                "request": question,
                "prompt": final_prompt,
                "response": final_response,
                "tool_calls": final_tool_calls,
                "all_tool_calls": combined_tool_calls,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return run_dir


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run Self-Discover over numbered questions.")
    parser.add_argument(
        "--only",
        type=str,
        default="",
        help="Comma-separated list of question numbers to run (e.g., 2,4,6).",
    )
    args = parser.parse_args()

    questions_path = Path("data/questions-10.txt")
    questions = _load_questions(questions_path)
    if args.only:
        wanted = {int(x.strip()) for x in args.only.split(",") if x.strip()}
        questions = [(num, q) for num, q in questions if num in wanted]
    dest_root = Path("data/self-discover")
    user = "user"

    for num, question in questions:
        run_dir = _run_single_question(question, user=user)
        dest_dir = dest_root / f"question-{num}"
        _copy_results(run_dir, dest_dir)
        print(f"Saved results to {dest_dir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
