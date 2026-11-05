import os
import sys
import shutil

# Pack the AmBe analysis runtime for the grid and stage to pnfs scratch.
#
# This job runs the PYTHON pipeline `ambe mc process && ambe mc features` on
# already-produced ANNIEEvent_cc_neutrino_<N>.root files. AmBeNeutronsAnalysis is
# standalone scientific Python — no ANNIE software, no ToolAnalysis, no EB_BC_TA.
#
# We ship THREE things:
#   1. ambe_env.tar.gz   — a PLAIN tar of the `myboy` venv (numpy/pandas/uproot/
#                          awkward/sklearn/pyarrow). No venv-pack: we never use the
#                          venv's console-script shebangs. On the worker we call
#                          `myboy/bin/python3 -m ambe.cli ...` with PYTHONPATH set,
#                          which is path-agnostic. myboy/bin/python3 is a symlink to
#                          /usr/bin/python3, which the default fnal-wn-el9 grid
#                          container provides at the SAME version (3.9.25). So the
#                          venv's compiled .so files load with no relocation step.
#   2. ambe_src.tar.gz   — the AmBeNeutronsAnalysis source tree (src/ goes on
#                          PYTHONPATH) + the two LoadGeometry CSVs (geometry/).
#   3. the worker scripts (run_ambe_job.sh, ambe_container.sh).
#
# Run this ONCE (re-run whenever the ambe source or the venv changes).
#
# Capture mode (`ambe mc capture`, one job per input file = parquet row group):
#   python3 tar_ambe_env.py --capture-runs <run>[,<run>] [--skip-env]
# also packs capture_<run>.tar per run: the run's `mc process` parquets, the overlay
# parquets and geometry CSVs its tags use, a worker config (__WORK__ = job dir) and one
# <tag>.args file per capture tag of workflow/config.yaml (the Snakemake options).
#
# NOTE: tar only READS the venv — running this while a local pipeline uses the same
# venv is safe.

import argparse
import tempfile

import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import EXP_BASE, PNFS_SCRATCH

ap = argparse.ArgumentParser()
ap.add_argument("--capture-runs", default="", help="comma list of ambe run names to stage capture inputs for")
ap.add_argument("--skip-env", action="store_true", help="keep the staged ambe_env.tar.gz (venv unchanged)")
ap.add_argument("--capture-unit", choices=["particle", "capture"],
                help="required with --capture-runs: particle = CCinc truth objects (workflow capture:), "
                     "capture = AmBe MC per-capture truth, one shard per position label (workflow capture_ambe:)")
ap.add_argument("--no-stage", action="store_true",
                help="pack ambe_src.tar.gz and the capture tars, keep them here, write nothing to pnfs (local worker test)")
cli = ap.parse_args()
if cli.capture_runs and not cli.capture_unit:
    ap.error("--capture-runs needs --capture-unit")

VENV_PARENT  = EXP_BASE          # parent of the venv
# Source the MINIMAL grid venv (myboy_grid, ~554 MB) — built with only the
# feature-stage deps (numpy/pandas/scipy/uproot/awkward/pyarrow/matplotlib/
# scikit-learn/PyYAML). The full `myboy` (3.2 GB) carries TensorFlow/CUDA/XGBoost
# which are MVA-only and run on the LOGIN node, never on the grid.
VENV_DIRNAME = "myboy_grid"
# ...but the worker (ambe_container.sh) unpacks and calls `./myboy/bin/python3`,
# so we rewrite the archive's top-level dir back to `myboy` (tar --transform,
# same trick used for src below). Disk dir = myboy_grid; in-tar dir = myboy.
VENV_TAR_NAME = "myboy"
SRC_DIR      = os.path.join(EXP_BASE, "AmBeNeutronsAnalysis")
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
GEO_DIR      = os.path.join(BASE_DIR, "geometry")
INPUT_PATH   = f"{PNFS_SCRATCH}/Analysis_grid/ambe_analysis/"

ENV_TARBALL = os.path.join(BASE_DIR, "ambe_env.tar.gz")
SRC_TARBALL = os.path.join(BASE_DIR, "ambe_src.tar.gz")

# --- sanity checks ------------------------------------------------------------
print("\nSanity check: venv present?")
venv_python = os.path.join(VENV_PARENT, VENV_DIRNAME, "bin", "python3")
if not os.path.exists(venv_python):
    sys.exit(f"  ERROR: {venv_python} not found.")
print(f"  found {VENV_PARENT}/{VENV_DIRNAME}")

print("\nSanity check: ambe source present?")
if not os.path.isdir(os.path.join(SRC_DIR, "src", "ambe")):
    sys.exit(f"  ERROR: {SRC_DIR}/src/ambe not found.")
print(f"  found {SRC_DIR}")

print("\nSanity check: geometry CSVs present?")
for csv in ("FullTankPMTGeometry.csv", "TankPMTTimingOffsets.csv"):
    if not os.path.isfile(os.path.join(GEO_DIR, csv)):
        sys.exit(f"  ERROR: {GEO_DIR}/{csv} not found. Copy it from "
                 f"EB_BC_TA/configfiles/LoadGeometry/.")
    print(f"  found geometry/{csv}")

