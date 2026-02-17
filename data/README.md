# data/ README

This folder contains evaluation inputs/outputs and a simple runner for the
LLM-as-a-judge.

## File types

- `case_1.<model>.json`
  - Single-case inputs (e.g., `case_1.gemini.json`, `case_1.chatgpt.json`,
    `case_1.self-discover.json`).
  - Format (minimum):
    ```json
    {
      "request": "user question",
      "response": "model answer"
    }
    ```

- `question_<n>.<model>.json`
  - Batch inputs for numbered questions (1–10).

- `*.eval.json`
  - Output files produced by the judge. These are created next to each input
    file with the same stem.

- `questions-10.<model>.txt`
  - Source text used to generate the `question_<n>.<model>.json` files.

## Run evaluation

From repo root:

```bash
python3 data/evaluator.py gemini
python3 data/evaluator.py chatgpt
python3 data/evaluator.py self-discover
```

Optional count:

```bash
python3 data/evaluator.py gemini --count 10
```

## Judge input requirements

The judge expects JSON with:
- `request`
- `response`

Optional fields (used only if present):
- `context`
- `allowed_evidence`
- `red_flags`

## Self-Discover batch runner

Run the Self-Discover pipeline over `data/questions-10.txt` and copy each run’s
results into `data/self-discover/question-<n>/`:

```bash
python3 data/self-discover.py
```

Run only specific question numbers:

```bash
python3 data/self-discover.py --only 2,4,6,8,10
```

## Build self-discover batch file

Generate `data/questions-10.self-discover.txt` from
`data/self-discover/question-<n>/final_result.json`:

```bash
python3 data/make_data_for_evaluator.py
```
