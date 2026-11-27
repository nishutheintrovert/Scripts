#!/usr/bin/env bash

#	Author	: Nishikant Kanunje
#	Date	: 14/11/2026
#	Purpose	: Reinstalls app and loades it temporarily to generate directory structure in /data/data/ concurrently for adb devices

# ANSI color codes
RED='\033[0;31m'
GREEN='\033[0;92m'
YELLOW='\033[0;93m'
BLUE='\033[0;34m'
MAGENTA='\033[0;95m'
CYAN='\033[0;96m'
WHITE='\033[0;97m'
RESET='\033[0m'

if [ "$#" -ne 2 ]; then
    SCRIPT_NAME="$(basename "$0")"
    echo -e "${MAGENTA}Usage: $SCRIPT_NAME [package-name] [path-to-directory]${RESET}"
    exit 1
fi

PKG="$1"
APK_PATH="${2%/}/*.apk"

echo -e "${CYAN}Uninstalling app $PKG...${RESET}"
adb uninstall "$PKG"

sleep 1

echo -e "${CYAN}Installing app $PKG...${RESET}"
if ! adb install-multiple $APK_PATH; then
    echo -e "${RED}Failed to install $PKG. Aborting.${RESET}"
    exit 1
fi

sleep 1

echo -e "${CYAN}Launching app $PKG...${RESET}"
adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1

SECONDS=0
while true; do
    printf "\r${YELLOW}Press ENTER to force-close %s... ${WHITE}[%02d:%02d]${RESET}" "$PKG" $((SECONDS / 60)) $((SECONDS % 60))
    if read -r -s -t 1; then
        echo ""
        break
    fi
done

echo -e "${CYAN}Force-stopping app $PKG...${RESET}"
adb shell am force-stop "$PKG"

echo -e "${GREEN}Done!${RESET}"
