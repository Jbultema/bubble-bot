import json
import subprocess
from types import SimpleNamespace

import pytest

from bubble_bot.analyst_runtime import config, invoke, reviewed_note
from bubble_bot.contracts import digest, key, write_json
from bubble_bot.ecosystem import capture


def enable(root):
    write_json(root / "config/analyst.json", {"enabled": True, "provider": "authenticated_codex", "public_evidence_transfer_approved": True})


def note():
    return {"headline": "Price damage is not proof of an investment bust", "sections": [
        {"title": title, "paragraphs": [{"text": "Evidence [[quality]] remains incomplete; this does not establish market timing or justify a portfolio instruction.", "fact_ids": ["quality"]}]}
        for title in ["Market", "Counterargument", "Financing", "History", "Falsifiers"]]}


def test_requires_explicit_transfer_approval(tmp_path):
    write_json(tmp_path / "config/analyst.json", {"enabled": True, "provider": "authenticated_codex"})
    with pytest.raises(ValueError, match="approval"):
        config(tmp_path)


def test_separate_reviewer_is_evidence_and_draft_bound(tmp_path):
    enable(tmp_path)
    calls = []
    facts = {"quality": {"display": "Unknown", "type": "unknown"}}

    def call(payload, schema, **kwargs):
        calls.append(payload)
        if payload["role"] == "analyst":
            return {"evidence_sha256": key(facts), "note": note()}, {"thread_id": "analyst"}
        return {"approved": True, "issues": [], "evidence_sha256": key(facts), "note_sha256": key(note())}, {"thread_id": "reviewer"}

    result, receipt = reviewed_note(tmp_path, facts, "Use supplied facts", call=call)
    assert result == note() and receipt["accepted"]
    assert [c["role"] for c in calls] == ["analyst", "skeptical_reviewer"]
    assert calls[1]["note_sha256"] == key(note())
    assert len(list((tmp_path / "reports/analyst").glob("*/receipt.json"))) == 1


@pytest.mark.parametrize("failure", ["same_thread", "wrong_evidence", "wrong_draft", "rejected"])
def test_review_cannot_silently_accept_invalid_proposals(tmp_path, failure):
    enable(tmp_path)
    facts = {"quality": {"display": "Unknown"}}

    def call(payload, schema, **kwargs):
        if payload["role"] == "analyst":
            return {"evidence_sha256": key(facts), "note": note()}, {"thread_id": "a"}
        return {"approved": failure != "rejected", "issues": ["Unsupported inference"] if failure == "rejected" else [],
                "evidence_sha256": "other" if failure == "wrong_evidence" else key(facts),
                "note_sha256": "other" if failure == "wrong_draft" else key(note())}, {"thread_id": "a" if failure == "same_thread" else "r"}

    with pytest.raises(ValueError):
        reviewed_note(tmp_path, facts, "Evidence only", call=call)


def test_cli_disables_tools_and_rejects_tool_events(monkeypatch):
    seen = []

    def run(args, **kwargs):
        seen.append((args, kwargs))
        return SimpleNamespace(stdout='{"type":"thread.started","thread_id":"a"}\n{"type":"item.started","item":{"type":"command_execution"}}')

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(ValueError, match="forbidden event type"):
        invoke({"public": "evidence"}, {}, executable="codex")
    args, kwargs = seen[0]
    assert "--ignore-user-config" in args and "--ephemeral" in args
    assert 'web_search="disabled"' in args and "shell_tool" in args and "apps" in args
    assert "OPENAI_API_KEY" not in kwargs["env"]


@pytest.mark.parametrize("terminal", ["turn.completed", "turn.failed"])
def test_startup_warnings_are_not_tool_calls_but_completion_is_required(monkeypatch, terminal):
    events = [{"type": "thread.started", "thread_id": "a"},
              {"type": "item.completed", "item": {"type": "error", "message": "Optional code-mode host disabled"}},
              {"type": "item.completed", "item": {"type": "agent_message", "text": '{"result":"okay"}'}},
              {"type": terminal}]
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(json.dumps(e) for e in events)))
    if terminal == "turn.failed":
        with pytest.raises(ValueError, match="did not complete"):
            invoke({}, {}, executable="codex")
    else:
        result, receipt = invoke({}, {}, executable="codex")
        assert result == {"result": "okay"} and receipt["tools_used"] is False
        assert receipt["startup_warnings"] == ["Optional code-mode host disabled"]


def synchronized(root, *, captured="2026-11-30T22:00:00Z"):
    pack = {"as_of_session": "2026-11-30", "facts": [{"id": "QQQ.r20", "value": -.1, "label": "QQQ monthly return", "unit": "percent"}],
            "bots": [{"system": "swing-trader", "as_of": "2026-11-30", "eligible_for_comparison": True,
                      "rules": {"cadence": "monthly", "personal_holdings": "SECRET"}, "account_balance": "SECRET"}],
            "account_balance": "SECRET", "holdings": ["SECRET"]}
    write_json(root / "ecosystem_pack.json", pack)
    write_json(root / "ecosystem_receipt.json", {"schema_version": 1, "public_evidence_only": True, "captured_at_utc": captured,
               "artifacts": {"ecosystem_pack.json": digest(root / "ecosystem_pack.json")}})


def test_ecosystem_uses_current_receipt_not_previous_archive_and_whitelists(tmp_path):
    synchronized(tmp_path)
    value = capture(tmp_path / "nonexistent_old_archive", "2026-11-30", at="2026-11-30T23:00:00Z", context=tmp_path)
    assert value["synchronized_current_inputs"] and len(value["facts"]) == 1
    assert value["bots"][0]["selection_cadence"] == "monthly"
    assert "SECRET" not in json.dumps(value) and value["account_data_allowed"] is False


def test_ecosystem_rejects_future_and_tampered_packs(tmp_path):
    synchronized(tmp_path, captured="2026-12-01T22:00:00Z")
    with pytest.raises(ValueError, match="Future"):
        capture(tmp_path, "2026-11-30", at="2026-11-30T23:00:00Z", context=tmp_path)
    write_json(tmp_path / "ecosystem_pack.json", {})
    with pytest.raises(ValueError, match="integrity"):
        capture(tmp_path, "2026-11-30", at="2026-11-30T23:00:00Z", context=tmp_path)
