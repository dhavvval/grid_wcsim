import os
import sys
import glob
import re

# Submit ambe feature-extraction grid jobs — ONE per ANNIEEvent_cc_neutrino_<N>.root.
#
# Each job runs the standalone Python pipeline (ambe mc process && ambe mc features)
# on its single input file and copies back <N>__cluster_features.parquet. The MVA is
# NOT run per-file — after all jobs return, concat the per-file feature parquets into
# one table on the login node and train the MVA ONCE (gather step). Per-file training
# would bias each model on a few-cluster slice.
#
# Smart resubmission:
#   default        : skip N whose <N>__cluster_features.parquet already exists
#   --all          : resubmit everything
#   <lo> <hi>      : restrict to N in [lo, hi]  (e.g. `send_ambe.py features 0 4` test batch)
#
# usage: python3 send_ambe.py features [<lo> <hi>] [--all]
#        python3 send_ambe.py capture <run> <tag>[,<tag>] --unit particle [<lo> <hi>] [--all]
#        python3 send_ambe.py capture <run> <tag> --unit capture [--shards <name>[,<name>]] [--all]
# --unit capture (AmBe MC): one job per position label of capture_<run>.shards.txt, or the named
# shards (a label or g<i>); a shard is done when capture_truth_{clusters,captures}__<tag>_<shard> exist.
# capture: one `ambe mc capture --groups <i>` job per tag and input file i of configs/<run>.yaml
# (stage first: tar_ambe_env.py --capture-runs <run>); a shard is done when its three
# parquets are in output/ambe_capture/<run>/. Join them on the gpvm with
# `ambe mc capture ... --merge-shards --tag <tag>_all`.
#
# Mirrors genie_analysis/send_analysis.py.

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import EXP_BASE, PNFS_PERSISTENT

MODES = ("features", "capture")
if len(sys.argv) < 2 or sys.argv[1] not in MODES:
    sys.exit(f"usage: send_ambe.py {{{'|'.join(MODES)}}} ...")
MODE = sys.argv[1]
args = sys.argv[2:]

ROOT_DIR = f"{PNFS_PERSISTENT}/output/genie_wcsim_tank/gridtest"
OUT_DIR  = f"{PNFS_PERSISTENT}/output/ambe_features"
SHARD_PARTS = ("truth_object_clusters", "truth_objects", "truth_event_multiplicity")

def dir_nums(d, pattern):
    """File numbers matching pattern in directory d."""
    nums = set()
    regex = pattern.replace("*", r"(\d+)")
    for p in glob.glob(os.path.join(d, pattern)):
        m = re.fullmatch(regex, os.path.basename(p))
        if m:
            nums.add(int(m.group(1)))
    return nums

flag_all = "--all" in args
opts = {}
for k in ("--unit", "--shards"):
    if k in args:
        i = args.index(k)
        opts[k] = args[i + 1]
        del args[i:i + 2]
pos = [a for a in args if not a.startswith("--")]

if MODE == "capture":
    import yaml
    if len(pos) < 2:
        sys.exit("usage: send_ambe.py capture <run> <tag>[,<tag>] [<lo> <hi>] [--all]")
    run, tags, range_args = pos[0], pos[1].split(","), pos[2:]
    unit = opts.get("--unit")
    if unit not in ("particle", "capture"):
        sys.exit("capture needs --unit particle|capture")
    if unit == "capture":
        sf = f"{os.path.dirname(os.path.abspath(__file__))}/capture_{run}.shards.txt"
        names = [l.split()[0] for l in open(sf) if l.strip()]
        want = opts["--shards"].split(",") if "--shards" in opts else [n for n in names if not n.startswith("g")]
        bad = [w for w in want if w not in names]
        if bad:
            sys.exit(f"shards not in {sf}: {bad}")
        out_dir = f"{PNFS_PERSISTENT}/output/ambe_capture/{run}"
        jobs = [(t, w) for t in tags for w in want]
        done = {(t, w) for t, w in jobs if all(os.path.isfile(
            f"{out_dir}/{run}__capture_truth_{b}__{t}_{w}.parquet") for b in ("clusters", "captures"))}
        final = jobs if flag_all else [j for j in jobs if j not in done]
        print(f"\n--- ambe capture jobs (unit capture): {run}, tags {tags}, {len(want)} shards ---")
        print(f"already done: {len(done)} of {len(jobs)}; submitting {len(final)}")
        if not final:
            sys.exit("\nNothing to submit.")
        if input("\nProceed with submission? [y/N]: ").strip().lower() != "y":
            sys.exit("aborted.")
        for t, w in final:
            print(f"\n########## {run} {t} {w} ##########\n")
            os.system(f"sh submit_ambe_job.sh capture {run} {t} {w}")
        print("\nJobs sent\n")
        sys.exit(0)
    cfg = yaml.safe_load(open(f"{EXP_BASE}/AmBeNeutronsAnalysis/configs/{run}.yaml"))
    n_files = len(cfg["inputs"]["root_files"])
    out_dir = f"{PNFS_PERSISTENT}/output/ambe_capture/{run}"
    jobs = [(t, g) for t in tags for g in range(n_files)]
    done = {(t, g) for t, g in jobs if all(os.path.isfile(
        f"{out_dir}/{run}__{b}__{t}_all_g{g}_plurality.parquet") for b in SHARD_PARTS)}
    print(f"\n--- ambe capture jobs: {run}, tags {tags}, {n_files} row groups ---")
    print(f"already done: {len(done)} of {len(jobs)}")
    final = jobs if flag_all else [j for j in jobs if j not in done]
    if len(range_args) == 2:
        lo, hi = int(range_args[0]), int(range_args[1])
        final = [j for j in final if lo <= j[1] <= hi]
        print(f"(restricted to groups in [{lo},{hi}])")
    print(f"submitting {len(final)} jobs")
    if not final:
        sys.exit("\nNothing to submit.")
    if input("\nProceed with submission? [y/N]: ").strip().lower() != "y":
        sys.exit("aborted.")
    for t, g in final:
        print(f"\n########## {run} {t} g{g} ##########\n")
        os.system(f"sh submit_ambe_job.sh capture {run} {t} {g}")
    print("\nJobs sent\n")
    sys.exit(0)

inputs = dir_nums(ROOT_DIR, "ANNIEEvent_cc_neutrino_*.root")
done   = dir_nums(OUT_DIR,  "ambe_*__cluster_features.parquet")
range_args = pos

print(f"\n--- ambe feature jobs ---")
print(f"input ROOT files in gridtest/: {len(inputs)}")
print(f"already done (feature parquet present): {len(done)}")
missing = inputs - done
print(f"missing: {len(missing)}")

if flag_all:
    final = sorted(inputs)
    print(f"\n[--all] resubmitting all {len(final)} jobs.")
else:
    final = sorted(missing)
    print(f"\n[default] submitting {len(final)} missing jobs.")

if len(range_args) == 2:
    lo, hi = int(range_args[0]), int(range_args[1])
    final = [n for n in final if lo <= n <= hi]
    print(f"(restricted to N in [{lo},{hi}] -> {len(final)} jobs)")

if not final:
    sys.exit("\nNothing to submit.")

ans = input("\nProceed with submission? [y/N]: ").strip().lower()
if ans != "y":
    sys.exit("aborted.")

print("\nSending job(s)...\n")
for n in final:
    print(f"\n########## N={n} ##########\n")
    os.system(f"sh submit_ambe_job.sh features {n}")

print("\nJobs sent\n")
