# Troubleshooting Log

Problems hit while building this project and how they were resolved. Format: symptom, cause, fix. Newest entries last. Verbatim log lines behind every number here are committed in `data/validation/timing_evidence.txt`.

## CTS Dies With Illegal Instruction

Symptom: `make ... finish` fails at `4_1_cts` with `Error: cts.tcl, 81 child killed: illegal instruction`. Steps 1-3 (synth, floorplan, place) complete normally.

Cause: this image enables `LEC_CHECK=1` by default. After CTS timing repair, `cts.tcl` execs the external equivalence checker `kepler-formal` (`lec_check.tcl:52` inside the image, see `timing_evidence.txt`). That binary uses an instruction neither translation layer on an arm64 Mac supports; the exact instruction was not identified from the crash. The same crash reproduces under Rosetta and under QEMU TCG. OpenROAD itself is unaffected - every stage before and after the LEC call runs under both.

Fix: pass `LEC_CHECK=0` on the make command line. LEC (logical equivalence check) formally compares the netlist before and after timing repair to prove the optimization changed no logic; it only audits that step, and the place-and-route flow reads nothing it writes. The launcher (`sweep/orfs_docker.py`) sets it unconditionally.

## Rosetta vs QEMU For The amd64 Image

`openroad/orfs` publishes linux/amd64 only. On an Apple Silicon host Docker Desktop can translate with either Rosetta or QEMU. Measured on the same `4_1_cts` stage of gcd/asap7: Rosetta 3.53 s vs QEMU 23.86 s, about 7x. Full gcd/asap7 flow under Rosetta: 2 min 03 s. Keep "Use Rosetta for x86_64/amd64 emulation" enabled in Docker Desktop settings; without Rosetta everything runs about 7x slower.

## Parallel Runs Do Not Increase Throughput

Measured: three sequential aes runs with `NUM_CORES=8` took 8:46, 9:10 and 9:24. Two concurrent runs with `NUM_CORES=4` each took 17.9 and 17.7 min (different sweep points). Per-run time doubles when two runs share the 8 host cores, so throughput stays roughly flat; the emulation layer saturates the host either way. The driver keeps `workers: 2` so one slow run does not stall the queue. Untested: on native amd64 hardware this tradeoff would likely differ.
