# Troubleshooting

| Symptom | Cause and remedy |
| --- | --- |
| `port is already allocated` | Set `WEB_PORT`, `API_PORT` or `POSTGRES_PORT` in `.env` |
| Sign-in fails right after an upgrade, or the API reports that it is not ready | Look at `docker compose logs migrate`. `make reset` starts over and **deletes all demo data** |
| An investigation stays in "received" | The worker is not running: `docker compose logs worker` |
| A validation stays in "queued" | The server allows sandbox validation but no validator runs. Use `make up-validation`, which starts it |
| Validation ends with "container did not start" | Build the image with `make sandbox` |
| "provider not configured" | Key and model must both be set in `.env`; run `make up` again. An investigation keeps the model it was requested with, so start a new one after changing it |
| Demo trigger reports an upstream error | FreightFlow is not running: `docker compose ps` |
| Backend tests cannot connect | They need PostgreSQL on localhost:5432; set `TRACEPILOT_TEST_DATABASE_URL` for another address |
| Sandbox tests are skipped | Docker or the image is missing: `make sandbox` |

Every error shows a correlation ID. Search the logs for it:
`docker compose logs api worker | grep <id>`.
