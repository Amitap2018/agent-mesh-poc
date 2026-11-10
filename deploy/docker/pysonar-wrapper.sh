#!/bin/sh
# Org-owned SonarQube scanner, installed outside any repo. -I: no user site, no current directory on sys.path,
# so nothing in the repo being analysed can replace the scanner's own modules.
exec python -I -c 'import sys; sys.path.insert(0, "/opt/agent-tools/lib"); sys.argv[0] = "pysonar"; from pysonar_scanner.__main__ import main; sys.exit(main())' "$@"
