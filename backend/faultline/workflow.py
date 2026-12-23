"""Deterministic investigation graph with optional model-assisted summaries."""
import ast
import difflib
import json
import os
import subprocess
from pathlib import Path
from typing import TypedDict
import httpx
from langgraph.graph import StateGraph, START, END
from sqlalchemy import select
from .db import Event, Incident

DEMO_BEFORE = "def unit_price(total, count):\n    return total / count\n"
DEMO_AFTER = "def unit_price(total, count):\n    return total / count if count else 0\n"


class State(TypedDict, total=False):
    service: str
    message: str
    data: dict
    evidence: list
    hypotheses: list
    patch: str
    test: str
    verification: dict
    summary: str
    proposal_kind: str
    sandbox_case: dict


def collect(state: State):
    evidence = [{"type": "trigger", "message": state["message"]}]
    root = os.getenv("FAULTLINE_REPO")
    if root:
        try:
            root_path = Path(root).resolve()
            git = ["git", "-c", "safe.directory=" + str(root_path), "-c", "core.fsmonitor=false",
                   "--no-pager", "-C", str(root_path)]
            result = subprocess.run([*git, "log", "-5",
                                     "--format=%h %s"], capture_output=True, text=True,
                                    timeout=5, check=True)
            evidence.append({"type": "git", "commits": result.stdout[:3000].splitlines()})
            files = subprocess.run([*git, "ls-files", "--", "*.py"],
                                   capture_output=True, text=True, timeout=5, check=True)
            matches = []
            if "zero" in state["message"].lower():
                for name in files.stdout.splitlines()[:500]:
                    path = (root_path / name).resolve()
                    if not path.is_relative_to(root_path) or not path.is_file() or path.stat().st_size > 100000:
                        continue
                    try:
                        tree = ast.parse(path.read_text(encoding="utf-8"))
                        for fn in tree.body:
                            if not isinstance(fn, ast.FunctionDef):
                                continue
                            if len(fn.args.args) != 2 or fn.args.posonlyargs or fn.args.kwonlyargs or fn.args.vararg or fn.args.kwarg:
                                continue
                            for node in fn.body:
                                if (isinstance(node, ast.Return) and isinstance(node.value, ast.BinOp)
                                        and isinstance(node.value.op, ast.Div)
                                        and isinstance(node.value.left, ast.Name)
                                        and isinstance(node.value.right, ast.Name)
                                        and node.lineno == node.end_lineno):
                                    if {node.value.left.id, node.value.right.id} != {a.arg for a in fn.args.args}:
                                        continue
                                    matches.append({"file": name, "line": node.lineno,
                                        "function": fn.name, "left": node.value.left.id,
                                        "right": node.value.right.id})
                    except (SyntaxError, UnicodeError, OSError):
                        continue
                    if len(matches) >= 20:
                        break
            evidence.append({"type": "source_analysis", "division_candidates": matches[:20]})
        except (OSError, subprocess.SubprocessError):
            evidence.append({"type": "git", "error": "Repository history unavailable"})
    return {"evidence": evidence}


def correlate(state: State):
    db = state["data"]["session"]
    trigger = db.get(Event, state["data"]["event_id"])
    deploys = db.scalars(select(Event).where(Event.service == state["service"],
                          Event.kind == "deployment", Event.created <= trigger.created)
                          .order_by(Event.created.desc()).limit(3)).all()
    past = db.scalars(select(Incident).where(Incident.service == state["service"],
                        Incident.status == "resolved").order_by(Incident.created.desc()).limit(3)).all()
    evidence = list(state["evidence"])
    evidence += [{"type": "deployment", "message": d.message, "time": str(d.created)} for d in deploys]
    evidence += [{"type": "previous_incident", "id": p.id, "title": p.title} for p in past]
    if trigger.trace_id:
        related = db.scalars(select(Event).where(Event.trace_id == trigger.trace_id,
                             Event.id != trigger.id).limit(20)).all()
        evidence += [{"type": "trace", "service": e.service, "message": e.message} for e in related]
    return {"evidence": evidence}


def hypothesize(state: State):
    msg = state["message"].lower()
    if "zerodivision" in msg or "division by zero" in msg:
        hypotheses = ["A zero denominator caused a division error. Check empty input handling."]
    elif "timeout" in msg or "timed out" in msg:
        hypotheses = ["A dependency may be responding slowly. Inspect upstream latency and traces."]
    else:
        hypotheses = ["The triggering event indicates a service failure. Inspect correlated telemetry."]
    return {"hypotheses": hypotheses}


