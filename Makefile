# ==============================================================================
# Multi-Cloud Monitoring Platform - Master Automation Makefile
# ==============================================================================
# Prerequisites: Linux / WSL2 / macOS / Git Bash with docker, k3d, kubectl
# ==============================================================================

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
export MSYS_NO_PATHCONV := 1

# Automatically load and export variables from .env if present
ifneq (,$(wildcard ./.env))
  include .env
  export
endif

HUB_CTX    := k3d-hub-k3d
AWS_CTX    := k3d-aws-k3d
AZURE_CTX  := k3d-azure-k3d
OUT        := .out
PYTHON     ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; elif command -v python3 >/dev/null 2>&1; then echo python3; else echo python; fi)

HELM_IMAGE        := alpine/helm:3.17.3
KUBECONFORM_IMAGE := ghcr.io/yannh/kubeconform:v0.8.0
KYVERNO_CLI_IMAGE := ghcr.io/kyverno/kyverno-cli:v1.20.0
PROMTOOL_IMAGE    := prom/prometheus:v3.16.0
AMTOOL_IMAGE      := prom/alertmanager:v0.27.0
WEAVER_IMAGE      := otel/weaver:v0.28.0
TRIVY_IMAGE       := aquasec/trivy:0.69.3
ZIZMOR_IMAGE      := ghcr.io/zizmorcore/zizmor:1.22.0

HELM_RUN := $(if $(shell command -v helm 2>/dev/null),helm,docker run --rm -v "$(CURDIR):/work" -w /work $(HELM_IMAGE))
KYVERNO_RUN := $(if $(shell command -v kyverno 2>/dev/null),kyverno,docker run --rm -v "$(CURDIR)/deploy/policies/kyverno:/policies:ro" -v "$(CURDIR)/.out:/work/.out:ro" -w /work $(KYVERNO_CLI_IMAGE))

KUBECONFORM := docker run --rm --mount type=bind,src="$(CURDIR)",dst=/work -w /work \
	$(KUBECONFORM_IMAGE) -strict -summary -skip CustomResourceDefinition -kubernetes-version 1.37.2 \
	-schema-location default \
	-schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json'

.PHONY: help
help: ## Display this help message
	@echo "======================================================================"
	@echo " Multi-Cloud Monitoring Platform (TeaStore Hub-Spoke Observability)"
	@echo "======================================================================"
	@awk 'BEGIN {FS = ":.*?## "} /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo "======================================================================"

##@ Setup & Infra

.PHONY: env-setup
env-setup: ## Ensure .env file exists from template
	@if [ ! -f .env ]; then \
		echo "Creating .env from .env.example..."; \
		cp .env.example .env; \
	fi
	@echo ".env configuration is ready."

.PHONY: pull-images
pull-images: ## Pre-pull all version-pinned container images on host
	$(PYTHON) -m infra.cli pull-images

.PHONY: preload-images
preload-images: ## Import pre-pulled images into all 3 k3d clusters
	$(PYTHON) -m infra.cli preload-images

.PHONY: cache-charts
cache-charts: ## Pull all 13 version-pinned Helm charts (.tgz) into .cache/charts/
	@echo "--> Pulling 13 pinned Helm charts into .cache/charts/..."
	@mkdir -p .cache/charts
	$(HELM_RUN) pull sealed-secrets --repo https://bitnami.github.io/sealed-secrets --version 2.14.1 -d .cache/charts
	$(HELM_RUN) pull cert-manager --repo https://charts.jetstack.io --version v1.21.3 -d .cache/charts
	$(HELM_RUN) pull kyverno --repo https://kyverno.github.io/kyverno/ --version 3.10.0 -d .cache/charts
	$(HELM_RUN) pull kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 94.4.1 -d .cache/charts
	$(HELM_RUN) pull thanos --repo https://charts.bitnami.com/bitnami --version 17.3.1 -d .cache/charts
	$(HELM_RUN) pull loki --repo https://grafana.github.io/helm-charts --version 7.7.0 -d .cache/charts
	$(HELM_RUN) pull tempo --repo https://grafana.github.io/helm-charts --version 1.24.4 -d .cache/charts
	$(HELM_RUN) pull grafana --repo https://grafana.github.io/helm-charts --version 10.5.15 -d .cache/charts
	$(HELM_RUN) pull pyrra --repo https://pyrra-dev.github.io/helm-charts --version 1.16.1 -d .cache/charts
	$(HELM_RUN) pull alertmanager --repo https://prometheus-community.github.io/helm-charts --version 2.5.3 -d .cache/charts
	$(HELM_RUN) pull robusta --repo https://robusta-charts.storage.googleapis.com --version 0.53.0 -d .cache/charts
	$(HELM_RUN) pull argo-workflows --repo https://argoproj.github.io/argo-helm --version 2.0.18 -d .cache/charts
	$(HELM_RUN) pull argo-cd --repo https://argoproj.github.io/argo-helm --version 10.19.0 -d .cache/charts

