"""Rule-based stand-in for a model. It is NOT artificial intelligence.

It receives exactly the request a real model receives, reads the same JSON context, and answers
through the same tool calls, so it exercises the whole workflow offline and reproducibly. It knows
four defect patterns and abstains on everything else. See docs/EVALUATION.md for what results
obtained with it do and do not show.
"""

import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from tracepilot.providers.base import ModelRequest, ModelResponse, ToolCall

Json = dict[str, Any]


@dataclass(frozen=True)
class Rule:
    category: str
    title: str
    explanation: str
    log_pattern: re.Pattern[str]
    source_query: str
    source_pattern: re.Pattern[str]
    # If the file contains this, the defect is considered handled.
    handled_pattern: re.Pattern[str] | None
    missing: str
    next_step: str


RULES = (
    Rule(
        "missing_timeout",
        "Outbound call has no client-side timeout",
        "The service gives up on its own request deadline while it is still waiting for a"
        " dependency. The outbound client is configured without a timeout, so a slow dependency"
        " consumes the whole deadline instead of failing fast.",
        re.compile(r"deadline exceeded|timed out|read timeout", re.I),
        "timeout",
        re.compile(r"timeout\s*=\s*None"),
        None,
        "Why the dependency responded slowly is not established by this evidence.",
        "Reproduce with a deliberately slow dependency and assert that the call is bounded.",
    ),
    Rule(
        "connection_exhaustion",
        "Pooled connections are not returned",
        "Requests fail while waiting for a pooled connection, and the code takes connections from"
        " the pool without a visible release.",
        re.compile(
            r"pool (is )?exhausted|QueuePool limit|waiting for a? ?(pooled )?connection", re.I
        ),
        "acquire(",
        re.compile(r"^(?!.*\bwith\b).*\.acquire\("),
        re.compile(r"\.release\(|\.close\("),
        "Pool usage over time was not available.",
        "Run the code path repeatedly against a pool of size one.",
    ),
    Rule(
        "retry_amplification",
        "Retry loop multiplies load on a failing dependency",
        "One request produces many attempts against a dependency that is already failing. The retry"
        " loop has a high attempt count and no backoff.",
        re.compile(r"\bretrying\b|\battempt[ =]\d+", re.I),
        "range(",
        re.compile(r"for \w+ in range\((?:[5-9]|\d{2,})\)"),
        re.compile(r"backoff|sleep\("),
        "Why the dependency failed in the first place is not established.",
        "Count the outbound attempts for one request against a dependency that always fails.",
    ),
)
_HANDLES_DUPLICATES = re.compile(r"processed|seen|idempot|already|dedup", re.I)
_MESSAGE = re.compile(r"^\S+ \S+ ((?:DEBUG|INFO|WARNING|ERROR) \S+ (.*?)) trace=(\S+) (.*)$")


class DeterministicProvider:
    name = "deterministic"
    billed = False
    model = "rules-v1"

    def complete(self, request: ModelRequest) -> ModelResponse:
        context = json.loads(request.context)
        if any(tool.name == "submit_patch" for tool in request.tools):
            return ModelResponse([_propose_patch(context)])
        return ModelResponse(_Investigation(context).next_calls())


