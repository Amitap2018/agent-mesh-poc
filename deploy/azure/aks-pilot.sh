#!/usr/bin/env bash
# Agent mesh pilot on AKS, run from Azure Cloud Shell (Bash) inside the unzipped code bundle:
#
#   ./deploy/azure/aks-pilot.sh check         read-only: subscription type, your role, vCPU quota, CLI version
#   ./deploy/azure/aks-pilot.sh deploy        creates the pilot (asks you to type "yes" first; about 30-40 min)
#   ./deploy/azure/aks-pilot.sh secrets       sets the SonarQube admin password and stores tokens in Key Vault
#   ./deploy/azure/aks-pilot.sh sonar-setup   agent identities and org quality gate; tokens straight to Key Vault
#   ./deploy/azure/aks-pilot.sh attack        isolation attack tests on the real cluster (PASS/FAIL per test)
#   ./deploy/azure/aks-pilot.sh stop          stops the cluster (VM billing stops; registry/storage remain, ~$1/day)
#   ./deploy/azure/aks-pilot.sh start         starts it again
#   ./deploy/azure/aks-pilot.sh destroy       deletes the pilot's resource group (asks you to type its name)
#
# deploy creates, in one resource group tagged created-by=agent-mesh-pilot: a container registry (image built in
# Azure, no local Docker), an AKS cluster (Azure Linux, Azure CNI overlay + Cilium, workload identity) with a
# system pool and a Pod Sandboxing pool (each step's pod in its own Kata VM), Azure Files shares for the work
# area and dependency cache, Key Vault (RBAC), a managed identity for the mesh, SonarQube in the cluster, and the
# mesh itself with its CronJobs suspended until pilot repos are named. Safe to re-run after a failure.
# Override defaults with environment variables, e.g.  LOC=southindia VM=Standard_D4s_v3 ./deploy/azure/aks-pilot.sh deploy
set -euo pipefail

LOC=${LOC:-centralindia}
RG=${RG:-agent-mesh-pilot}
VM=${VM:-}                         # Gen2 with nested virtualization, as Pod Sandboxing requires; chosen below
PACKAGE_PROXY=${PACKAGE_PROXY:-}   # in-cluster proxy "namespace/app-label"; empty = pilot relaxation (public HTTPS)
FORCE=${FORCE:-}                   # FORCE=1 skips the role/offer/quota stop (only if you know better)
AKS=agent-mesh-aks
ID=agent-mesh-id
TAG=created-by=agent-mesh-pilot

need() { command -v "$1" >/dev/null || { echo "missing $1 (use Azure Cloud Shell, which has it)"; exit 1; }; }
need az; need kubectl; need python3
python3 -c "import yaml" 2>/dev/null || python3 -m pip install --user -q pyyaml
cd "$(dirname "$0")/../.."             # bundle root: Dockerfile context, mesh/, deploy/
SUB=$(az account show --query id -o tsv)
SFX=$(printf %s "$SUB" | sha256sum | cut -c1-6)
ACR=agentmesh${SFX}                    # registry, vault and storage names are global, so they carry a suffix
KV=agentmesh-kv-${SFX}
ST=agentmeshst${SFX}
ME=$(az ad signed-in-user show --query id -o tsv)

offer_id() { az rest --method get --url "https://management.azure.com/subscriptions/$SUB?api-version=2022-12-01" \
               --query subscriptionPolicies.quotaId -o tsv; }
if [ -z "$VM" ]; then    # free trials allow 4 vCPUs per region: two 2-vCPU nodes; otherwise two 4-vCPU nodes
  case "$(offer_id)" in FreeTrial*) VM=Standard_D2s_v5 ;; *) VM=Standard_D4s_v5 ;; esac
fi
# vCPUs and quota family for common sizes from a table (the live lookup, az vm list-skus, can take minutes)
case "$VM" in
  Standard_D2s_v5) VCPU=2; FAMILY=standardDSv5Family ;;
  Standard_D4s_v5) VCPU=4; FAMILY=standardDSv5Family ;;
  Standard_D2s_v3) VCPU=2; FAMILY=standardDSv3Family ;;
  Standard_D4s_v3) VCPU=4; FAMILY=standardDSv3Family ;;
  *) VCPU=$(az vm list-skus -l "$LOC" --size "$VM" --resource-type virtualMachines \
              --query "[0].capabilities[?name=='vCPUs'].value | [0]" -o tsv)
     FAMILY=$(az vm list-skus -l "$LOC" --size "$VM" --resource-type virtualMachines --query "[0].family" -o tsv) ;;
