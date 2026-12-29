from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

import sys

LAB_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_DIR / "scripts"))

import run_benchmarks  # noqa: E402


def test_gke_flink_deployment_uses_flink_120_keys_and_guards() -> None:
    manifest = yaml.safe_load((LAB_DIR / "k8s" / "flink-gke-production.yaml").read_text(encoding="utf-8"))
    assert manifest["kind"] == "FlinkDeployment"
    assert manifest["spec"]["flinkVersion"] == "v1_20"

    cfg = manifest["spec"]["flinkConfiguration"]
    assert cfg["pipeline.generic-types"] == "false"
    assert cfg["execution.checkpointing.incremental"] == "true"
    assert cfg["execution.checkpointing.dir"].startswith("gs://YOUR_BUCKET/")
    assert cfg["job.autoscaler.utilization.target"] == "0.7"
    assert cfg["taskmanager.memory.jvm-overhead.max"] == "2g"
    assert cfg["taskmanager.memory.task.off-heap.size"] == "256m"
    assert cfg["state.backend.rocksdb.files.open"] == "2000"

    # Deprecated Flink 1.x keys must not appear
    for deprecated_key in (
        "state.backend.incremental",
        "state.checkpoints.dir",
        "state.savepoints.dir",
        "job.autoscaler.target.utilization",
    ):
        assert deprecated_key not in cfg

    pod_spec = manifest["spec"]["taskManager"]["podTemplate"]["spec"]
    assert pod_spec["nodeSelector"]["cloud.google.com/gke-ephemeral-storage-local-ssd"] == "true"
    volumes = {v["name"]: v for v in pod_spec["volumes"]}
    assert volumes["rocksdb-local-ssd"]["emptyDir"]["sizeLimit"] == "100Gi"


def test_ha_rbac_manifest_defines_sa_role_and_binding() -> None:
    docs = list(yaml.safe_load_all((LAB_DIR / "k8s" / "flink-ha-rbac.yaml").read_text(encoding="utf-8")))
    kinds = [d["kind"] for d in docs]
    assert kinds == ["ServiceAccount", "Role", "RoleBinding"]

    role_rules = docs[1]["rules"]
    cm_rule = next(r for r in role_rules if "configmaps" in r["resources"])
    for verb in ("get", "list", "watch", "create", "update", "patch", "delete"):
        assert verb in cm_rule["verbs"]


def test_pom_xml_valid_and_targets_flink_120_lts() -> None:
    tree = ET.parse(LAB_DIR / "pom.xml")
    root = tree.getroot()
    ns = {"m": "http://maven.apache.org/POM/4.0.0"}
    flink_ver = root.findtext("m:properties/m:flink.version", namespaces=ns)
    assert flink_ver is not None and flink_ver.startswith("1.20.")
    main_class = root.findtext(".//m:mainClass", namespaces=ns)
    assert main_class == "com.hajekim.flinkops.FlinkOpsPlaybookJob"


def test_no_hardcoded_local_user_paths_or_real_buckets() -> None:
    forbidden = re.compile(r"(/Users/|/home/|gs://(?!YOUR_BUCKET|\[YOUR_BUCKET\]|<bucket>|\.\.\.))")
    checked = 0
    for rel in (
        "README.md",
        "AGENTS.md",
        "pom.xml",
        "Dockerfile",
        "k8s/flink-gke-production.yaml",
        "k8s/flink-ha-rbac.yaml",
        "scripts/build_jar.sh",
        "scripts/run_benchmarks.py",
        "src/main/java/com/hajekim/flinkops/FlinkOpsPlaybookJob.java",
    ):
        text = (LAB_DIR / rel).read_text(encoding="utf-8")
        assert forbidden.search(text) is None, f"Hardcoded path or bucket found in {rel}"
        checked += 1
    assert checked == 9


def test_parse_scenarios_and_validation() -> None:
    assert run_benchmarks.parse_scenarios("idle,state-ttl") == ["idle", "state-ttl"]
    with pytest.raises(ValueError):
        run_benchmarks.parse_scenarios("unknown")


def test_build_config_lines_replaces_managed_keys_without_duplicating() -> None:
    base = "jobmanager.memory.process.size: 1600m\ntaskmanager.numberOfTaskSlots: 1\nfs.gs.project.id: old\n"
    out = run_benchmarks.build_config_lines(base, gcp_project="")
    assert "jobmanager.memory.process.size: 1600m" in out
    assert "taskmanager.numberOfTaskSlots: 4" in out
    assert sum(1 for ln in out if ln.startswith("taskmanager.numberOfTaskSlots:")) == 1
    assert all(not ln.startswith("fs.gs.") for ln in out)

    out_gcs = run_benchmarks.build_config_lines(base, gcp_project="demo-project")
    assert "fs.gs.project.id: demo-project" in out_gcs


def test_sum_metric_suffix() -> None:
    metrics = {"0.window_emitted_count": "12", "1.window_emitted_count": "24", "other": "99"}
    assert run_benchmarks.sum_metric_suffix(metrics, "window_emitted_count") == 36.0
    assert run_benchmarks.sum_metric_suffix(metrics, "missing") is None


def test_dry_run_outputs_commands_without_gcs_by_default(capsys: pytest.CaptureFixture[str]) -> None:
    rc = run_benchmarks.main(["--dry-run", "--scenarios", "idle,backpressure"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["gcs_checkpoint_dir"] is None
    assert len(payload["commands"]) == 4
