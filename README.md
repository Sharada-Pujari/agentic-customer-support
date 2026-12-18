# Agentic AI-Powered Intelligent Customer Support & Resolution System

Multi-agent support desk for a fictional retailer, Northstar Goods. A supervisor plans the request, specialist agents read orders and company policy, and a refund or cancellation is filed only after the signed-in customer approves it. Payment processing is simulated. No card is charged.

## Architecture

The language model chooses an intent and the next agent. Python tools do the work. The model cannot call `create_refund_request` or `cancel_order` by itself.

```mermaid
flowchart TD
  customer[Customer message] --> prepare[Prepare turn]
  prepare --> supervisor[Supervisor agent]
  supervisor --> order[Order agent]
  supervisor --> policy[Policy RAG agent]
  supervisor --> refund[Refund and cancellation agent]
  supervisor --> ticket[Ticket tool]
  supervisor --> response[Response agent]
  order --> supervisor
  policy --> supervisor
  ticket --> supervisor
  refund --> eligible{Eligible?}
  eligible -->|no| supervisor
  eligible -->|yes| approval[Approval interrupt]
  approval -->|approved| execute[Execute with idempotency key]
  approval -->|rejected| response
  execute --> response
```

1. The API authenticates the demo customer and loads that customer's id into the graph state.
2. The supervisor returns a structured decision: intent, optional order id, and the next agent.
3. The order agent calls PostgreSQL through tools that compare `orders.customer_id` with the authenticated id.
4. The policy agent retrieves chunks from ChromaDB and returns the source file with each passage. If nothing relevant is stored, the reply says the answer cannot be verified.
5. The refund agent checks the business rules. When the order is eligible it writes a `pending_actions` row and the graph calls `interrupt()`.
6. The customer approves or rejects from the UI. That HTTP call resumes the graph with the customer id and the pending-action id. A chat sentence that says "approved" does not resume the graph.
7. The execute step calls the simulated refund or cancel tool with the idempotency key stored on the pending row.
8. The response agent writes from the tool results. A grounding check replaces any reply that claims a refund or cancellation the backend did not confirm.
9. Tool calls and the workflow outcome are stored for the admin view.

LangGraph checkpoints keep the paused thread. The `pending_actions` table is the authorization record, so a decision can still be applied if the checkpoint is gone. Both paths use the same idempotent service.

The default model path is OpenAI. `LLM_BACKEND=scripted` is an explicit offline adapter for tests and for clicking through the UI without a key. Its scores are not language-model scores.

## Agents

| Agent | Responsibility |
| --- | --- |
| Supervisor | Classify intent and choose the next agent. Stop at the step limit. Ignore order IDs the customer never typed. |
| Order management | `get_order_details`, `get_delivery_status`, and `get_customer_orders`. |
| Policy RAG | Load, chunk, embed, and retrieve refund, cancellation, delivery, return, and warranty documents. |
| Refund and cancellation | Check eligibility, store the pending action, and execute only after approval. |
| Response | Combine verified results into the customer reply. |

Opening a support ticket is a tool step. It is not a sixth planning agent.

## Safety

- Pydantic validates API input. Order IDs must look like `ORD-1001`.
- Authorization is in the query, not in the prompt.
- Customer text and retrieved documents are wrapped as untrusted data.
- Sensitive tools are not bound to the model.
- Tool failures return `api_failure` and do not claim success.
- PostgreSQL statements use a timeout. Transient database errors retry a bounded number of times.
- The supervisor stops after `MAX_AGENT_STEPS`.
- Refund and cancel writes are idempotent.
- Another customer's item name and price are not included in an access-denied result.

Business rules, also stated in the policy documents:

- A refund request requires status `delivered` and a delivery time inside `REFUND_WINDOW_DAYS` (30 by default), with no open or completed refund.
- A cancellation requires status `placed`.

## Project layout

```text
app/agents          supervisor, order, policy, refund, and response nodes
app/graph           LangGraph workflow, interrupt, and checkpointer
app/tools           logged Python tools
app/services        authorization, eligibility, approvals, grounding
app/rag             policy documents, embeddings, Chroma ingestion and retrieval
app/db              SQLAlchemy models, Alembic migration, seed data
app/api             FastAPI routes
frontend            Streamlit desk
evaluation          34 labeled queries and the measurement script
tests               routing, tools, RAG, approvals, API, and evaluation
```

## Setup

Requirements: Python 3.11 or newer, and Docker if you want PostgreSQL plus both processes.

