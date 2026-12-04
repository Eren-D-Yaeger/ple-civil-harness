Title: Hard-Constraint Gating and Two-Phase Deliverable Audits for Physical-Engineering Agents (ple-civil-harness)
Repository: https://github.com/Eren-D-Yaeger/ple-civil-harness
Target Model (submission.yaml): google-cloud/claude-opus-5-5

Headline Finding
Auditing the official 29-task Physical-Engineering's Last Exam (PLE) dev baseline (Pi on Claude Opus 5.5, mean reward 0.4912) reveals that a large share of lost score comes not from missing textbook knowledge, but from three operational failure modes: silent zero-file exits (2/29 tasks scored 0.000 because zero deliverables were written), 3D IFC/MEP geometric clashes (2/29 tasks scored 0.000), and hard-constraint violations under PLE's s = 0.4*p + 0.6*G*O' rubric (8/29 tasks capped below 0.45, including structural diaphragm shear, roof deck design, and EOR review corrections). We built ple-civil-harness on top of taskbridge.Relay to enforce a deterministic two-phase workflow: (1) folder reconnaissance, Python-only unit-checked calculations, and programmatic IFC clearance checks, followed by (2) an independent deliverable and formula audit pass whenever remaining task budget exceeds 180 seconds.

1. Insight & Failure Analysis
Across the 29 public dev tasks in baseline_manifest.json (mean = 0.4912), outcomes cluster into four distinct buckets (see Figure 3):
- Zero-file exits (2 tasks, 0.000): foundation-strategy and solar-witness-test-package both terminated cleanly ("ended": "ok") while writing zero files to the required output directory. Eliminating silent empty exits alone recovers up to +0.069 in mean dev reward.
- 3D geometric clash failures (2 tasks, 0.000): data-hall-mep-routing and data-hall-mep-routing-offset produced output files that failed clash/clearance checks against structural grids and sprinklers.
- Hard-constraint cap zone (8 tasks, 0.208 to 0.400): structural and civil design tasks—roof-deck-design (0.286), eor-review-corrections (0.302), wind-diaphragm-shear (0.316), and seismic-diaphragm-shear (0.316)—consistently stall near PLE's G=0 cap of 0.40 when a single load combination, code clause, or unit conversion (kip/kN, psf/kPa, ksi/MPa) is missed.
- Strong passes (8 tasks, >=0.700): well-scoped memo, cable-sizing, and site-model tasks already exceed 0.80 when inputs are unambiguous.

2. Engineering Reasoning (Licensed Structural Engineer Workflow vs. Agent Trajectory)
Consider seismic-diaphragm-shear and roof-deck-design. A licensed structural engineer follows a non-negotiable sequence: (a) inventory the entire project folder and confirm governing codes (ASCE 7, IBC, ACI 318 / AISC 360 / SDPWS), (b) lock a single unit system and verify every load combination in a reproducible script rather than mental arithmetic, (c) verify hard safety/feasibility constraints first (G=1) before optimizing material economy (O'), and (d) perform an independent deliverable sign-off check on the final .docx/.xlsx files to catch broken formulas (#REF!, #VALUE!, NaN) or missing sections.
In contrast, a single-pass coding agent reads partial files, computes intermediate numbers inline in prose, and stops as soon as it believes its summary is complete—sometimes without verifying that the deliverable file actually exists at the exact path requested. ple-civil-harness encodes the engineer's sign-off loop directly into harness.py and engineering_audit.py.

3. Architecture & Two-Phase Audit Gate
Figure 1 summarizes the harness architecture built on Google's official taskbridge.Relay WebSocket protocol:
- Phase 1 (Domain Solve): Injects an explicit 4-step physical-engineering SOP (folder reconnaissance, Python unit/code ledger, programmatic 3D clash verification, and deliverable gate).
- Phase 2 (Independent Audit): After Phase 1 completes, if session.time_left() > 180s, harness.py builds a targeted audit prompt via engineering_audit.build_audit_prompt() listing expected deliverable paths parsed from the task instruction, and runs a fresh audit pass that re-opens generated .xlsx/.docx/.csv/.ifc files in Python to verify existence, non-emptiness, formula integrity, and unit consistency before returning.

4. Cross-Model Generalizability & Efficiency Plan (Local Dev Milestone)
This repository commit passes local unit verification (pytest -v tests/test_engineering_audit.py: 3/3 passed covering output-path extraction, exact SI/Imperial unit conversions, and audit prompt construction) and preserves the official unpacked 29-task baseline artifacts/ layout. Next scheduled milestone before the Jan 6, 2027 deadline: run uv run python eval/run.py on a Linux Docker host across two model families (google-cloud/claude-opus-5-5 vs. google-cloud/gemini-3.8-flash), log token/runtime cost per task, and replace Figure 2 and the ablation table with live 29-task Phase-1 vs. Phase-1+Phase-2 delta scores.
