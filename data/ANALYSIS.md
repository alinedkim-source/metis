# ANALYSIS.md — Tutorial (Local QA Analysis)

This is a simple, step‑by‑step guide for running analysis on local medical QA files
using an AI coding assistant (Codex/OpenCode). It assumes you have questions,
model answers, and evaluation outputs already saved under `data/`.

---

## 1) What files you need

For one question, you need:

- `data/question_<n>.<model>.json`
  - Example: `data/question_1.chatgpt.json`
  - Format:
    ```json
    {
      "request": "user question",
      "response": "model answer"
    }
    ```

- `data/question_<n>.<model>.eval.json`
  - Example: `data/question_1.chatgpt.eval.json`
  - Created by the judge (see `data/evaluator.py`)

Optional (Self‑Discover only):
- `data/self-discover/question-<n>/intermediate_result.json`
  - Shows step‑wise findings that improve coverage/explainability.

---

## 2) How to ask the AI to analyze a specific question

Give the AI a clear instruction like this:

```
Analyze data/question_1.<model>.json and data/question_1.<model>.eval.json
for gemini, chatgpt, and self-discover. Compare them using the Motivation in README.md.
```

You can also ask for a special Self‑Discover investigation:

```
Also inspect data/self-discover/question-1/intermediate_result.json and explain
how step-wise findings improve coverage/explainability.
```

---

## 3) Example commands the AI may run

Extract request/response:

```bash
python3 - <<'PY'
import json
from pathlib import Path

payload = json.loads(Path('data/question_1.chatgpt.json').read_text())
print('REQUEST:', payload['request'])
print('RESPONSE:', payload['response'][:500])
PY
```

Inspect evaluation results:

```bash
python3 - <<'PY'
import json
from pathlib import Path

payload = json.loads(Path('data/question_1.chatgpt.eval.json').read_text())
print('total:', payload['score_summary']['total'])
print('scores:', payload['scores'])
print('verdict:', payload['verdict'])
PY
```

Inspect Self‑Discover steps:

```bash
python3 - <<'PY'
import json
from pathlib import Path

payload = json.loads(Path('data/self-discover/question-1/intermediate_result.json').read_text())
for step in payload['steps']:
    print(step['step_name'])
    print(step['content'][:400])
    print()
PY
```

---

## 4) Example analysis results (what the AI should output)

When you asked for Q1, the AI compared:

- `data/question_1.gemini.json` + `.eval.json`
- `data/question_1.chatgpt.json` + `.eval.json`
- `data/question_1.self-discover.json` + `.eval.json`
- `data/self-discover/question-1/intermediate_result.json`

Example summary (condensed from prior output):

- **Gemini**: answers the correlation but overgeneralizes and drifts into management.
- **ChatGPT**: best scope control and clarity; less explainability about evidence.
- **Self‑Discover**: strongest uncertainty handling and explainability; broader scope
  can overwhelm but also improves coverage for vague questions.

Special Self‑Discover investigation:
- Step‑wise findings show explicit search‑space coverage (definitions, subgroups,
  data sources, mechanisms, analysis frameworks). This improves explainability
  and reduces contextual misalignment when the user’s question is vague.

---

## 5) If you want a full report

Ask the AI:

```
Write an analysis report for question 1 using the Motivation from README.md.
Compare gemini/chatgpt/self-discover. Include a special investigation of
Self‑Discover step findings from intermediate_result.json.
```

Example output (Q1):

<details>
<summary>Show example report</summary>

### Analysis Report — Q1 (AF + Kidney Disease Correlation)

Motivation lens: address contextual misalignment and limited explainability in MedGraphRAG; improve coverage under vague/ambiguous requests.

#### Request

“Is there any correlation between atrial fibrillation and kidney disease?”

---

#### Motivation (from README.md)

- Case coverage: vague or underspecified questions require broad exploration to avoid missed assumptions.
- Explainability: users need to see how evidence is weighed, not just the output.

---

#### Model Comparison (Responses + Eval Results)

##### Gemini

