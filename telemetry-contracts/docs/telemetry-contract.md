# Đặc tả Telemetry Contract (Multi-Cloud Observability)

*Tài liệu này được sinh tự động từ OpenTelemetry Weaver Registry.*

---

## 1. Tầng Resource Attributes (`entity.multicloud.service_resource`)

Hop dong du lieu Resource chuan cho toan bo Traces, Logs, Metrics giua Spoke va Hub### 1.1. Required

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Ví dụ | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| `cloud.provider` | enum (`akamai_cloud`, `alibaba_cloud`, `aws`, `azure`, ...) | **required** | - | Name of the cloud provider. |
| `cloud.region` | `string` | **required** | `us-central1` | The geographical region within a cloud provider. When associated with a resource, this attribute specifies the region where the resource operates. When calling services or APIs deployed on a cloud, this attribute identifies the region where the called destination is deployed. |
| `k8s.cluster.name` | `string` | **required** | `opentelemetry-cluster` | The name of the cluster. |
| `k8s.namespace.name` | `string` | **required** | `default` | The name of the namespace that the pod is running in. |
| `k8s.pod.name` | `string` | **required** | `opentelemetry-pod-autoconf` | The name of the Pod. |
| `service.name` | `string` | **required** | `shoppingcart` | Logical name of the service. |


