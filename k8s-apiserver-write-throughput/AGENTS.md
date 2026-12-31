# Agent Guide: `k8s-apiserver-write-throughput`

## Purpose
Offline (`$0`) Kubernetes Pod `managedFields` bloat auditor, `kube-apiserver` `/metrics` Go GC / sticky degradation analyzer, and real Go (`k8s.io/api v0.38.0`) serialization/allocation benchmark suite.

## Safe Offline Commands (`$0`, No Cluster Required)
```bash
# 1. Python diagnostic CLI tests
uv run pytest -v

# 2. Sample Pod bloat audit
uv run pod-bloat-audit samples/pods_sample.json

# 3. Sample kube-apiserver /metrics two-snapshot audit
uv run apiserver-gc-audit samples/metrics_t0.txt samples/metrics_t1_degraded.txt --interval 60

# 4. Real Go k8s.io/api allocation benchmarks
cd go_bench && go test -v -run=TestPodFixtureSizes ./... && go test -bench=. -benchmem -count=3 -run='^$' ./...
```

## Live Cluster Usage (Read-Only Gate)
- Only run `kubectl` against a live cluster when explicitly authorized by the user.
- Use strictly read-only commands:
  - `kubectl get pods -A -o json | uv run pod-bloat-audit -`
  - `kubectl get --raw /metrics > /tmp/metrics_t0.txt` (wait 60s, capture `metrics_t1.txt`, run `apiserver-gc-audit`)
- On large production clusters (10,000+ Pods), prefer scoping by namespace (`kubectl get pods -n <ns> -o json`) to avoid adding list pressure to an already loaded `kube-apiserver`.
- Never commit live cluster `pods.json` or `/metrics` dumps (they may contain private Pod names, IPs, or annotations).

## Troubleshooting
- **`go` command not found**: Install Go 1.24+ or ensure `/opt/homebrew/bin/go` is on `PATH`.
- **Counter reset error in `apiserver-gc-audit`**: `go_memstats_alloc_bytes_total` decreased because `kube-apiserver` restarted between `t0` and `t1` (or requests hit different API server replicas behind a load balancer). Target a single `kube-apiserver` instance/endpoint when scraping `/metrics`.
- **Missing `kindest/node:v1.38.0`**: As of 2026-12-31, `kindest/node:v1.38.0` is not yet published on Docker Hub; use `go_bench/` against `k8s.io/api v0.38.0` for local allocation benchmarks.
