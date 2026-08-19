#!/bin/bash
""":"
# the absolute path of this script's directory
SCRIPT_DIR="$( cd -- "$(dirname "$0")" >/dev/null 2>&1 ; pwd -P )"
cd $SCRIPT_DIR
set -euo pipefail # Exit if any command fails

./pip/build_pip.sh
python ./pyinstaller/build_pyinstaller.py
./flatpak/build_flatpak.sh

 
