"""Unit tests for pod_bloat_audit."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from k8s_apiserver_audit.pod_bloat_audit import (
    audit_pod,
    audit_pod_list,
    format_text_report,
    main,
    project_gc_headroom,
)

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"


def test_audit_pod_bare_has_zero_managed_fields() -> None:
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "bare-0", "namespace": "default"},
        "spec": {"containers": [{"name": "c", "image": "busybox"}]},
    }
    item = audit_pod(pod)
    assert item.namespace == "default"
    assert item.name == "bare-0"
    assert item.json_bytes > 0
    assert item.gzip_bytes > 0
    assert item.managed_fields_bytes == 0
    assert item.managed_fields_pct == 0.0
    assert item.field_manager_count == 0


def test_audit_pod_detects_managed_fields_share() -> None:
    payload = json.loads((SAMPLES_DIR / "pods_sample.json").read_text(encoding="utf-8"))
    report = audit_pod_list(payload, bloat_pct_threshold=30.0)
    assert report.pod_count == 2
    assert report.max_managed_fields_pct > 40.0
    assert len(report.high_bloat_pods) == 1
    bloated = report.high_bloat_pods[0]
    assert bloated.name == "checkout-api-7f9b8c6d5e-k9x2p"
    assert bloated.field_manager_count == 5
    assert "argocd-application-controller" in bloated.field_managers


def test_project_gc_headroom_matches_upstream_30kb_order_of_magnitude() -> None:
    headroom = {h.release: h for h in project_gc_headroom(30_000.0)}
    assert headroom["v1.36"].amplification_factor == 152
    assert headroom["v1.37"].amplification_factor == 93
    assert headroom["v1.38"].amplification_factor == 54
    assert 1_300 <= headroom["v1.36"].max_qps_at_6gbs <= 1_900
    assert 1_700 <= headroom["v1.36"].max_qps_at_8gbs <= 2_000
    assert 3_600 <= headroom["v1.38"].max_qps_at_6gbs <= 4_000
    assert 4_700 <= headroom["v1.38"].max_qps_at_8gbs <= 5_100


def test_audit_pod_list_rejects_empty_and_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="No Pod objects"):
        audit_pod_list({"kind": "PodList", "items": []})
    with pytest.raises(ValueError, match="PodList"):
        audit_pod_list({"kind": "ConfigMap"})
    with pytest.raises(ValueError, match="positive"):
        project_gc_headroom(0)


def test_cli_outputs_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    sample_path = str(SAMPLES_DIR / "pods_sample.json")
    assert main([sample_path]) == 0
    text_out = capsys.readouterr().out
    assert "Pods audited" in text_out
    assert "v1.38" in text_out

    assert main([sample_path, "--json"]) == 0
    json_out = json.loads(capsys.readouterr().out)
    assert json_out["pod_count"] == 2
    assert len(json_out["gc_headroom_by_release"]) == 3


def test_format_text_report_contains_high_bloat_section() -> None:
    payload = json.loads((SAMPLES_DIR / "pods_sample.json").read_text(encoding="utf-8"))
    rendered = format_text_report(audit_pod_list(payload, bloat_pct_threshold=30.0))
    assert "High managedFields Bloat Pods:" in rendered
    assert "commerce-prod/checkout-api-7f9b8c6d5e-k9x2p" in rendered
