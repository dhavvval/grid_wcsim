#!/bin/bash
# Runs on the worker (already inside fnal-wn-el9 via jobsub).
# Unpacks the env + source tarballs, synthesizes a single-file pipeline config,
# and runs ONLY Stages 0+1:  ambe mc process && ambe mc features.
#
# IMPORTANT — do NOT run the MVA here. The MVA must train ONCE on the MERGED
# feature table from all files (gather step on the login node), never per-file.
# Per-file training would fit each model on ~2-3 clusters of noise and bias the
# result. This script's job ends at the per-file cluster_features parquet.

#
# Capture mode: `bash ambe_container.sh capture <run> <tag> <group>` runs
#   ambe mc capture --config <run config> $(<tag>.args) --groups <group> --tag <tag>_all_g<group>
# on capture_<run>.tar (staged by tar_ambe_env.py --capture-runs) and leaves the three
# shard parquets in the job dir; `mc capture --merge-shards --tag <tag>_all` joins them.
# A tar staged with --capture-unit capture (AmBe MC) takes <group> as a shards.txt name
# (position label or g<i>) and leaves capture_truth_{clusters,captures}__<tag>_<group>.

MODE=$1
case "${MODE}" in
  features) PART_NAME=$2 ;;
  capture)  RUN=$2; TAG=$3; GROUP=$4; PART_NAME="${RUN}_${TAG}_g${GROUP}" ;;
  *) echo "usage: ambe_container.sh features <N> | capture <run> <tag> <group>"; exit 2 ;;
esac
LOG="ambe_log_${PART_NAME}.txt"
touch "${LOG}"

WORK="$(pwd)"
echo "pwd: ${WORK}"          >> "${LOG}"
echo "PART_NAME=${PART_NAME}" >> "${LOG}"
echo "python (container): $(/usr/bin/python3 --version 2>&1)" >> "${LOG}"

# --- unpack env + source ---
echo "unpacking env + source..." >> "${LOG}"
tar -xzf ambe_env.tar.gz   # -> ./myboy
tar -xzf ambe_src.tar.gz   # -> ./AmBeNeutronsAnalysis  and  ./geometry

VENV_PY="${WORK}/myboy/bin/python3"
export PYTHONPATH="${WORK}/AmBeNeutronsAnalysis/src"
# myboy/bin/python3 is a symlink to /usr/bin/python3 (3.9.25) — present in this
# container at the same version, so it resolves. Confirm it actually runs.
echo "venv python: $(${VENV_PY} --version 2>&1)" >> "${LOG}"
${VENV_PY} -c "import numpy,pandas,uproot,awkward,sklearn,pyarrow; \
  print('imports OK:', numpy.__version__, pandas.__version__, pyarrow.__version__)" \
  >> "${LOG}" 2>&1
if [[ $? -ne 0 ]]; then
  echo "FATAL: venv imports failed in container — ABI/version mismatch." >> "${LOG}"
  exit 3
fi