def propose(state: State):
    if state["service"] == "pricing" and ("zerodivision" in state["message"].lower() or
                                           "division by zero" in state["message"].lower()):
        patch = "".join(difflib.unified_diff(DEMO_BEFORE.splitlines(True), DEMO_AFTER.splitlines(True),
                                            fromfile="a/backend/pricing.py", tofile="b/backend/pricing.py"))
        return {"patch": patch, "test": "from pricing import unit_price\n\ndef test_zero_count():\n    assert unit_price(10, 0) == 0\n    assert unit_price(10, 2) == 5\n",
                "proposal_kind": "pricing-zero"}
    if "zero" in state["message"].lower() and os.getenv("FAULTLINE_REPO"):
        for entry in state.get("evidence", []):
            for candidate in entry.get("division_candidates", []):
                root = Path(os.environ["FAULTLINE_REPO"]).resolve()
                path = (root / candidate["file"]).resolve()
                if not path.is_relative_to(root):
                    continue
                try:
                    original = path.read_text(encoding="utf-8")
                    lines = original.splitlines(keepends=True)
                    index = candidate["line"] - 1
                    left, right = candidate["left"], candidate["right"]
                    expected = "return " + left + " / " + right
                    if lines[index].strip() != expected:
                        continue
                    lines[index] = lines[index].replace(expected, expected + " if " + right + " else 0")
                    patch = "".join(difflib.unified_diff(original.splitlines(True), lines,
                                    fromfile="a/" + candidate["file"], tofile="b/" + candidate["file"]))
                    module = candidate["file"].removesuffix(".py").replace("/", ".").replace("\\", ".")
                    if not all(part.isidentifier() for part in module.split(".")):
                        continue
                    test = ("from " + module + " import " + candidate["function"] + "\n\n"
                            + "def test_zero_denominator():\n"
                            + "    assert " + candidate["function"] + "(**{"
                            + repr(left) + ": 10, " + repr(right) + ": 0}) == 0\n")
                    return {"patch": patch, "test": test, "proposal_kind": "source_candidate",
                            "sandbox_case": {"before": original, "after": "".join(lines),
                                "function": candidate["function"], "left": left, "right": right}}
                except (OSError, UnicodeError, IndexError):
                    continue
    return {"patch": "", "test": ""}


def verify(state: State):
    if not state.get("patch"):
        return {"verification": {"status": "not_applicable"}}
    endpoint = os.getenv("SANDBOX_URL")
    case = state.get("sandbox_case") or {"case": "pricing-zero"}
    if endpoint:
        try:
            r = httpx.post(endpoint.rstrip("/") + "/verify",
                           headers={"X-Sandbox-Key": os.environ["SANDBOX_KEY"]},
                           json=case, timeout=210)
            r.raise_for_status()
            return {"verification": r.json()}
        except (httpx.HTTPError, KeyError, ValueError):
            return {"verification": {"status": "unavailable", "reason": "Sandbox service unavailable"}}
    # Only trusted, built-in code is executed. No telemetry or model output enters the command.
    if os.getenv("FAULTLINE_SANDBOX", "docker") != "docker":
        return {"verification": {"status": "not_run", "reason": "Docker sandbox disabled"}}
    if state.get("sandbox_case"):
        from .runner import run_source_case
        return {"verification": run_source_case(state["sandbox_case"])}
    return {"verification": run_trusted_case()}


def run_trusted_case():
    from .runner import run_source_case
    return run_source_case({"before": DEMO_BEFORE, "after": DEMO_AFTER, "function": "unit_price",
                            "left": "total", "right": "count"})


def summarize(state: State):
    summary = " ".join(state["hypotheses"])
    endpoint = os.getenv("OLLAMA_URL")
    if endpoint:
        try:
            r = httpx.post(endpoint.rstrip("/") + "/api/generate", json={
                "model": os.getenv("OLLAMA_MODEL", "llama3.2"), "stream": False,
                "prompt": "Summarize these incident hypotheses without adding facts: " + summary
            }, timeout=30)
            r.raise_for_status()
            summary = str(r.json()["response"])[:2000]
        except (httpx.HTTPError, KeyError, ValueError):
            pass
    if os.getenv("FAULTLINE_LLM_PROVIDER") == "openai" and os.getenv("OPENAI_API_KEY"):
        # Only generic hypothesis text is sent. Telemetry and source remain local.
        try:
            r = httpx.post("https://api.openai.com/v1/chat/completions",
                           headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                           json={"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                                 "messages": [{"role": "user", "content":
                                     "Summarize this hypothesis without adding facts: " + summary}]}, timeout=30)
            r.raise_for_status()
            summary = str(r.json()["choices"][0]["message"]["content"])[:2000]
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            pass
    return {"summary": summary}


def build_graph():
    graph = StateGraph(State)
    nodes = [("collect", collect), ("correlate", correlate), ("hypothesize", hypothesize),
             ("propose", propose), ("verify", verify), ("summarize", summarize)]
    for name, fn in nodes:
        graph.add_node(name, fn)
    graph.add_edge(START, nodes[0][0])
    for (a, _), (b, _) in zip(nodes, nodes[1:]):
        graph.add_edge(a, b)
    graph.add_edge(nodes[-1][0], END)
    return graph.compile()


workflow = build_graph()


def investigate(db, incident):
    event = db.get(Event, incident.event_id)
    result = workflow.invoke({"service": incident.service, "message": event.message,
                              "data": {"session": db, "event_id": event.id}})
    result.pop("data", None)
    result.pop("sandbox_case", None)
    incident.findings = dict(result)
    incident.status = "investigated"
    return incident