class _Investigation:
    def __init__(self, context: Json) -> None:
        self.incident = context["incident"]
        self.services: list[str] = context["services"]
        self.evidence: list[Json] = context["evidence"]
        self.done = {
            (h["tool"], json.dumps(h["arguments"], sort_keys=True)) for h in context["tool_history"]
        }

    def next_calls(self) -> list[ToolCall]:
        for stage in self._plan():
            pending = [
                call
                for call in stage
                if (call.name, json.dumps(call.arguments, sort_keys=True)) not in self.done
            ]
            if pending:
                return pending
        return [ToolCall("submit_findings", self._findings())]

    def _plan(self) -> Iterator[list[ToolCall]]:
        """Each stage is computed from the evidence that the previous stages produced."""
        service = self.incident["service"]

        def logs(level: str) -> ToolCall:
            arguments = {"service": service, "query": "", "min_level": level, "limit": 100}
            return ToolCall("search_logs", arguments)

        yield [
            logs("WARNING"),
            ToolCall("get_service_metrics", {"service": service}),
            ToolCall("inspect_service_health", {"service": service}),
        ]
        yield [logs("DEBUG")]
        rules = [rule for rule in RULES if self._log_match(rule)]
        duplicate = self._duplicate()
        if rules:
            traces = [t for rule in rules if (t := self._log_match(rule)[3]) != "-"]  # type: ignore[index]
            yield [ToolCall("get_trace", {"trace_id": t}) for t in dict.fromkeys(traces)]
            yield [
                ToolCall("get_service_metrics", {"service": s})
                for s in self.services
                if s != service
            ]
        queries = [rule.source_query for rule in rules]
        if duplicate:
            queries.append(duplicate[1])
        yield [ToolCall("search_source_code", {"query": q}) for q in dict.fromkeys(queries)]
        paths = []
        for item in self.evidence:
            if item["kind"] == "source" and item["title"].partition(" ")[2].startswith(
                "source mat"
            ):
                paths += [line.split(":", 1)[0] for line in item["content"].splitlines()]
        yield [
            ToolCall("read_source_file", {"path": p, "start_line": 1, "end_line": 300})
            for p in dict.fromkeys(paths)
            if p.endswith(".py") and "test" not in p
        ][:4]

    def _log_lines(self) -> Iterator[tuple[str, re.Match[str]]]:
        for item in self.evidence:
            if item["kind"] == "logs":
                for line in item["content"].splitlines():
                    if match := _MESSAGE.match(line):
                        yield item["id"], match

    def _log_match(self, rule: Rule) -> tuple[str, str, str, str] | None:
        """(evidence id, quote, message, trace id) of the first matching log record."""
        for evidence_id, match in self._log_lines():
            if rule.log_pattern.search(match[2]) and not match[1].startswith(("DEBUG", "INFO")):
                return evidence_id, match[1], match[2], match[3]
        return None

    def _duplicate(self) -> tuple[str, str, list[str]] | None:
        """(evidence id, log message, quotes) if one event id was handled more than once."""
        groups: dict[tuple[str, str, str], list[str]] = {}
        for evidence_id, match in self._log_lines():
            attributes = json.loads(match[4]) if match[4].startswith("{") else {}
            event_id = attributes.get("event_id") or attributes.get("message_id")
            if event_id:
                record = match.string.split(" ", 1)[0]
                key = (evidence_id, match[2], str(event_id))
                if record not in [q.split(" ", 1)[0] for q in groups.setdefault(key, [])]:
                    groups[key].append(match.string)
        for (evidence_id, message, _), lines in groups.items():
            if len(lines) > 1:
                return evidence_id, message, [line[:400] for line in lines[:2]]
        return None

    def _sources(self) -> Iterator[tuple[Json, str, list[tuple[int, str]]]]:
        for item in self.evidence:
            if item["kind"] == "source" and re.search(r":\d+-\d+$", item["title"]):
                lines = []
                for raw in item["content"].splitlines():
                    number, _, code = raw.partition(" | ")
                    if number.strip().isdigit():
                        lines.append((int(number), code))
                yield item, item["title"].rsplit(":", 1)[0], lines

    def _findings(self) -> Json:
        hypotheses = [h for rule in RULES if (h := self._apply(rule))]
        if duplicate := self._apply_duplicate():
            hypotheses.append(duplicate)
        if not hypotheses:
            symptoms = Counter(m[2] for _, m in self._log_lines() if not m[1].startswith("INFO"))
            missing = ["No source location was found that explains the recorded symptoms."]
            if not symptoms:
                missing = ["No warnings or errors were recorded in the incident window."]
            return {
                "outcome": "insufficient_evidence",
                "summary": "The collected evidence matches none of the known defect patterns, so"
                " no root cause is proposed.",
                "hypotheses": [],
                "missing_information": missing,
                "recommended_next_steps": [
                    "Widen the incident window or add telemetry for the affected operation."
                ],
            }
        likely = len(hypotheses) == 1
        return {
            "outcome": "likely_root_cause" if likely else "competing_hypotheses",
            "summary": hypotheses[0]["explanation"]
            if likely
            else "Several known defect patterns match the evidence.",
            "hypotheses": hypotheses[:3],
            "missing_information": [m for h in hypotheses for m in h["missing_information"]],
            "recommended_next_steps": [r.next_step for r in RULES if self._apply(r)]
            or ["Deliver the same event twice and assert that it takes effect once."],
        }

    def _apply(self, rule: Rule) -> Json | None:
        symptom = self._log_match(rule)
        if symptom is None:
            return None
        for item, path, lines in self._sources():
            text = "\n".join(code for _, code in lines)
            if rule.handled_pattern and rule.handled_pattern.search(text):
                continue
            for number, code in lines:
                if not rule.source_pattern.search(code):
                    continue
                supporting = [
                    _observe(symptom[0], symptom[1], "The symptom, as logged by the service."),
                    _observe(item["id"], code.strip(), "The code that explains the symptom."),
                ]
                corroboration = self._slow_dependency()
                if corroboration:
                    supporting.append(corroboration)
                return _hypothesis(
                    rule.category,
                    rule.title,
                    rule.explanation,
                    0.8 if corroboration else 0.6,
                    supporting,
                    rule.missing,
                    _location(item, path, number),
                )
        return None

    def _apply_duplicate(self) -> Json | None:
        duplicate = self._duplicate()
        if duplicate is None:
            return None
        evidence_id, message, quotes = duplicate
        for item, path, lines in self._sources():
            if _HANDLES_DUPLICATES.search("\n".join(code for _, code in lines)):
                continue
            for number, code in lines:
                if message in code:
                    return _hypothesis(
                        "duplicate_processing",
                        "Event handler is not idempotent",
                        "The same event identifier was handled more than once and each delivery"
                        " took effect. The handler does not check whether an event was already"
                        " processed.",
                        0.8,
                        [
                            *(
                                _observe(evidence_id, q, "One handling of the event.")
                                for q in quotes
                            ),
                            _observe(item["id"], code.strip(), "Logged by this handler."),
                        ],
                        "Why the event was delivered more than once is not established.",
                        _location(item, path, number),
                    )
        return None

    def _slow_dependency(self) -> Json | None:
        for item in self.evidence:
            if item["kind"] == "trace":
                for line in item["content"].splitlines():
                    if " client " in line and "status=error" in line:
                        return _observe(
                            item["id"], line[:400], "The outbound call was still open or failed."
                        )
        return None