.PHONY: setup
setup: env-setup pull-images cache-charts ## Pre-pull images, cache all 13 Helm charts, and cache OTel SemConv v1.45.0
	@echo "--> Caching OpenTelemetry Semantic Conventions v1.45.0 in .cache/semconv/..."
	@mkdir -p .cache/semconv
	@if [ ! -f .cache/semconv/v1.45.0.tar.gz ]; then \
		curl -fsSL https://github.com/open-telemetry/semantic-conventions/archive/refs/tags/v1.45.0.tar.gz -o .cache/semconv/v1.45.0.tar.gz; \
	fi
	@echo "Setup completed."

.PHONY: infra
infra: ## Provision 3 k3d clusters, WAN tc/netem, CoreDNS, and preload images
	@echo "--> Provisioning infrastructure via Python Platform CLI..."
	$(PYTHON) -m infra.cli up && $(PYTHON) -m infra.cli sync-hosts && $(PYTHON) -m infra.cli wan
	@echo "Importing container images into freshly provisioned clusters..."
	@$(MAKE) preload-images

##@ Deploy & GitOps

.PHONY: seal-secrets
seal-secrets: env-setup ## Seal runtime secrets using SealedSecrets
	@echo "--> Sealing secrets via Python Platform CLI..."
	$(PYTHON) -m infra.cli seal-secrets

.PHONY: deploy-gitops
deploy-gitops: env-setup ## Bootstrap Argo CD, apply root App-of-Apps, and sync Spoke mTLS certs
	@echo "--> Bootstrapping Argo CD on $(HUB_CTX)..."
	bash infra/scripts/bootstrap-argocd.sh
	@echo "--> Applying root GitOps application..."
	kubectl --context $(HUB_CTX) apply -f deploy/bootstrap/root-app.yaml
	@$(MAKE) sync-certs

.PHONY: sync-certs
sync-certs: ## Sync cert-manager Spoke mTLS client Secrets from hub-k3d to aws-k3d and azure-k3d
	@echo "--> Syncing Spoke mTLS client Secrets from $(HUB_CTX)..."
	$(PYTHON) -m infra.cli sync-certs

##@ Verify & Operate

.PHONY: status
status: ## Verify cluster nodes, tc/netem WAN parameters, and Argo CD app sync status
	@echo "=== Cluster Nodes ==="
	@kubectl --context $(HUB_CTX) get nodes
	@kubectl --context $(AWS_CTX) get nodes
	@kubectl --context $(AZURE_CTX) get nodes
	@echo "=== WAN tc/netem Parameters ==="
	@docker exec k3d-aws-k3d-server-0 tc qdisc show || true
	@echo "=== Argo CD Applications ==="
	@kubectl --context $(HUB_CTX) -n argocd get applications || true
	$(PYTHON) -m infra.cli status

.PHONY: ui
ui: ## Port-forward Grafana, Argo CD, Prometheus/Thanos, and TeaStore WebUI
	@echo "Opening port-forwards for platform UIs..."
	@echo "  - Grafana:          http://localhost:3000"
	@echo "  - Argo CD:          https://localhost:8443"
	@echo "  - Prometheus/Thanos: http://localhost:9090"
	@echo "  - TeaStore WebUI:   http://localhost:8080/tools.descartes.teastore.webui/"
	@trap 'kill 0' EXIT; \
	kubectl --context $(HUB_CTX) -n monitoring port-forward svc/grafana 3000:3000 >/dev/null 2>&1 & \
	kubectl --context $(HUB_CTX) -n argocd port-forward svc/argocd-server 8443:443 >/dev/null 2>&1 & \
	kubectl --context $(HUB_CTX) -n monitoring port-forward svc/thanos-query 9090:9090 >/dev/null 2>&1 & \
	kubectl --context $(AWS_CTX) -n teastore port-forward svc/teastore-webui 8080:8080 >/dev/null 2>&1 & \
	wait

