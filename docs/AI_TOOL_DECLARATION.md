# AI Tool Declaration

Course: AI-4009 Generative AI, Assignment 4. Project: Experience Vault (Section B).

## AI components inside the product

The product itself calls Groq `openai/gpt-oss-120b` and Google `gemini-3.8-flash` through hosted APIs, and uses `BAAI/bge-small-en-v1.5`
locally for embeddings. Their purpose is described in `docs/AI_CARD.md`.

## AI tools used to build the product and write the documents

| Member | Tool | Purpose |
|---|---|---|
| Maryam Fatima | Claude (Anthropic): chat and agentic coding assistant | Drafting and revising the Assignment 3 proposal in LaTeX; reviewing the repository against the Assignment 4 rubric; fixing and extending the evaluation harness (`eval/run.py`: resumable runs, rejection of silent fallbacks, UTF-8 output); writing the Assignment 4 documents in `docs/` (architecture, AI card, requirements, user guide, API notes, this declaration), the evaluation report, and the slide deck |
| Eman Ul Huda | Claude (Anthropic): coding assistant | Help writing and debugging code for the parts of the product Eman worked on. The design decisions, feature choices, and what to build and keep were Eman's own; generated code was read, run and tested before it was kept |
| Iman Suleman | Claude (Anthropic): coding assistant | Help writing and debugging code, and drafting documents, for the parts Iman worked on. The decisions (scope, evaluation design, what to include) were Iman's own; the output was reviewed, run and edited before it was kept |

## How AI output was handled

- Generated code was run and tested (`python -m pytest -q tests`) before use; evaluation numbers in the documents come from the saved files in `eval/results/`, not from an AI tool's estimate.
- AI-written text was reviewed and edited by the team. Every member is responsible for being able to explain the work.
- No API keys or personal data were pasted into an AI tool. Real keys are only in each member's local `.env`, which is not committed.

*Each member must complete and confirm their own row before submission.*
