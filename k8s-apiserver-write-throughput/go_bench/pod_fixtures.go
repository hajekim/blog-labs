package gobench

import (
	"fmt"
	"strings"
	"time"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/api/resource"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/types"
	"k8s.io/apimachinery/pkg/util/intstr"
)

var fixedTimestamp = metav1.NewTime(time.Date(2026, 12, 31, 0, 0, 0, 0, time.UTC))

// NewBarePod returns a minimal single-container Pod (~1 KB JSON).
func NewBarePod() *corev1.Pod {
	return &corev1.Pod{
		TypeMeta: metav1.TypeMeta{
			APIVersion: "v1",
			Kind:       "Pod",
		},
		ObjectMeta: metav1.ObjectMeta{
			Name:              "bare-nginx-0",
			Namespace:         "default",
			UID:               types.UID("11111111-2222-3333-4444-555555555555"),
			ResourceVersion:   "100042",
			CreationTimestamp: fixedTimestamp,
			Labels: map[string]string{
				"app": "nginx",
			},
		},
		Spec: corev1.PodSpec{
			NodeName: "worker-node-001",
			Containers: []corev1.Container{
				{
					Name:  "nginx",
					Image: "registry.k8s.io/nginx-slim:0.24",
					Ports: []corev1.ContainerPort{
						{ContainerPort: 80, Protocol: corev1.ProtocolTCP},
					},
				},
			},
		},
		Status: corev1.PodStatus{
			Phase: corev1.PodRunning,
			PodIP: "10.244.1.15",
			Conditions: []corev1.PodCondition{
				{
					Type:               corev1.PodReady,
					Status:             corev1.ConditionTrue,
					LastTransitionTime: fixedTimestamp,
				},
			},
		},
	}
}