# --- pack the venv (plain tar, read-only on the source) -----------------------
if cli.skip_env and not os.path.isfile(INPUT_PATH + "ambe_env.tar.gz"):
    sys.exit(f"  ERROR: --skip-env but {INPUT_PATH}ambe_env.tar.gz is not staged.")
print("\npacking venv (plain tar — large, be patient)...\n" if not cli.skip_env else "\nvenv: keeping staged copy\n")
os.system(f"rm -f {ENV_TARBALL}")
COMPRESS = "--use-compress-program=pigz" if shutil.which("pigz") else "-z"
PROGRESS = "--checkpoint=2000 --checkpoint-action=echo='  tar: %u files...'"
# Exclude pip/setuptools caches and bytecode — not needed at runtime.
ENV_EXCLUDES = " ".join([
    "--exclude='*.pyc'",
    "--exclude='__pycache__'",
    f"--exclude='{VENV_DIRNAME}/lib/python3.9/site-packages/pip/_vendor/*/tests'",
])
# --transform rewrites the on-disk dir (myboy_grid) to myboy inside the archive,
# so the worker's hardcoded `./myboy/bin/python3` resolves after unpack.
if not cli.skip_env:
    rc = os.system(f"tar {ENV_EXCLUDES} {PROGRESS} {COMPRESS} -cf {ENV_TARBALL} "
                   f"--transform 's,^{VENV_DIRNAME},{VENV_TAR_NAME},' "
                   f"-C {VENV_PARENT} {VENV_DIRNAME}")
    if rc != 0 or not os.path.isfile(ENV_TARBALL):
        sys.exit(f"  ERROR: venv tar failed (rc={rc}).")
    print(f"  wrote {ENV_TARBALL}  ({os.path.getsize(ENV_TARBALL)/1e9:.2f} GB)")

# --- pack the ambe source + geometry ------------------------------------------
# Pack ONLY src/ (the importable `ambe` package, ~700 KB) — NOT the whole
# AmBeNeutronsAnalysis working dir, which holds tens of GB of data/outputs
# (newPMTPhysics/, test/, ambe_output/, *.log). The pipeline runs via
# `PYTHONPATH=<unpacked>/src python3 -m ambe.cli`, so src/ is all that's needed.
# We rebase src/ under AmBeNeutronsAnalysis/ in the archive so the worker layout
# matches what ambe_container.sh expects (AmBeNeutronsAnalysis/src on PYTHONPATH).
print("\npacking ambe source (src/ only) + geometry...\n")
os.system(f"rm -f {SRC_TARBALL}")
SRC_EXCLUDES = " ".join([
    "--exclude='.git'",
    "--exclude='*.pyc'",
    "--exclude='__pycache__'",
    "--exclude='*.egg-info'",
])
SRC_SUBDIR = os.path.join(SRC_DIR, "src")   # .../AmBeNeutronsAnalysis/src
# Transform 'src' -> 'AmBeNeutronsAnalysis/src' inside the tar so the unpacked
# tree is AmBeNeutronsAnalysis/src/ambe/... (matches container PYTHONPATH).
os.system(f"python3 {SRC_DIR}/src/ambe/provenance.py snapshot --tag ambe_src.tar.gz "
          f"--out-file {BASE_DIR}/PROVENANCE.json")
tar_cmd = (f"tar {SRC_EXCLUDES} "
           f"--transform 's,^src,AmBeNeutronsAnalysis/src,' "
           f"--transform 's,^PROVENANCE.json,AmBeNeutronsAnalysis/PROVENANCE.json,' "
           f"-czf {SRC_TARBALL} "
           f"-C {SRC_DIR} src "
           f"-C {BASE_DIR} geometry PROVENANCE.json")
print("  running: " + tar_cmd)
rc = os.system(tar_cmd)
if rc != 0:
    sys.exit(f"  ERROR: source tar failed (rc={rc}).")
os.remove(f"{BASE_DIR}/PROVENANCE.json")
print(f"  wrote {SRC_TARBALL}  ({os.path.getsize(SRC_TARBALL)/1e6:.1f} MB)")

# --- capture inputs, one tar per run --------------------------------------------
def capture_shards(pulses):
    """AmBe MC shards: one per position label (its row groups), plus g<i> per single row group."""
    import re
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(pulses)
    by, rows = {}, []
    for i in range(pf.num_row_groups):
        f = pf.read_row_group(i, columns=["_source_file"]).column(0)[0].as_py()
        by.setdefault(re.search(r"AmBe_(port\d_z\w+?)QE", f).group(1), []).append(str(i))
        rows.append(f"g{i} {i}")
    return [f"{lab} {','.join(g)}" for lab, g in sorted(by.items())] + rows


