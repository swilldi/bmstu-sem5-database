set labDir to "/Users/dmitriy/BMSTU/DB/lab-08"
set labCommand to "cd " & quoted form of labDir & " && "
set baseCommand to labCommand & "python3 generate_track.py"

set logCommand to labCommand & "docker compose -f ../docker-compose.yml exec -T nifi tail -n 100 -F /opt/nifi/nifi-current/logs/nifi-app.log | python3 track_logs.py"

tell application "Terminal"
    do script (baseCommand & " --watch --interval 5")
    do script (baseCommand & " --watch --interval 10 --all-errors")
    do script logCommand
    activate
end tell
