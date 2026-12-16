# Weaver Live-Check Report

- **Nguồn dữ liệu:** `reports/live_check.json`
- **Độ phủ Contract (`registry_coverage`):** `41.38%`
- **Tổng thực thể kiểm tra (`total_entities`):** `9660`
- **Đạt chuẩn tuyệt đối (`no_advice_count`):** `1807`

## 1. Thống kê theo loại tín hiệu
| Loại tín hiệu | Số lượng |
|---|---:|
| `span` | 145 |
| `data_point` | 5750 |
| `instrumentation_scope` | 252 |
| `log` | 100 |
| `exemplar` | 14 |
| `resource` | 245 |
| `metric` | 91 |
| `attribute` | 3063 |

## 2. Phân loại cảnh báo (Advice Levels)
| Mức độ | Số lượng |
|---|---:|
| `improvement` | 6930 |
| `violation` | 1085 |
| `information` | 332 |

## 3. Chi tiết lỗi & khuyến nghị phổ biến
| Số lần | Nội dung thông báo |
|---:|---|
| 5632 | Recommended attribute 'cpu.mode' is not present. |
| 245 | Attribute 'cloud.provider' is not stable; stability = development. |
| 245 | Attribute 'k8s.cluster.name' is not stable; stability = development. |
| 245 | Attribute 'cloud.region' is not stable; stability = development. |
| 245 | Attribute 'deployment.environment.name' is not stable; stability = development. |
| 159 | Attribute key 'server.port' collides with existing namespace 'server' |
| 159 | Attribute 'server.port' does not exist in the registry. |
| 145 | Attribute key 'network.protocol.version' collides with existing namespace 'network' |
| 145 | Attribute 'thread.name' does not exist in the registry. |
| 145 | Attribute 'url.full' does not exist in the registry. |
| 145 | Attribute 'network.protocol.version' does not exist in the registry. |
| 145 | Attribute 'thread.id' does not exist in the registry. |
| 56 | Attribute 'k8s.namespace.name' is not stable; stability = development. |
| 56 | Attribute 'k8s.pod.name' is not stable; stability = development. |
| 54 | Attribute key 'logtag' must include a namespace (e.g. '{namespace}.{attribute_key}') |
| 54 | Attribute 'stream' does not exist in the registry. |
| 54 | Attribute 'log.file.path' does not exist in the registry. |
| 54 | Attribute 'logtag' does not exist in the registry. |
| 54 | Attribute key 'stream' must include a namespace (e.g. '{namespace}.{attribute_key}') |
| 54 | Attribute 'log.file.name' does not exist in the registry. |
| 54 | Attribute 'time' does not exist in the registry. |
| 54 | Attribute key 'time' must include a namespace (e.g. '{namespace}.{attribute_key}') |
| 44 | Metric 'system.cpu.utilization' is not stable; stability = development. |
| 14 | Attribute 'network.peer.address' does not exist in the registry. |
| 14 | Attribute 'client.address' does not exist in the registry. |
| 14 | Attribute key 'network.peer.address' collides with existing namespace 'network' |
| 14 | Attribute 'network.peer.port' does not exist in the registry. |
| 14 | Attribute 'url.path' does not exist in the registry. |
| 14 | Attribute 'user_agent.original' does not exist in the registry. |
| 14 | Attribute key 'network.peer.port' collides with existing namespace 'network' |
| 6 | Attribute 'url.query' does not exist in the registry. |