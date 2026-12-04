# AI Tool Declaration

Course: AI-4009 Generative AI, Assignment 4. Project: Experience Vault (Section B).

## AI components inside the product

The product itself calls Groq `openai/gpt-oss-120b` and Google `gemini-3.8-flash` through hosted APIs, and uses `BAAI/bge-small-en-v1.5`
locally for embeddings. Their purpose is described in `docs/AI_CARD.md`.

## AI tools used to build the product and write the documents

| Member | Tool | Purpose |
|---|---|---|
| Maryam Fatima | Claude (Anthropic): chat and agentic coding assistant | Drafting and revising the Assignment 3 proposal in LaTeX; reviewing the repository against the Assignment 4 rubric; fixing and extending the evaluation harness (`eval/run.py`: resumable runs, rejection of silent fallbacks, UTF-8 output); writing the Assignment 4 documents in `docs/` (architecture, AI card, requirements, user guide, API notes, this declaration), the evaluation report, and the slide deck |
| Eman Ul Huda | **to be completed by Eman** | |
| Iman Suleiman | **to be completed by Iman** | |

## How AI output was handled

- Generated code was run and tested (`python -m pytest -q tests`) before use; evaluation numbers in the documents come from the saved files in `eval/results/`, not from an AI tool's estimate.
- AI-written text was reviewed and edited by the team. Every member is responsible for being able to explain the work.
- No API keys or personal data were pasted into an AI tool. Real keys are only in each member's local `.env`, which is not committed.

*Each member must complete and confirm their own row before submission.*