esac
NEED_VCPU=$(( 2 * ${VCPU:-4} ))      # 2 nodes: system + sandbox
RATE=$(awk -v v="${VCPU:-4}" 'BEGIN { printf "%.2f-%.2f", 0.10 * v, 0.11 * v }')   # USD/hour for both nodes, approx.

offer() { offer_id; }
can_assign_roles() {     # role assignments (registry pull, Key Vault) need Owner or User Access Administrator
  az role assignment list --assignee "$ME" --all --include-inherited --include-groups \
    --query "[?(roleDefinitionName=='Owner' || roleDefinitionName=='User Access Administrator') && (scope=='/' || starts_with(scope,'/providers/Microsoft.Management/') || scope=='/subscriptions/$SUB' || scope=='/subscriptions/$SUB/resourceGroups/$RG')] | length(@)" -o tsv
}
vm_family() { echo "$FAMILY"; }
family_free() {          # free vCPUs in the quota family of $VM (e.g. standardDSv5Family)
  local fam; fam=$(vm_family)
  az vm list-usage --location "$LOC" --query "[?name.value=='$fam'].[limit,currentValue]" -o tsv | awk '{print $1-$2}'
}

check() {
  echo "== Azure CLI";      az version --query '"azure-cli"' -o tsv
  echo "   (Pod Sandboxing needs 2.80.0 or later; Cloud Shell is kept current)"
  echo "== Subscription";   az account show --query "{name:name, state:state, user:user.name}" -o table
  echo "== Offer type";     offer
  echo "== Your roles";     az role assignment list --assignee "$ME" --all --include-inherited --include-groups \
                              --query "[].{role:roleDefinitionName, scope:scope}" -o table
  echo "== vCPU quota in $LOC (the pilot needs $NEED_VCPU vCPUs for $VM)"
  az vm list-usage --location "$LOC" --query "[?contains(name.value,'cores') || contains(name.value,'DSv5') || contains(name.value,'DSv3')].{name:name.localizedValue, used:currentValue, limit:limit}" -o table
  echo "== Resource providers"
  for p in Microsoft.ContainerService Microsoft.ContainerRegistry Microsoft.KeyVault Microsoft.ManagedIdentity Microsoft.Storage; do
    printf '%-32s %s\n' "$p" "$(az provider show -n $p --query registrationState -o tsv)"; done
  echo "== Storage account key access (the work-area mount uses it; some organisations' Azure Policy forbids it)"
  az policy assignment list --query "[?contains(to_string(displayName),'shared key') || contains(to_string(displayName),'Shared Key')].displayName" -o tsv \
    | sed 's/^/   policy: /' || true
  echo "   (no lines above = no policy found that names shared-key access)"
  echo "== Verdict"; preflight report
  echo "Nothing was created or changed."
}