def pack_capture_run(run, unit):
    """capture_<run>.tar: what `ambe mc capture --groups <i>` reads, with no /exp or /pnfs paths."""
    wf = yaml.safe_load(open(os.path.join(SRC_DIR, "workflow", "config.yaml")))
    block = wf["capture"] if unit == "particle" else wf["capture_ambe"]
    cfg = yaml.safe_load(open(os.path.join(SRC_DIR, "configs", f"{run}.yaml")))
    if (cfg.get("capture_truth") or {}).get("offset_ns") is None:
        sys.exit(f"  ERROR: {run}: set capture_truth.offset_ns, or each shard calibrates its own offset.")
    pq_dir = os.path.join(SRC_DIR, "ambe_output", run, "parquet")
    if unit == "particle":
        names = ["pulses", "clusterfinder", "true_captures", "true_nu_vertices",
                 f"cc_{cfg['cuts']['cc_stream']}_events"]
    else:
        names = ["pulses", "clusterfinder", "true_captures", "events"]
        if os.path.isfile(os.path.join(pq_dir, f"{run}__true_nu_vertices.parquet")):
            names.append("true_nu_vertices")
    work = tempfile.mkdtemp(prefix=f"capture_{run}_", dir=BASE_DIR)
    os.makedirs(f"{work}/parquet"); os.makedirs(f"{work}/args")
    os.makedirs(f"{work}/geometry"); os.makedirs(f"{work}/overlays")
    open(f"{work}/unit", "w").write(unit + "\n")
    members = "parquet args geometry overlays config.yaml unit"
    if unit == "capture":
        shards = capture_shards(os.path.join(pq_dir, f"{run}__pulses.parquet"))
        open(f"{work}/shards.txt", "w").write("\n".join(shards) + "\n")
        open(os.path.join(BASE_DIR, f"capture_{run}.shards.txt"), "w").write("\n".join(shards) + "\n")
        members += " shards.txt"
    for n in names:
        src = os.path.join(pq_dir, f"{run}__{n}.parquet")
        if not os.path.isfile(src):
            sys.exit(f"  ERROR: {src} missing (run `ambe mc process/cc` and `mc capture --cache-only` first).")
        os.symlink(src, f"{work}/parquet/{run}__{n}.parquet")
    for k in ("pmt_geometry", "timing_offsets"):
        src = cfg["geometry"][k]
        os.symlink(src, f"{work}/geometry/{os.path.basename(src)}")
        cfg["geometry"][k] = f"__WORK__/geometry/{os.path.basename(src)}"
    cfg["output_root"] = "__WORK__/out"
    open(f"{work}/config.yaml", "w").write(yaml.safe_dump(cfg, sort_keys=False))
    for tag, t in block["tags"].items():
        args = f"{' '.join(block['options'].split())} --hit-cleaning {t['hit_cleaning']}"
        if "overlay" in t:
            src = os.path.join(SRC_DIR, wf["overlays"][t["overlay"]])
            if not os.path.lexists(f"{work}/overlays/{os.path.basename(src)}"):
                os.symlink(src, f"{work}/overlays/{os.path.basename(src)}")
            args += f" --overlay __WORK__/overlays/{os.path.basename(src)}"
        open(f"{work}/args/{tag}.args", "w").write(args + "\n")
    out = os.path.join(BASE_DIR, f"capture_{run}.tar")
    rc = os.system(f"tar -chf {out} -C {work} {members}")
    os.system(f"rm -rf {work}")
    if rc != 0:
        sys.exit(f"  ERROR: capture tar for {run} failed (rc={rc}).")
    print(f"  wrote {out}  ({os.path.getsize(out)/1e6:.0f} MB; unit {unit}; tags {', '.join(block['tags'])})")
    return out


capture_tars = [pack_capture_run(r, cli.capture_unit) for r in cli.capture_runs.split(",") if r]

# --- stage everything to pnfs scratch -----------------------------------------
if cli.no_stage:
    sys.exit("\n--no-stage: kept " + " ".join([SRC_TARBALL] + capture_tars) + "\n")
print("\nstaging to pnfs scratch...\n")
os.system("mkdir -p " + INPUT_PATH)

def stage(src, dst):
    # dCache forbids overwriting an existing path — always rm first, then cp.
    os.system("rm -f " + dst)
    rc = os.system("cp " + src + " " + dst)
    if rc != 0:
        sys.exit(f"  ERROR: failed to stage {dst} (rc={rc}).")
    print(f"  staged {os.path.basename(dst)}")

if not cli.skip_env:
    stage(ENV_TARBALL,                 INPUT_PATH + "ambe_env.tar.gz")
stage(SRC_TARBALL,                     INPUT_PATH + "ambe_src.tar.gz")
stage(BASE_DIR + "/ambe_container.sh", INPUT_PATH + "ambe_container.sh")
stage(BASE_DIR + "/run_ambe_job.sh",   INPUT_PATH + "run_ambe_job.sh")
for t in capture_tars:
    stage(t, INPUT_PATH + os.path.basename(t))

# Remove the large local tarballs to save app-area quota (staged copies remain).
os.system(f"rm -f {ENV_TARBALL} {SRC_TARBALL} " + " ".join(capture_tars))

print("\ndone! Env + source + scripts staged to " + INPUT_PATH + "\n")
