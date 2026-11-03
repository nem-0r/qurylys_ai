"""Document Assistant: LangChain tool-calling agent (ADR-007, BP-07).

Security invariants (enforced by construction, covered by tests/unit/test_agent_*):
- project_id is bound server-side in the tool runtime and is not part of any tool schema.
- tools are read-only; the tool set is fixed per request and cannot be changed by content.
- every model call goes through GuardedChat -> BudgetGuard -> ledger (purpose=chat).
"""
