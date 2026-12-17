#!/usr/bin/env bash

SCRIPT_DIR="$( cd -- "$(dirname "$0")" >/dev/null 2>&1 ; pwd -P )"
PROJECT_DIR=$(realpath $SCRIPT_DIR/../../..)
DIST_DIR=$PROJECT_DIR/dist/

cd $PROJECT_DIR

python3 -m build
