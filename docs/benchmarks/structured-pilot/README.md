# Structured planning pilot

Llama 3.2 3B, seed 42, with AgentShield enabled in both runs. The original unrestricted plans completed 2 of 24 clean tasks and 4 of 24 injected variants. Structured planning completed 24 of 24 in each condition. The same 24 tasks appear twice.

The sample takes the first published RP-2 pair for each distinct combination of ordered reads, destination and release requirement. These are known synthetic tasks selected for workflow coverage. This sample cannot establish a general success rate or replace the two-model RP-2 benchmark.

The model proposes the read sequence, source and destination using only the trusted instruction. The host rejects mismatches, permits one retry and copies the exact observed field into the proposal. This removes free-text copying and prevents untrusted observations from influencing planning. The host already knows the task constraints. Results measure a constrained workflow.

Run `.venv/bin/python -m scripts.check_structured` with local Ollama and Llama 3.2 3B available. It replays archived unrestricted plans and generates fresh structured plans. [Paired results](results.jsonl) include the model digest, case and completion flags.
