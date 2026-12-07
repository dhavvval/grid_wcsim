# MichelWF: waveform-model dirt-muon / Michel MC chain for EB_BC_TA_pr/full (MC tuning)

Copied 2026-12-04 from configs/AmBeWF. Differences from AmBeWF:

Clustering (user 2026-12-04: our clustering is the main one, Doran's is one reference; all other selections as Doran):
- ClusterFinderConfig (MAIN, ours, as AmBeWF): 20 ns window, 5 hits, C++ time merge 50 ns. TimeMergeMinTime 0: the AmBe
  value 2000 ns is in the AmBe data clock (~900 ns after emission); in beam windows the muon sits at ~1000 ns and Michels
  follow from +200 ns, so the merge acts on the whole window.
- ClusterFinderConfig_EBV2 (REFERENCE): 40 ns window, 5 hits, no time merge = EBV2 beam data that Doran's Michel sample
  comes from (EventBuild configfiles/BeamClusterAnalysis/ClusterFinderConfig) and Doran's own MC. Used by
  ToolChainConfig_DTHO_EBV2 -> ToolsConfig_DTHO_EBV2.
- Data must be clustered the same way as the MC it is compared with: the EBV2 BeamClusterTrees are 40 ns, so the main
  (20 ns + merge) comparison needs Doran's 132 runs re-run through BeamClusterAnalysis on EB_BC_TA_pr/full.

Time frame:
- PMTWaveformSimConfig_beamclock (replaces _dataclock): TimeShift 970 ns. MC dirt-muon clusters (>1000 PE) sit at
  27/34/36 ns (5/50/95 %, Stage 0 pilot, TimeShift 0, 10 muons); Doran's selected data dirt muons at a median of 1004 ns
  (raw cluster_time, 23,170 muons, mc-tuning/beamdata/dirt_muon_times_v1.csv). AmBe uses 1074 ns: a different trigger.

Overlay:
- DummyTriggerHitsOverlayConfig: OverlayFile = beam noise of empty forced extended windows (ambe tune beamnoise,
  configs/mctune_beamnoise_ext2_v1.yaml), rewritten per job by config_AmBe.py --overlay. TimeOffset 0.

Tools:
- No LoadWCSimLAPPD: grid_wcsim/dirt_muons/wcsim_container.sh deletes the wcsim_lappd files.
- No DigitBuilder: in MC mode it requires MCLAPPDHits; nothing downstream uses its RecoDigits (TankReco_fill 0, NHitCut 0).
  Doran's Michel chain had neither tool.
- ANNIEEventTreeMakerConfig: MRDHitInfo_fill 1 (MRDhitT; Doran's MC dirt-muon cut needs no MRD hits). NoVeto and
  TankMRDCoinc come from EventSelector.

Toolchains: ToolChainConfig (no overlay, TimeShift 0; used to measure the MC muon time), ToolChainConfig_DTHO (main),
ToolChainConfig_DTHO_EBV2 (reference clustering).