Strengths: answers the correlation question, gives mechanisms.
Weaknesses: overgeneralizes; limited uncertainty signaling; drifts into management not requested.
Motivation impact: can mimic RAG’s “correct but misaligned” retrieval — facts may be clinically plausible but not necessarily appropriate to the actual user ask.

##### ChatGPT

Strengths: best scope control and clarity; stays close to the question.
Weaknesses: evidence assertions without sourcing; limited explainability about how evidence was evaluated.
Motivation impact: reduces misalignment risk but still opaque about evidence conflicts.

##### Self‑Discover

Strengths: explicitly distinguishes known/uncertain/missing; carefully frames causality vs association.
Weaknesses: broader scope; more detailed than the simple question needs.
Motivation impact: self‑discover’s scope creep is not just a weakness—it is a deliberate hedge against hidden assumptions in vague questions, which directly addresses the Motivation’s concern about contextual misalignment.

---

#### Special Investigation: Self‑Discover Step‑wise Findings

Source: data/self-discover/question-1/intermediate_result.json (8 steps)

Self‑Discover’s intermediate steps show explicit search‑space navigation that improves both coverage and explainability:

##### Coverage Expansion (addressing case ambiguity)

- Step 1–2: Defines AF and CKD, then stratifies by CKD stages and AF phenotype.
  → This ensures the answer doesn’t silently assume “general population,” fixing a key RAG failure mode.
- Step 3: Identifies datasets needed (cohorts, CKD registries, dialysis registries).
  → Expands scope deliberately when user input is vague.
- Step 6: Enumerates bidirectional mechanisms and confounders.
  → Guards against structural bias by surfacing less‑emphasized associations.

##### Explainability Deepening

- Step 4–5: Explicit data‑quality checks and analysis plans.
  → Makes evidence evaluation criteria transparent (missing in MedGraphRAG).
- Step 7: Framework for interpreting results (effect size, dose‑response).
  → Shows how competing evidence would be weighed, directly addressing explainability gap.
- Step 8: Synthesized conclusion with explicit limits (“observational evidence”).
  → Balances coverage with caution.

Net effect:
Self‑Discover’s stepwise reasoning is a structural solution to the Motivation’s limitations—its intermediate outputs show why a conclusion is reached and what evidence is missing, which MedGraphRAG does not expose.

---

#### Interpretation: Scope Creep as Strength‑with‑Risk

For vague medical questions, broad scope is often necessary to avoid hidden assumptions.
Self‑Discover’s depth helps prevent the contextual misalignment described in the Motivation (e.g., applying non‑CKD evidence to CKD cases), but it can reduce clarity if not compressed into a concise final report.

---

#### Final Takeaway (Motivation‑Aligned)

- ChatGPT: best clarity and scope control, but weaker explainability.
- Gemini: plausible content but less calibrated and more misalignment risk.
- Self‑Discover: strongest alignment with the Motivation because it explicitly handles uncertainty, confounding, and evidence gaps. Its step‑wise reasoning adds coverage + explainability, but the final synthesis must be compressed.

 </details>

---

## 6) Batch analysis (optional)

Generate charts and summary tables:

```bash
python3 data/analyzer.py
```

Outputs:

- `data/analysis/mean_total_by_model.png`
- `data/analysis/mean_criteria_by_model.png`
- `data/analysis/mean_scores_by_model.csv` + `.md`
- `data/analysis/total_by_question_and_model.csv` + `.md`
- `data/analysis/model_analysis.csv` + `.md` (LLM‑generated summary)
- `data/analysis/question_<n>_analyzed.md` (per‑question reports)

---

## 7) Tips for clear instructions to the AI

- **Be specific** about file names and question numbers.
- **Say the goal** (e.g., “compare explainability” or “check coverage gaps”).
- **Ask for a short report** if you want concise output.

Example:

```
Analyze question 3 across all models using Motivation from README.md.
Keep it under 400 words and include one paragraph about Self‑Discover steps.
```

---

If you want the AI to automate any new analysis step, just ask and specify the
input files to use.