### 1.2. Recommended / Conditional

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Ví dụ | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| `cloud.account.id` | `string` | recommended | `111111111111` | The cloud account ID the resource is assigned to. |
| `cloud.platform` | enum (`akamai_cloud.compute`, `alibaba_cloud_ecs`, `alibaba_cloud_fc`, `alibaba_cloud_openshift`, ...) | recommended | - | The cloud platform in use. |
| `cloud.resource_id` | `string` | recommended | `arn:aws:lambda:REGION:ACCOUNT_ID:function:my-function` | Cloud provider-specific native identifier of the monitored cloud resource (e.g. an [ARN](https://docs.aws.amazon.com/general/latest/gr/aws-arns-and-namespaces.html) on AWS, a [fully qualified resource ID](https://learn.microsoft.com/rest/api/resources/resources/get-by-id) on Azure, a [full resource name](https://google.aip.dev/122#full-resource-names) on GCP) |
| `deployment.environment.name` | enum (`production`, `staging`, `test`, `development`) | recommended | `staging` | Name of the [deployment environment](https://wikipedia.org/wiki/Deployment_environment) (aka deployment tier). |
| `host.name` | `string` | recommended | `opentelemetry-test` | Name of the host. On UNIX systems, it may contain what the hostname command returns, or the fully qualified hostname, or another name specified by the user. |
| `k8s.container.name` | `string` | recommended | `redis` | The name of the Container from Pod specification, must be unique within a Pod. Container runtime usually uses different globally unique name (`container.name`). |
| `k8s.daemonset.name` | `string` | recommended | `opentelemetry` | The name of the DaemonSet. |
| `k8s.deployment.name` | `string` | recommended | `opentelemetry` | The name of the Deployment. |
| `k8s.node.name` | `string` | recommended | `node-1` | The name of the Node. |
| `k8s.statefulset.name` | `string` | recommended | `opentelemetry` | The name of the StatefulSet. |
| `k8s.volume.name` | `string` | recommended | `volume0` | The name of the K8s volume. |
| `multicloud.cloud.identity.arn` | `string` | recommended | `arn:aws:iam::851725492014:role/teastore-webui-irsa-role` | Dinh danh quyen truy cap IAM Role (AWS) hoac Managed Identity (Azure). |
| `multicloud.entra.tenant_id` | `string` | recommended | `72f988bf-86f1-41af-91ab-2d7cd011db47` | Tenant ID dinh danh cho cum Azure Spoke. |
| `multicloud.hub.received_time` | `int` | recommended | `1735689600000` | Moc thoi gian (Unix milliseconds) khi Hub tiep nhan goi tin (chi dung cho Logs/Traces). |
| `multicloud.network.security_group.id` | `string` | recommended | `sg-01a2b3c4d5e6f7a8b` | ID cua Security Group (AWS) hoac NSG (Azure). |
| `multicloud.network.subnet.id` | `string` | recommended | `subnet-09a8b7c6d5e4f3a21` | ID cua Subnet trong mang Cloud. |
| `multicloud.network.vnet.id` | `string` | recommended | `vnet-teastore-southasia` | ID cua Azure Virtual Network noi cum Spoke dang hoat dong. |
| `multicloud.network.vpc.id` | `string` | recommended | `vpc-0f8a3c2b1e7d9a4f6` | ID cua AWS VPC noi cum Spoke dang hoat dong. |
| `service.namespace` | `string` | recommended | `Shop` | A namespace for `service.name`. |


---

## 2. Tầng Metrics

### 2.1. Danh mục Metrics được phép thu thập

| Tên Metric | Loại Instrument | Đơn vị | Mô tả |
| :--- | :--- | :--- | :--- |
| `http.server.request.duration` | `histogram` | `s` | Thời gian xử lý HTTP request trên server. |
| `jvm.cpu.recent_utilization` | `gauge` | `1` | Ty le su dung CPU gan day cua tien trinh JVM. |
| `jvm.gc.duration` | `histogram` | `s` | Thoi gian thuc hien Garbage Collection cua JVM. |
| `jvm.memory.limit` | `updowncounter` | `By` | Gioi han bo nho toi da cua JVM (heap/non_heap). |
| `jvm.memory.used` | `updowncounter` | `By` | Luong bo nho JVM dang su dung (heap/non_heap). |
| `jvm.thread.count` | `updowncounter` | `{thread}` | So luong thread hien tai cua JVM theo trang thai. |
| `k8s.container.ready` | `gauge` | `1` | Trang thai san sang (0/1) cua container trong Pod (k8s_cluster). |
| `k8s.container.restarts` | `counter` | `{restart}` | Tong so lan khoi dong lai cua container trong Pod (k8s_cluster). |
| `k8s.deployment.available` | `gauge` | `{pod}` | So luong replica kha dung cua Deployment (k8s_cluster). |
| `k8s.deployment.desired` | `gauge` | `{pod}` | So luong replica mong muon cua Deployment (k8s_cluster). |
| `k8s.node.condition_disk_pressure` | `gauge` | `1` | Trang thai DiskPressure cua Kubernetes node (k8s_cluster). |
| `k8s.node.condition_memory_pressure` | `gauge` | `1` | Trang thai MemoryPressure cua Kubernetes node (k8s_cluster). |
| `k8s.node.condition_ready` | `gauge` | `1` | Trang thai Ready cua Kubernetes node (k8s_cluster). |
| `k8s.node.cpu.usage` | `gauge` | `1` | Luong CPU su dung tren Kubernetes node (kubeletstats). |
| `k8s.node.memory.working_set` | `gauge` | `By` | Bo nho working set (bytes) tren Kubernetes node (kubeletstats). |
| `k8s.pod.cpu.usage` | `gauge` | `1` | Luong CPU su dung cua Pod (kubeletstats). |
| `k8s.pod.memory.working_set` | `gauge` | `By` | Bo nho working set (bytes) cua Pod (kubeletstats). |
| `k8s.pod.phase` | `gauge` | `1` | Giai doan hien tai cua Pod (1=Pending, 2=Running, 3=Succeeded, 4=Failed, 5=Unknown). |
| `k8s.statefulset.desired_pods` | `gauge` | `{pod}` | So luong pod mong muon cua StatefulSet (k8s_cluster). |
| `k8s.statefulset.ready_pods` | `gauge` | `{pod}` | So luong pod san sang cua StatefulSet (k8s_cluster). |
| `k8s.volume.available` | `gauge` | `By` | Dung luong con trong (bytes) cua PersistentVolume (kubeletstats). |
| `k8s.volume.capacity` | `gauge` | `By` | Tong dung luong (bytes) cua PersistentVolume (kubeletstats). |
| `mysql.buffer_pool.data_pages` | `updowncounter` | `{page}` | So luong InnoDB buffer pool data pages theo trang thai (dirty, clean). |
| `mysql.buffer_pool.pages` | `updowncounter` | `{page}` | So luong InnoDB buffer pool pages theo loai (free, data, misc). |
| `mysql.handlers` | `counter` | `{handler}` | Tong so lenh handler noi bo cua MySQL theo loai. |
| `mysql.locks` | `counter` | `{lock}` | Tong so table locks (immediate, waited) cua MySQL. |
| `mysql.operations` | `counter` | `{operation}` | Tong so thao tac SQL (select, insert, update, delete) cua MySQL. |
| `mysql.sorts` | `counter` | `{sort}` | Tong so thao tac sort (scan, range, merge_passes, rows) cua MySQL. |
| `mysql.threads` | `updowncounter` | `{thread}` | So luong thread hien tai cua MySQL (connected, running, cached, created). |
| `otelcol_exporter_enqueue_failed_spans` | `counter` | `{span}` | So span dua vao hang doi that bai tren OTel Collector Spoke. |
| `otelcol_exporter_queue_capacity` | `gauge` | `{item}` | Suc chua toi da cua hang doi exporter tren OTel Collector Spoke. |
| `otelcol_exporter_queue_size` | `gauge` | `{item}` | Kich thuoc hien tai cua hang doi exporter tren OTel Collector Spoke. |
| `otelcol_exporter_send_failed_log_records` | `counter` | `{log_record}` | So log record gui that bai tu exporter cua OTel Collector Spoke. |
| `otelcol_exporter_send_failed_metric_points` | `counter` | `{metric_point}` | So metric point gui that bai tu exporter cua OTel Collector Spoke. |
| `otelcol_exporter_send_failed_spans` | `counter` | `{span}` | So span gui that bai tu exporter cua OTel Collector Spoke. |
| `otelcol_process_runtime_heap_alloc_bytes` | `gauge` | `By` | Bo nho Go heap dang cap phat (bytes) cua OTel Collector Spoke. |
| `otelcol_process_runtime_total_sys_memory_bytes` | `gauge` | `By` | Tong bo nho he thong (bytes) cap cho Go runtime cua OTel Collector Spoke. |
| `otelcol_receiver_accepted_log_records` | `counter` | `{log_record}` | So log record duoc receiver tiep nhan thanh cong tren OTel Collector. |
| `otelcol_receiver_accepted_metric_points` | `counter` | `{metric_point}` | So metric point duoc receiver tiep nhan thanh cong tren OTel Collector. |
| `otelcol_receiver_accepted_spans` | `counter` | `{span}` | So span duoc receiver tiep nhan thanh cong tren OTel Collector. |
| `otelcol_receiver_refused_log_records` | `counter` | `{log_record}` | So log record bi receiver tu choi tren OTel Collector Spoke. |
| `otelcol_receiver_refused_metric_points` | `counter` | `{metric_point}` | So metric point bi receiver tu choi tren OTel Collector Spoke. |
| `otelcol_receiver_refused_spans` | `counter` | `{span}` | So span bi receiver tu choi tren OTel Collector Spoke. |
| `system.cpu.time` | `counter` | `s` | Tong thoi gian CPU tieu thu theo trang thai (idle, wait, user, system). |
| `system.cpu.utilization` | `gauge` | `1` | Ty le phan tram CPU dang su dung tren node/cluster. |
| `system.disk.operations` | `counter` | `{operation}` | Tong so thao tac doc/ghi o dia tren host. |
| `system.filesystem.usage` | `updowncounter` | `By` | Dung luong filesystem da dung / con trong theo mountpoint va trang thai. |
| `system.memory.usage` | `updowncounter` | `By` | Luong bo nho RAM (bytes) theo trang thai (free, cached, buffered, used). |
| `system.memory.utilization` | `gauge` | `1` | Ty le phan tram RAM dang su dung tren node/cluster. |
| `system.network.dropped` | `counter` | `{packet}` | Tong so goi tin mang bi drop (packet loss) tren host. |
| `system.network.errors` | `counter` | `{error}` | Tong so loi giao dien mang (tc/netem hoac interface errors) tren host. |
| `system.network.io` | `counter` | `By` | Luu luong mang (bytes) vao/ra tren host. |
| `system.paging.faults` | `counter` | `{fault}` | So lan page fault (major/minor) tren host. |

### 2.2. Chi tiết DataPoint Attributes theo từng Metric

#### `http.server.request.duration`
- **Instrument:** `histogram` | **Unit:** `s`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `http.request.method` | enum (`CONNECT`, `DELETE`, `GET`, `HEAD`, ...) | **required** | HTTP request method. |
| `http.response.status_code` | `int` | **required** | [HTTP response status code](https://tools.ietf.org/html/rfc7231#section-6). |


#### `jvm.cpu.recent_utilization`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `jvm.gc.duration`
- **Instrument:** `histogram` | **Unit:** `s`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `jvm.gc.name` | `string` | recommended | Name of the garbage collector. |


#### `jvm.memory.limit`
- **Instrument:** `updowncounter` | **Unit:** `By`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `jvm.memory.type` | enum (`heap`, `non_heap`) | recommended | The type of memory. |


#### `jvm.memory.used`
- **Instrument:** `updowncounter` | **Unit:** `By`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `jvm.memory.type` | enum (`heap`, `non_heap`) | recommended | The type of memory. |


#### `jvm.thread.count`
- **Instrument:** `updowncounter` | **Unit:** `{thread}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `jvm.thread.state` | enum (`new`, `runnable`, `blocked`, `waiting`, ...) | recommended | State of the thread. |


#### `k8s.container.ready`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.container.restarts`
- **Instrument:** `counter` | **Unit:** `{restart}`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.deployment.available`
- **Instrument:** `gauge` | **Unit:** `{pod}`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.deployment.desired`
- **Instrument:** `gauge` | **Unit:** `{pod}`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.node.condition_disk_pressure`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.node.condition_memory_pressure`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.node.condition_ready`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.node.cpu.usage`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.node.memory.working_set`
- **Instrument:** `gauge` | **Unit:** `By`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.pod.cpu.usage`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.pod.memory.working_set`
- **Instrument:** `gauge` | **Unit:** `By`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.pod.phase`
- **Instrument:** `gauge` | **Unit:** `1`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.statefulset.desired_pods`
- **Instrument:** `gauge` | **Unit:** `{pod}`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.statefulset.ready_pods`
- **Instrument:** `gauge` | **Unit:** `{pod}`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.volume.available`
- **Instrument:** `gauge` | **Unit:** `By`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `k8s.volume.capacity`
- **Instrument:** `gauge` | **Unit:** `By`

- *Metric này không sử dụng DataPoint attributes (mảng rỗng `[]`).*


#### `mysql.buffer_pool.data_pages`
- **Instrument:** `updowncounter` | **Unit:** `{page}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `status` | `string` | recommended | Trang thai InnoDB buffer pool data pages tu mysql receiver. |


#### `mysql.buffer_pool.pages`
- **Instrument:** `updowncounter` | **Unit:** `{page}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `kind` | `string` | recommended | Phan loai thread, handler, lock, sort hoac buffer pool page tu mysql receiver. |


#### `mysql.handlers`
- **Instrument:** `counter` | **Unit:** `{handler}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `kind` | `string` | recommended | Phan loai thread, handler, lock, sort hoac buffer pool page tu mysql receiver. |


#### `mysql.locks`
- **Instrument:** `counter` | **Unit:** `{lock}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `kind` | `string` | recommended | Phan loai thread, handler, lock, sort hoac buffer pool page tu mysql receiver. |


#### `mysql.operations`
- **Instrument:** `counter` | **Unit:** `{operation}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `operation` | `string` | recommended | Loai thao tac SQL tu mysql receiver. |


#### `mysql.sorts`
- **Instrument:** `counter` | **Unit:** `{sort}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `kind` | `string` | recommended | Phan loai thread, handler, lock, sort hoac buffer pool page tu mysql receiver. |


#### `mysql.threads`
- **Instrument:** `updowncounter` | **Unit:** `{thread}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `kind` | `string` | recommended | Phan loai thread, handler, lock, sort hoac buffer pool page tu mysql receiver. |


#### `otelcol_exporter_enqueue_failed_spans`
- **Instrument:** `counter` | **Unit:** `{span}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `exporter` | `string` | recommended | Ten exporter trong metric noi bo cua OTel Collector. |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_exporter_queue_capacity`
- **Instrument:** `gauge` | **Unit:** `{item}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `data_type` | `string` | recommended | Loai tin hieu (traces, metrics, logs) trong hang doi exporter cua OTel Collector. |
| `exporter` | `string` | recommended | Ten exporter trong metric noi bo cua OTel Collector. |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_exporter_queue_size`
- **Instrument:** `gauge` | **Unit:** `{item}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `data_type` | `string` | recommended | Loai tin hieu (traces, metrics, logs) trong hang doi exporter cua OTel Collector. |
| `exporter` | `string` | recommended | Ten exporter trong metric noi bo cua OTel Collector. |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_exporter_send_failed_log_records`
- **Instrument:** `counter` | **Unit:** `{log_record}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `exporter` | `string` | recommended | Ten exporter trong metric noi bo cua OTel Collector. |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_exporter_send_failed_metric_points`
- **Instrument:** `counter` | **Unit:** `{metric_point}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `exporter` | `string` | recommended | Ten exporter trong metric noi bo cua OTel Collector. |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_exporter_send_failed_spans`
- **Instrument:** `counter` | **Unit:** `{span}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `exporter` | `string` | recommended | Ten exporter trong metric noi bo cua OTel Collector. |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_process_runtime_heap_alloc_bytes`
- **Instrument:** `gauge` | **Unit:** `By`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_process_runtime_total_sys_memory_bytes`
- **Instrument:** `gauge` | **Unit:** `By`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |


#### `otelcol_receiver_accepted_log_records`
- **Instrument:** `counter` | **Unit:** `{log_record}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |
| `receiver` | `string` | recommended | Ten receiver trong metric noi bo cua OTel Collector. |


#### `otelcol_receiver_accepted_metric_points`
- **Instrument:** `counter` | **Unit:** `{metric_point}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |
| `receiver` | `string` | recommended | Ten receiver trong metric noi bo cua OTel Collector. |


#### `otelcol_receiver_accepted_spans`
- **Instrument:** `counter` | **Unit:** `{span}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |
| `receiver` | `string` | recommended | Ten receiver trong metric noi bo cua OTel Collector. |


#### `otelcol_receiver_refused_log_records`
- **Instrument:** `counter` | **Unit:** `{log_record}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |
| `receiver` | `string` | recommended | Ten receiver trong metric noi bo cua OTel Collector. |


#### `otelcol_receiver_refused_metric_points`
- **Instrument:** `counter` | **Unit:** `{metric_point}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |
| `receiver` | `string` | recommended | Ten receiver trong metric noi bo cua OTel Collector. |


#### `otelcol_receiver_refused_spans`
- **Instrument:** `counter` | **Unit:** `{span}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `instance` | `string` | recommended | Dia chi target scrape cua OTel Collector. |
| `job` | `string` | recommended | Ten Prometheus scrape job cho metric noi bo cua OTel Collector. |
| `receiver` | `string` | recommended | Ten receiver trong metric noi bo cua OTel Collector. |


#### `system.cpu.time`
- **Instrument:** `counter` | **Unit:** `s`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `state` | `string` | recommended | Trang thai CPU, Memory hoac Filesystem tu hostmetrics receiver. |


#### `system.cpu.utilization`
- **Instrument:** `gauge` | **Unit:** `1`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `cpu.mode` | enum (`user`, `system`, `nice`, `idle`, ...) | recommended | The mode of the CPU |


#### `system.disk.operations`
- **Instrument:** `counter` | **Unit:** `{operation}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `direction` | `string` | recommended | Chieu I/O cua disk hoac network tu hostmetrics receiver. |


#### `system.filesystem.usage`
- **Instrument:** `updowncounter` | **Unit:** `By`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `mountpoint` | `string` | recommended | Diem gan ket filesystem tu hostmetrics receiver. |
| `state` | `string` | recommended | Trang thai CPU, Memory hoac Filesystem tu hostmetrics receiver. |


#### `system.memory.usage`
- **Instrument:** `updowncounter` | **Unit:** `By`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `state` | `string` | recommended | Trang thai CPU, Memory hoac Filesystem tu hostmetrics receiver. |


#### `system.memory.utilization`
- **Instrument:** `gauge` | **Unit:** `1`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `system.memory.state` | enum (`used`, `available`, `free`, `shared`, ...) | recommended | The memory state |


#### `system.network.dropped`
- **Instrument:** `counter` | **Unit:** `{packet}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `direction` | `string` | recommended | Chieu I/O cua disk hoac network tu hostmetrics receiver. |


#### `system.network.errors`
- **Instrument:** `counter` | **Unit:** `{error}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `direction` | `string` | recommended | Chieu I/O cua disk hoac network tu hostmetrics receiver. |


#### `system.network.io`
- **Instrument:** `counter` | **Unit:** `By`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `direction` | `string` | recommended | Chieu I/O cua disk hoac network tu hostmetrics receiver. |


#### `system.paging.faults`
- **Instrument:** `counter` | **Unit:** `{fault}`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `type` | `string` | recommended | Loai paging fault tu hostmetrics receiver. |


---

## 3. Các nhóm tín hiệu bổ sung (Traces / Logs)

### `log.cluster.application` (`event`)
Quy chuẩn dữ liệu log ứng dụng thu thập từ các Kubernetes cluster.

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `exception.message` | `string` | recommended | The exception message. |
| `exception.stacktrace` | `string` | recommended | A stacktrace as a string in the natural representation for the language runtime. The representation is to be determined and documented by each language SIG. |
| `exception.type` | `string` | recommended | The type of the exception (its fully-qualified class name, if applicable). The dynamic type of the exception should be preferred over the static type in languages that support it. |
| `k8s.container.name` | `string` | recommended | The name of the Container from Pod specification, must be unique within a Pod. Container runtime usually uses different globally unique name (`container.name`). |


### `span.cluster.http.client` (`span`)
Quy chuẩn dữ liệu Trace/Span cho các HTTP request nội bộ giữa các service trên cluster.

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `http.request.method` | enum (`CONNECT`, `DELETE`, `GET`, `HEAD`, ...) | **required** | HTTP request method. |
| `http.response.status_code` | `int` | recommended | [HTTP response status code](https://tools.ietf.org/html/rfc7231#section-6). |
| `server.address` | `string` | **required** | Server domain name if available without reverse DNS lookup; otherwise, IP address or UNIX domain socket name. |
