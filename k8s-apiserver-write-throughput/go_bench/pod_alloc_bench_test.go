package gobench

import (
	"compress/gzip"
	"bytes"
	"encoding/json"
	"testing"
	"time"

	corev1 "k8s.io/api/core/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
)

func gzipSize(data []byte) int {
	var buf bytes.Buffer
	w := gzip.NewWriter(&buf)
	_, _ = w.Write(data)
	_ = w.Close()
	return buf.Len()
}

func TestPodFixtureSizes(t *testing.T) {
	fixtures := []struct {
		name string
		pod  *corev1.Pod
	}{
		{"Bare", NewBarePod()},
		{"Realistic", NewRealisticPod()},
		{"BloatedManagedFields", NewBloatedManagedFieldsPod()},
	}

	for _, f := range fixtures {
		jsonBytes, err := json.Marshal(f.pod)
		if err != nil {
			t.Fatalf("%s json marshal: %v", f.name, err)
		}
		pbBytes, err := f.pod.Marshal()
		if err != nil {
			t.Fatalf("%s protobuf marshal: %v", f.name, err)
		}
		mfBytes, err := json.Marshal(f.pod.ObjectMeta.ManagedFields)
		if err != nil {
			t.Fatalf("%s managedFields json marshal: %v", f.name, err)
		}
		mfRatio := 0.0
		if len(f.pod.ObjectMeta.ManagedFields) > 0 {
			mfRatio = float64(len(mfBytes)) / float64(len(jsonBytes)) * 100.0
		}
		t.Logf("%-22s JSON=%6d B (gzip=%5d B) | Protobuf=%6d B | managedFields=%6d B (%.1f%%) | managers=%d",
			f.name, len(jsonBytes), gzipSize(jsonBytes), len(pbBytes), len(mfBytes), mfRatio, len(f.pod.ObjectMeta.ManagedFields))
	}
}

func BenchmarkPodJSONMarshal(b *testing.B) {
	cases := []struct {
		name string
		pod  *corev1.Pod
	}{
		{"Bare", NewBarePod()},
		{"Realistic", NewRealisticPod()},
		{"BloatedManagedFields", NewBloatedManagedFieldsPod()},
	}
	for _, tc := range cases {
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			for i := 0; i < b.N; i++ {
				if _, err := json.Marshal(tc.pod); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkPodJSONUnmarshal(b *testing.B) {
	cases := []struct {
		name string
		pod  *corev1.Pod
	}{
		{"Bare", NewBarePod()},
		{"Realistic", NewRealisticPod()},
		{"BloatedManagedFields", NewBloatedManagedFieldsPod()},
	}
	for _, tc := range cases {
		raw, err := json.Marshal(tc.pod)
		if err != nil {
			b.Fatal(err)
		}
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			for i := 0; i < b.N; i++ {
				var out corev1.Pod
				if err := json.Unmarshal(raw, &out); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkPodProtobufMarshal(b *testing.B) {
	cases := []struct {
		name string
		pod  *corev1.Pod
	}{
		{"Bare", NewBarePod()},
		{"Realistic", NewRealisticPod()},
		{"BloatedManagedFields", NewBloatedManagedFieldsPod()},
	}
	for _, tc := range cases {
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			for i := 0; i < b.N; i++ {
				if _, err := tc.pod.Marshal(); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkPodProtobufUnmarshal(b *testing.B) {
	cases := []struct {
		name string
		pod  *corev1.Pod
	}{
		{"Bare", NewBarePod()},
		{"Realistic", NewRealisticPod()},
		{"BloatedManagedFields", NewBloatedManagedFieldsPod()},
	}
	for _, tc := range cases {
		raw, err := tc.pod.Marshal()
		if err != nil {
			b.Fatal(err)
		}
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			for i := 0; i < b.N; i++ {
				var out corev1.Pod
				if err := out.Unmarshal(raw); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

// BenchmarkPodStatusPatchRoundTrip models the whole-object decode, DeepCopy/merge,
// storage encode, watch-cache decode, and watcher encode cycle for a tiny status patch.
func BenchmarkPodStatusPatchRoundTrip(b *testing.B) {
	patchTime := metav1.NewTime(time.Date(2026, 12, 31, 0, 5, 0, 0, time.UTC))

	cases := []struct {
		name              string
		pod               *corev1.Pod
		useProtobuf       bool
		dropManagedFields bool
	}{
		{"Bare_JSON", NewBarePod(), false, false},
		{"Realistic_JSON", NewRealisticPod(), false, false},
		{"Bloated_JSON", NewBloatedManagedFieldsPod(), false, false},
		{"Bare_Protobuf", NewBarePod(), true, false},
		{"Realistic_Protobuf", NewRealisticPod(), true, false},
		{"Bloated_Protobuf", NewBloatedManagedFieldsPod(), true, false},
		{"Bloated_DropManagedFields_Protobuf", NewBloatedManagedFieldsPod(), true, true},
	}

	for _, tc := range cases {
		storedPB, err := tc.pod.Marshal()
		if err != nil {
			b.Fatal(err)
		}
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			for i := 0; i < b.N; i++ {
				var existing corev1.Pod
				if err := existing.Unmarshal(storedPB); err != nil {
					b.Fatal(err)
				}
				updated := existing.DeepCopy()
				updated.Status.Conditions[0].LastTransitionTime = patchTime
				updated.ResourceVersion = "98451231"

				encodedForEtcd, err := updated.Marshal()
				if err != nil {
					b.Fatal(err)
				}

				var watchEvent corev1.Pod
				if err := watchEvent.Unmarshal(encodedForEtcd); err != nil {
					b.Fatal(err)
				}
				if tc.dropManagedFields {
					watchEvent.ObjectMeta.ManagedFields = nil
				}

				if tc.useProtobuf {
					if _, err := watchEvent.Marshal(); err != nil {
						b.Fatal(err)
					}
				} else {
					if _, err := json.Marshal(&watchEvent); err != nil {
						b.Fatal(err)
					}
				}
			}
		})
	}
}
