WEAVER_IMAGE  := otel/weaver:v0.28.0
OTELCOL_IMAGE := otel/opentelemetry-collector-contrib:0.166.0
PWD_DIR       := $(CURDIR)
WEAVER_CACHE  := $(PWD_DIR)/.weaver-cache
DEPLOY_OTEL   := $(abspath $(PWD_DIR)/../deploy/platform/telemetry/otel-collector)
DOCKER_USER   := --user $(shell id -u):$(shell id -g) -e HOME=/home/weaver

.PHONY: check-model generate-spoke generate-hub generate-docs generate-all

check-model:
	mkdir -p "$(WEAVER_CACHE)"
	docker run --rm $(DOCKER_USER) \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/policies:/policies:ro" \
		$(WEAVER_IMAGE) registry check --v2 -r /model -p /policies

generate-spoke:
	mkdir -p "$(WEAVER_CACHE)"
	docker run --rm $(DOCKER_USER) \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(DEPLOY_OTEL)/edge:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates collector /output
	python3 -c 'p="$(DEPLOY_OTEL)/edge/02-configmap.yaml"; s=open(p,"rb").read().replace(b"\r\n",b"\n").rstrip(b"\n")+b"\n"; open(p,"wb").write(s)'

generate-hub:
	mkdir -p "$(WEAVER_CACHE)"
	docker run --rm $(DOCKER_USER) \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(DEPLOY_OTEL)/gateway:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates hub-collector /output
	python3 -c 'p="$(DEPLOY_OTEL)/gateway/03-configmap.yaml"; s=open(p,"rb").read().replace(b"\r\n",b"\n").rstrip(b"\n")+b"\n"; open(p,"wb").write(s)'

generate-docs:
	mkdir -p "$(WEAVER_CACHE)" docs
	docker run --rm $(DOCKER_USER) \
		-v "$(WEAVER_CACHE):/home/weaver/.weaver" \
		-v "$(PWD_DIR)/model:/model:ro" \
		-v "$(PWD_DIR)/templates:/templates:ro" \
		-v "$(PWD_DIR)/docs:/output" \
		$(WEAVER_IMAGE) registry generate -r /model --templates /templates markdown /output
	python3 -c 'p="$(PWD_DIR)/docs/telemetry-contract.md"; s=open(p,"rb").read().replace(b"\r\n",b"\n").rstrip(b"\n")+b"\n"; open(p,"wb").write(s)'

generate-all: generate-spoke generate-hub generate-docs