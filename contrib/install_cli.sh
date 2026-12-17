 #!/usr/bin/env bash

 # Execute this file to install the nember cli tools into your path on OS X

 CURRENT_LOC="$( cd "$(dirname "$0")" ; pwd -P )"
 LOCATION=${CURRENT_LOC%Nember-Qt.app*}

 # Ensure that the directory to symlink to exists
 sudo mkdir -p /usr/local/bin

 # Create symlinks to the cli tools
 sudo ln -s ${LOCATION}/Nember-Qt.app/Contents/MacOS/nemberd /usr/local/bin/nemberd
 sudo ln -s ${LOCATION}/Nember-Qt.app/Contents/MacOS/nember-cli /usr/local/bin/nember-cli
