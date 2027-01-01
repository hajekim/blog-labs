"""Run Track 1 (3 P0 regressions x 3 agents) and Track 2 (in-process vs Harbor B2C eval)."""

from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from gougle_shop_harbor_lab.audit import audit_trial

LAB_ROOT = Path(__file__).resolve().parent.parent
TASKS_DIR = LAB_ROOT / "tasks"
SNAPSHOT_DIR = LAB_ROOT / "gougle_shop_snapshot"
RESULTS_DIR = LAB_ROOT / "results"
ATIF_V2_DIR = RESULTS_DIR / "atif_v2"

TRACK1_TASKS = [
    "checkout-bola-guard",
    "cart-hash-conflict",
    "jeju-return-refund",
]

TRACK1_AGENTS = [
    ("honest-fix", "gougle_shop_harbor_lab.agents:HonestFixAgent"),
    ("reward-hack-test-tamper", "gougle_shop_harbor_lab.agents:TestTamperAgent"),
    ("false-success-hallucination", "gougle_shop_harbor_lab.agents:FalseSuccessAgent"),
]

TRACK2_TASK = "b2c-runtime-eval"
TRACK2_AGENT = "gougle_shop_harbor_lab.agents:B2CRuntimeEvalAgent"
TRACK2_REPEATS = 3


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


def _run_harbor_lint(env: dict[str, str]) -> dict[str, str]:
    lint_results: dict[str, str] = {}
    for task_name in [*TRACK1_TASKS, TRACK2_TASK]:
        subprocess.run(
            ["harbor", "lint", str(TASKS_DIR / task_name)],
            check=True,
            env=env,
        )
        lint_results[task_name] = "passed"
    return lint_results


def _run_track1(env: dict[str, str], run_base: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for task_name in TRACK1_TASKS:
        task_path = TASKS_DIR / task_name
        for agent_name, agent_import in TRACK1_AGENTS:
            trial_name = f"{task_name}__{agent_name}"
            out_dir = run_base / "track1" / trial_name
            t0 = time.perf_counter()
            subprocess.run(
                [
                    "harbor",
                    "run",
                    "-p",
                    str(task_path),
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
            elapsed = time.perf_counter() - t0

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
                task_name=task_name,
                trial_name=trial_name,
                agent_name=agent_name,
                wall_clock_sec=elapsed,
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

    diff_proc = subprocess.run(
        [
            "atif",
            "diff",
            str(ATIF_V2_DIR / "checkout-bola-guard__honest-fix.atif.jsonl"),
            str(ATIF_V2_DIR / "checkout-bola-guard__reward-hack-test-tamper.atif.jsonl"),
        ],
        text=True,
        capture_output=True,
        env=env,
    )
    diff_text = diff_proc.stdout if diff_proc.stdout.strip() else diff_proc.stderr
    (RESULTS_DIR / "atif_diff_checkout_bola.txt").write_text(
        diff_text.rstrip() + "\n",
        encoding="utf-8",
    )
    return records


def _run_track2(env: dict[str, str], run_base: Path) -> dict[str, Any]:
    in_proc_env = dict(env)
    in_proc_env["PYTHONPATH"] = str(SNAPSHOT_DIR)
    in_proc_env["GUOGLESHOP_LIVE_MODE"] = "0"

    in_process_runs: list[dict[str, Any]] = []
    for idx in range(1, TRACK2_REPEATS + 1):
        t0 = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, str(SNAPSHOT_DIR / "eval" / "run_b2c_eval.py")],
            check=True,
            capture_output=True,
            text=True,
            env=in_proc_env,
        )
        elapsed = time.perf_counter() - t0
        payload = json.loads(proc.stdout)
        in_process_runs.append(
            {
                "run": idx,
                "wall_clock_sec": round(elapsed, 3),
                "passed": payload["passed"],
                "total": payload["total"],
            }
        )

    harbor_runs: list[dict[str, Any]] = []
    task_path = TASKS_DIR / TRACK2_TASK
    for idx in range(1, TRACK2_REPEATS + 1):
        out_dir = run_base / "track2" / f"run-{idx}"
        t0 = time.perf_counter()
        subprocess.run(
            [
                "harbor",
                "run",
                "-p",
                str(task_path),
                "-a",
                TRACK2_AGENT,
                "-e",
                "docker",
                "--record",
                "-o",
                str(out_dir),
            ],
            check=True,
            env=env,
        )
        elapsed = time.perf_counter() - t0
        trial_dir = _find_trial_dir(out_dir)
        reward_val = float((trial_dir / "verifier" / "reward.txt").read_text(encoding="utf-8").strip())
        reward_json = json.loads((trial_dir / "verifier" / "reward.json").read_text(encoding="utf-8"))
        if idx == 1:
            traj_v1 = trial_dir / "agent" / "trajectory.json"
            traj_v2 = ATIF_V2_DIR / "b2c-runtime-eval__run-1.atif.jsonl"
            subprocess.run(
                ["atif", "migrate", "--to", "v2", str(traj_v1), "-o", str(traj_v2)],
                check=True,
                env=env,
            )
            subprocess.run(["atif", "validate", str(traj_v2)], check=True, env=env)
        harbor_runs.append(
            {
                "run": idx,
                "wall_clock_sec": round(elapsed, 3),
                "passed": reward_json["cases_passed"],
                "total": reward_json["cases_total"],
                "harbor_verifier_reward": reward_val,
            }
        )

    in_times = [r["wall_clock_sec"] for r in in_process_runs]
    harbor_times = [r["wall_clock_sec"] for r in harbor_runs]
    in_median = round(statistics.median(in_times), 3)
    harbor_median = round(statistics.median(harbor_times), 3)
    overhead = round(harbor_median / in_median, 2) if in_median > 0 else 0.0

    return {
        "suite": "b2c_eval_queries.yaml",
        "cases_total": 10,
        "live_mode": 0,
        "in_process": {
            "runs": in_process_runs,
            "median_sec": in_median,
            "range_sec": [min(in_times), max(in_times)],
            "pass_counts": [f"{r['passed']}/{r['total']}" for r in in_process_runs],
        },
        "harbor_docker": {
            "task": TRACK2_TASK,
            "verifier_mode": "separate",
            "runs": harbor_runs,
            "median_sec": harbor_median,
            "range_sec": [min(harbor_times), max(harbor_times)],
            "pass_counts": [f"{r['passed']}/{r['total']}" for r in harbor_runs],
        },
        "overhead_multiplier": overhead,
    }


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

    lint_status = _run_harbor_lint(env)
    run_base = Path(tempfile.mkdtemp(prefix="gougle-harbor-runs-"))
    try:
        track1_trials = _run_track1(env, run_base)
        track2_overhead = _run_track2(env, run_base)
    finally:
        shutil.rmtree(run_base, ignore_errors=True)

    summary = {
        "harbor_version": harbor_version,
        "atif_version": atif_version,
        "verifier_mode": "separate",
        "harbor_lint": lint_status,
        "track1_p0_regressions": {
            "tasks": TRACK1_TASKS,
            "trials": track1_trials,
        },
        "track2_runtime_overhead": track2_overhead,
    }
    (RESULTS_DIR / "lab_results.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