.PHONY: test-scripts
test-scripts: ## Run pytest suite under tests/scripts/
	@echo "--> Running pytest suite..."
	PYTHONPATH=. $(PYTHON) -m pytest tests/scripts/ -q

.PHONY: test-chaos
test-chaos: ## Run chaos evaluation unit tests
	@echo "--> Running chaos evaluation unit tests..."
	$(PYTHON) -m unittest tests/chaos/test_live_evaluation.py -v

.PHONY: lint-yaml
lint-yaml: ## Run yamllint on .github and deploy
	@echo "--> Running yamllint..."
	yamllint -c .yamllint.yaml -f parsable .github deploy

.PHONY: validate-secrets
validate-secrets: ## Validate SealedSecret manifests and block plaintext K8s Secrets
	@echo "--> Validating SealedSecrets and anti-plaintext-secret hygiene..."
	$(PYTHON) infra/scripts/ci_helpers.py check-secrets

.PHONY: validate-kustomize
validate-kustomize: ## Render Kustomize targets, check kubeconform strict, and apply Kyverno CEL policies
	@echo "--> Rendering Kustomize targets..."
	@mkdir -p $(OUT)/kustomize
	@for pair in \
		"bootstrap:deploy/bootstrap" \
		"bootstrap-apps:deploy/bootstrap/apps" \
		"cluster-hub:deploy/clusters/hub" \
		"cluster-aws:deploy/clusters/aws" \
		"cluster-azure:deploy/clusters/azure" \
		"minio:deploy/platform/storage/minio" \
		"storage-namespace:deploy/platform/storage/namespace" \
		"security-pki:deploy/platform/security/pki" \
		"otel-edge:deploy/platform/telemetry/otel-collector/edge" \
		"otel-gateway:deploy/platform/telemetry/otel-collector/gateway" \
		"grafana-datasources:deploy/platform/observability/grafana/datasources" \
		"grafana-dashboards:deploy/platform/observability/grafana/dashboards" \
		"prometheus-rules:deploy/platform/observability/prometheus/rules" \
		"pyrra-slos:deploy/platform/slo/pyrra/slos" \
		"policies-hub:deploy/policies/hub" \
		"policies-spokes:deploy/policies/spokes" \
		"teastore-namespace:deploy/workloads/teastore/namespace" \
		"teastore-aws:deploy/workloads/teastore/aws-spoke" \
		"teastore-azure:deploy/workloads/teastore/azure-spoke"; do \
		name="$${pair%%:*}"; path="$${pair#*:}"; \
		echo "  -> kustomize $$path"; \
		kubectl kustomize "$$path" > "$(OUT)/kustomize/$$name.yaml"; \
	done
	@echo "--> Running kubeconform on Kustomize manifests..."
	$(KUBECONFORM) $(OUT)/kustomize
	@echo "--> Running offline Kyverno policy validation on Kustomize manifests..."
	@for target in \
		cluster-aws \
		cluster-azure \
		minio \
		otel-gateway \
		teastore-aws \
		teastore-azure; do \
		echo "  -> kyverno apply $(OUT)/kustomize/$$target.yaml"; \
		if command -v kyverno >/dev/null 2>&1; then \
			kyverno apply \
				deploy/policies/kyverno/01-disallow-latest-tag.yaml \
				deploy/policies/kyverno/02-require-resource-limits.yaml \
				deploy/policies/kyverno/03-disallow-root-user.yaml \
				deploy/policies/kyverno/04-disallow-privilege-escalation.yaml \
				deploy/policies/kyverno/05-require-health-probes.yaml \
				-e deploy/policies/kyverno/06-policy-exception-mysql.yaml \
				-e deploy/policies/kyverno/07-policy-exception-teastore-tomcat.yaml \
				--resource "$(OUT)/kustomize/$$target.yaml" --table --warn-exit-code 1; \
		else \
			$(KYVERNO_RUN) apply \
				/policies/01-disallow-latest-tag.yaml \
				/policies/02-require-resource-limits.yaml \
				/policies/03-disallow-root-user.yaml \
				/policies/04-disallow-privilege-escalation.yaml \
				/policies/05-require-health-probes.yaml \
				-e /policies/06-policy-exception-mysql.yaml \
				-e /policies/07-policy-exception-teastore-tomcat.yaml \
				--resource "$(OUT)/kustomize/$$target.yaml" --table --warn-exit-code 1; \
		fi; \
	done

