#!/bin/bash
set -e
cd /lustrefs/atlas/SUSY/users/liaocx/HGTD/HGTD-analysis
source ./setup.sh
export OPENBLAS_NUM_THREADS=1
export MPLCONFIGDIR="${TMPDIR:-/tmp}/mpl-sqc-${USER}"
exec .venv/bin/python -u SQC/sqc_cqc_shift_diagnostics.py
