#!/bin/zsh
# Runs the Mac texter once an hour inside Terminal (Terminal has Full Disk Access; launchd's Python does not).
PIDF=/tmp/lws-texter.pid
if [ -f $PIDF ] && kill -0 "$(cat $PIDF)" 2>/dev/null; then exit 0; fi   # already running
echo $$ > $PIDF
cd ~/Projects/restaurant-ai-bot-fix
caffeinate -i -w $$ &
while :; do
  ../restaurant-ai-bot/venv/bin/python scripts/mac_texter.py --live >> ~/Library/Logs/lws-texter.log 2>&1
  sleep 3300
done