.PHONY: validate-helm
validate-helm: ## Lint, template, kubeconform, and Kyverno-apply all 13 cached Helm .tgz charts
	@echo "--> Validating 13 Helm charts (.tgz)..."
	@mkdir -p $(OUT)/helm
	@for entry in \
		"sealed-secrets|sealed-secrets-2.14.1.tgz|kube-system|deploy/platform/security/sealed-secrets/values.yaml" \
		"cert-manager|cert-manager-v1.21.3.tgz|cert-manager|deploy/platform/security/cert-manager/values.yaml" \
		"kyverno|kyverno-3.10.0.tgz|kyverno|deploy/platform/security/kyverno/values.yaml" \
		"kube-prometheus-stack|kube-prometheus-stack-94.4.1.tgz|monitoring|deploy/platform/observability/prometheus/values.yaml" \
		"thanos|thanos-17.3.1.tgz|monitoring|deploy/platform/observability/thanos/values.yaml" \
		"loki|loki-7.7.0.tgz|monitoring|deploy/platform/observability/loki/values.yaml" \
		"tempo|tempo-1.24.4.tgz|monitoring|deploy/platform/observability/tempo/values.yaml" \
		"grafana|grafana-10.5.15.tgz|monitoring|deploy/platform/observability/grafana/values.yaml" \
		"pyrra|pyrra-1.16.1.tgz|monitoring|deploy/platform/slo/pyrra/values.yaml" \
		"alertmanager|alertmanager-2.5.3.tgz|monitoring|deploy/platform/alerting/alertmanager/values.yaml" \
		"robusta|robusta-0.53.0.tgz|monitoring|deploy/platform/alerting/robusta/values.yaml" \
		"argo-workflows|argo-workflows-2.0.18.tgz|argo|deploy/platform/gitops/argo-workflows/values.yaml" \
		"argo-cd|argo-cd-10.19.0.tgz|argocd|deploy/platform/gitops/argo-cd/values.yaml"; do \
		IFS="|" read -r name tgz ns vals <<< "$$entry"; \
		test -f ".cache/charts/$$tgz" || { echo "Missing .cache/charts/$$tgz; run 'make cache-charts' first"; exit 1; }; \
		echo "  -> helm lint & template $$name ($$tgz)"; \
		$(HELM_RUN) lint ".cache/charts/$$tgz" -f "$$vals"; \
		$(HELM_RUN) template "$$name" ".cache/charts/$$tgz" -n "$$ns" -f "$$vals" > "$(OUT)/helm/$$name.yaml"; \
	done
	@echo "--> Running kubeconform on rendered Helm manifests..."
	$(KUBECONFORM) $(OUT)/helm
	@echo "--> Running offline Kyverno policy validation on rendered Helm manifests..."
	@for f in $(OUT)/helm/*.yaml; do \
		echo "  -> kyverno apply $$f"; \
		if command -v kyverno >/dev/null 2>&1; then \
			kyverno apply \
				deploy/policies/kyverno/01-disallow-latest-tag.yaml \
				deploy/policies/kyverno/02-require-resource-limits.yaml \
				deploy/policies/kyverno/03-disallow-root-user.yaml \
				deploy/policies/kyverno/04-disallow-privilege-escalation.yaml \
				deploy/policies/kyverno/05-require-health-probes.yaml \
				-e deploy/policies/kyverno/06-policy-exception-mysql.yaml \
				-e deploy/policies/kyverno/07-policy-exception-teastore-tomcat.yaml \
				--resource "$$f" --table --warn-exit-code 1; \
		else \
			$(KYVERNO_RUN) apply \
				/policies/01-disallow-latest-tag.yaml \
				/policies/02-require-resource-limits.yaml \
				/policies/03-disallow-root-user.yaml \
				/policies/04-disallow-privilege-escalation.yaml \
				/policies/05-require-health-probes.yaml \
				-e /policies/06-policy-exception-mysql.yaml \
				-e /policies/07-policy-exception-teastore-tomcat.yaml \
				--resource "$$f" --table --warn-exit-code 1; \
		fi; \
	done

.PHONY: validate-rules
validate-rules: ## Validate Prometheus rules (promtool), Alertmanager (amtool), OTel rules & Weaver schema
	@echo "--> Validating Prometheus rules with promtool..."
	$(PYTHON) infra/scripts/ci_helpers.py extract-prom-rules
	docker run --rm -v "$(CURDIR)/$(OUT)/prom-rules:/rules:ro" --entrypoint sh $(PROMTOOL_IMAGE) -c 'promtool check rules /rules/*.yaml'
	@echo "--> Validating Alertmanager config with amtool (utf8-strict-mode)..."
	$(PYTHON) infra/scripts/ci_helpers.py extract-alertmanager
	docker run --rm -v "$(CURDIR)/$(OUT)/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro" --entrypoint amtool $(AMTOOL_IMAGE) check-config --enable-feature="utf8-strict-mode" /etc/alertmanager/alertmanager.yml
	@echo "--> Validating OpenTelemetry Collector rules..."
	$(PYTHON) tests/scripts/validate_otel_rules.py --check
	@echo "--> Validating OpenTelemetry Weaver schema..."
	docker run --rm -v "$(CURDIR)/schemas:/schemas:ro" $(WEAVER_IMAGE) registry check -r /schemas/registry -p /schemas/policies

.PHONY: validate-security
validate-security: ## Run Trivy vuln/secret/misconfig scan and Zizmor GitHub Actions lint
	@echo "--> Running Trivy filesystem scan..."
	docker run --rm -v "$(CURDIR):/work" -w /work $(TRIVY_IMAGE) fs . \
		--ignorefile .trivyignore.yaml \
		--skip-dirs reference,.cache,.out,.venv,.pytest_cache,docs,.git \
		--skip-files .env \
		--scanners vuln,secret,misconfig \
		--severity HIGH,CRITICAL --ignore-unfixed --exit-code 1
	@echo "--> Running Zizmor on workflows..."
	docker run --rm -v "$(CURDIR):/work" -w /work $(ZIZMOR_IMAGE) \
		.github/workflows/ci.yml .github/workflows/scorecard.yml .github/workflows/auto-remediate.yml

.PHONY: validate
validate: test-scripts test-chaos lint-yaml validate-secrets validate-kustomize validate-helm validate-rules validate-security ## Run full offline validation & security gates (CI parity)
	@echo "All validations PASSED!"

##@ Cleanup

.PHONY: clean
clean: ## Remove local Python caches and temporary build artifacts
	@echo "--> Cleaning local caches and temporary files..."
	@find . -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name ".ruff_cache" \) -exec rm -rf {} + 2>/dev/null || true
	@rm -rf .coverage htmlcov dist build *.egg-info $(OUT)

.PHONY: clean-images
clean-images: ## Remove all project container images and prune dangling images
	@echo "--> Cleaning up project container images..."
	@bash infra/scripts/clean_images.sh || true

.PHONY: teardown
teardown: ## Destroy k3d clusters, mc-monitoring-net, dangling volumes, and ephemeral keys
	@echo "--> Tearing down all clusters, network, volumes, and ephemeral keys..."
	$(PYTHON) -m infra.cli down
	@docker network rm mc-monitoring-net >/dev/null 2>&1 || true
	@docker volume prune -f >/dev/null 2>&1 || true
	@rm -rf .cache/certs/ infra/certs/ 2>/dev/null || true

.PHONY: purge-all
purge-all: teardown clean-images ## Full deep clean: teardown clusters + remove all project container images from host
	@echo "Full purge completed (clusters, network, certs, and Docker images cleaned)."

.PHONY: reset-wan
reset-wan: ## Reapply WAN emulation parameters
	@echo "--> Resetting WAN netem configuration..."
	$(PYTHON) -m infra.cli wan

.PHONY: fmt
fmt: ## Format Python code with ruff if installed
	@if $(PYTHON) -m ruff --version >/dev/null 2>&1; then \
		$(PYTHON) -m ruff format infra/ tests/; \
	else \
		echo "ruff not installed; skipping Python formatting."; \
	fi
