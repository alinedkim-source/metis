import asyncio
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

import fast_json_repair

from medical_agent.deep_research.llm import LLM
from medical_agent.deep_research.reasoning.self_discover import (
    reasoning_modules as default_reasoning_modules,
)

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


class SelfDiscover:
    """Reasoning workflow that iteratively builds a plan from generic modules."""

    def __init__(self, llm: LLM) -> None:
        self.llm = llm

    async def select_reasoning_modules(
        self,
        task_description: str,
        reasoning_modules: List[str],
        previous_justification: Optional[str] = None,
        previous_modules: Optional[str] = None,
    ) -> str:
        """Select reasoning modules relevant to the task."""
        system_prompt = (
            "For the given task, select 1 to 5 reasoning modules that are crucial to "
            "solve the task. Respond with only the module names."
        )

        if previous_modules:
            user_content = (
                "Your goal is to add more modules based on the feedback from the "
                "previous selection. If nothing relevant, reply with creative ideas "
                "to resolve the task.\n\n"
                f"# Task\n{task_description}\n\n"
                f"# Already selected modules\n{previous_modules}\n\n"
                f"# Feedback\n{previous_justification}\n\n"
                "Which of the following reasoning modules are relevant? You can reuse "
                "previous modules. Do not elaborate on why.\n\n"
                + "\n".join(reasoning_modules)
            )
        else:
            user_content = (
                f"## Task\n{task_description}\n\n"
                "## Reasoning Modules\n"
                + "\n".join(reasoning_modules)
                + "\n\nReturn only the names of the selected modules."
            )

        logger.info("🧠 Selecting reasoning modules")
        try:
            response = await self.llm.ask(
                messages=[{"role": "user", "content": user_content}],
                system_msgs=[system_prompt],
            )
            result = response.strip()
            logger.info("Selected reasoning modules:\n%s", result)
            return result
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Failed to select reasoning modules: %s", exc, exc_info=True)

        logger.warning("Falling back in select_reasoning_modules.")
        fallback_msg = "Unable to determine relevant modules."
        logger.info("Selected reasoning modules fallback:\n%s", fallback_msg)
        return fallback_msg

    async def adapt_reasoning_modules(
        self,
        selected_modules: str,
        task_example: str,
    ) -> str:
        """Adapt selected reasoning modules to the specific task."""
        system_prompt = (
            "You are a reasoning specialist adapting modules for a specific task."
        )
        user_content = (
            "Without solving the full task, adapt the following reasoning modules so "
            "they become specific to our task.\n"
            f"{selected_modules}\n\n"
            f"Our task:\n{task_example}"
        )

        logger.info("🧠 Adapting selected reasoning modules")
        try:
            response = await self.llm.ask(
                messages=[{"role": "user", "content": user_content}],
                system_msgs=[system_prompt],
            )
            result = response.strip()
            logger.info("Adapted reasoning modules:\n%s", result)
            return result
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Failed to adapt reasoning modules: %s", exc, exc_info=True)

        logger.warning("Falling back in adapt_reasoning_modules.")
        fallback_msg = "Unable to adapt reasoning modules to task."
        logger.info("Adapted reasoning modules fallback:\n%s", fallback_msg)
        return fallback_msg

    async def implement_reasoning_structure(
        self,
        adapted_modules: str,
        task_description: str,
        *,
        max_retries: int = 2,
        retry_delay: float = 0.5,
    ) -> List[Dict[str, Any]]:
        """Turn adapted modules into an actionable reasoning structure."""
        system_prompt = (
            "You are a reasoning structure planner. Transform the adapted modules "
            "into an optimized, actionable reasoning plan for execution. Preserve "
            "distinct tasks, remove redundancy, ensure logical ordering, and respond "
            "as a strictly formatted JSON array of steps."
        )
        user_content = (
            f"## Task\n{task_description}\n\n"
            f"## Adapted Reasoning Modules\n{adapted_modules}\n\n"
            "### JSON Format\n"
            '[\n'
            '  { "step": "Step 1", "content": "First optimized, actionable step..." },\n'
            '  { "step": "Step 2", "content": "Next optimized, actionable step..." }\n'
            "]\n\n"
            "Do not include commentary outside of the JSON."
        )

        for attempt in range(max_retries + 1):
            try:
                if attempt == 0:
                    logger.info("🧠 Implementing reasoning structure")
                else:
                    logger.info("🔁 Retrying reasoning structure generation (attempt %s)", attempt + 1)

                response = await self.llm.ask(
                    messages=[{"role": "user", "content": user_content}],
                    system_msgs=[system_prompt],
                )
                structured = fast_json_repair.loads(response)
                if isinstance(structured, list) and all(
                    isinstance(step, dict) and "step" in step and "content" in step
                    for step in structured
                ):
                    logger.info(
                        "Implemented reasoning structure:\n%s",
                        json.dumps(structured, indent=2),
                    )
                    return structured
                logger.warning("Parsed structure is not valid, retrying.")
            except json.JSONDecodeError as exc:
                logger.warning("JSON parsing failed: %s", exc, exc_info=True)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Unexpected failure: %s", exc, exc_info=True)

            await asyncio.sleep(retry_delay)

        logger.warning("All attempts failed. Falling back to default structure.")
        default_steps = ["Analyze request", "Execute task", "Verify results"]
        default_structure = [
            {"step": f"Step {index + 1}", "content": step}
            for index, step in enumerate(default_steps)
        ]
        logger.info(
            "Implemented reasoning structure fallback:\n%s",
            json.dumps(default_structure, indent=2),
        )
        return default_structure

    async def evaluate_reasoning_structure(
        self,
        structure: List[Dict[str, Any]],
        task_description: str,
    ) -> Dict[str, Any]:
        """Evaluate whether the reasoning structure is sufficient for the task."""
        system_prompt = (
            "You are an efficient evaluator of reasoning structure. Avoid overthinking. "
            "If the structure clearly meets the task, approve it concisely."
        )
        user_content = (
            "Evaluate whether the following reasoning structure fully and efficiently "
            f"addresses the task '{task_description}'. Respond ONLY with a JSON object "
            'like {"is_sufficient": true/false, "justification": "..."}\n\n'
            f"Structure:\n{json.dumps(structure, indent=2)}"
        )

        logger.info("🧠 Evaluating reasoning structure")
        try:
            response = await self.llm.ask(
                messages=[{"role": "user", "content": user_content}],
                system_msgs=[system_prompt],
            )
            parsed = fast_json_repair.loads(response)
            if isinstance(parsed, dict):
                return {
                    "is_sufficient": bool(parsed.get("is_sufficient", True)),
                    "justification": str(parsed.get("justification", "")),
                }
            logger.warning("Evaluation response was not a JSON object. Using fallback.")
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Failed to evaluate reasoning structure: %s", exc, exc_info=True)

        return {
            "is_sufficient": True,
            "justification": "Defaulting to sufficient due to evaluation error.",
        }

    async def plan(
        self,
        task: str,
        *,
        reasoning_modules: Optional[List[str]] = None,
        max_iterations: int = 3,
    ) -> List[Dict[str, Any]]:
        """Run the full self-discover loop until the structure is approved."""
        structure, _ = await self.plan_with_trace(
            task,
            reasoning_modules=reasoning_modules,
            max_iterations=max_iterations,
        )
        return structure

    async def plan_with_trace(
        self,
        task: str,
        *,
        reasoning_modules: Optional[List[str]] = None,
        max_iterations: int = 3,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Run the self-discover loop and return the trace for each iteration."""
        implemented_structure: Optional[List[Dict[str, Any]]] = None
        previous_justification: Optional[str] = None
        previous_selected_modules: Optional[str] = None
        available_modules = list(reasoning_modules if reasoning_modules is not None else default_reasoning_modules)
        iterations: List[Dict[str, Any]] = []

        for iteration in range(1, max_iterations + 1):
            logger.info("=== Self-discover iteration %s ===", iteration)

            selected_modules = await self.select_reasoning_modules(
                task,
                available_modules,
                previous_justification,
                previous_selected_modules,
            )
            previous_selected_modules = selected_modules

            adapted_modules = await self.adapt_reasoning_modules(selected_modules, task)
            implemented_structure = await self.implement_reasoning_structure(adapted_modules, task)

            feedback = await self.evaluate_reasoning_structure(implemented_structure, task)
            previous_justification = feedback.get("justification", "No justification provided.")

            iterations.append(
                {
                    "iteration": iteration,
                    "selected_modules": selected_modules,
                    "adapted_modules": adapted_modules,
                    "implemented_structure": implemented_structure,
                    "feedback": feedback,
                }
            )

            if feedback.get("is_sufficient", True):
                logger.info("Self-discover converged at iteration %s", iteration)
                break

        return implemented_structure or [], iterations


__all__ = ["SelfDiscover"]
