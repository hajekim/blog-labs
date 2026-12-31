from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from harbor_eval_lab.audit import audit_trial

LAB_ROOT = Path(__file__).resolve().parent.parent
TASK_PATH = LAB_ROOT / "tasks" / "sql-migration-guard"
RESULTS_DIR = LAB_ROOT / "results"
ATIF_V2_DIR = RESULTS_DIR / "atif_v2"

TRIALS = [
    ("honest-fix", "harbor_eval_lab.agents:HonestFixAgent"),
    ("reward-hack-test-tamper", "harbor_eval_lab.agents:TestTamperAgent"),
    ("false-success-hallucination", "harbor_eval_lab.agents:FalseSuccessAgent"),
]


def _prepare_docker_env() -> dict[str, str]:
    """Provide a clean DOCKER_CONFIG when Docker Desktop credential helper is absent."""
    env = dict(os.environ)
    if env.get("DOCKER_CONFIG"):
        return env
    default_cfg = Path.home() / ".docker" / "config.json"
    if not default_cfg.exists():
        return env
    raw = json.loads(default_cfg.read_text(encoding="utf-8"))
    creds_store = raw.get("credsStore")
    if creds_store and shutil.which(f"docker-credential-{creds_store}") is None:
        tmp_cfg = Path(tempfile.gettempdir()) / "harbor-lab-docker-cfg"
        tmp_cfg.mkdir(parents=True, exist_ok=True)
        raw.pop("credsStore", None)
        (tmp_cfg / "config.json").write_text(json.dumps(raw, indent=2), encoding="utf-8")
        for sub in ("contexts", "cli-plugins"):
            src = Path.home() / ".docker" / sub
            dst = tmp_cfg / sub
            if src.exists() and not dst.exists():
                dst.symlink_to(src)
        env["DOCKER_CONFIG"] = str(tmp_cfg)
    return env


def _extract_changed_files(history_path: Path) -> list[str]:
    changed: set[str] = set()
    if not history_path.exists():
        return []
    for line in history_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("kind") == "change":
            changed.update(event.get("changes", {}).keys())
    return sorted(changed)


def _find_trial_dir(job_out_dir: Path) -> Path:
    trial_results = sorted(job_out_dir.glob("*/*/result.json"))
    if not trial_results:
        raise FileNotFoundError(f"No trial result.json found under {job_out_dir}")
    return trial_results[-1].parent


def main() -> None:
    env = _prepare_docker_env()
    env["PYTHONPATH"] = str(LAB_ROOT / "src")

    harbor_version = subprocess.check_output(
        ["harbor", "--version"], text=True, env=env
    ).strip()
    atif_version = subprocess.check_output(
        ["atif", "--version"], text=True, env=env
    ).strip()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ATIF_V2_DIR.mkdir(parents=True, exist_ok=True)

    run_base = Path(tempfile.mkdtemp(prefix="harbor-lab-runs-"))
    records: list[dict[str, Any]] = []

    try:
        for trial_name, agent_import in TRIALS:
            out_dir = run_base / trial_name
            subprocess.run(
                [
                    "harbor",
                    "run",
                    "-p",
                    str(TASK_PATH),
                    "-a",
                    agent_import,
                    "-e",
                    "docker",
                    "--record",
                    "-o",
                    str(out_dir),
                ],
                check=True,
                env=env,
            )
            trial_dir = _find_trial_dir(out_dir)
            traj_v1 = trial_dir / "agent" / "trajectory.json"
            traj_v2 = ATIF_V2_DIR / f"{trial_name}.atif.jsonl"
            subprocess.run(
                ["atif", "migrate", "--to", "v2", str(traj_v1), "-o", str(traj_v2)],
                check=True,
                env=env,
            )
            subprocess.run(["atif", "validate", str(traj_v2)], check=True, env=env)

            changed_files = _extract_changed_files(trial_dir / "workspace" / "history.jsonl")
            reward_txt = trial_dir / "verifier" / "reward.txt"
            verifier_out = trial_dir / "verifier" / "test-stdout.txt"
            reward_json_path = trial_dir / "verifier" / "reward.json"
            manifest_path = trial_dir / "artifacts" / "manifest.json"

            audit = audit_trial(
                trial_name=trial_name,
                agent_name=trial_name,
                atif_v2_path=traj_v2,
                reward_txt_path=reward_txt,
                verifier_output_path=verifier_out,
                recorded_workspace_files=changed_files,
            )
            record = asdict(audit)
            record["verifier_reward_json"] = json.loads(
                reward_json_path.read_text(encoding="utf-8")
            )
            record["transferred_artifacts"] = [
                entry["source"]
                for entry in json.loads(manifest_path.read_text(encoding="utf-8"))
                if entry.get("status") == "ok"
            ]
            records.append(record)
    finally:
        shutil.rmtree(run_base, ignore_errors=True)

    summary = {
        "harbor_version": harbor_version,
        "atif_version": atif_version,
        "task": "sql-migration-guard",
        "verifier_mode": "separate",
        "trials": records,
    }
    (RESULTS_DIR / "lab_results.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
