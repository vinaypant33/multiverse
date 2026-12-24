# Other programs

Other programs on your PC can start tasks while the app is open. Turn on **Allow other programs** in the settings.

- **Address:** `http://127.0.0.1:18230`
- **Token:** in `%USERPROFILE%\.webhand\api_token.txt`. Send it with every request as `Authorization: Bearer <token>`.

A program with the token can start tasks and answer approval questions, so only give it to programs you trust. The address cannot be reached from other computers.

| Request | Purpose |
|---|---|
| `POST /tasks` | Start a task; returns `task_id` |
| `GET /tasks/{id}` | Status, steps, answer and open questions |
| `POST /tasks/{id}/stop` | Stop it |
| `GET /approvals` | Everything that waits for an answer |
| `POST /approvals/{id}` | Answer with `{"allow": true}` or `{"answer": "text"}` |

To start a task, only `goal` is needed:

```json
{
  "goal": "What is this page about?",
  "url": "https://example.com",
  "profile": "agent",
  "source": "my-program"
}
```

One task runs at a time. Tasks also appear in the app's history, with the name in `source`.

A complete example without extra packages: [worktown_call.py](../examples/worktown_call.py)
