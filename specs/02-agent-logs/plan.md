# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. It does not add or change Feature 2 rules.

## 1. Approach

Build the support chat as a LangChain 1.x `create_agent` application. Feature 1 remains the source of truth for order, product, refund, and ticket behavior. `copilot/agent.py` receives a model and `Store` instance, wraps the five existing store methods as LangChain tools, adds the policy/system instructions, and uses middleware for logging and tool errors. It must not construct a model or hold shared mutable state.

`copilot/logs.py` owns JSONL writing and log summaries. `copilot/cli.py` owns only terminal interaction and commands. Chat memory uses LangGraph's in-memory checkpointer unless a caller supplies one. Tests use `tests/fakes.py::FakeChatModel` and never call a real model or API key.

Feature 2 stops before Feature 3 guardrails: no input guardrail middleware, leak middleware, PII middleware, human approval middleware, or AI/tool limits are implemented in this feature.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/agent.py` | New | `TOOL_NAMES`, `build_agent()`, exact five tools, system prompt/policies, chat middleware, and tool-error handling |
| `copilot/logs.py` | New | `log_event()` and `summarize_logs()` with recursive PII masking and JSONL behavior |
| `copilot/cli.py` | New | `chat`, `logs`, and `logs --last 20` terminal commands; `new` and `exit` chat controls |
| `copilot/store.py` | Existing; no contract changes | Provides the store methods already implemented for R1 to R18 |
| `copilot/safety.py` | Existing; reuse | Provides `mask_pii()` for recursive log masking and existing privacy behavior |
| `copilot/config.py` | Existing; no model changes in agent code | Keeps environment model/key/rate-limit configuration in settings |
| `tests/test_agent.py` | New | Offline agent/tool/memory/error tests using `tests/fakes.py::FakeChatModel` |
| `tests/test_logs.py` | New | Offline JSONL masking, event shape, summary, and CLI log-output tests |
| `tests/fakes.py` | Existing; reuse or minimally extend only if a test requires | Scripted fake chat model, tool binding, and message recording |
| `tests/test_setup.py` | Existing; retain | Setup, data, fake-model, and environment coverage |
| `data/policies.md` | Existing, unchanged | Source policy text included in the agent system instructions |
| `logs/` | Runtime-created, ignored by Git | Default JSONL log location |

No implementation file may create a model except `copilot/config.py`. No global variable may hold stores, chats, tickets, refunds, or checkpointers.

## 3. Architecture and data flow

### Agent creation

1. `build_agent(model, store, checkpointer=None, log_path=...)` validates no model creation responsibility belongs inside it.
2. Read `data/policies.md` and build a system prompt that includes QuickBasket behavior.
3. Create exactly five LangChain tools with exact names and input names:
   - `get_order(order_id: str)`
   - `find_products(query: str)`
   - `check_refund(order_id: str, sku: str, reason: str)`
   - `issue_refund(order_id: str, sku: str, reason: str)`
   - `create_ticket(summary: str, category: str, priority: str, order_id: str = optional)`
4. Each tool calls the matching method on the supplied store and returns JSON/text to the model.
5. Add only Feature 2 middleware needed for tool logging/error recovery. Middleware for Feature 3 is explicitly excluded.
6. Use `langgraph.checkpoint.memory.InMemorySaver` when `checkpointer` is `None`.
7. Call LangChain 1.x `create_agent(model, tools=..., system_prompt=..., checkpointer=...)`.
8. Do not set a model temperature anywhere in agent code.

### Chat flow

1. The CLI creates or receives a store and agent/checkpointer.
2. It generates a unique `thread_id` for a chat.
3. A customer/staff-entered message is sent with `{"messages": [{"role": "user", "content": text}]}` and `{"configurable": {"thread_id": thread_id}}`.
4. The agent can call tools. Tool steps may be displayed.
5. The final response is printed only after the run finishes.
6. `new` creates a new thread ID and therefore a new chat memory context.
7. `exit` stops the command loop.

### Tool call and logging flow

1. Before/around a tool call, record the tool name and exact arguments.
2. Measure elapsed milliseconds.
3. Call the store method.
4. On success, log `tool_call` with `ok=true`.
5. On failure, log `tool_call` with `ok=false`, then use tool-error middleware to return a safe error result instead of throwing.
6. The model apologizes and offers a ticket; the chat can continue.
7. Log inbound and outbound message events at the CLI/agent boundary.

Tool arguments and text are stored or written only after PII masking. Masking does not alter the data passed to store methods or the model's tool-call arguments.

### JSONL data flow

1. `log_event()` merges a UTC/local ISO time, the supplied level, event name, and fields.
2. It recursively masks strings in dict keys/values and list elements using R5 labels.
3. It truncates message-like text to 500 characters and `guardrail_blocked.text` to 200 characters.
4. It removes API-key-like fields or values if present, instead of writing them.
5. It creates the parent directory and appends one JSON object plus newline.
6. `summarize_logs()` reads one JSON object per line and computes exact counters.

Missing files produce every summary key with zero.

## 4. State and shapes

### Chat state

Stored only by LangGraph/checkpointer for the current process:

- `thread_id`
- prior agent and user messages
- agent run state
- store instance state supplied to the agent

No chat memory is a module-level global.

### Log event base shape

```text
{
  "time": "2026-12-21T14:05:09",
  "level": "INFO",
  "event": "message_in",
  "thread_id": "chat-id"
}
```

`thread_id` is omitted if no chat context applies.

### Event shapes

| Event | Extra fields |
|---|---|
| `message_in` | `text`, `chars` |
| `message_out` | `text` |
| `tool_call` | `tool`, `args`, `ok`, `ms` |
| `approval` | `tool`, `decision`, `reason` |
| `guardrail_blocked` | `rule`, `text` |
| `prompt_leak_blocked` | none required |
| `chat_flagged` | `ticket_id` |
| `error` | `where`, `error` |

### Summary shape

```text
{
  "messages_in": 0,
  "messages_out": 0,
  "tool_calls": 0,
  "tool_errors": 0,
  "blocked": 0,
  "refunds_approved": 0,
  "refunds_rejected": 0,
  "errors": 0
}
```

## 5. Functions and responsibilities

| Function | Input | Output | Rules |
|---|---|---|---|
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | passed-in model, store, optional checkpointer, optional log path | LangChain agent | R24 to R29 |
| `log_event(path, event, level="INFO", **fields)` | path, event, level, fields | written dict | L1 to L6 |
| `summarize_logs(path)` | JSONL path | exact eight-key summary dict | L7 |
| `TOOL_NAMES` | none | exact five tool names | R24 |

Exact CLI entry points:

- `python -m copilot.cli chat`
- `python -m copilot.cli logs`
- `python -m copilot.cli logs --last 20`

The bonus triage command is excluded from Feature 2.

## 6. LangChain details

- Use LangChain 1.x `create_agent`, not `AgentExecutor`, `initialize_agent`, or `LLMChain`.
- Use `@tool` tools or the project's supported LangChain 1.x tool decorators for exact names/docstrings.
- Pass the supplied model and five tools to `create_agent`.
- Pass system instructions and policies through the supported `create_agent` prompt argument.
- Use LangGraph's in-memory checkpointer when none is supplied.
- Add `ToolErrorMiddleware` or equivalent tool-call middleware for R28.
- Middleware order for later features is not finalized here; no Feature 3 middleware is introduced.
- Do not set `temperature`, including in `config.py` or `build_agent()`.
- Never create a model in `agent.py`, `store.py`, `triage.py`, `safety.py`, or `logs.py`.

## 7. Testing strategy

All tests use pytest and offline fakes. No test invokes `.env`, a real Gemini model, or a network service.

### Agent tests

Use `tests/fakes.py::FakeChatModel` to script:

- Plain text replies.
- Tool-call dictionaries for each of the five tools.
- Follow-up replies after a tool result.

The fake must have `bind_tools()`, record message lists, and allow `create_agent` to execute scripted tool calls.

Cover:

- Exact `TOOL_NAMES`.
- Tool binding and exact tool input schemas/names.
- `get_order`, `find_products`, `check_refund`, `issue_refund`, and `create_ticket` store delegation.
- Policy text in the agent instructions.
- Tool call and follow-up behavior.
- Distinct chat IDs and preserved memory.
- Tool errors that become safe agent results rather than exceptions.
- No model construction in agent code.

### Logging tests

Use `tmp_path` JSONL files.

Cover:

- Valid JSON per line and required base keys.
- `thread_id` inclusion and omission.
- INFO/WARNING/ERROR levels.
- Phone, CNIC, email, card, and nested PII masking.
- 500-character message limits and 200-character blocked-text limits.
- API key omission.
- Tool call fields and success/failure timing fields.
- Approval fields and valid decisions.
- Every event's extra keys.
- Missing log summary as all zero values.
- Exact summary counters for messages, tools, blocks, refunds, and errors.
- Readable CLI summary and `--last 20` behavior.

### Memory tests

Use two checkpointer configurations or thread IDs in the fake model. Verify that:

- Same thread ID sees prior messages.
- Different thread IDs do not share prior messages.
- A new CLI thread begins with no prior memory.

### Terminal tests

Keep terminal tests offline and do not type through real network/model calls. Script stdin or isolate a command loop. Verify:

- `new` and `exit` are handled locally.
- Tool activity can be surfaced.
- Final replies are printed only after the run completes.
- No word-by-word streaming.

Use test names following `test_R24a_exact_tools`, `test_L4a_masks_nested_pii`, and similar criterion names.

## 8. Risks

- Fake model script exhaustion may make agent tests fail. Mitigation: assert each scripted reply sequence and add `received_messages` checks.
- Middleware order may accidentally allow tool exceptions or block final replies. Mitigation: cover success, tool failure, and final text with fake-model tests.
- `message_out` could log raw PII. Mitigation: centralize `log_event()` masking and test nested PII plus truncation.
- Tool logging may alter tool arguments seen by the model. Mitigation: mask only at the logging copy boundary.
- Chat memory may leak across thread IDs. Mitigation: pass explicit thread IDs and test isolation.
- A missing log file may break CLI summary. Mitigation: make `summarize_logs()` return a complete zero dict.
- The wrong checkpointer API could break agent construction. Mitigation: use supported LangGraph in-memory saver and test with `create_agent`.
- Extra tools could violate R24. Mitigation: assert exact tool names and schemas.
- A real model temperature could be set by configuration. Mitigation: tests/source review ensure no temperature argument exists.

## 9. Completion definition

Feature 2 is complete only when:

- Every R24 to R29 and L1 to L8 acceptance criterion has an offline test.
- `uv run pytest` passes.
- `build_agent()` exposes exactly five tools and uses `create_agent`.
- Memory is isolated by chat/thread ID.
- Broken tools return safe results and do not crash.
- All JSONL events are valid, masked, truncated where required, and have required fields.
- `summarize_logs()` has exact keys and correct counts.
- CLI chat/log commands meet their contracts.
- No real model call or API key is needed for tests.
- No Feature 3 guardrail or approval implementation is present.
