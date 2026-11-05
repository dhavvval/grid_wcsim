import os
import sys
import glob
import argparse

import pandas as pd

# GATHER step — run on the login node AFTER all grid feature jobs return.
#
# Concatenates the per-file <N>__cluster_features.parquet files (produced in
# parallel on the grid) into ONE merged feature table, then the MVA trains ONCE
# on that pooled table. This is the boundary that prevents per-file bias: the
# grid jobs only extract stateless per-cluster features; the statistics are
# pooled here before any training happens.
#
# After this writes the merged parquet under a run_name matching your MVA config,
# run mva_analysis.py exactly as the local pipeline does — it sees the full
# dataset, identical to a serial run.
#
# Usage:
#   python gather_and_train.py \
#     --features-dir /pnfs/annie/persistent/users/dajana/output/ambe_features \
#     --out /exp/.../ambe_output/cc_neutrino_productionv2/parquet/cc_neutrino_productionv2__cluster_features.parquet

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--features-dir", required=True,
                   help="Dir with per-file ambe_<N>__cluster_features.parquet from the grid.")
    p.add_argument("--out", required=True,
                   help="Merged cluster_features parquet path (name it to match the MVA config's "
                        "<run_name>__cluster_features.parquet so mva_analysis.py finds it).")
    args = p.parse_args()

    parts = sorted(glob.glob(os.path.join(args.features_dir,
                                          "ambe_*__cluster_features.parquet")))
    if not parts:
        sys.exit(f"No per-file feature parquets found in {args.features_dir}")

    print(f"[gather] found {len(parts)} per-file feature parquets")
    frames = []
    eid_offset = 0
    total_clusters = 0
    for fp in parts:
        df = pd.read_parquet(fp)
        # Re-offset eventID so events from different files don't collide. This is
        # cosmetic bookkeeping — no feature depends on it.
        if "eventID" in df.columns and len(df):
            df = df.copy()
            df["eventID"] = df["eventID"] + eid_offset
            eid_offset = int(df["eventID"].max()) + 1
        frames.append(df)
        total_clusters += len(df)

    merged = pd.concat(frames, ignore_index=True)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    merged.to_parquet(args.out, index=False)

    print(f"[gather] merged {total_clusters} clusters from {len(parts)} files "
          f"-> {args.out}")
    if "method" in merged.columns:
        print(f"[gather] by method: {merged['method'].value_counts().to_dict()}")
    if "is_truth_neutron" in merged.columns:
        opt = merged[merged["method"] == "optics"] if "method" in merged else merged
        n_sig = int((opt["is_truth_neutron"] == 1).sum())
        n_bkg = int((opt["is_truth_neutron"] == 0).sum())
        print(f"[gather] OPTICS signal={n_sig}  background={n_bkg}")
    print(f"\n[gather] now train the MVA ONCE on the merged table:")
    print(f"  python mva_analysis.py --config <your_config.yaml> --cc-only --bkg-mode all --save-model")


if __name__ == "__main__":
    main()