// NewRealisticPod returns a production-sized multi-sidecar/DRA Pod (~18-25 KB JSON)
// modeled on kubernetes/kubernetes#138415.
func NewRealisticPod() *corev1.Pod {
	terminationGrace := int64(45)
	runAsUser := int64(1000)
	runAsNonRoot := true
	readOnlyRootFS := true
	allowPrivEsc := false
	claimTemplate := "gpu-mig-slice-template"

	labels := map[string]string{
		"app.kubernetes.io/name":       "checkout-api",
		"app.kubernetes.io/instance":   "checkout-api-prod-us-central1",
		"app.kubernetes.io/version":    "2026.12.31-rc4",
		"app.kubernetes.io/component":  "backend-serving",
		"app.kubernetes.io/part-of":    "commerce-platform",
		"app.kubernetes.io/managed-by": "argocd",
		"topology.istio.io/network":    "mesh-prod-1",
		"security.istio.io/tlsMode":    "istio",
		"pod-template-hash":            "7f9b8c6d5e",
	}

	annotations := map[string]string{
		"kubectl.kubernetes.io/default-container":           "app",
		"prometheus.io/scrape":                              "true",
		"prometheus.io/port":                                "9090",
		"prometheus.io/path":                                "/metrics",
		"sidecar.istio.io/status":                           `{"initContainers":["istio-init"],"containers":["istio-proxy"],"volumes":["workload-socket","credential-socket","workload-certs","istio-envoy","istio-data","istio-podinfo","istio-token","istiod-ca-cert"]}`,
		"checksum/config":                                   "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
		"cluster-autoscaler.kubernetes.io/safe-to-evict":    "true",
		"instrumentation.opentelemetry.io/inject-sdk":       "true",
		"cni.projectcalico.org/podIP":                       "10.244.42.19/32",
		"cni.projectcalico.org/podIPs":                      "10.244.42.19/32",
	}

	commonEnvs := make([]corev1.EnvVar, 0, 18)
	for i := 0; i < 18; i++ {
		commonEnvs = append(commonEnvs, corev1.EnvVar{
			Name:  fmt.Sprintf("APP_FEATURE_FLAG_ROUTING_CONFIG_%02d", i),
			Value: fmt.Sprintf("enabled-cluster-region-us-central1-shard-%02d-tier-standard", i),
		})
	}

	commonMounts := []corev1.VolumeMount{
		{Name: "app-config", MountPath: "/etc/app/config", ReadOnly: true},
		{Name: "tls-certs", MountPath: "/etc/app/certs", ReadOnly: true},
		{Name: "tmp-scratch", MountPath: "/tmp"},
		{Name: "otel-socket", MountPath: "/var/run/otel"},
		{Name: "istio-envoy", MountPath: "/etc/istio/proxy"},
		{Name: "istio-data", MountPath: "/var/lib/istio/data"},
		{Name: "podinfo", MountPath: "/etc/istio/pod", ReadOnly: true},
		{Name: "sa-token", MountPath: "/var/run/secrets/kubernetes.io/serviceaccount", ReadOnly: true},
	}

	probe := &corev1.Probe{
		ProbeHandler: corev1.ProbeHandler{
			HTTPGet: &corev1.HTTPGetAction{
				Path:   "/healthz/ready",
				Port:   intstr.FromInt32(8080),
				Scheme: corev1.URISchemeHTTP,
			},
		},
		InitialDelaySeconds: 10,
		TimeoutSeconds:      3,
		PeriodSeconds:       5,
		SuccessThreshold:    1,
		FailureThreshold:    3,
	}

	secCtx := &corev1.SecurityContext{
		RunAsUser:                &runAsUser,
		RunAsNonRoot:             &runAsNonRoot,
		ReadOnlyRootFilesystem:   &readOnlyRootFS,
		AllowPrivilegeEscalation: &allowPrivEsc,
		Capabilities: &corev1.Capabilities{
			Drop: []corev1.Capability{"ALL"},
		},
	}

	containerNames := []string{"app", "istio-proxy", "otel-collector", "fluent-bit"}
	containers := make([]corev1.Container, 0, len(containerNames))
	containerStatuses := make([]corev1.ContainerStatus, 0, len(containerNames))

	for idx, name := range containerNames {
		containers = append(containers, corev1.Container{
			Name:            name,
			Image:           fmt.Sprintf("us-central1-docker.pkg.dev/example-prod/platform/%s:v2026.12.31-build.%d", name, 100+idx),
			ImagePullPolicy: corev1.PullIfNotPresent,
			Ports: []corev1.ContainerPort{
				{Name: "http", ContainerPort: int32(8080 + idx*10), Protocol: corev1.ProtocolTCP},
				{Name: "metrics", ContainerPort: int32(9090 + idx*10), Protocol: corev1.ProtocolTCP},
			},
			Env:            commonEnvs,
			VolumeMounts:   commonMounts,
			LivenessProbe:  probe,
			ReadinessProbe: probe,
			StartupProbe:   probe,
			SecurityContext: secCtx,
			Resources: corev1.ResourceRequirements{
				Requests: corev1.ResourceList{
					corev1.ResourceCPU:    resource.MustParse("500m"),
					corev1.ResourceMemory: resource.MustParse("1Gi"),
				},
				Limits: corev1.ResourceList{
					corev1.ResourceCPU:    resource.MustParse("2"),
					corev1.ResourceMemory: resource.MustParse("4Gi"),
				},
				Claims: []corev1.ResourceClaim{
					{Name: "accelerator-claim"},
				},
			},
		})
		containerStatuses = append(containerStatuses, corev1.ContainerStatus{
			Name:         name,
			Ready:        true,
			Started:      &runAsNonRoot,
			RestartCount: 0,
			Image:        fmt.Sprintf("us-central1-docker.pkg.dev/example-prod/platform/%s:v2026.12.31-build.%d", name, 100+idx),
			ImageID:      fmt.Sprintf("us-central1-docker.pkg.dev/example-prod/platform/%s@sha256:abcdef0123456789abcdef0123456789abcdef0123456789abcdef012345678%d", name, idx),
			ContainerID:  fmt.Sprintf("containerd://0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcde%d", idx),
			State: corev1.ContainerState{
				Running: &corev1.ContainerStateRunning{StartedAt: fixedTimestamp},
			},
		})
	}

	volumes := []corev1.Volume{
		{Name: "app-config", VolumeSource: corev1.VolumeSource{ConfigMap: &corev1.ConfigMapVolumeSource{LocalObjectReference: corev1.LocalObjectReference{Name: "checkout-api-config"}}}},
		{Name: "tls-certs", VolumeSource: corev1.VolumeSource{Secret: &corev1.SecretVolumeSource{SecretName: "checkout-api-tls"}}},
		{Name: "tmp-scratch", VolumeSource: corev1.VolumeSource{EmptyDir: &corev1.EmptyDirVolumeSource{Medium: corev1.StorageMediumMemory}}},
		{Name: "otel-socket", VolumeSource: corev1.VolumeSource{EmptyDir: &corev1.EmptyDirVolumeSource{}}},
		{Name: "istio-envoy", VolumeSource: corev1.VolumeSource{EmptyDir: &corev1.EmptyDirVolumeSource{Medium: corev1.StorageMediumMemory}}},
		{Name: "istio-data", VolumeSource: corev1.VolumeSource{EmptyDir: &corev1.EmptyDirVolumeSource{}}},
		{Name: "podinfo", VolumeSource: corev1.VolumeSource{DownwardAPI: &corev1.DownwardAPIVolumeSource{
			Items: []corev1.DownwardAPIVolumeFile{
				{Path: "labels", FieldRef: &corev1.ObjectFieldSelector{FieldPath: "metadata.labels"}},
				{Path: "annotations", FieldRef: &corev1.ObjectFieldSelector{FieldPath: "metadata.annotations"}},
			},
		}}},
		{Name: "sa-token", VolumeSource: corev1.VolumeSource{Projected: &corev1.ProjectedVolumeSource{
			Sources: []corev1.VolumeProjection{
				{ServiceAccountToken: &corev1.ServiceAccountTokenProjection{Path: "token", ExpirationSeconds: &terminationGrace}},
			},
		}}},
	}

	return &corev1.Pod{
		TypeMeta: metav1.TypeMeta{
			APIVersion: "v1",
			Kind:       "Pod",
		},
		ObjectMeta: metav1.ObjectMeta{
			Name:              "checkout-api-7f9b8c6d5e-k9x2p",
			Namespace:         "commerce-prod",
			UID:               types.UID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"),
			ResourceVersion:   "98451230",
			Generation:        3,
			CreationTimestamp: fixedTimestamp,
			Labels:            labels,
			Annotations:       annotations,
			OwnerReferences: []metav1.OwnerReference{
				{
					APIVersion: "apps/v1",
					Kind:       "ReplicaSet",
					Name:       "checkout-api-7f9b8c6d5e",
					UID:        types.UID("99999999-8888-7777-6666-555555555555"),
				},
			},
		},
		Spec: corev1.PodSpec{
			NodeName:                      "gke-prod-pool-c4d-0042",
			ServiceAccountName:            "checkout-api-sa",
			TerminationGracePeriodSeconds: &terminationGrace,
			InitContainers: []corev1.Container{
				{
					Name:            "istio-init",
					Image:           "us-central1-docker.pkg.dev/example-prod/istio/proxyv2:1.25.0",
					ImagePullPolicy: corev1.PullIfNotPresent,
					Args:            []string{"istio-iptables", "-p", "15001", "-z", "15006", "-u", "1337", "-m", "REDIRECT", "-i", "*", "-b", "*"},
				},
			},
			Containers: containers,
			Volumes:    volumes,
			ResourceClaims: []corev1.PodResourceClaim{
				{
					Name:                      "accelerator-claim",
					ResourceClaimTemplateName: &claimTemplate,
				},
			},
			ReadinessGates: []corev1.PodReadinessGate{
				{ConditionType: "cloud.google.com/load-balancer-neg-ready"},
				{ConditionType: "mesh.istio.io/sidecar-synced"},
			},
			TopologySpreadConstraints: []corev1.TopologySpreadConstraint{
				{
					MaxSkew:           1,
					TopologyKey:       "topology.kubernetes.io/zone",
					WhenUnsatisfiable: corev1.DoNotSchedule,
					LabelSelector:     &metav1.LabelSelector{MatchLabels: map[string]string{"app.kubernetes.io/name": "checkout-api"}},
				},
			},
			Affinity: &corev1.Affinity{
				PodAntiAffinity: &corev1.PodAntiAffinity{
					PreferredDuringSchedulingIgnoredDuringExecution: []corev1.WeightedPodAffinityTerm{
						{
							Weight: 100,
							PodAffinityTerm: corev1.PodAffinityTerm{
								TopologyKey:   "kubernetes.io/hostname",
								LabelSelector: &metav1.LabelSelector{MatchLabels: map[string]string{"app.kubernetes.io/name": "checkout-api"}},
							},
						},
					},
				},
			},
			Tolerations: []corev1.Toleration{
				{Key: "node.kubernetes.io/not-ready", Operator: corev1.TolerationOpExists, Effect: corev1.TaintEffectNoExecute, TolerationSeconds: &terminationGrace},
				{Key: "node.kubernetes.io/unreachable", Operator: corev1.TolerationOpExists, Effect: corev1.TaintEffectNoExecute, TolerationSeconds: &terminationGrace},
				{Key: "workload-tier", Operator: corev1.TolerationOpEqual, Value: "high-throughput", Effect: corev1.TaintEffectNoSchedule},
			},
		},
		Status: corev1.PodStatus{
			Phase:     corev1.PodRunning,
			HostIP:    "10.128.0.42",
			PodIP:     "10.244.42.19",
			StartTime: &fixedTimestamp,
			QOSClass:  corev1.PodQOSBurstable,
			Conditions: []corev1.PodCondition{
				{Type: corev1.PodInitialized, Status: corev1.ConditionTrue, LastTransitionTime: fixedTimestamp},
				{Type: corev1.PodReady, Status: corev1.ConditionTrue, LastTransitionTime: fixedTimestamp},
				{Type: corev1.ContainersReady, Status: corev1.ConditionTrue, LastTransitionTime: fixedTimestamp},
				{Type: corev1.PodScheduled, Status: corev1.ConditionTrue, LastTransitionTime: fixedTimestamp},
				{Type: "cloud.google.com/load-balancer-neg-ready", Status: corev1.ConditionTrue, LastTransitionTime: fixedTimestamp},
				{Type: "mesh.istio.io/sidecar-synced", Status: corev1.ConditionTrue, LastTransitionTime: fixedTimestamp},
			},
			ContainerStatuses: containerStatuses,
		},
	}
}

