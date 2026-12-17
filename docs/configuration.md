# Configuration

codeveil reads `config.json` from `CODEVEIL_HOME` (default `~/.codeveil`). Edit it through
**Settings**: the file starts with a `_warning` key (restored if removed), and hand-editing it is at
your own risk.

It needs at least one provider and that provider's API key, pasted in Settings (see
[API keys and security](api-keys.md)).

## Example

Every key is optional:

```json
{
  "providers": [
    {"name": "local", "type": "openai", "baseURL": "http://localhost:11434/v1",
     "models": [{"id": "my-model", "name": "Local", "reasoning": false}]}
  ],
  "default_model": {"provider": "local", "model": "my-model"},
  "chat_archive_after_days": 7,
  "chat_delete_after_archived_days": 30
}
```

## Keys

| Key | Default | Meaning |
| --- | --- | --- |
| `providers` | `[]` | Model providers. `type` is `openai` for any OpenAI-compatible API. Use `https`; plain `http` is only allowed towards `127.0.0.1` or `localhost`. |
| `default_model` | none | Provider and model preselected for new chats. |
| `chat_archive_after_days` | `7` | Inactive chats are archived (read only) after this many days. Unarchive them from the chat's "..." menu. |
| `chat_delete_after_archived_days` | `30` | Archived chats are deleted after this many days. |
| `auto_title` | `true` | The first message of a new chat sends one extra request to name the chat. Also in Settings > Chats. |
| `timeout` | `300` | Seconds to wait without receiving data from the model. Also per provider. |
| `key_storage` | keychain | `"file"` forces the file fallback for API keys. |

Other keys: `ai_root`, `teams`, `view_access`.
