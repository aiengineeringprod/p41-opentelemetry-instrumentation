# ADR 0003: An explicit bounded loop instead of LangGraph

Status: accepted for this slice.

Context: the standard suggests LangGraph for stateful graphs. This project needs one linear loop with budget checks before
each step, an explicit deadline, and a fixed set of outcomes. The telemetry boundary is what the PRD asks to learn.

Decision: `app/agent.py` implements the loop in plain async Python. Each stage is a function with one span. Budgets are
checked before the call they guard.

Consequences: fewer dependencies and a visible control flow. Graph checkpointing is not available, and runs are not resumable
after a crash (an interrupted run stays `running`). A future project can move the loop into LangGraph without changing the spans.
