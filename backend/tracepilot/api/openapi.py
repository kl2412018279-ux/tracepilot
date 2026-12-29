"""Prints the OpenAPI schema; `make types` generates the frontend's types from it."""

import json

from tracepilot.api.app import create_app

if __name__ == "__main__":
    print(json.dumps(create_app().openapi(), indent=2, sort_keys=True))
