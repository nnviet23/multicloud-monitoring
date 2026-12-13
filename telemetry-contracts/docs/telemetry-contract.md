# Đặc tả Telemetry Contract (Multi-Cloud Observability)

*Tài liệu này được sinh tự động từ OpenTelemetry Weaver Registry.*

---

## 1. Tầng Resource Attributes (`entity.multicloud.service_resource`)

Hop dong du lieu Resource chuan cho toan bo Traces, Logs, Metrics giua Spoke va Hub### 1.1. Required

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Ví dụ | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| `cloud.provider` | enum (`alibaba_cloud`, `aws`, `azure`, `gcp`, ...) | **required** | - | Name of the cloud provider. |
| `cloud.region` | `string` | **required** | `us-central1` | The geographical region within a cloud provider. When associated with a resource, this attribute specifies the region where the resource operates. When calling services or APIs deployed on a cloud, this attribute identifies the region where the called destination is deployed. |
| `k8s.cluster.name` | `string` | **required** | `opentelemetry-cluster` | The name of the cluster. |
| `k8s.namespace.name` | `string` | **required** | `default` | The name of the namespace that the pod is running in. |
| `k8s.pod.name` | `string` | **required** | `opentelemetry-pod-autoconf` | The name of the Pod. |
| `service.name` | `string` | **required** | `shoppingcart` | Logical name of the service. |


### 1.2. Recommended / Conditional

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Ví dụ | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| `cloud.account.id` | `string` | recommended | `111111111111` | The cloud account ID the resource is assigned to. |
| `cloud.platform` | enum (`alibaba_cloud_ecs`, `alibaba_cloud_fc`, `alibaba_cloud_openshift`, `aws_ec2`, ...) | recommended | - | The cloud platform in use. |
| `cloud.resource_id` | `string` | recommended | `arn:aws:lambda:REGION:ACCOUNT_ID:function:my-function` | Cloud provider-specific native identifier of the monitored cloud resource (e.g. an [ARN](https://docs.aws.amazon.com/general/latest/gr/aws-arns-and-namespaces.html) on AWS, a [fully qualified resource ID](https://learn.microsoft.com/rest/api/resources/resources/get-by-id) on Azure, a [full resource name](https://google.aip.dev/122#full-resource-names) on GCP) |
| `deployment.environment.name` | `string` | recommended | `staging` | Name of the [deployment environment](https://wikipedia.org/wiki/Deployment_environment) (aka deployment tier). |
| `multicloud.cloud.identity.arn` | `string` | recommended | `arn:aws:iam::851725492014:role/teastore-webui-irsa-role` | Dinh danh quyen truy cap IAM Role (AWS) hoac Managed Identity (Azure). |
| `multicloud.entra.tenant_id` | `string` | recommended | `72f988bf-86f1-41af-91ab-2d7cd011db47` | Tenant ID dinh danh cho cum Azure Spoke. |
| `multicloud.hub.received_time` | `int` | recommended | `1735689600000` | Moc thoi gian (Unix milliseconds) khi Hub tiep nhan goi tin (chi dung cho Logs/Traces). |
| `multicloud.network.security_group.id` | `string` | recommended | `sg-01a2b3c4d5e6f7a8b` | ID cua Security Group (AWS) hoac NSG (Azure). |
| `multicloud.network.subnet.id` | `string` | recommended | `subnet-09a8b7c6d5e4f3a21` | ID cua Subnet trong mang Cloud. |
| `multicloud.network.vnet.id` | `string` | recommended | `vnet-teastore-southasia` | ID cua Azure Virtual Network noi cum Spoke dang hoat dong. |
| `multicloud.network.vpc.id` | `string` | recommended | `vpc-0f8a3c2b1e7d9a4f6` | ID cua AWS VPC noi cum Spoke dang hoat dong. |


---

## 2. Tầng Metrics

### 2.1. Danh mục Metrics được phép thu thập

| Tên Metric | Loại Instrument | Đơn vị | Mô tả |
| :--- | :--- | :--- | :--- |
| `http.server.request.duration` | `histogram` | `s` | Thời gian xử lý HTTP request trên server. |
| `system.cpu.utilization` | `gauge` | `1` | Tỷ lệ phần trăm CPU đang sử dụng trên node/cluster. |
| `system.memory.utilization` | `gauge` | `1` | Tỷ lệ phần trăm RAM đang sử dụng trên node/cluster. |

### 2.2. Chi tiết DataPoint Attributes theo từng Metric

#### `http.server.request.duration`
- **Instrument:** `histogram` | **Unit:** `s`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `http.request.method` | enum (`CONNECT`, `DELETE`, `GET`, `HEAD`, ...) | **required** | HTTP request method. |
| `http.response.status_code` | `int` | **required** | [HTTP response status code](https://tools.ietf.org/html/rfc7231#section-6). |


#### `system.cpu.utilization`
- **Instrument:** `gauge` | **Unit:** `1`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `cpu.mode` | enum (`user`, `system`, `nice`, `idle`, ...) | recommended | The mode of the CPU |


#### `system.memory.utilization`
- **Instrument:** `gauge` | **Unit:** `1`

| Tên Attribute | Kiểu dữ liệu | Mức độ bắt buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `system.memory.state` | enum (`used`, `free`, `shared`, `buffers`, ...) | recommended | The memory state |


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
| `server.address` | `string` | **required** | Server domain name if available without reverse DNS lookup; otherwise, IP address or Unix domain socket name. |

