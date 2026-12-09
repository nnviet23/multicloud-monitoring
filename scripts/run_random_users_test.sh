#!/usr/bin/env bash
# ==============================================================================
# False-positive test of the online AI detector under randomised, persona-based
# user load (tests/locust/random_users.py). No fault is injected.
#
# Usage:
#   scripts/run_random_users_test.sh <run_id> [duration_s] [max_users] [seed]
#   e.g. scripts/run_random_users_test.sh 20261127_teastore_random-users_run01 3600 60 20261127
#
# Environment:
#   PROFILE  load profile of random_users.py (default | workday; workday is held-out)
#   CONFIGS  space-separated model configs; one detector per config runs on the same
#            traffic. The first writes detector/detector.json, the others
#            detector/detector_<config stem>.json (A/B comparison of model versions).
#
# Writes experiments/raw/<run_id>/{workload,detector,system}. Refuses to reuse an
# existing run directory (raw data is immutable). Telegram is always disabled.
# ==============================================================================
set -uo pipefail

RUN_ID="${1:?usage: $0 <run_id> [duration_s] [max_users] [seed]}"
DURATION="${2:-3600}"
MAX_USERS="${3:-60}"
SEED="${4:-20261127}"
INTERVAL=10      # detector cycle, same as training sampling interval
WARMUP=180       # load runs this long before the detector starts (cold JVMs excluded)
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${ROOT}/experiments/raw/${RUN_ID}"
PY="${PYTHON:-${ROOT}/.venv/bin/python}"
CLUSTERS=(hub aws azure)
PROFILE="${PROFILE:-default}"
read -r -a CONFIG_LIST <<< "${CONFIGS:-ai-engine/configs/model_config_v3.yaml}"

if [[ -e "${OUT}" ]]; then
  echo "Refusing to overwrite existing run directory ${OUT}" >&2
  exit 2
fi
mkdir -p "${OUT}/workload" "${OUT}/detector" "${OUT}/metrics" "${OUT}/system"
cp "$0" "${OUT}/system/run_command.sh"
echo "$0 $*" > "${OUT}/system/invocation.txt"
cd "${ROOT}"

ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
log() { echo "$(ts) $*" | tee -a "${OUT}/system/run.log"; }

