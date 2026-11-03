# ADR-007: LangChain for agent tools, LangGraph only for the stateful review workflow

Status: Accepted (2026-11-03)

## Context
The assistant needs tool calling across local (Ollama) and hosted providers; the review workflow needs persistent state, conditional branching, human interrupt and resume. Avoid frameworks used only for appearance.

## Decision
- LangChain: tool definitions (typed Pydantic args), provider-agnostic chat models, tool-calling loop for the Document Assistant.
- LangGraph: only the human-in-the-loop review graph (load → checks → triage → model analysis → verifier → human interrupt → report) with `PostgresSaver` checkpoints.
- Structured extraction and research calls use our own thin `LlmProvider` (no framework) so prompts, parameters and raw outputs are fully controlled and reproducible.

## Alternatives
Direct vendor SDKs everywhere (max control, re-implement tool loop and checkpointing); LangGraph for everything (unnecessary for single-shot extraction); LlamaIndex/Haystack (stronger in ingestion, weaker for HITL graphs).

## Consequences / risks
Two framework dependencies with fast-moving APIs — pin versions, verify docs at implementation time. Tool-calling reliability of small local models must be measured (tool-calling eval set) before trusting them.

## Reversibility
Medium: tools are plain functions with Pydantic schemas, reusable without LangChain; graph nodes are plain functions.

## Implementation note (2026-11-04)
LangChain tools and the tool-calling loop exist in `qurylys.agents` (7 read-only tools, 6 iterations, 12 tool calls, 60 s per turn; the hosted-budget guard wraps the chat model). LangGraph is installed but the review graph is **not implemented**; `POST /reviews/{thread_id}/resume` does not exist.