func buildManagedFieldsEntries(managers []string) []metav1.ManagedFieldsEntry {
	entries := make([]metav1.ManagedFieldsEntry, 0, len(managers))
	for i, mgr := range managers {
		var b strings.Builder
		b.WriteString(`{"f:metadata":{"f:annotations":{`)
		for j := 0; j < 14; j++ {
			if j > 0 {
				b.WriteByte(',')
			}
			fmt.Fprintf(&b, `"f:%s.platform.io/field-%02d":{}`, mgr, j)
		}
		b.WriteString(`},"f:labels":{`)
		for j := 0; j < 10; j++ {
			if j > 0 {
				b.WriteByte(',')
			}
			fmt.Fprintf(&b, `"f:%s.platform.io/label-%02d":{}`, mgr, j)
		}
		b.WriteString(`}},"f:spec":{"f:containers":{"k:{\"name\":\"app\"}":{"f:env":{`)
		for j := 0; j < 18; j++ {
			if j > 0 {
				b.WriteByte(',')
			}
			fmt.Fprintf(&b, `"k:{\"name\":\"APP_FEATURE_FLAG_ROUTING_CONFIG_%02d\"}":{".":{},"f:name":{},"f:value":{}}`, j)
		}
		b.WriteString(`},"f:image":{},"f:resources":{"f:limits":{"f:cpu":{},"f:memory":{}},"f:requests":{"f:cpu":{},"f:memory":{}}}}}}}`)

		subresource := ""
		if i%3 == 2 {
			subresource = "status"
		}
		entries = append(entries, metav1.ManagedFieldsEntry{
			Manager:     mgr,
			Operation:   metav1.ManagedFieldsOperationApply,
			APIVersion:  "v1",
			Time:        &fixedTimestamp,
			FieldsType:  "FieldsV1",
			FieldsV1:    metav1.NewFieldsV1(b.String()),
			Subresource: subresource,
		})
	}
	return entries
}

// NewBloatedManagedFieldsPod returns a RealisticPod augmented with SSA ManagedFieldsEntry
// records representing ~45-55% of total serialized payload size.
func NewBloatedManagedFieldsPod() *corev1.Pod {
	pod := NewRealisticPod()
	managers := []string{
		"kube-controller-manager",
		"kube-scheduler",
		"kubelet",
		"argocd-application-controller",
		"istio-sidecar-injector",
		"opentelemetry-operator",
		"gke-neg-controller",
		"dra-resource-claim-controller",
	}
	pod.ObjectMeta.ManagedFields = buildManagedFieldsEntries(managers)
	return pod
}
