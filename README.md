# Sonar Coverage Agent Mesh: proof of concept

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24887557.svg)](https://doi.org/10.5281/zenodo.24887557)

A working implementation of the design in the "Sonar Coverage Agent Mesh" doc: an orchestrator
and seven agents that find unscanned code, onboard it to SonarQube, generate tests, fix issues and
enforce governance. Every change is a pull request that an independent Verifier must pass.

## Layout

```
mesh/
  orchestrator.py          plans work, routes every PR through the Verifier, applies approval policy, kill switch, budgets
  agents/                  discovery, onboarding, coverage_analyst, test_generator, remediation, verifier, governance
  adapters/                sonar (Web API), scm (local git | Azure Repos | GitHub), llm (gateway: offline | Azure OpenAI |
                           OpenAI-compatible | Anthropic), secrets (file | env | Azure Key Vault | HashiCorp),
                           sandbox (steps without network run with no egress; on a laptop, steps that
                           are allowed network get the host's network - only the Kubernetes sandbox limits
                           them to the package proxy or SonarQube), ci (runs a repo's azure-pipelines.yml)
  tools/                   pyexplore.py (coverage-guided Python input search), JavaExplore.java (reflection search),
                           pymutate.py (mutation testing)
  templates/               org-approved pipeline templates (Azure Pipelines, GitHub Actions) + JaCoCo snippet
  config/                  poc.yaml (exercised), azure.yaml, onprem-k8s.yaml (adapter shapes, not exercised)
mesh_tests/                LLM gateway tests against a mock model server
scripts/bootstrap.py       platform setup: admin password, least-privilege agent identities, org gate + profile,
                           seed the sample estate, reproduce today's misconfigured CI
seed/                      sample estate: payments-service, genai-assistant, inventory-api, docs-site
runs/<run-id>/             state.json, audit.jsonl, pipeline logs of a run
```

## Run it

Prerequisites: SonarQube (any edition, 2025.1+), Python 3.11+, Java 21 + Maven, `pip install pysonar pytest pytest-cov pyyaml`.

```bash
python3 scripts/bootstrap.py                         # once: identities, gate, profile, sample estate
python3 -m mesh --config mesh/config/poc.yaml        # run the mesh
python3 -m pytest -q mesh_tests                      # gateway tests
touch KILL                                           # kill switch: the next phase stops
```

To use a real model, set `llm.provider` (see `config/azure.yaml`), add its host to `allowed_hosts`
and export the key named by `api_key_env`. With `offline`, agents use their deterministic engines
and report what they could not do.

## Azure pilot (AKS with Pod Sandboxing)

Run from Azure Cloud Shell (Bash) in this unzipped folder. Every step prints what it will do; `deploy` and
`destroy` ask you to type a confirmation, and nothing secret is ever echoed.

```bash
./deploy/azure/aks-pilot.sh check        # read-only: offer type, your role, vCPU quota -> "OK" or "BLOCKED: why"
CONFIRM=yes ./deploy/azure/aks-pilot.sh deploy   # ~30-40 min (CONFIRM=yes skips the typed "yes"); registry, AKS (system + Kata sandbox pool), Files, Key Vault
./deploy/azure/aks-pilot.sh secrets      # new SonarQube admin password, Git token, model key (typed hidden)
./deploy/azure/aks-pilot.sh sonar-setup  # agent identities + org quality gate; tokens straight to Key Vault
./deploy/azure/aks-pilot.sh attack       # 17 isolation tests on the real cluster, PASS/FAIL each
./deploy/azure/aks-pilot.sh stop         # pause VM billing (start resumes); destroy removes everything
```

Needs: a Pay-As-You-Go or company subscription, Owner or User Access Administrator (for the role assignments),
and 8 vCPUs of DSv5 quota in the region (default Central India). About $0.40-0.45/hour while running.
Pilot relaxations, stated in the results: SonarQube uses its embedded database, and without `PACKAGE_PROXY` the
dependency-download steps may reach any public HTTPS host (never private ranges or the metadata endpoint).
The mesh's CronJobs stay suspended until pilot repos and their Git host are configured.

## Licence and credit

Agent Mesh PoC was created by Amit Ashok Punjabi ([@Amitap2018](https://github.com/Amitap2018)) as independent research.

It is open source under the [Apache License 2.0](LICENSE). You may use, change and redistribute it,
including commercially, as long as you keep the [NOTICE](NOTICE) file, which credits the author, with
any copy or derivative you distribute. To cite it, use DOI [10.5281/zenodo.24887557](https://doi.org/10.5281/zenodo.24887557) or [CITATION.cff](CITATION.cff) (GitHub's
"Cite this repository" button).

Not affiliated with or endorsed by SonarSource, GitHub, Diffblue or Microsoft.
