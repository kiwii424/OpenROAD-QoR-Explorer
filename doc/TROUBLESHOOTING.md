# Troubleshooting log

Problems hit while building this project and how they were resolved.
Format: symptom, cause, fix. Newest entries last.

## CTS stage dies with "child killed: illegal instruction"

Symptom: `make ... finish` fails at `4_1_cts` with
`Error: cts.tcl, 81 child killed: illegal instruction`. Steps 1-3
(synth, floorplan, place) complete normally.

Cause: this image enables `LEC_CHECK=1` by default. After CTS timing repair,
`cts.tcl` execs the external equivalence checker `kepler-formal`
(`lec_check.tcl:52`). That binary uses an instruction set the emulation layer
on an arm64 Mac cannot translate. OpenROAD itself is unaffected: the same
crash reproduces under both Rosetta (macOS 14, no AVX support) and QEMU TCG
(no AVX-512 support), while every OpenROAD stage before and after runs fine.

Fix: pass `LEC_CHECK=0` on the make command line. LEC is an optional
logical-equivalence audit of the repair step; disabling it does not change
the P&R flow or any QoR number. The launcher (`sweep/orfs_docker.py`) sets
it unconditionally.

## Rosetta vs QEMU for the amd64-only ORFS image

`openroad/orfs` publishes linux/amd64 only. On an Apple Silicon host Docker
Desktop can translate with either Rosetta or QEMU. Measured on the same CTS
repair step: Rosetta 0.17 s vs QEMU 1.01 s (about 6x). Full gcd/asap7 flow
under Rosetta: 2 min 03 s. Keep "Use Rosetta for x86_64/amd64 emulation"
enabled in Docker Desktop settings; the sweep is emulation-bound without it.