preflight() {            # report: print problems only; otherwise stop on them unless FORCE=1
  local problems=() o free
  o=$(offer)
  case "$o" in
    AzureForStudents*) problems+=("offer $o: student subscriptions usually lack the quota and permissions; use Pay-As-You-Go or a company subscription") ;;
    FreeTrial*) echo "Note: free trial - using 2 x $VM (4 vCPUs); the image is built inside the cluster (registry builds are blocked on free trials)." ;;
  esac
  [ "$(can_assign_roles)" -gt 0 ] || problems+=("you are not Owner or User Access Administrator on the subscription or $RG, so the registry and Key Vault role assignments would fail; ask an Owner to run deploy or to grant you one of those roles")
  free=$(family_free); free=${free:-0}
  [ "${free%.*}" -ge "$NEED_VCPU" ] || problems+=("only $free vCPUs free for $VM ($(vm_family)) in $LOC, the pilot needs $NEED_VCPU; request a quota increase or set LOC/VM")
  if [ ${#problems[@]} -eq 0 ]; then echo "OK: ready to deploy."; return 0; fi
  printf 'BLOCKED: %s\n' "${problems[@]}"
  [ "${1:-}" = report ] && return 0
  [ -n "$FORCE" ] || { echo "Nothing was created. (FORCE=1 overrides, at your own risk.)"; exit 1; }
}

CONFIRM=${CONFIRM:-}                # CONFIRM=yes answers the deploy question in advance (destroy always asks)
confirm() {
  if [ "$2" = yes ] && [ "$CONFIRM" = yes ]; then echo "$1 Confirmed in advance (CONFIRM=yes)."; return 0; fi
  read -r -p "$1 Type '$2' to continue: " a; [ "$a" = "$2" ] || { echo "Stopped; nothing changed."; exit 1; }
}
owned_rg() { [ "$(az group show -n "$RG" --query "tags.\"created-by\"" -o tsv 2>/dev/null)" = agent-mesh-pilot ]; }

deploy() {
  preflight
  if az group show -n "$RG" -o none 2>/dev/null && ! owned_rg; then
    echo "Resource group $RG already exists and was not created by this script; set RG to a new name."; exit 1; fi
  echo "This creates (or completes) resource group $RG in $LOC: registry $ACR, AKS $AKS (2 x $VM), storage $ST, Key Vault $KV."
  echo "Approximate cost while running: \$$RATE/hour for the 2 nodes, plus about \$1/day for storage and registry."
  echo "Stop the nodes any time with: $0 stop"
  confirm "" yes
  for p in Microsoft.ContainerService Microsoft.ContainerRegistry Microsoft.KeyVault Microsoft.ManagedIdentity Microsoft.Storage; do
    az provider register -n $p --wait >/dev/null; done
  az group create -n "$RG" -l "$LOC" --tags "$TAG" -o none

  echo "== Registry + image (built in Azure from this bundle; .dockerignore keeps everything else out)"
  az acr show -n "$ACR" -o none 2>/dev/null || az acr create -g "$RG" -n "$ACR" --sku Basic -o none
  BUILD_IN_CLUSTER=
  if az acr repository show -n "$ACR" --image agent-mesh:pilot -o none 2>/dev/null; then
    echo "  image agent-mesh:pilot already in the registry"
  elif [[ "$(offer)" == FreeTrial* ]]; then
    echo "  free trial: registry builds are blocked, so the image is built inside the cluster"
    BUILD_IN_CLUSTER=1
  elif ! az acr build -r "$ACR" -t agent-mesh:pilot -f deploy/docker/Dockerfile . -o none 2>/tmp/acr-build.err; then
    if grep -q TasksOperationsNotAllowed /tmp/acr-build.err; then
      echo "  registry builds are not allowed on this subscription (free trial); building inside the cluster instead"
      BUILD_IN_CLUSTER=1
    else
      cat /tmp/acr-build.err; exit 1
    fi
  fi

  echo "== AKS: system pool (mesh, SonarQube) + Pod Sandboxing pool (agent-run steps)"
  az aks show -g "$RG" -n "$AKS" -o none 2>/dev/null || \
    az aks create -g "$RG" -n "$AKS" --tier free --os-sku AzureLinux --nodepool-name system \
      --node-vm-size "$VM" --node-count 1 --network-plugin azure --network-plugin-mode overlay \
      --network-dataplane cilium --network-policy cilium --enable-oidc-issuer --enable-workload-identity \
      --attach-acr "$ACR" --generate-ssh-keys -o none
  if ! az aks nodepool show -g "$RG" --cluster-name "$AKS" -n sandbox -o none 2>/dev/null; then
    az aks nodepool add -g "$RG" --cluster-name "$AKS" -n sandbox --mode User --os-sku AzureLinux \
      --workload-runtime KataVmIsolation --node-vm-size "$VM" --node-count 1 \
      --node-taints sandbox=true:NoSchedule --labels mesh.acme.example/pool=sandbox -o none
    az aks update -g "$RG" -n "$AKS" --yes -o none     # lets the cluster pick up the sandboxing pool
  fi
  az aks get-credentials -g "$RG" -n "$AKS" --overwrite-existing
  az aks check-acr -g "$RG" -n "$AKS" --acr "$ACR.azurecr.io" >/dev/null 2>&1 || {
    echo "  (registry access not active yet; checking again in 60 s)"; sleep 60
    az aks check-acr -g "$RG" -n "$AKS" --acr "$ACR.azurecr.io" >/dev/null \
      || { echo "The cluster cannot pull from $ACR (role assignment missing?). Fix that, then re-run deploy."; exit 1; }; }
  if [ -n "$BUILD_IN_CLUSTER" ]; then build_in_cluster; fi

  echo "== Azure Files: one share for clones (mesh + step pods), one for the dependency cache"
  az storage account show -g "$RG" -n "$ST" -o none 2>/dev/null || \
    az storage account create -g "$RG" -n "$ST" -l "$LOC" --sku Standard_LRS --kind StorageV2 \
      --min-tls-version TLS1_2 --allow-blob-public-access false -o none
  for share in work deps; do
    az storage share-rm show -g "$RG" --storage-account "$ST" -n $share -o none 2>/dev/null || \
      az storage share-rm create -g "$RG" --storage-account "$ST" -n $share --quota 100 -o none
  done

  echo "== Key Vault + the mesh's identity (workload identity: no stored credential)"
  if ! az keyvault show -n "$KV" -o none 2>/dev/null; then
    if [ -n "$(az keyvault list-deleted --query "[?name=='$KV'].name" -o tsv)" ]; then
      az keyvault recover -n "$KV" -o none                # left soft-deleted by an earlier run
    else
      az keyvault create -g "$RG" -n "$KV" -l "$LOC" --enable-rbac-authorization true -o none
    fi
  fi
  KV_ID=$(az keyvault show -n "$KV" --query id -o tsv)
  az identity show -g "$RG" -n "$ID" -o none 2>/dev/null || az identity create -g "$RG" -n "$ID" -o none
  CLIENT_ID=$(az identity show -g "$RG" -n "$ID" --query clientId -o tsv)
  PRINCIPAL=$(az identity show -g "$RG" -n "$ID" --query principalId -o tsv)
  az role assignment create --assignee-object-id "$PRINCIPAL" --assignee-principal-type ServicePrincipal \
    --role "Key Vault Secrets Officer" --scope "$KV_ID" -o none   # the mesh stores per-project Sonar tokens
  az role assignment create --assignee-object-id "$ME" --assignee-principal-type User \
    --role "Key Vault Secrets Officer" --scope "$KV_ID" -o none   # you, for the `secrets` step
  ISSUER=$(az aks show -g "$RG" -n "$AKS" --query oidcIssuerProfile.issuerUrl -o tsv)
  az identity federated-credential show -g "$RG" --identity-name "$ID" -n agent-mesh -o none 2>/dev/null || \
    az identity federated-credential create -g "$RG" --identity-name "$ID" -n agent-mesh \
      --issuer "$ISSUER" --subject system:serviceaccount:agent-mesh:agent-mesh --audiences api://AzureADTokenExchange -o none

  echo "== SonarQube (in the cluster) and the mesh"
  kubectl apply -f deploy/k8s/sonarqube-pilot.yaml
  python3 deploy/azure/render_pilot.py --image "$ACR.azurecr.io/agent-mesh:pilot" \
    --vault-url "https://$KV.vault.azure.net" --client-id "$CLIENT_ID" --tenant-id "$(az account show --query tenantId -o tsv)" \
    --storage-account "$ST" --resource-group "$RG" --package-proxy "$PACKAGE_PROXY" > /tmp/agent-mesh-pilot.yaml
  kubectl apply -f /tmp/agent-mesh-pilot.yaml
  KEY=$(az storage account keys list -g "$RG" -n "$ST" --query "[0].value" -o tsv)
  for ns in agent-mesh agent-mesh-sandbox; do               # the key goes through a file descriptor, never argv
    kubectl -n $ns create secret generic azure-files --dry-run=client -o yaml \
      --from-env-file=<(printf 'azurestorageaccountname=%s\nazurestorageaccountkey=%s\n' "$ST" "$KEY") | kubectl apply -f - >/dev/null
  done
  unset KEY
  kubectl -n agent-mesh-sandbox wait --for=jsonpath='{.status.phase}'=Bound pvc --all --timeout=5m
  kubectl -n agent-mesh wait --for=jsonpath='{.status.phase}'=Bound pvc/agent-mesh-work --timeout=5m
  kubectl -n sonarqube rollout status deploy/sonarqube --timeout=15m
  if [ -z "$PACKAGE_PROXY" ]; then
    echo "Note: without PACKAGE_PROXY, dependency-download steps may reach any public HTTPS host (pilot relaxation)."
  fi
  cat <<EOF

Deployed. Next:
  1. $0 secrets          (new SonarQube admin password, Git token, model key - typed hidden)
  2. $0 sonar-setup      (agent identities and the org quality gate; tokens go straight to Key Vault)
  3. $0 attack           (isolation tests on this cluster)
  4. Tell Claude the pilot repos; their names go into the agent-mesh-config ConfigMap and the
     CronJobs are resumed with: kubectl -n agent-mesh patch cronjob agent-mesh-run -p '{"spec":{"suspend":false}}'
EOF
}

build_in_cluster() {     # Kaniko builds the image from this bundle on the system node and pushes it to the registry
  echo "== Building the image inside the cluster (Kaniko), about 5-10 minutes"
  local ctx=/tmp/agent-mesh-context.tgz token
  tar czf "$ctx" --exclude=__pycache__ requirements.txt mesh deploy/docker/Dockerfile deploy/docker/pysonar-wrapper.sh
  kubectl create namespace agent-mesh-build --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  kubectl -n agent-mesh-build create configmap build-context --from-file=context.tgz="$ctx" \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  # a registry token valid for about 3 hours, handed over through a file descriptor (never argv); deleted after
  token=$(az acr login -n "$ACR" --expose-token --query accessToken -o tsv 2>/dev/null)
  kubectl -n agent-mesh-build create secret generic registry-push --dry-run=client -o yaml \
    --from-file=config.json=<(printf '{"auths":{"%s.azurecr.io":{"auth":"%s"}}}' "$ACR" \
      "$(printf '00000000-0000-0000-0000-000000000000:%s' "$token" | base64 -w0)") | kubectl apply -f - >/dev/null
  unset token
  kubectl -n agent-mesh-build delete job build-agent-mesh --ignore-not-found >/dev/null
  sed "s#__ACR__#$ACR#" deploy/azure/build-job.yaml | kubectl apply -f - >/dev/null
  if kubectl -n agent-mesh-build wait --for=condition=complete job/build-agent-mesh --timeout=40m; then
    echo "  image built and pushed: $ACR.azurecr.io/agent-mesh:pilot"
    kubectl delete namespace agent-mesh-build --wait=false >/dev/null
  else
    kubectl -n agent-mesh-build logs job/build-agent-mesh --tail=30 || true
    kubectl -n agent-mesh-build delete secret registry-push >/dev/null || true
    echo "The in-cluster image build failed (log above). Re-run deploy after fixing it."; exit 1
  fi
}

kv_set() {               # kv_set NAME, value on stdin; retries while a fresh role assignment propagates
  local v try err; v=$(cat)
  for try in 1 2 3; do
    err=$(printf '%s' "$v" | az keyvault secret set --vault-name "$KV" -n "$1" --file /dev/stdin -o none 2>&1) && return 0
    case "$err" in *Forbidden*|*403*) ;; *) echo "  error: $(printf '%s' "$err" | tail -1)"; return 1 ;; esac
    if [ $try -lt 3 ]; then echo "  (waiting 60 s for Key Vault access to take effect)"; sleep 60; fi
  done
  echo "  error: $(printf '%s' "$err" | tail -1)"
  return 1
}

