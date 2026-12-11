from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_worker_deployment_declares_restricted_container_and_hard_resources():
    manifest = (ROOT / "deploy/video-worker/worker.yaml").read_text(encoding="utf-8")
    assert "kind: Deployment" in manifest
    assert "replicas: 1" in manifest
    assert "automountServiceAccountToken: false" in manifest
    assert "runAsNonRoot: true" in manifest
    assert "runAsUser: 10001" in manifest
    assert "type: RuntimeDefault" in manifest
    assert "readOnlyRootFilesystem: true" in manifest
    assert "allowPrivilegeEscalation: false" in manifest
    assert 'drop: ["ALL"]' in manifest
    assert 'cpu: "1"' in manifest and "memory: 1Gi" in manifest
    assert "ephemeral-storage: 512Mi" in manifest
    assert "trustgate-video-worker-db" in manifest


def test_worker_network_policy_denies_ingress_and_declares_limited_egress():
    policy = (ROOT / "deploy/video-worker/network-policy.yaml").read_text(encoding="utf-8")
    assert "kind: NetworkPolicy" in policy
    assert "policyTypes:\n    - Ingress\n    - Egress" in policy
    assert "ingress: []" in policy
    assert "192.0.2.10/32" in policy
    assert "port: 27017" in policy
    assert "kube-dns" in policy


def test_independent_cleanup_job_is_scheduled_and_uses_worker_volume():
    manifest = (ROOT / "deploy/video-worker/worker.yaml").read_text(encoding="utf-8")
    assert "kind: CronJob" in manifest
    assert 'schedule: "*/5 * * * *"' in manifest
    assert 'command: ["python", "-m", "app.analysis.video.cleanup"]' in manifest
    assert "claimName: trustgate-video-staging" in manifest
    assert "name: trustgate-video-worker-db" in manifest
