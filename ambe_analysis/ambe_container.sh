#!/bin/bash
# Runs on the worker (already inside fnal-wn-el9 via jobsub).
# Unpacks the env + source tarballs, synthesizes a single-file pipeline config,
# and runs ONLY Stages 0+1:  ambe mc process && ambe mc features.
#
# IMPORTANT — do NOT run the MVA here. The MVA must train ONCE on the MERGED
# feature table from all files (gather step on the login node), never per-file.
# Per-file training would fit each model on ~2-3 clusters of noise and bias the
# result. This script's job ends at the per-file cluster_features parquet.

PART_NAME=$1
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