secrets() {
  local v name
  echo "Values are read without echo and go straight to Key Vault $KV (or SonarQube); leave one empty to skip it."
  read -r -s -p "new SonarQube admin password (12+ characters; replaces admin/admin): " v; echo
  if [ -n "$v" ]; then
    if printf '%s' "$v" | python3 deploy/azure/sonar_setup.py --set-admin-password && printf '%s' "$v" | kv_set sonar-admin-password
    then echo "  SonarQube admin password set and stored"; else echo "  FAILED: SonarQube admin password"; fi
  fi
  for name in scm-token llm-api-key; do
    read -r -s -p "$name: " v; echo
    [ -z "$v" ] && continue
    if printf '%s' "$v" | kv_set "$name"; then echo "  stored $name"
    else echo "  FAILED: $name (check you have Key Vault Secrets Officer on $KV)"; fi
  done
  unset v
}

case "${1:-}" in
  check) check ;;
  deploy) deploy ;;
  secrets) secrets ;;
  sonar-setup) python3 deploy/azure/sonar_setup.py "https://$KV.vault.azure.net" ;;
  attack) kubectl -n agent-mesh-sandbox wait --for=jsonpath='{.status.phase}'=Bound pvc --all --timeout=2m >/dev/null
          python3 deploy/azure/attack_tests.py ;;
  stop) az aks stop -g "$RG" -n "$AKS" && echo "Stopped. VM billing has stopped." ;;
  start) az aks start -g "$RG" -n "$AKS" && az aks get-credentials -g "$RG" -n "$AKS" --overwrite-existing ;;
  destroy)
    owned_rg || { echo "$RG was not created by this script (no created-by=agent-mesh-pilot tag); not deleting it."; exit 1; }
    confirm "This deletes resource group $RG and everything in it, including Key Vault $KV (purged)." "$RG"
    if az keyvault show -n "$KV" -o none 2>/dev/null; then az keyvault delete -n "$KV" -o none; fi
    az keyvault purge -n "$KV" -o none 2>/dev/null || true   # frees the name for a later deploy
    az group delete -n "$RG" --yes ;;
  *) sed -n '2,11p' "$0"; exit 1 ;;
esac
