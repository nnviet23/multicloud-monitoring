# Multi-Cloud Monitoring — Pod Inventory & 6-Step Network Debug Guide

Tài liệu này tổng hợp **100% danh mục Pod/Workload** trên cả 3 cụm `k3d` (`hub-k3d`, `aws-k3d`, `azure-k3d`) và **Quy trình 6 bước kiểm tra mạng & giao diện Pod** sử dụng `nicolaka/netshoot` (hoặc chạy tự động qua `python tests/scripts/verify_pods_network.py` / `make status`).

---

## 1. Danh mục Pod / Workload trên 3 Cluster

### 1.1. Hub Cluster (`k3d-hub-k3d`)

| Namespace | Deployment / StatefulSet | Container(s) | Service Name | Port(s) & Type | UI / Health Endpoint | NetworkPolicy |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `storage` | `minio` (StatefulSet) | `minio` | `minio-api`, `minio-console` | `9000` (LB), `9001` (LB) | `/minio/health/live` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `prometheus` (StatefulSet) | `prometheus`, `thanos-sidecar`, `config-reloader` | `prometheus` | `9090`, `10901` (ClusterIP) | `/-/ready` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `thanos-query` (Deployment) | `thanos-query` | `thanos-query` | `9090` (LB), `10901` | `/-/ready`, `http://localhost:9090` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `thanos-store` (Deployment) | `thanos-store` | `thanos-store` | `10901`, `10902` (ClusterIP) | `/-/ready` (:10902) | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `thanos-compact` (StatefulSet) | `thanos-compact` | — | `10902` (internal) | `/-/ready` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `loki` (StatefulSet) | `loki` | `loki` | `3100` (ClusterIP) | `/ready` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `tempo` (StatefulSet) | `tempo` | `tempo` | `3200`, `4317` (ClusterIP) | `/ready` (:3200) | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `grafana` (Deployment) | `grafana`, `grafana-sc-dashboard` | `grafana` | `3000` (LB) | `/api/health`, `http://localhost:3000` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `pyrra` (Deployment) | `pyrra-api`, `pyrra-kubernetes` | `pyrra` | `9099` (LB) | `/metrics`, `http://localhost:9099` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `robusta-runner` (Deployment) | `runner` | `robusta-runner` | `5000` (ClusterIP) | `/healthz` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `alertmanager` (Deployment) | `alertmanager` | `alertmanager` | `9093` (ClusterIP) | `/-/ready` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `monitoring` | `otel-collector-hub` (Deployment) | `otel-collector` | `otel-collector-hub`, `otel-collector-hub-metrics` | `4317`, `4318` (LB), `8888`, `8889` | `:13133/` (health) | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `kube-system` | `sealed-secrets-controller` (Deployment) | `sealed-secrets-controller` | `sealed-secrets-controller` | `8080` (ClusterIP) | `/healthz` | — |
| `argocd` | `argocd-server` (Deployment) | `argocd-server` | `argocd-server` | `443` (ClusterIP) | `/healthz`, `https://localhost:8443` (port-forward) | — |

### 1.2. AWS Spoke Cluster (`k3d-aws-k3d`)

| Namespace | Deployment / StatefulSet | Container(s) | Service Name | Port(s) & Type | UI / Health Endpoint | NetworkPolicy |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `teastore` | `teastore-registry` (Deployment) | `teastore-registry` | `teastore-registry` | `8080` (ClusterIP) | `/tools.descartes.teastore.registry/rest/ready/isready` | `default-deny`, `allow-core-traffic` |
| `teastore` | `teastore-auth` (Deployment) | `teastore-auth` | `teastore-auth` | `8080` (ClusterIP) | `/tools.descartes.teastore.auth/rest/ready/isready` | `default-deny`, `allow-core-traffic` |
| `teastore` | `teastore-image` (Deployment) | `teastore-image` | `teastore-image` | `8080` (ClusterIP) | `/tools.descartes.teastore.image/rest/ready/isready` | `default-deny`, `allow-core-traffic` |
| `teastore` | `teastore-recommender` (Deployment) | `teastore-recommender` | `teastore-recommender` | `8080` (ClusterIP) | `/tools.descartes.teastore.recommender/rest/ready/isready` | `default-deny`, `allow-core-traffic` |
| `teastore` | `teastore-webui` (Deployment) | `teastore-webui` | `teastore-webui` | `8080` (LB) | `/tools.descartes.teastore.webui/`, `http://localhost:8080/tools.descartes.teastore.webui/` | `default-deny`, `allow-core-traffic` |
| `monitoring` | `otel-collector-spoke` (Deployment) | `otel-collector` | `otel-collector-spoke` | `4317`, `4318`, `8888`, `8889` (ClusterIP) | `:13133/` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `kube-system` | `sealed-secrets-controller` (Deployment) | `sealed-secrets-controller` | `sealed-secrets-controller` | `8080` (ClusterIP) | `/healthz` | — |

### 1.3. Azure Spoke Cluster (`k3d-azure-k3d`)

