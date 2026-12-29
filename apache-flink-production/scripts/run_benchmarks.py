#!/usr/bin/env python3
"""Run Apache Flink 1.20 LTS Break-and-Fix experiments and collect REST API metrics."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LAB_DIR = Path(__file__).resolve().parent.parent
DEFAULT_REST_URL = "http://127.0.0.1:8081"
VALID_SCENARIOS = ("idle", "backpressure", "state-ttl")

SCENARIO_SPECS = {
    "idle": {"duration_sec": 32, "poll_sec": 4},
    "backpressure": {"duration_sec": 28, "poll_sec": 4},
    "state-ttl": {"duration_sec": 65, "poll_sec": 5},
}


def detect_flink_home(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_home = os.environ.get("FLINK_HOME")
    if env_home:
        return Path(env_home).expanduser().resolve()
    flink_dir = LAB_DIR / ".flink"
    if flink_dir.exists():
        matches = sorted(flink_dir.glob("flink-1.20.*"))
        if matches:
            return matches[-1]
    return flink_dir / "flink-1.20.4"


def parse_scenarios(raw: str) -> list[str]:
    items = [s.strip() for s in raw.split(",") if s.strip()]
    if not items:
        raise ValueError("At least one scenario must be specified")
    unknown = [s for s in items if s not in VALID_SCENARIOS]
    if unknown:
        raise ValueError(f"Unknown scenarios: {', '.join(unknown)}. Valid: {', '.join(VALID_SCENARIOS)}")
    return items


def build_config_lines(existing_text: str, gcp_project: str = "") -> list[str]:
    managed_prefixes = (
        "taskmanager.numberOfTaskSlots:",
        "taskmanager.memory.process.size:",
        "state.backend.rocksdb.metrics.",
        "fs.gs.auth.type:",
        "fs.gs.project.id:",
    )
    lines = [
        ln
        for ln in existing_text.splitlines()
        if not ln.strip().startswith(managed_prefixes)
    ]
    additions = [
        "taskmanager.numberOfTaskSlots: 4",
        "taskmanager.memory.process.size: 2048m",
        "state.backend.rocksdb.metrics.estimate-live-data-size: true",
        "state.backend.rocksdb.metrics.total-sst-files-size: true",
        "state.backend.rocksdb.metrics.num-running-compactions: true",
    ]
    if gcp_project:
        additions.extend(
            [
                "fs.gs.auth.type: APPLICATION_DEFAULT",
                f"fs.gs.project.id: {gcp_project}",
            ]
        )
    lines.extend(additions)
    return lines


def build_submit_cmd(
    flink_home: Path,
    jar_path: Path,
    scenario: str,
    fix: bool,
    checkpoint_dir: str = "",
    parallelism: int = 4,
) -> list[str]:
    cmd = [
        str(flink_home / "bin" / "flink"),
        "run",
        "-d",
        "-c",
        "com.hajekim.flinkops.FlinkOpsPlaybookJob",
        str(jar_path),
        f"--scenario={scenario}",
        f"--fix={'true' if fix else 'false'}",
        f"--parallelism={parallelism}",
    ]
    if checkpoint_dir:
        cmd.append(f"--checkpoint-dir={checkpoint_dir}")
    return cmd


def http_json(rest_url: str, path: str, method: str = "GET") -> dict | list:
    req = urllib.request.Request(f"{rest_url}{path}", method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def wait_for_cluster(rest_url: str, timeout: int = 30) -> dict:
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            ov = http_json(rest_url, "/overview")
            if isinstance(ov, dict) and ov.get("taskmanagers", 0) >= 1 and ov.get("slots-total", 0) >= 4:
                return ov
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_err = exc
        time.sleep(1)
    raise RuntimeError(f"Flink cluster did not become ready in time (last error: {last_err})")


def submit_job(
    flink_home: Path,
    jar_path: Path,
    scenario: str,
    fix: bool,
    checkpoint_dir: str = "",
    timeout_sec: int = 30,
) -> str:
    cmd = build_submit_cmd(flink_home, jar_path, scenario, fix, checkpoint_dir)
    out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=timeout_sec)
    match = re.search(r"JobID\s+([0-9a-f]{32})", out)
    if not match:
        raise RuntimeError(f"Could not parse JobID from output:\n{out}")
    return match.group(1)


def cancel_job(rest_url: str, jid: str) -> None:
    try:
        http_json(rest_url, f"/jobs/{jid}?mode=cancel", method="PATCH")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        print(f"    Cancel request note for {jid}: {exc}", flush=True)
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            info = http_json(rest_url, f"/jobs/{jid}")
            if isinstance(info, dict) and info.get("state") in ("CANCELED", "FINISHED", "FAILED"):
                return
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print(f"    Job status poll ended for {jid}: {exc}", flush=True)
            return
        time.sleep(0.5)


def collect_vertex_metrics(rest_url: str, jid: str, vertex_id: str, patterns: list[str]) -> dict[str, str]:
    avail = http_json(rest_url, f"/jobs/{jid}/vertices/{vertex_id}/metrics")
    if not isinstance(avail, list):
        return {}
    names = [m["id"] for m in avail if any(p in m["id"] for p in patterns)]
    if not names:
        return {}
    result: dict[str, str] = {}
    for i in range(0, len(names), 20):
        chunk = names[i : i + 20]
        qs = urllib.parse.urlencode({"get": ",".join(chunk)})
        vals = http_json(rest_url, f"/jobs/{jid}/vertices/{vertex_id}/metrics?{qs}")
        if isinstance(vals, list):
            for item in vals:
                result[item["id"]] = item["value"]
    return result


def sum_metric_suffix(metrics_dict: dict[str, str], suffix: str) -> float | None:
    total = 0.0
    found = 0
    for k, v in metrics_dict.items():
        if k.endswith(suffix):
            try:
                total += float(v)
                found += 1
            except ValueError:
                pass
    return total if found else None


def run_experiment(
    rest_url: str,
    flink_home: Path,
    jar_path: Path,
    scenario: str,
    fix: bool,
    duration_sec: int,
    checkpoint_dir: str = "",
    poll_sec: int = 5,
) -> dict:
    print(
        f"\n>>> Running scenario={scenario} fix={fix} duration={duration_sec}s ckpt={checkpoint_dir or 'default'}",
        flush=True,
    )
    jid = submit_job(flink_home, jar_path, scenario, fix, checkpoint_dir)
    print(f"    Submitted JobID={jid}", flush=True)
    time.sleep(2)
    job_info = http_json(rest_url, f"/jobs/{jid}")
    vertices = {v["name"]: v["id"] for v in (job_info.get("vertices", []) if isinstance(job_info, dict) else [])}
    timeline = []
    start = time.time()
    while time.time() - start < duration_sec:
        elapsed = round(time.time() - start, 1)
        snap: dict = {"elapsed_sec": elapsed}
        try:
            ck = http_json(rest_url, f"/jobs/{jid}/checkpoints")
            if isinstance(ck, dict):
                counts = ck.get("counts", {})
                latest = ck.get("latest", {})
                completed_ckpt = latest.get("completed") or {}
                failed_ckpt = latest.get("failed") or {}
                snap["checkpoints"] = {
                    "total": counts.get("total", 0),
                    "completed": counts.get("completed", 0),
                    "failed": counts.get("failed", 0),
                    "in_progress": counts.get("in_progress", 0),
                    "latest_completed_duration_ms": completed_ckpt.get("end_to_end_duration"),
                    "latest_completed_size_bytes": completed_ckpt.get("state_size"),
                    "latest_completed_checkpointed_size_bytes": completed_ckpt.get("checkpointed_size"),
                    "latest_completed_unaligned": completed_ckpt.get("unaligned_checkpoint"),
                    "latest_completed_external_path": completed_ckpt.get("external_path"),
                    "latest_failed_reason": failed_ckpt.get("failure_message"),
                }
        except Exception as e:
            snap["checkpoints_error"] = str(e)

        if scenario == "idle":
            for vname, vid in vertices.items():
                if "tumbling-5s-window" in vname or "window-sink" in vname or "late-dlq" in vname:
                    m = collect_vertex_metrics(rest_url, jid, vid, ["window_emitted_count", "late_dlq_count", "currentInputWatermark"])
                    if m:
                        snap.setdefault("metrics", {})[vname] = {
                            "window_emitted_sum": sum_metric_suffix(m, "window_emitted_count"),
                            "late_dlq_sum": sum_metric_suffix(m, "late_dlq_count"),
                            "min_watermark": min(
                                (int(v) for k, v in m.items() if k.endswith("currentInputWatermark")),
                                default=None,
                            ),
                        }
        elif scenario == "backpressure":
            for vname, vid in vertices.items():
                if "high-throughput" in vname or "slow-downstream" in vname:
                    try:
                        bp = http_json(rest_url, f"/jobs/{jid}/vertices/{vid}/backpressure")
                        if isinstance(bp, dict):
                            snap.setdefault("backpressure", {})[vname] = bp.get("backpressure-level")
                    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                        snap.setdefault("backpressure_errors", {})[vname] = str(exc)
                    m = collect_vertex_metrics(rest_url, jid, vid, ["sink_processed_count", "outPoolUsage", "isBackPressured"])
                    if m:
                        snap.setdefault("metrics", {})[vname] = {
                            "sink_processed_sum": sum_metric_suffix(m, "sink_processed_count"),
                        }
        elif scenario == "state-ttl":
            for vname, vid in vertices.items():
                if "rocksdb-state-operator" in vname:
                    m = collect_vertex_metrics(
                        rest_url,
                        jid,
                        vid,
                        ["state_updates_count", "rocksdb.estimate-live-data-size", "rocksdb.total-sst-files-size"],
                    )
                    snap.setdefault("metrics", {})[vname] = {
                        "state_updates_sum": sum_metric_suffix(m, "state_updates_count"),
                        "rocksdb_live_data_bytes": sum_metric_suffix(m, "rocksdb.estimate-live-data-size"),
                        "rocksdb_sst_files_bytes": sum_metric_suffix(m, "rocksdb.total-sst-files-size"),
                    }

        timeline.append(snap)
        print(f"    t={elapsed:4.1f}s | {json.dumps(snap, ensure_ascii=False)[:180]}", flush=True)
        time.sleep(poll_sec)

    cancel_job(rest_url, jid)
    time.sleep(2)
    return {"scenario": scenario, "fix": fix, "checkpoint_dir": checkpoint_dir, "job_id": jid, "timeline": timeline}


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Apache Flink 1.20 Break-and-Fix experiments.")
    parser.add_argument(
        "--scenarios",
        default="idle,backpressure,state-ttl",
        help="Comma-separated list of scenarios to run (idle,backpressure,state-ttl).",
    )
    parser.add_argument("--flink-home", default=None, help="Path to extracted Flink 1.20.x directory (or $FLINK_HOME).")
    parser.add_argument(
        "--jar-path",
        default=str(LAB_DIR / "target" / "flink-ops-playbook.jar"),
        help="Path to compiled flink-ops-playbook.jar.",
    )
    parser.add_argument(
        "--results-path",
        default=str(LAB_DIR / "results" / "benchmark_results.json"),
        help="Output JSON file path for collected REST API metrics.",
    )
    parser.add_argument("--rest-url", default=DEFAULT_REST_URL, help="Flink REST API base URL.")
    parser.add_argument(
        "--gcs-checkpoint-dir",
        default="",
        help="Optional opt-in gs://<bucket>/path to run live GCS checkpoint verification (disabled by default).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned commands without starting Flink or calling any API.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    scenarios = parse_scenarios(args.scenarios)
    flink_home = detect_flink_home(args.flink_home)
    jar_path = Path(args.jar_path).expanduser().resolve()
    results_path = Path(args.results_path).expanduser().resolve()
    local_ckpt = f"file://{LAB_DIR / 'build' / 'checkpoints'}"
    gcp_project = os.environ.get("GOOGLE_CLOUD_PROJECT", "")

    if args.dry_run:
        plan = []
        for scenario in scenarios:
            for fix in (False, True):
                plan.append(build_submit_cmd(flink_home, jar_path, scenario, fix, local_ckpt))
        if args.gcs_checkpoint_dir:
            plan.append(build_submit_cmd(flink_home, jar_path, "idle", True, args.gcs_checkpoint_dir))
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "flink_home": str(flink_home),
                    "jar_path": str(jar_path),
                    "local_checkpoint_dir": local_ckpt,
                    "gcs_checkpoint_dir": args.gcs_checkpoint_dir or None,
                    "commands": plan,
                },
                indent=2,
            )
        )
        return 0

    if not jar_path.exists():
        raise FileNotFoundError(f"Job JAR not found: {jar_path}. Run 'mvn package' or 'bash scripts/build_jar.sh' first.")
    conf_file = flink_home / "conf" / "config.yaml"
    if not conf_file.exists():
        raise FileNotFoundError(f"Flink config.yaml not found under {flink_home}. Set --flink-home or $FLINK_HOME.")

    if args.gcs_checkpoint_dir:
        adc_path = Path.home() / ".config" / "gcloud" / "application_default_credentials.json"
        if adc_path.exists() and "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ:
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(adc_path)

    conf_lines = build_config_lines(conf_file.read_text(encoding="utf-8"), gcp_project=gcp_project if args.gcs_checkpoint_dir else "")
    conf_file.write_text("\n".join(conf_lines) + "\n", encoding="utf-8")

    subprocess.run([str(flink_home / "bin" / "stop-cluster.sh")], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    subprocess.run([str(flink_home / "bin" / "start-cluster.sh")], check=True)
    ov = wait_for_cluster(args.rest_url)
    print(f"Cluster ready: {ov}", flush=True)

    (LAB_DIR / "build" / "checkpoints").mkdir(parents=True, exist_ok=True)
    results_path.parent.mkdir(parents=True, exist_ok=True)
    results: dict = {"flink_version": ov.get("flink-version"), "runs": []}

    def save_results() -> None:
        results_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    try:
        for scenario in scenarios:
            spec = SCENARIO_SPECS[scenario]
            for fix in (False, True):
                results["runs"].append(
                    run_experiment(
                        args.rest_url,
                        flink_home,
                        jar_path,
                        scenario,
                        fix,
                        duration_sec=spec["duration_sec"],
                        checkpoint_dir=local_ckpt,
                        poll_sec=spec["poll_sec"],
                    )
                )
                save_results()

        if args.gcs_checkpoint_dir:
            try:
                results["runs"].append(
                    run_experiment(
                        args.rest_url,
                        flink_home,
                        jar_path,
                        "idle",
                        True,
                        duration_sec=22,
                        checkpoint_dir=args.gcs_checkpoint_dir,
                        poll_sec=6,
                    )
                )
            except Exception as e:
                results["gcs_checkpoint_error"] = str(e)
                print(f"    GCS checkpoint test note: {e}", flush=True)
            save_results()
    finally:
        subprocess.run([str(flink_home / "bin" / "stop-cluster.sh")], check=False)

    print(f"\nSaved all results to {results_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
