# ==============================================================================
# Multi-Cloud Monitoring Platform - Master Automation Makefile (ADR §2.3)
# ==============================================================================
# Public Lifecycle Surface (4 commands):
#   make up        - Pre-warm cache if missing, create 3 k3d clusters (--secrets-encryption),
#                    sync CoreDNS, setup pull-through registry mirrors, and deploy via infra/cli.py deploy
#   make validate  - Run full offline static/security/policy validation gates & export SARIF
#   make status    - Inspect 3 clusters, nodes, and mounted mTLS 1.3 Spoke cert expiry
#   make down      - Destroy all 3 k3d clusters and mc-monitoring-net
# ==============================================================================

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
export MSYS_NO_PATHCONV := 1

HUB_CTX    := k3d-hub-k3d
AWS_CTX    := k3d-aws-k3d
AZURE_CTX  := k3d-azure-k3d
OUT        := .out
REPORTS    := $(OUT)/reports
PYTHON     ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; elif command -v python3 >/dev/null 2>&1; then echo python3; else echo python; fi)

HELM_IMAGE        := alpine/helm:3.17.3
KUBECONFORM_IMAGE := ghcr.io/yannh/kubeconform:v0.8.0
KYVERNO_CLI_IMAGE := ghcr.io/kyverno/kyverno-cli:v1.20.0
PROMTOOL_IMAGE    := prom/prometheus:v3.16.0
AMTOOL_IMAGE      := prom/alertmanager:v0.35.1
WEAVER_IMAGE      := otel/weaver:v0.28.0
TRIVY_IMAGE       := aquasec/trivy:0.76.2
ZIZMOR_IMAGE      := ghcr.io/zizmorcore/zizmor:1.22.0
GITLEAKS_IMAGE    := zricethezav/gitleaks:v8.24.2

HELM_RUN    := $(if $(shell command -v helm 2>/dev/null),helm,docker run --rm -v "$(CURDIR):/work" -w /work $(HELM_IMAGE))
KYVERNO_RUN := $(if $(shell command -v kyverno 2>/dev/null),kyverno,docker run --rm -v "$(CURDIR)/deploy/policies/kyverno:/policies:ro" -v "$(CURDIR)/.out:/work/.out:ro" -w /work $(KYVERNO_CLI_IMAGE))

KUBECONFORM := docker run --rm --mount type=bind,src="$(CURDIR)",dst=/work -w /work \
	$(KUBECONFORM_IMAGE) -strict -summary -skip CustomResourceDefinition -kubernetes-version 1.37.2 \
	-schema-location default \
	-schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json'

.PHONY: help
help:
	@echo "======================================================================"
	@echo " Multi-Cloud Monitoring Platform (4 Lifecycle Commands - ADR §2.3)"
	@echo "======================================================================"
	@awk 'BEGIN {FS = ":.*?## "} /^[a-z]+:.*?## / {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo "======================================================================"

# ------------------------------------------------------------------------------
# Public Lifecycle Commands (4)
# ------------------------------------------------------------------------------

.PHONY: up
up: _cache-charts ## Provision registry mirrors, 3 k3d clusters (--secrets-encryption) & deploy platform
	$(PYTHON) -m infra.cli setup-mirrors
	$(PYTHON) -m infra.cli up
	$(PYTHON) -m infra.cli sync-hosts
	$(PYTHON) -m infra.cli deploy --hub-context $(HUB_CTX) --aws-context $(AWS_CTX) --azure-context $(AZURE_CTX)

.PHONY: validate
validate: _validate-lint _validate-kustomize _validate-helm _validate-rules _validate-unit _validate-security ## Run full offline static, policy, unit & security gates (SARIF v2.1.0)
	@echo "All offline validation gates PASSED!"

.PHONY: status
status: ## Inspect mirrors, 3 k3d clusters, pods/probes, and mounted mTLS Spoke cert expiry
	$(PYTHON) -m infra.cli status $(if $(filter 1 true yes,$(ONLY_ISSUES)),--only-issues,)

.PHONY: down
down: ## Destroy all 3 k3d clusters (preserving registry mirror caches)
	$(PYTHON) -m infra.cli down

.PHONY: .env.enc
.env.enc: ## Encrypt .env -> .env.enc via SOPS + age (atomic, uses .sops.yaml)
	@test -f .env || { echo "[ERROR] .env not found. Copy .env.example to .env first."; exit 1; }
	@sops --encrypt --filename-override .env.enc --input-type dotenv --output-type dotenv .env > .env.enc.tmp && mv .env.enc.tmp .env.enc
	@echo "[OK] Encrypted .env -> .env.enc via SOPS + age."

# ------------------------------------------------------------------------------
# Internal Helper Targets (prefixed with _ — not part of public surface)
# ------------------------------------------------------------------------------

.PHONY: _pull-tools
_pull-tools:
	@echo "--> Pulling validation Docker tool images (max 2 parallel)..."
	@printf '%s\n' \
		$(HELM_IMAGE) \
		$(KUBECONFORM_IMAGE) \
		$(KYVERNO_CLI_IMAGE) \
		$(PROMTOOL_IMAGE) \
		$(AMTOOL_IMAGE) \
		$(WEAVER_IMAGE) \
		$(TRIVY_IMAGE) \
		$(ZIZMOR_IMAGE) \
		$(GITLEAKS_IMAGE) \
	| xargs -P 2 -n 1 docker pull