| Namespace | Deployment / StatefulSet | Container(s) | Service Name | Port(s) & Type | UI / Health Endpoint | NetworkPolicy |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `teastore` | `teastore-db` (StatefulSet) | `teastore-db` | `teastore-db` | `3306` (ClusterIP) | TCP `3306` (MySQL) | `default-deny`, `allow-core-traffic` |
| `teastore` | `teastore-persistence` (Deployment) | `teastore-persistence` | `teastore-persistence` | `8080` (ClusterIP) | `/tools.descartes.teastore.persistence/rest/ready/isready` | `default-deny`, `allow-core-traffic` |
| `monitoring` | `otel-collector-spoke` (Deployment) | `otel-collector` | `otel-collector-spoke` | `4317`, `4318`, `8888`, `8889` (ClusterIP) | `:13133/` | `default-deny`, `allow-core-traffic`, `monitoring-storage` |
| `kube-system` | `sealed-secrets-controller` (Deployment) | `sealed-secrets-controller` | `sealed-secrets-controller` | `8080` (ClusterIP) | `/healthz` | — |

---

## 2. Quy trình 6 bước Debug mạng & giao diện Pod bằng `nicolaka/netshoot`

Khi một Pod ở trạng thái `Running` nhưng không truy cập được UI hoặc Service bị timeout, thực hiện lần lượt 6 bước sau:

### Bước 1: Tạo toolbox trong network namespace của Pod
```bash
# Ví dụ với TeaStore WebUI trên aws-k3d:
kubectl --context k3d-aws-k3d debug -it -n teastore deploy/teastore-webui --image=nicolaka/netshoot --target=teastore-webui

# Ví dụ với Grafana trên hub-k3d:
kubectl --context k3d-hub-k3d debug -it -n monitoring deploy/grafana --image=nicolaka/netshoot --target=grafana
```

### Bước 2: Kiểm tra phân giải DNS nội bộ
```bash
dig +short teastore-webui.teastore.svc.cluster.local
dig +short grafana.monitoring.svc.cluster.local
dig +short thanos-query.monitoring.svc.cluster.local
dig +short otel-collector-spoke.monitoring.svc.cluster.local
```
*Kỳ vọng:* Trả về đúng `ClusterIP` của Service. Nếu rỗng, kiểm tra `coredns` trong `kube-system`.

### Bước 3: Kiểm tra địa chỉ lắng nghe (`0.0.0.0` vs `127.0.0.1`)
```bash
ss -tlnp
```
*Kỳ vọng:* Ứng dụng phải listen trên `0.0.0.0:<port>` hoặc `:::<port>`. Nếu chỉ listen trên `127.0.0.1:<port>`, kube-proxy và Service sẽ không thể forward traffic vào Pod.

### Bước 4: Cô lập lỗi tại Pod IP hay tại Service/Selector
```bash
# 1. Gọi trực tiếp vào Pod IP (bỏ qua kube-proxy/Service):
curl -m 3 -I http://<POD_IP>:8080/tools.descartes.teastore.webui/

# 2. Gọi qua Service DNS:
curl -m 3 -I http://teastore-webui.teastore.svc.cluster.local:8080/tools.descartes.teastore.webui/

# Các endpoint mẫu khác:
curl -m 3 http://grafana.monitoring.svc.cluster.local:3000/api/health
curl -m 3 http://minio-api.storage.svc.cluster.local:9000/minio/health/live
curl -m 3 http://thanos-query.monitoring.svc.cluster.local:9090/-/ready
curl -m 3 http://loki.monitoring.svc.cluster.local:3100/ready
curl -m 3 http://tempo.monitoring.svc.cluster.local:3200/ready
curl -m 3 http://pyrra.monitoring.svc.cluster.local:9099/metrics
curl -m 3 http://robusta-runner.monitoring.svc.cluster.local:5000/healthz
```
*Phân tích:* Nếu Pod IP trả về `200 OK` nhưng Service DNS timeout -> lỗi ở `Endpoints` / `Selector` / `kube-proxy`.

### Bước 5: Bắt gói tin phát hiện packet drop do NetworkPolicy
```bash
# Trong netshoot container:
tcpdump -i any -nn port 8080

# Kiểm tra các NetworkPolicy đang áp dụng trong namespace:
kubectl --context k3d-aws-k3d get networkpolicy -n teastore -o wide
kubectl --context k3d-hub-k3d get networkpolicy -n monitoring -o wide
```

### Bước 6: Kiểm tra định tuyến `conntrack` trên Node
```bash
kubectl --context k3d-aws-k3d debug node/k3d-aws-k3d-server-0 -it --profile=sysadmin --image=nicolaka/netshoot -- conntrack -L -d <CLUSTER_IP>
```

---

## 3. Kiểm tra tự động (Non-Interactive)

Chạy lệnh sau để tự động kiểm tra toàn bộ Pod, Endpoints, NetworkPolicy và Host LoadBalancer ports trên cả 3 cluster mà không bị treo terminal:

```bash
make verify
# Hoặc chỉ chạy kiểm tra Pod & Network:
make verify-pods
```
