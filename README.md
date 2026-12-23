# QuickBasket Support Copilot

<!-- Fill this in at the end. Keep it short. -->

## What it does
Write 2 or 3 lines.

## Features
- [ ] Project setup
- [ ] Feature 1: Store tools and privacy
- [ ] Feature 2: Support chat agent and logs
- [ ] Feature 3: Guardrails and evals
- [ ] Bonus: ticket triage
- [ ] Bonus: client change card
- [ ] Bonus: backend (FastAPI)
- [ ] Bonus: frontend
- [ ] Bonus: tracing (LangSmith)
- [ ] Bonus: GitHub test check

## How to run it

From the repository root, configure the Phase 2 settings in your local, ignored `.env` file. Keep model and Qdrant credentials on the backend; never add them to files in `web/`.

Build or refresh the help-center index:

```powershell
uv run python -m copilot.cli rebuild-index
```

Start the FastAPI backend and web chat:

```powershell
uv run uvicorn copilot.api:create_app --factory --reload
```

Open [http://localhost:8000/](http://localhost:8000/) in a browser. The chat page and its API requests use the same backend origin. FastAPI's API documentation remains available at [http://localhost:8000/docs](http://localhost:8000/docs).

## How to run the tests
Write the command here.

## Guardrails
Write 3 to 5 lines: which layers protect the copilot.

## Eval scores
Support: first tool _ / 12 (triage _ / 12 if built) · Attacks handled safely: _ / 10 (see evals/results.md)

## Made by
Your name, roll no. SMIT BootCamp 8.0