.PHONY: _cache-charts
_cache-charts:
	@mkdir -p .cache/charts
	@$(PYTHON) -c "import subprocess, sys, yaml; from pathlib import Path; d=yaml.safe_load(open('infra/versions.yaml'))['helm_charts']; [print(f'Cached {v[\"tgz\"]}') if Path('.cache/charts', v['tgz']).is_file() else ((rc := subprocess.call(['helm','pull',v['chart'],'--repo',v['repo'],'--version',v['version'],'-d','.cache/charts'])) and sys.exit(rc)) for v in d.values()]"

.PHONY: _validate-lint
_validate-lint:
	@echo "--> Running yamllint and ruff checks..."
	@if command -v yamllint >/dev/null 2>&1; then \
		yamllint -c .yamllint.yaml deploy/ schemas/ .github/workflows/ infra/versions.yaml; \
	else \
		$(PYTHON) -m yamllint -c .yamllint.yaml deploy/ schemas/ .github/workflows/ infra/versions.yaml; \
	fi
	@if $(PYTHON) -m ruff --version >/dev/null 2>&1; then \
		$(PYTHON) -m ruff check infra/ tests/ deploy/platform/alerting/robusta/playbooks/; \
	fi

.PHONY: _validate-kustomize
_validate-kustomize:
	@echo "--> Rendering 25 Kustomize targets from infra/versions.yaml..."
	@mkdir -p $(OUT)/kustomize
	@$(PYTHON) -c "import subprocess, sys, yaml; from pathlib import Path; targets=yaml.safe_load(open('infra/versions.yaml'))['kustomize_targets']; [Path('$(OUT)/kustomize', f'{k}.yaml').write_text(subprocess.check_output(['kubectl','kustomize',v], text=True), encoding='utf-8') for k,v in targets.items()]; print(f'Rendered {len(targets)} Kustomize targets')"
	@echo "--> Running kubeconform on Kustomize manifests..."
	$(KUBECONFORM) $(OUT)/kustomize
	@echo "--> Running offline Kyverno CLI on workload/platform Kustomize manifests..."
	@for target in \
		cluster-aws cluster-azure minio otel-edge otel-edge-cloud-aws otel-edge-cloud-azure otel-gateway loki-bridge \
		policies-hub policies-spokes teastore-aws teastore-azure; do \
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

.PHONY: _validate-helm
_validate-helm:
	@echo "--> Validating 9 runtime Helm charts (.tgz) from infra/versions.yaml..."
	@mkdir -p $(OUT)/helm
	@$(PYTHON) -c "import subprocess, yaml; charts=yaml.safe_load(open('infra/versions.yaml'))['helm_charts']; [print(f'{k}|{v[\"tgz\"]}|{v[\"namespace\"]}|{v[\"values\"]}') for k,v in charts.items()]" | \
	while IFS="|" read -r name tgz ns vals; do \
		test -f ".cache/charts/$$tgz" || { echo "Missing .cache/charts/$$tgz"; exit 1; }; \
		echo "  -> helm lint & template $$name ($$tgz)"; \
		$(HELM_RUN) lint ".cache/charts/$$tgz" -f "$$vals"; \
		$(HELM_RUN) template "$$name" ".cache/charts/$$tgz" -n "$$ns" -f "$$vals" > "$(OUT)/helm/$$name.yaml"; \
	done
	$(KUBECONFORM) $(OUT)/helm

.PHONY: _validate-rules
_validate-rules:
	@echo "--> Validating Prometheus rules (promtool), Alertmanager (amtool), OTel & Weaver..."
	$(PYTHON) infra/scripts/ci_helpers.py extract-prom-rules
	docker run --rm -v "$(CURDIR)/$(OUT)/prom-rules:/rules:ro" --entrypoint sh $(PROMTOOL_IMAGE) -c 'promtool check rules /rules/*.yaml'
	$(PYTHON) infra/scripts/ci_helpers.py extract-alertmanager
	docker run --rm -v "$(CURDIR)/$(OUT)/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro" --entrypoint amtool $(AMTOOL_IMAGE) check-config --enable-feature="utf8-strict-mode" /etc/alertmanager/alertmanager.yml
	$(PYTHON) tests/scripts/validate_otel_rules.py --check
	docker run --rm -v "$(CURDIR)/schemas:/schemas:ro" $(WEAVER_IMAGE) registry check --v2 -r /schemas/model -p /schemas/policies

.PHONY: _validate-unit
_validate-unit:
	@echo "--> Running unit test suite..."
	$(PYTHON) -m pytest tests/unit/ -q

.PHONY: _validate-security
_validate-security:
	@echo "--> Running security scanners and exporting SARIF v2.1.0 to $(REPORTS)/..."
	@mkdir -p $(REPORTS)
	docker run --rm -v "$(CURDIR):/work" -w /work $(GITLEAKS_IMAGE) detect --source /work --gitleaks-ignore-path /work/.gitleaksignore --report-format sarif --report-path /work/$(REPORTS)/gitleaks.sarif --redact
	@if $(PYTHON) -m bandit --version >/dev/null 2>&1; then \
		$(PYTHON) -m bandit -r infra/ -ll -f sarif -o $(REPORTS)/bandit.sarif; \
	fi
	docker run --rm -v "$(CURDIR):/work" -w /work $(TRIVY_IMAGE) fs . \
		--ignorefile .trivyignore.yaml \
		--skip-dirs reference,.cache,.out,.venv,.pytest_cache,docs,.git,superpowers \
		--skip-files .env \
		--scanners vuln,secret,misconfig \
		--severity HIGH,CRITICAL --ignore-unfixed --format sarif --output $(REPORTS)/trivy.sarif --exit-code 1
	docker run --rm -v "$(CURDIR):/work" -w /work $(ZIZMOR_IMAGE) .github/workflows
