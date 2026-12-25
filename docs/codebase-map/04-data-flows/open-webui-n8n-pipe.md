# Flow 3 — Open WebUI to n8n Pipe (Optional, Archived: `archive/n8n_pipe.py`)

> **Status**: Not essential to the core stack. Moved to the local git-ignored `archive/n8n_pipe.py` directory (not mounted or auto-loaded by `docker-compose.yml`). Kept here as reference documentation if you manually install the function in Open WebUI.

Archetype strategy: Backend integration / plugin (trace chat turn → event extraction → HTTP POST → response). Diagram: embedded below.

```mermaid
sequenceDiagram
    participant User
    participant OWUI as Open WebUI
    participant Pipe as archive/n8n_pipe.py (Pipe.pipe)
    participant N8N as n8n Webhook (http://n8n:5678/webhook/...)

    User->>OWUI: Sends chat message
    OWUI->>Pipe: pipe(body, __user__, __event_emitter__)
    Pipe->>OWUI: emit_status("info", "/Calling N8N Workflow...", False)
    Pipe->>Pipe: extract_event_info(__event_emitter__) -> chat_id
    Pipe->>N8N: asyncio.to_thread(requests.post, n8n_url, json={sessionId, chatInput}, timeout=120)
    alt HTTP 200 & JSON contains response_field
        N8N-->>Pipe: {output: "..."}
        Pipe->>Pipe: Append assistant message to body["messages"]
        Pipe->>OWUI: emit_status("info", "Complete", True)
        Pipe-->>OWUI: return n8n_response
    else Error / timeout / missing field
        Pipe->>OWUI: emit_status("error", "...", True)
        Pipe-->>OWUI: return {"error": str(e)}
    end
```

## Trigger

Open WebUI invokes `Pipe.pipe()` whenever a user sends a message to a model backed by the manually installed `n8n_pipe` function (`archive/n8n_pipe.py:76`).

## Path — [CONFIRMED unless labelled]

1. `Pipe.pipe()` emits an initial status update via `emit_status()` (`archive/n8n_pipe.py:83-85`).
2. `extract_event_info()` walks `__event_emitter__.__closure__` looking for a `dict` containing `chat_id` and `message_id` (`archive/n8n_pipe.py:16-24`, `86`).
3. Reads `question = messages[-1]["content"]` from `body.get("messages", [])` (`archive/n8n_pipe.py:87-91`).
4. Builds `Authorization: Bearer <n8n_bearer_token>` header and payload `{"sessionId": f"{chat_id}", input_field: question}` (defaults: `input_field="chatInput"`, `response_field="output"`, `request_timeout=120`) (`archive/n8n_pipe.py:27-41`, `93-99`).
5. Calls `requests.post(...)` inside `asyncio.to_thread()` to avoid blocking Open WebUI's event loop (`archive/n8n_pipe.py:100-106`).
6. On HTTP `200`, parses JSON, verifies `data` is a `dict` containing `self.valves.response_field`, appends the assistant message to `body["messages"]`, emits `"Complete"`, and returns `n8n_response` (`archive/n8n_pipe.py:107-118`, `142-143`).

## Data touched

| value | where it is stored | which flow writes it |
| :--- | :--- | :--- |
| `Valves` config (`n8n_url`, `n8n_bearer_token`, timeouts) | Open WebUI DB (plugin settings) | Admin in Open WebUI |
| `last_emit_time` | In-memory on `Pipe` instance (`archive/n8n_pipe.py:48`) | `emit_status()` |
| `body["messages"]` | Request dict mutated in place (`archive/n8n_pipe.py:118,133`) | `Pipe.pipe()` |

## Failure modes — [CONFIRMED from code, not observed]

| failure | what the code does | what the user sees |
| :--- | :--- | :--- |
| Empty `body["messages"]` | Emits error status, appends notice to `body["messages"]`, returns `{"error": ...}` (`archive/n8n_pipe.py:127-140`) | Error message |
| Non-200 HTTP response | Raises `Exception`, caught by `except Exception`, emits error status (`archive/n8n_pipe.py:114-125`) | `{"error": "Error: <code> - <text>"}` |
| Missing `response_field` or non-dict JSON | Raises `ValueError`, caught and returned as `{"error": ...}` (`archive/n8n_pipe.py:109-112,119-125`) | Error status + error dict |
| Request timeout (> `120s`) | Raises `requests.Timeout`, caught and returned as `{"error": ...}` (`archive/n8n_pipe.py:105,119-125`) | Error status + error dict |

## What is NOT in this flow

- No streaming (SSE/chunked) response handling — waits for the full JSON response.
- No retry logic on transient network or 5xx errors.
- Default `n8n_url` is a placeholder (`http://n8n:5678/webhook/[your webhook URL]`) and must be configured in Open WebUI Valves.

## Observations — [INFERRED, not verified at runtime]

- `extract_event_info()` relies on inspecting `__event_emitter__.__closure__` internals, which can break silently (returning `chat_id = None`) if Open WebUI refactors how it creates event emitters.
- `emit_status()` has a subtle default typo in its message string: `"/Calling N8N Workflow..."` (`archive/n8n_pipe.py:84`).

## Where the trace stops

Stops at the HTTP POST to `self.valves.n8n_url` (executed inside the `n8n` container by whichever workflow owns that webhook).