if [[ "${MODE}" == "capture" ]]; then
  tar -xf "capture_${RUN}.tar"
  [[ -f unit ]] || { echo "FATAL: capture_${RUN}.tar has no unit file (restage with tar_ambe_env.py)" >> "${LOG}"; exit 7; }
  UNIT=$(cat unit)
  sed -i "s|__WORK__|${WORK}|g" config.yaml "args/${TAG}.args"
  mkdir -p "out/${RUN}/parquet"
  for f in parquet/*.parquet; do ln -s "${WORK}/${f}" "out/${RUN}/parquet/"; done
  if [[ "${UNIT}" == "capture" ]]; then
    # GROUP is a shard name of shards.txt: a position label or g<row group>
    ROWS=$(awk -v s="${GROUP}" '$1==s{print $2}' shards.txt)
    [[ -z "${ROWS}" ]] && { echo "FATAL: shard ${GROUP} not in shards.txt" >> "${LOG}"; exit 7; }
    SHARD="${TAG}_${GROUP}"; BASES="capture_truth_clusters capture_truth_captures"; SUFFIX=""
  else
    ROWS="${GROUP}"
    SHARD="${TAG}_all_g${GROUP}"; BASES="truth_object_clusters truth_objects truth_event_multiplicity"; SUFFIX="_plurality"
  fi
  echo "=== ambe mc capture ${RUN} ${SHARD} (unit ${UNIT}, groups ${ROWS}): $(cat args/${TAG}.args) ===" >> "${LOG}"
  ${VENV_PY} -m ambe.cli mc capture --config config.yaml $(cat "args/${TAG}.args") \
    --groups "${ROWS}" --tag "${SHARD}" >> "${LOG}" 2>&1
  rc=$?
  echo "capture rc: ${rc}" >> "${LOG}"
  [[ ${rc} -ne 0 ]] && { echo "FATAL: capture failed" >> "${LOG}"; exit 4; }
  for b in ${BASES}; do
    f="out/${RUN}/parquet/${RUN}__${b}__${SHARD}${SUFFIX}.parquet"
    [[ -f "${f}" ]] || { echo "ERROR: ${f} not produced" >> "${LOG}"; exit 6; }
    cp "${f}" "${WORK}/"
  done
  echo "shard parquets ready: ${SHARD}" >> "${LOG}"
  exit 0
fi

# --- synthesize a single-file pipeline config (no /exp, no /pnfs at runtime) ---
ROOT_FILE="${WORK}/ANNIEEvent_cc_neutrino_${PART_NAME}.root"
CFG="${WORK}/ambe_${PART_NAME}.yaml"
cat > "${CFG}" <<YAML
run_name: ambe_${PART_NAME}
display_label: "CC Neutrino grid feature job ${PART_NAME}"
campaign: "grid ambe_analysis"
description: "Single-file grid feature extraction (process + OPTICS features)."

output_root: ${WORK}/out

inputs:
  root_files:
    - ${ROOT_FILE}

cuts:
  min_pulses_per_event: 0
  cc_stream: ccinc_truth
  cc_cuts:
    require_cc: true
    require_fsl_muon: true
    mu_p_min_mev: 600.0
    mu_p_max_mev: 1200.0
    cos_theta_min: 0.8
    require_fv: true
    fv_radius_cm: 100.0
    fv_y_max_cm: 100.0
    fv_require_z_negative: false
    nhit_min: 4

fit_params: {}

residual:
  cc_only: true
  prompt_window_ns: 2000

optics:
  min_samples: [8]
  xi: [0.10]
  t_unit_ns: [25]
  truth_window_ns: 75.0
  hit_prefilter_ns: 0.0

features:
  min_samples: 8
  xi: 0.10
  t_unit_ns: 25.0
  hit_prefilter_ns: 0.0
  truth_window_ns: 75.0

geometry:
  pmt_geometry:   ${WORK}/geometry/FullTankPMTGeometry.csv
  timing_offsets: ${WORK}/geometry/TankPMTTimingOffsets.csv
YAML
echo "wrote config ${CFG}" >> "${LOG}"

# --- Stage 0: process (ROOT -> per-hit parquet) ---
echo "=== Stage 0: ambe mc process ===" >> "${LOG}"
${VENV_PY} -m ambe.cli mc process --config "${CFG}" >> "${LOG}" 2>&1
rc0=$?
echo "process rc: ${rc0}" >> "${LOG}"
[[ ${rc0} -ne 0 ]] && { echo "FATAL: process failed" >> "${LOG}"; exit 4; }

# --- Stage 1: features (OPTICS clustering + per-cluster features) ---
echo "=== Stage 1: ambe mc features ===" >> "${LOG}"
${VENV_PY} -m ambe.cli mc features --config "${CFG}" >> "${LOG}" 2>&1
rc1=$?
echo "features rc: ${rc1}" >> "${LOG}"
[[ ${rc1} -ne 0 ]] && { echo "FATAL: features failed" >> "${LOG}"; exit 5; }

# --- surface the per-file feature parquet for run_ambe_job.sh to copy back ---
FEAT="${WORK}/out/ambe_${PART_NAME}/parquet/ambe_${PART_NAME}__cluster_features.parquet"
if [[ -f "${FEAT}" ]]; then
  cp "${FEAT}" "${WORK}/ambe_${PART_NAME}__cluster_features.parquet"
  echo "feature parquet ready: ambe_${PART_NAME}__cluster_features.parquet" >> "${LOG}"
else
  echo "ERROR: ${FEAT} not produced" >> "${LOG}"
  exit 6
fi
### END ###
