#!/bin/bash
set -e
cd "$(dirname "$0")"
source ../../../setup.sh
mkdir -p logs
hep_sub "$PWD/job.sh" -o "$PWD/logs/stdout" -e "$PWD/logs/stderr"
