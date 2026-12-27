# Editor API

The editor's HTTP routes, in `backend/api/`. `create_router(store, tools)` builds them from an `AgentStore` and the tool catalog, and `bot.py` adds them to the Pipecat runner's FastAPI `app` before `main()`. They're served next to the runner's own routes, on the same port (7860 by default).

While the server runs, the OpenAPI description is at `http://localhost:7860/openapi.json`. Request and response bodies are pydantic models in `backend/api/models.py`, so the description carries their full shape.

## Routes

| Method and path | Body | Response |
|---|---|---|
| `GET /agents` | | `[{id, name}]` |
| `POST /agents` | `{name}` | `{id, name}`, 201 |
| `GET /agents/{id}` | | `{id, graph, layout, versions, issues}` |
| `PUT /agents/{id}/draft` | `{graph?, layout?}` | `{issues}` of the stored draft |
| `POST /agents/{id}/versions` | | `{version}`, 201; or `{issues}`, 422, when the draft has errors |
| `POST /agents/validate` | `{graph}` | `{issues}` |
| `GET /tools` | | `[{name, description, properties, required}]` |

An unknown agent id gives 404.

## Behaviour worth knowing

- **The draft route writes only the fields sent.** A body with only `layout` never touches the graph, so dragging a card can't overwrite a graph that changed elsewhere in the meantime. Send `graph`, `layout`, or both.
- **Drafts may be incomplete.** The draft route stores any graph that fits the models, and reports what's wrong as issues ([agent-format.md](agent-format.md), "Validation"). Only a wrong type, such as `required: "slot"`, is refused with a 422 before validation.
- **The stored draft is what was sent.** The route stores only the keys in the request, keeps keys the models don't name, and drops `null`s. `GET /agents/{id}` returns only the keys the stored graph has, so a round trip doesn't add defaults to the file.
- **Saving a version validates first.** With any error, it answers 422 with the issues and saves nothing.
- **`POST /agents/validate` stores nothing.** The editor can call it as often as the graph changes.
- **A new agent starts valid:** one `greeting` node that greets the caller and ends the call, with a short persona for spoken replies.
- **Routes are `async def`.** They run one at a time on the event loop, so two storage calls never overlap, and a version number can't be taken twice. Storage calls are quick file operations ([storage.md](storage.md)).