# --- Provenance -------------------------------------------------------------
{ git rev-parse HEAD; git status --porcelain; } > "${OUT}/system/git_commit.txt"
for cfg in "${CONFIG_LIST[@]}"; do
  save_dir=$("${PY}" -c "import sys,yaml;print(yaml.safe_load(open(sys.argv[1]))['training']['save_dir'])" "${cfg}")
  echo "# ${cfg} -> ${save_dir}"
  sha256sum "${save_dir}"/*.pt "${save_dir}"/*.json
done > "${OUT}/system/model_sha256.txt"
for node in k3d-aws-k3d-server-0 k3d-azure-k3d-server-0; do
  echo "${node} $(docker run --rm --net=container:${node} alpine:3.20 sh -c \
    'apk add --no-cache iproute2 >/dev/null 2>&1 && tc qdisc show dev eth0' 2>&1)"
done > "${OUT}/system/netem_start.txt"
for ctx in "${CLUSTERS[@]}"; do
  kubectl --context "k3d-${ctx}-k3d" get pods -A -o wide
done > "${OUT}/system/pods_start.txt" 2>&1
"${PY}" tests/locust/random_users.py --duration "${DURATION}" --max-users "${MAX_USERS}" \
  --seed "${SEED}" --profile "${PROFILE}" --print-curve > "${OUT}/workload/load_curve.jsonl"

log "run ${RUN_ID} start duration=${DURATION}s warmup=${WARMUP}s max_users=${MAX_USERS} seed=${SEED} profile=${PROFILE} configs=${CONFIG_LIST[*]}"

# --- Port-forwards to hub Prometheus and Tempo, restarted if they drop --------
pf_loop() {  # $1 svc  $2 port
  while true; do
    echo "$(ts) port-forward $1 start" >> "${OUT}/system/port-forward.log"
    kubectl --context k3d-hub-k3d -n monitoring port-forward "svc/$1" "$2:$2" >> "${OUT}/system/port-forward.log" 2>&1
    echo "$(ts) port-forward $1 exited rc=$?" >> "${OUT}/system/port-forward.log"
    sleep 2
  done
}
pf_loop prometheus 9090 & PF_PROM=$!
pf_loop tempo 3200 & PF_TEMPO=$!

LOAD=""
DETS=()
COL=""
cleanup() {
  for d in "${DETS[@]}"; do kill -TERM "${d}" 2>/dev/null; wait "${d}" 2>/dev/null; done
  [[ -n "${COL}" ]] && { kill -TERM "${COL}" 2>/dev/null; wait "${COL}" 2>/dev/null; }
  [[ -n "${LOAD}" ]] && { kill -TERM "${LOAD}" 2>/dev/null; wait "${LOAD}" 2>/dev/null; }
  for p in "${PF_PROM}" "${PF_TEMPO}"; do
    kill -STOP "${p}" 2>/dev/null; pkill -P "${p}" 2>/dev/null; kill -KILL "${p}" 2>/dev/null
  done
}
trap cleanup EXIT

for _ in $(seq 1 60); do
  curl -s -o /dev/null -m 2 http://localhost:9090/-/ready && curl -s -o /dev/null -m 2 http://localhost:3200/ready && break
  sleep 1
done
curl -s -o /dev/null -m 2 http://localhost:9090/-/ready || { log "prometheus unreachable"; exit 1; }
curl -s -o /dev/null -m 2 http://localhost:3200/ready || log "WARN tempo /ready not reachable; detector records tempo_ok per cycle"
curl -s -f -o /dev/null -m 10 http://localhost:8080/tools.descartes.teastore.webui/status \
  || { log "TeaStore entrypoint unreachable"; exit 1; }
log "prometheus and TeaStore reachable"

"${PY}" tests/locust/random_users.py --url "http://localhost:8080/tools.descartes.teastore.webui" \
  --duration "$((DURATION + WARMUP))" --max-users "${MAX_USERS}" --seed "${SEED}" --profile "${PROFILE}" \
  --stats-out "${OUT}/workload/random_users_stats.jsonl" > "${OUT}/workload/random_users.log" 2>&1 &
LOAD=$!
log "load generator pid=${LOAD}; warm-up ${WARMUP}s before the detector starts"
sleep "${WARMUP}"

for i in "${!CONFIG_LIST[@]}"; do
  cfg="${CONFIG_LIST[$i]}"
  if [[ "${i}" -eq 0 ]]; then name="detector"; else name="detector_$(basename "${cfg}" .yaml)"; fi
  "${PY}" ai-engine/inference/detector.py --config "${cfg}" --interval "${INTERVAL}" --disable-telegram --metrics-port 0 \
    --max-samples "$((DURATION / INTERVAL))" --summary-out "${OUT}/detector/${name}.json" \
    > "${OUT}/detector/${name}.log" 2>&1 &
  DETS+=($!)
  log "detector ${name} (${cfg}) pid=$!"
done
# Same feature path as the detector, recorded so later model versions can be replayed offline
# (ai-engine/inference/replay_eval.py) and so the run can serve as training data if needed.
"${PY}" ai-engine/data/collector.py --prometheus-url http://localhost:9090 \
  --duration "${DURATION}" --interval "${INTERVAL}" --label 0 \
  --output "${OUT}/metrics/entity_features.csv" --summary-out "${OUT}/metrics/collection_summary.json" \
  > "${OUT}/system/collector.log" 2>&1 &
COL=$!
log "collector pid=${COL}"
for d in "${DETS[@]}"; do
  wait "${d}"
  log "detector pid=${d} exited rc=$?"
done
DETS=()
wait "${COL}" 2>/dev/null
log "collector exited rc=$?"
COL=""
wait "${LOAD}" 2>/dev/null
LOAD=""
for ctx in "${CLUSTERS[@]}"; do
  kubectl --context "k3d-${ctx}-k3d" get pods -A -o wide
done > "${OUT}/system/pods_end.txt" 2>&1
log "run ${RUN_ID} end"