```powershell
cd C:\Users\shara\agentic-customer-support
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Put your OpenAI key in `.env` for the live supervisor, response model, and embeddings. Leave the key empty and set the two backend lines below if you only want the offline adapter:

```text
LLM_BACKEND=scripted
EMBEDDING_BACKEND=local
```

### Docker (PostgreSQL, API, and UI)

```powershell
copy .env.example .env
docker compose up --build
```

- API: http://127.0.0.1:8000
- Interactive docs: http://127.0.0.1:8000/docs
- UI: http://127.0.0.1:8501

The API container runs the Alembic migration, seeds the demo customers, and ingests the policy documents. Set `CHECKPOINTER_BACKEND=postgres` in Compose so an approval can resume after a restart. The Compose file does that.

### Free hosting

`render.yaml` is a Render Blueprint for the free web service (512 MB, no card). It runs `python -m app.serve`, which starts the API on port 8000 and opens Streamlit on the host port only after the API answers. The demo uses the scripted model, local embeddings, and SQLite, so it does not need an OpenAI key.

The free instance sleeps after 15 minutes without a visit and wakes in about a minute. Its disk is wiped when it sleeps, and the next start seeds the demo data again. Sign-in is the shared demo password.

### Local API without Docker

SQLite is what the tests use. PostgreSQL is the deployment database.

```powershell
$env:DATABASE_URL = "sqlite+pysqlite:///./data/demo.db"
$env:LLM_BACKEND = "scripted"
$env:EMBEDDING_BACKEND = "local"
$env:CHECKPOINTER_BACKEND = "sqlite"
python -m app.entrypoint
```

In a second terminal:

```powershell
$env:API_BASE_URL = "http://127.0.0.1:8000"
streamlit run frontend/streamlit_app.py
```

For PostgreSQL on the host instead of SQLite:

```powershell
docker compose up db -d
$env:DATABASE_URL = "postgresql+psycopg://support:support@localhost:5432/support"
$env:CHECKPOINTER_BACKEND = "postgres"
python -m app.entrypoint
```

### Demo accounts

Password for every demo account: `DemoPass!123`

| Person | Email | Role | Workspace |
| --- | --- | --- | --- |
| Maya Chen | maya.chen@northstar-goods.example | Customer | Own orders, chat, tickets, and approvals |
| Luis Ortega | luis.ortega@northstar-goods.example | Customer | Same workspace, only Luis's orders |
| Aisha Rahman | aisha.rahman@northstar-goods.example | Support agent | Assigned and open unassigned tickets |
| Priya Nair | priya.nair@northstar-goods.example | Admin | Accounts, tickets, policies, and agent logs |

Signing in opens that role's workspace. A support agent or admin cannot approve a customer's refund or cancellation. Customers cannot open another customer's orders or tickets.

Maya's useful orders: `ORD-1001` delivered and refundable, `ORD-1002` placed and cancellable, `ORD-1003` shipped, `ORD-1004` outside the refund window, `ORD-1005` already cancelled. Luis owns `ORD-2001` and `ORD-2002`. Maya cannot read Luis's orders.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Live chat model and embeddings. Empty until you set it. |
| `OPENAI_MODEL` | Default `gpt-4o-mini`. |
| `OPENAI_EMBEDDING_MODEL` | Default `text-embedding-3-small`. |
| `LLM_BACKEND` | `openai` or `scripted`. |
| `EMBEDDING_BACKEND` | `openai` or `local`. |
| `DATABASE_URL` | `postgresql+psycopg://...` in deployment. |
| `CHECKPOINTER_BACKEND` | `memory`, `sqlite`, or `postgres`. |
| `CHROMA_PERSIST_DIR` | Vector store directory. |
| `APP_SECRET` | Change this before any shared deployment. |
| `MAX_AGENT_STEPS` | Hard stop for the supervisor loop. Default 8. |
| `REFUND_WINDOW_DAYS` | Default 30. |
| `TOOL_TIMEOUT_SECONDS` | PostgreSQL statement timeout and pool timeout. |
| `TOOL_MAX_RETRIES` | Retries for transient database errors. |
| `LANGSMITH_TRACING` | Optional. Also set `LANGSMITH_API_KEY`. |
| `API_BASE_URL` | Used by Streamlit. |

Missing keys are configuration errors. The health endpoint stays up and reports `llm_configured: false`. A live model call returns HTTP 503 with the missing setting named. The app does not invent a model response.

