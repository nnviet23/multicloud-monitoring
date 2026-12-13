WEAVER_IMAGE  := otel/weaver:latest
OTELCOL_IMAGE := otel/opentelemetry-collector-contrib:0.114.0
PWD_DIR       := $(shell pwd)
DEPLOY_OTEL   := $(abspath $(PWD_DIR)/../deploy/platform/otel-collector)

.PHONY: check-model generate-spoke generate-hub generate-docs generate-all validate-collectors

check-model:
	docker run --rm \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/policies:/policies:ro" \
		$(WEAVER_IMAGE) registry check -r /model -p /policies

generate-spoke:
	docker run --rm \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(DEPLOY_OTEL)/edge:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates collector /output

generate-hub:
	docker run --rm \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(DEPLOY_OTEL)/gateway:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates hub-collector /output

generate-docs:
	mkdir -p docs
	docker run --rm \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(PWD_DIR)/docs:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates markdown /output

generate-all: check-model generate-spoke generate-hub generate-docs

validate-collectors: generate-spoke generate-hub
	mkdir -p /tmp/otel-validate
	python3 -c 'import yaml; d=yaml.safe_load(open("$(DEPLOY_OTEL)/edge/02-configmap.yaml")); open("/tmp/otel-validate/spoke.yaml","w").write(d["data"]["config.yaml"])'
	python3 -c 'import yaml; d=yaml.safe_load(open("$(DEPLOY_OTEL)/gateway/03-configmap.yaml")); open("/tmp/otel-validate/hub.yaml","w").write(d["data"]["config.yaml"])'
	docker run --rm -e CLUSTER_NAME=aws-k3d -e CLOUD_PROVIDER=aws -e CLOUD_REGION=us-east-1 -e K8S_NODE_NAME=node-1 \
		-v "/tmp/otel-validate:/cfg:ro" $(OTELCOL_IMAGE) validate --config=/cfg/spoke.yaml
	docker run --rm \
		-v "/tmp/otel-validate:/cfg:ro" $(OTELCOL_IMAGE) validate --config=/cfg/hub.yaml