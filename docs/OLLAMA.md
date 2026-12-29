# Free local models with Ollama

[Ollama](https://ollama.com) runs open models on your own computer. There is no key and no charge, and
incident data does not leave the machine.

## Set up

1. Install Ollama and pull a model that lists `tools` under "Capabilities" in `ollama show <model>`.
2. Set in `.env`, with the exact name from `ollama list`:

   ```bash
   TRACEPILOT_PROVIDER=ollama
   TRACEPILOT_OLLAMA_MODEL=<name>
   TRACEPILOT_PROVIDER_TIMEOUT_SECONDS=900
   TRACEPILOT_INVESTIGATION_DEADLINE_SECONDS=3600
   ```

3. Run `make up`.

The containers reach Ollama at `host.docker.internal:11434`. This works with Docker Desktop. On Linux,
Ollama listens only on `127.0.0.1` by default. Make it listen on the Docker bridge, for example with
`OLLAMA_HOST=172.17.0.1`, and set `TRACEPILOT_OLLAMA_URL=http://172.17.0.1:11434`. Avoid `0.0.0.0`:
Ollama has no authentication, so everyone on your network could use it.

## Evaluate

```bash
docker compose exec api python -m tracepilot.evals run --provider ollama --case healthy-window
docker compose exec api python -m tracepilot.evals run --provider ollama
```

Start with the single case to see how long your computer takes. The full dataset has 17 cases with
several calls each. The report records a digest of the model weights, because a model name can point
to other weights later.

## If it does not work

| Message | Remedy |
| --- | --- |
| connection failed; is Ollama running? | Start Ollama and check `TRACEPILOT_OLLAMA_URL` |
| Ollama has no model ... | `ollama pull <name>`, or correct the name |
| ... does not support tools | Choose another model |
| the evidence does not fit into ... context tokens | Raise `TRACEPILOT_OLLAMA_CONTEXT_TOKENS`; this needs more memory |
| no response within ... | Raise the timeout, or choose a smaller model |

## What to expect

Small models often misread evidence or reply in the wrong format. TracePilot rejects invented quotes
and malformed replies, and the investigation then ends as failed. That is a result, not a defect. It
cannot detect a wrong conclusion drawn from a real quote.
