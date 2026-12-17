# Architecture notes

This file records the decisions that are easy to miss when reading the graph from top to bottom.

## The model plans. The service writes.

`OpenAISupervisor` must return a `SupervisorDecision`: an intent, an optional order id, and one next agent. The graph routes on `next_agent`. It does not scan the customer sentence for keywords in the OpenAI path.

`ScriptedSupervisor` exists only when `LLM_BACKEND=scripted`. Tests and the offline UI use it so the same graph, tools, database rules, and approval interrupt run without an API key. It is not a hidden fallback inside the OpenAI path. If the live backend is selected and the key is missing, graph construction raises `ConfigurationError`.

Order IDs proposed by the model are accepted only when that same ID appears in the conversation text. A prompt that asks the model to switch to someone else's order does not become a tool argument.

## Tools are functions, not model-bound tool calls.

The order, policy, ticket, and eligibility functions are normal Python. Agent nodes call them. `create_refund_request` and `cancel_order` are reached from `apply_approval_decision` after the approval node has checked the resume payload.

Giving those two functions to an OpenAI tool-calling loop would let a prompt-injected document or a customer sentence ask for execution. The extra agent would not make that safer. The execute node is the one place that performs the side effect.

## Approval is an event, not a sentence.

`approval_node` calls LangGraph `interrupt()` and stops. The resume value is whatever the API passes to `Command(resume=...)`. The node accepts it only when all of these are true:

- `decision` is `approved` or `rejected`
- `customer_id` equals the customer stored on the thread
- `pending_action_id` equals the action the refund agent created

The chat route refuses to start a new model turn while an interrupt is waiting. "I approve this" stays in the transcript and does not call the execute node.

The pending row is updated with a conditional `status = pending` write before the side effect. A second approval sees the row already executed and returns the stored result. The refund table also has a unique `idempotency_key`.

If the process restarts and the checkpoint is gone, the approval route can still apply the same decision through `apply_approval_decision`. That path is still the authenticated HTTP handler, not the model.

## Policy answers are retrieved, then checked.

Documents are split to about 500 characters, embedded, and stored in Chroma with the file name and policy type. Retrieval returns those fields with the passage.

The local encoder is deterministic hashing. A local hit also has to share meaningful tokens with the question, because hashing is not a semantic model. The OpenAI encoder uses cosine distance. Either way, an empty or irrelevant result sets `verified` to false and the customer is told the point cannot be verified.

The response prompt receives the verified summary. `enforce_grounding` then rejects success claims when `action_result.executed` is not true, and it rejects a policy answer that does not admit a miss when retrieval was unverified.

## State and storage

Graph state holds ids, tool payloads, the trace, and messages. It does not hold a SQLAlchemy session. The session for the current request is a context variable, because a session cannot be checkpointed.

Conversation rows and messages are the UI history. The checkpointer is the LangGraph memory used to resume an interrupt. Agent logs and workflow events feed the admin counts.

## Reliability boundaries

- ORM calls stay on the request thread. A SQLAlchemy session shared with a worker thread would be unsafe. PostgreSQL gets `statement_timeout`. Retries cover `OperationalError` only.
- Expected problems (unknown order, not eligible, not the owner) are result objects. Unexpected exceptions become `api_failure` without a raw database message.
- `MAX_AGENT_STEPS` forces the supervisor to the response agent. LangGraph `recursion_limit` is a second backstop.

## What is intentionally not an agent

Password checks, seed data, money formatting, idempotency, and the grounding rewrite are ordinary functions. Wrapping them in agents would add steps without a decision the model is qualified to make.
