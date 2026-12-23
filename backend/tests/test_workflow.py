from faultline.workflow import collect, propose, hypothesize, DEMO_BEFORE, DEMO_AFTER
import ast
from faultline.service import sanitize


def test_repair_is_valid_python():
    ast.parse(DEMO_BEFORE)
    ast.parse(DEMO_AFTER)
    state = {"service": "pricing", "message": "division by zero"}
    assert "denominator" in hypothesize(state)["hypotheses"][0]
    assert "+    return" in propose(state)["patch"]
    assert propose({"service": "other", "message": "failure"})["patch"] == ""


def test_source_candidate(tmp_path, monkeypatch):
    source = tmp_path / "calc.py"
    source.write_text("def ratio(total, count):\n    return total / count\n", encoding="utf-8")
    monkeypatch.setenv("FAULTLINE_REPO", str(tmp_path))
    state = {"service": "calc", "message": "division by zero", "evidence": [
        {"division_candidates": [{"file": "calc.py", "line": 2, "function": "ratio",
                                  "left": "total", "right": "count"}]}]}
    proposal = propose(state)
    assert proposal["proposal_kind"] == "source_candidate"
    assert "if count else 0" in proposal["patch"]
    ast.parse(proposal["test"])
    assert "if count else 0" in proposal["sandbox_case"]["after"]


def test_redaction():
    result = sanitize({"Authorization": "Bearer abc", "nested": {"password": "secret"},
                       "message": "Bearer abc.def"})
    assert result["Authorization"] == "[redacted]"
    assert result["nested"]["password"] == "[redacted]"
    assert "abc.def" not in result["message"]


def test_git_source_analysis(tmp_path, monkeypatch):
    import subprocess
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    git("init")
    (tmp_path / "calc.py").write_text("def ratio(total, count):\n    return total / count\n", encoding="utf-8")
    git("add", "calc.py")
    git("-c", "core.hooksPath=" + str(tmp_path / "no-hooks"), "-c", "commit.gpgsign=false",
        "-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "-m", "initial")
    monkeypatch.setenv("FAULTLINE_REPO", str(tmp_path))
    evidence = collect({"service": "calc", "message": "division by zero"})["evidence"]
    assert any(e["type"] == "git" and e.get("commits") for e in evidence)
    assert any(e.get("division_candidates") for e in evidence)