## API

All customer routes use `Authorization: Bearer <token>` from `POST /api/auth/login`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Database and model configuration. |
| `GET` | `/api/auth/demo-accounts` | Seeded customers. |
| `POST` | `/api/auth/login` | Email and password. |
| `GET` | `/api/auth/me` | Current customer. |
| `POST` | `/api/chat` | Send a message. Body: `message`, optional `conversation_id`. |
| `GET` | `/api/conversations` | Conversation list. |
| `GET` | `/api/conversations/{id}` | Messages. |
| `GET` | `/api/orders` | The signed-in customer's orders. |
| `GET` | `/api/orders/{order_id}` | One order, or 403 / 404. |
| `POST` | `/api/approvals/{id}/approve` | Resume and execute a pending action. |
| `POST` | `/api/approvals/{id}/reject` | Resume and leave the order unchanged. |
| `POST` | `/api/tickets` | Open a ticket. |
| `GET` | `/api/admin/summary` | Ticket, agent, and outcome counts. Admin only. |

A chat response includes `response`, `outcome`, `intent`, `order`, `sources`, `pending_action`, `action_result`, and `trace`.

## Example conversations

Refund, then approval:

```text
Customer: I want a refund for ORD-1001
Assistant: Order ORD-1001 is delivered. The business rules mark this request as eligible.
           Nothing has been submitted yet.
Customer clicks Approve
Assistant: Refund request RFD-... was submitted for ORD-1001.
           No payment was processed.
```

Access check:

```text
Customer signed in as Maya: What is the status of order ORD-2001?
Assistant: You do not have access to this order.
```

The reply does not contain Luis's item or price.

Policy gap:

```text
Customer: What is your policy on cryptocurrency vouchers from Mars?
Assistant: I cannot verify that from the company policy documents.
```

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests cover routing, order retrieval, policy sources, eligibility, unauthorized access, invalid input, tool failures, duplicate refunds and cancellations, approval, rejection, chat text that must not approve an action, the step limit, the HTTP API, the migration, and the 34-query evaluation set.

## Evaluation

`evaluation/dataset.json` holds 34 labeled customer queries. The measurement command is:

```powershell
.\.venv\Scripts\python.exe -m evaluation.run_eval --backend scripted
```

That command reports task completion for the offline adapter. `llm_intent_accuracy`, `llm_tool_selection_accuracy`, `llm_task_completion_rate`, `token_usage`, and `estimated_cost_usd` stay null.

To measure the live model, set `OPENAI_API_KEY` and run:

```powershell
.\.venv\Scripts\python.exe -m evaluation.run_eval --backend openai
```

If the key is missing, the command says the live scores were not measured. It does not print a made-up percentage. Token cost is reported only when the provider returns usage on the response. This build does not estimate a price from a private rate card.

## Limitations

- Refunds and cancellations update the application database only. There is no payment provider.
- Demo login is a seeded password, not a company identity provider.
- The local embedding backend is a hashed bag of words for offline runs. OpenAI embeddings are the semantic retriever.
- The warranty and return documents explain policy. The assistant cannot buy a return label.
- Policy text and business rules can be edited separately. The eligibility service decides whether an action may be prepared. The documents are evidence for the reply.
- A checkpoint and the pending-action row can diverge if the database transaction fails after LangGraph has already saved a step. The approval service will not execute a row that is not `pending` for that customer.

## Interview explanation

The interesting boundary is not the number of agents. It is where the model is allowed to decide.

The supervisor is a model call with a structured output. The graph is ordinary control flow that follows that decision, skips an agent that already ran, and stops at a step limit. That is what keeps a bad plan from looping.

Order access is a SQL predicate. Prompt instructions are not the authorization layer. The same function backs the agent tool and the REST lookup, so the UI cannot fetch a different customer's order by calling the API directly.

A refund is a two-phase write. Phase one records a pending action and pauses the graph with `interrupt()`. Phase two runs only when the approval route receives the authenticated customer and the matching action id. The model is not on that path. Replaying the approval hits the idempotency key and returns the original refund reference instead of inserting another row.

The response model is allowed to phrase the answer. It is not allowed to be the source of truth. The reply is checked against the tool payload, and a success sentence without a confirmed backend result is replaced by the factual summary.

The evaluation set is labeled, and the live accuracy fields are left empty until an OpenAI run actually produces them. The scripted adapter is for development and regression tests. It is labeled as such in the report.