def _observe(evidence_id: str, quote: str, interpretation: str) -> Json:
    return {"evidence_id": evidence_id, "quote": quote[:500], "interpretation": interpretation}


def _location(item: Json, path: str, line: int) -> Json:
    return {"evidence_id": item["id"], "path": path, "start_line": line, "end_line": line}


def _hypothesis(
    category: str,
    title: str,
    explanation: str,
    confidence: float,
    supporting: list[Json],
    missing: str,
    location: Json,
) -> Json:
    return {
        "title": title,
        "category": category,
        "explanation": explanation,
        "confidence_estimate": confidence,
        "supporting": supporting,
        "contradicting": [],
        "missing_information": [missing],
        "code_location": location,
    }


# --- Patch template -----------------------------------------------------------------------------

_TIMEOUT_TEST = '''\
"""Regression test: a slow gateway must not hold a payment call open."""

import asyncio
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from {module} import {client}, {error}
from freightflow.config import Settings
from freightflow.telemetry import Telemetry

GATEWAY_DELAY_SECONDS = 2.0


class SlowGateway(BaseHTTPRequestHandler):
    def do_POST(self):
        time.sleep(GATEWAY_DELAY_SECONDS)
        try:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{{"authorization_id": "auth_slow"}}')
        except OSError:
            pass  # the client hung up, which is what the fix makes it do

    def log_message(self, *args):
        pass


def test_slow_gateway_is_bounded_by_the_configured_timeout():
    server = HTTPServer(("127.0.0.1", 0), SlowGateway)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings = Settings(
        gateway_url=f"http://127.0.0.1:{{server.server_port}}", gateway_timeout_seconds=0.2
    )
    started = time.monotonic()
    try:
        asyncio.run({client}(settings, Telemetry("test")).authorize("shp_1", 100))
        outcome = "succeeded"
    except {error}:
        outcome = "payment error"
    elapsed = time.monotonic() - started
    server.shutdown()
    server.server_close()

    assert elapsed < GATEWAY_DELAY_SECONDS / 2, "outbound call was not bounded by a timeout"
    assert outcome == "payment error"
'''


def _propose_patch(context: Json) -> ToolCall:
    """Only the FreightFlow timeout defect has a template; everything else is declined."""
    category = context["hypothesis"]["category"]
    for path, source in context["source_files"].items():
        client = re.search(r"class (\w+Client)\b", source)
        error = re.search(r"class (\w+Error)\(Exception\)", source)
        configured = any("gateway_timeout_seconds" in s for s in context["source_files"].values())
        if (
            category == "missing_timeout"
            and source.count("timeout=None") == 1
            and client
            and error
            and configured
        ):
            test = _TIMEOUT_TEST.format(
                module=path.removesuffix(".py").replace("/", "."), client=client[1], error=error[1]
            )
            return ToolCall(
                "submit_patch",
                {
                    "summary": "Bound the payment gateway call with the configured timeout.",
                    "rationale": "The setting gateway_timeout_seconds exists but is not used. With"
                    " it, a slow gateway raises an HTTP timeout, which the client already"
                    " translates into a payment error.",
                    "edits": [
                        {
                            "path": path,
                            "search": "timeout=None",
                            "replace": "timeout=self._settings.gateway_timeout_seconds",
                        }
                    ],
                    "regression_test": {
                        "path": f"{context['test_directory']}/test_gateway_timeout.py",
                        "content": test,
                        "expected_failure": "outbound call was not bounded by a timeout",
                    },
                    "limitations": [
                        "The gateway may still complete an authorization after the client gave up,"
                        " so a retry could authorize twice.",
                        "The timeout applies per network operation, not to the call as a whole.",
                    ],
                },
            )
    return ToolCall(
        "decline_patch",
        {"reason": f"The rule-based provider has no patch template for '{category}' here."},
    )
