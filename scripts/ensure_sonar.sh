#!/bin/bash
# Idempotent: make sure SonarQube is up (this PoC host can restart; production uses a managed service).
SQ=/home/claude/poc/vendor/sonarqube-26.11.0.134175
if curl -s -m 5 http://localhost:9000/api/system/status | grep -q '"UP"'; then
  echo "SonarQube UP"; exit 0
fi
sysctl -qw vm.max_map_count=524288 fs.file-max=131072
rm -rf /home/sandbox/.sonar/cache/*jre* /home/sandbox/.sonar/cache/*OpenJDK* 2>/dev/null
sudo -u sonar bash -c "cd $SQ && JAVA_TOOL_OPTIONS= bin/linux-x86-64/sonar.sh start" >/dev/null 2>&1
for i in $(seq 1 60); do
  if curl -s -m 5 http://localhost:9000/api/system/status | grep -q '"UP"'; then echo "SonarQube UP"; exit 0; fi
  sleep 5
done
echo "SonarQube did not start"; tail -5 $SQ/logs/sonar.log; exit 1
