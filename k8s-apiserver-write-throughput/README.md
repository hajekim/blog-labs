# Kubernetes `kube-apiserver` Write Throughput & Go GC Ceiling Audit Lab

Reproducible `$0` offline audit suite and real Go (`k8s.io/api v0.38.0`) allocation benchmarks accompanying the blog post:
- **Blog Post**: [Kubernetes v1.38 kube-apiserver 쓰기 병목과 Go GC 6-8 GB/s 천장: Sticky Degradation 대응과 진단](https://haje.dev/cloud/2027/01/01/k8s-v138-apiserver-write-throughput-and-gc-ceiling/)
- **For Coding Agents**: See [`AGENTS.md`](./AGENTS.md)

## Architecture Overview

```mermaid
flowchart LR
    A["kubectl get pods -A -o json"] --> B["pod-bloat-audit (Python CLI)"]
    B --> C["JSON / gzip / managedFields % & v1.36-v1.38 GC QPS Headroom"]
    D["kubectl get --raw /metrics (t0, t1)"] --> E["apiserver-gc-audit (Python CLI)"]
    E --> F["Alloc Rate (GB/s), Fallback %, >3s Wait, Watcher Drops"]
    G["go_bench (k8s.io/api v0.38.0)"] --> H["testing.Benchmark (-benchmem -count=3)"]
    H --> I["results/go_bench_results.txt"]
```

## Components

| Path | Description |
| :--- | :--- |
| `go_bench/` | Real Go `testing.Benchmark` using `k8s.io/api v0.38.0` and `k8s.io/apimachinery v0.38.0` comparing Bare (0.6 KB), Realistic Multi-Sidecar/DRA (20.9 KB), and Bloated `managedFields` (46.0 KB, 54.5% `managedFields`) Pods across JSON and Protobuf. |
| `results/go_bench_results.txt` | Raw `go test -bench=. -benchmem -count=3` output (Apple M1 Pro, `go1.27.5`, `darwin/arm64`). |
| `src/k8s_apiserver_audit/pod_bloat_audit.py` | Parses `kubectl get pods -A -o json` (or `samples/pods_sample.json`), measures JSON/gzip/`managedFields` byte share and `fieldManager` count, and projects write QPS headroom against the 6-8 GB/s Go GC sweep ceiling using official v1.36 (`152x`), v1.37 (`93x`), and v1.38 (`54x`) amplification factors. |
| `src/k8s_apiserver_audit/apiserver_gc_audit.py` | Compares two `kube-apiserver` `/metrics` snapshots to compute Go allocation rate (GB/s), direct `etcd` consistent-read fallback ratio, >3s watch-cache wait counts, watcher stalls, and forced watcher terminations. |
| `samples/` | Offline PodList JSON and healthy/degraded `/metrics` snapshot fixtures. |
| `tests/` | `pytest` unit test suite (12 tests, `$0` offline). |

## Quick Start (`$0` Offline)

### 1. Run Python Unit Tests & Sample Audits

```bash
git clone https://github.com/hajekim/blog-labs.git
cd blog-labs/k8s-apiserver-write-throughput

uv run pytest -v
uv run pod-bloat-audit samples/pods_sample.json
uv run apiserver-gc-audit samples/metrics_t0.txt samples/metrics_t1_degraded.txt --interval 60
```

### 2. Run Real Go Allocation Benchmarks

```bash
cd go_bench
go test -v -run=TestPodFixtureSizes ./...
go test -bench=. -benchmem -count=3 -run='^$' ./...
```

## Live Cluster Read-Only Audit

Run strictly read-only commands against an authorized cluster. On clusters with 10,000+ Pods, scope `kubectl get pods` to a single namespace first to avoid adding list load.

```bash
# Audit Pod payload size and managedFields bloat
kubectl get pods -n <target-namespace> -o json | uv run pod-bloat-audit -

# Capture two kube-apiserver /metrics snapshots 60 seconds apart (target a single apiserver replica)
kubectl get --raw /metrics > /tmp/apiserver_t0.txt
# Wait 60 seconds, then capture the second snapshot:
kubectl get --raw /metrics > /tmp/apiserver_t1.txt
uv run apiserver-gc-audit /tmp/apiserver_t0.txt /tmp/apiserver_t1.txt --interval 60
```

## Local Go Benchmark Summary (`go1.27.5`, `k8s.io/api v0.38.0`, Apple M1 Pro, median of 3 runs)

| Scenario | Payload Size | Latency (ns/op) | Allocated (B/op) | Allocs/op |
| :--- | :---: | :---: | :---: | :---: |
| `StatusPatchRoundTrip/Bare_JSON` | 568 B | 5,313 | 5,463 | 51 |
| `StatusPatchRoundTrip/Realistic_JSON` | 20,908 B | 163,507 | 261,415 | 1,567 |
| `StatusPatchRoundTrip/Bloated_JSON` | 46,000 B | 253,931 | 450,372 | 1,712 |
| `StatusPatchRoundTrip/Bare_Protobuf` | 295 B | 2,869 | 5,104 | 46 |
| `StatusPatchRoundTrip/Realistic_Protobuf` | 13,862 B | 124,261 | 174,498 | 1,424 |
| `StatusPatchRoundTrip/Bloated_Protobuf` | 38,311 B | 177,156 | 233,203 | 1,549 |
| `StatusPatchRoundTrip/Bloated_DropManagedFields_Protobuf` | 38,311 B (watcher stripped) | 124,995 | 206,578 | 1,549 |

Note: These microbenchmarks measure single-process Go serialization and `DeepCopy` overhead on `corev1.Pod` structs. Upstream 5,000-node cluster write-throughput ceilings (`1,800 -> 4,800 QPS` on `c4d-standard-96`) are documented separately in the Kubernetes v1.38 official blog.

## License

Apache 2.0
