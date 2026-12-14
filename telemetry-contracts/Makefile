WEAVER_IMAGE  := otel/weaver:latest
OTELCOL_IMAGE := otel/opentelemetry-collector-contrib:0.166.0
PWD_DIR       := $(CURDIR)
WEAVER_CACHE  := $(PWD_DIR)/.weaver-cache
DEPLOY_OTEL   := $(abspath $(PWD_DIR)/../deploy/platform/telemetry/otel-collector)

.PHONY: check-model generate-spoke generate-hub generate-docs generate-all validate-collectors

check-model:
	mkdir -p "$(WEAVER_CACHE)"
	docker run --rm \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/policies:/policies:ro" \
		$(WEAVER_IMAGE) registry check -r /model -p /policies

generate-spoke:
	mkdir -p "$(WEAVER_CACHE)"
	docker run --rm \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(DEPLOY_OTEL)/edge:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates collector /output

generate-hub:
	mkdir -p "$(WEAVER_CACHE)"
	docker run --rm \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(DEPLOY_OTEL)/gateway:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates hub-collector /output

generate-docs:
	mkdir -p "$(WEAVER_CACHE)" docs
	docker run --rm \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(PWD_DIR)/docs:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates markdown /output

generate-all: check-model generate-spoke generate-hub generate-docs

validate-collectors:
	@set -eu; \
	trap 'rm -rf /tmp/otel-validate' EXIT; \
	mkdir -p /tmp/otel-validate/sa; \
	openssl req -x509 -newkey rsa:2048 -nodes \
		-keyout /tmp/otel-validate/sa/key.pem \
		-out /tmp/otel-validate/sa/ca.crt \
		-days 1 -subj '/CN=k8s-validate' 2>/dev/null; \
	echo 'dummy-token' > /tmp/otel-validate/sa/token; \
	python3 -c 'import yaml; d=yaml.safe_load(open("$(DEPLOY_OTEL)/edge/02-configmap.yaml")); open("/tmp/otel-validate/spoke.yaml","w").write(d["data"]["config.yaml"])'; \
	python3 -c 'import yaml; d=yaml.safe_load(open("$(DEPLOY_OTEL)/gateway/03-configmap.yaml")); open("/tmp/otel-validate/hub.yaml","w").write(d["data"]["config.yaml"])'; \
	docker run --rm -e CLUSTER_NAME=aws-k3d -e CLOUD_PROVIDER=aws -e CLOUD_REGION=us-east-1 -e K8S_NODE_NAME=node-1 \
		-e KUBERNETES_SERVICE_HOST=127.0.0.1 -e KUBERNETES_SERVICE_PORT=6443 \
		-v "/tmp/otel-validate:/cfg:ro" \
		-v "/tmp/otel-validate/sa:/var/run/secrets/kubernetes.io/serviceaccount:ro" \
		$(OTELCOL_IMAGE) validate --config=/cfg/spoke.yaml; \
	docker run --rm \
		-v "/tmp/otel-validate:/cfg:ro" $(OTELCOL_IMAGE) validate --config=/cfg/hub.yaml \
		--feature-gates=-exporter.prometheus.DisableResourceToTelemetryConversion