"""Renders deploy/k8s/agent-mesh.yaml for the AKS pilot and prints it (aks-pilot.sh deploy applies it).

Changes from the generic manifest:
  - sandbox steps use AKS Pod Sandboxing (runtimeClass kata-vm-isolation) on the tainted `sandbox` node pool
  - secrets come from Azure Key Vault through workload identity (no stored credential)
  - the image is the one built in the pilot's registry; CronJobs start suspended until pilot repos are named
  - storage: one Azure Files share for clones, mounted by the mesh and (by subPath) by each step pod in the
    other namespace through two static volumes; a second share for the dependency cache
  - egress: the mesh and, without a package proxy, the `packages` steps may reach public HTTPS (443) only -
    never private ranges, the cluster, Azure's platform address 168.63.129.16 or the metadata endpoint
    169.254.169.254. With PACKAGE_PROXY set, `packages` steps reach only that proxy (the production design).
    Under Cilium the API server is an entity, not an IP, so the mesh gets an explicit rule to reach it.
"""
import argparse
import os

import yaml

# keep multi-line strings (the mesh config) as readable `|` blocks in the output
yaml.SafeDumper.add_representer(str, lambda d, v: d.represent_scalar("tag:yaml.org,2002:str", v,
                                                                       style="|" if "\n" in v else None))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NOT_PRIVATE = {"cidr": "0.0.0.0/0", "except": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
                                                "100.64.0.0/10", "127.0.0.0/8", "168.63.129.16/32"]}
MOUNT_OPTS = ["dir_mode=0777", "file_mode=0777", "uid=0", "gid=0", "mfsymlinks", "cache=strict", "nosharesock",
              "actimeo=30"]


def static_volume(name, ns, claim, share, size, a):
    """A PV for one namespace's claim on an existing Azure Files share (several PVs may point at one share)."""
    return {"apiVersion": "v1", "kind": "PersistentVolume", "metadata": {"name": name},
            "spec": {"capacity": {"storage": size}, "accessModes": ["ReadWriteMany"],
                     "persistentVolumeReclaimPolicy": "Retain", "storageClassName": "", "mountOptions": MOUNT_OPTS,
                     "claimRef": {"namespace": ns, "name": claim},
                     "csi": {"driver": "file.csi.azure.com", "volumeHandle": "%s#%s#%s#%s" % (
                         a.resource_group, a.storage_account, share, ns),
                             "volumeAttributes": {"resourceGroup": a.resource_group, "storageAccount": a.storage_account,
                                                  "shareName": share},
                             "nodeStageSecretRef": {"name": "azure-files", "namespace": ns}}}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--vault-url", required=True)
    ap.add_argument("--client-id", required=True)
    ap.add_argument("--tenant-id", required=True)
    ap.add_argument("--package-proxy", default="")
    ap.add_argument("--storage-account", required=True)
    ap.add_argument("--resource-group", required=True)
    a = ap.parse_args()
    docs = [d for d in yaml.safe_load_all(open(os.path.join(ROOT, "deploy/k8s/agent-mesh.yaml"))) if d]
    out = []
    for d in docs:
        kind, name = d["kind"], d["metadata"]["name"]
        if kind == "RuntimeClass":
            continue                                   # AKS provides kata-vm-isolation itself
        if kind == "ConfigMap" and name == "agent-mesh-config":
            cfg = yaml.safe_load(d["data"]["mesh.yaml"])
            cfg["environment"] = "aks-pilot"
            cfg["vault"] = {"kind": "azure_key_vault", "vault_url": a.vault_url}
            cfg["scm"] = {"kind": "github", "owner": "SET-WHEN-PILOT-REPOS-ARE-CHOSEN", "repos": []}
            cfg["llm"] = {"provider": "anthropic", "model": "claude-sonnet-5-5", "base_url": "https://api.anthropic.com",
                          "api_key_secret": "llm-api-key", "allowed_hosts": ["api.anthropic.com"],
                          "max_tokens_per_run": 1000000}
            cfg["sandbox"].update({"image": a.image, "runtime_class": "kata-vm-isolation",
                                   "node_selector": {"mesh.acme.example/pool": "sandbox"},
                                   "tolerations": [{"key": "sandbox", "operator": "Equal", "value": "true",
                                                    "effect": "NoSchedule"}]})
            d["data"]["mesh.yaml"] = yaml.safe_dump(cfg, sort_keys=False)
        if kind == "ServiceAccount" and name == "agent-mesh":
            d["metadata"].setdefault("annotations", {}).update({"azure.workload.identity/client-id": a.client_id,
                                                                "azure.workload.identity/tenant-id": a.tenant_id})
        if kind == "CronJob":
            d["spec"]["suspend"] = True
            tmpl = d["spec"]["jobTemplate"]["spec"]["template"]
            tmpl.setdefault("metadata", {}).setdefault("labels", {})["azure.workload.identity/use"] = "true"
            for c in tmpl["spec"]["containers"]:
                c["image"] = a.image
                c.pop("envFrom", None)                   # secrets come from Key Vault now
        if kind == "PersistentVolumeClaim" and name in ("agent-mesh-work", "agent-mesh-deps-cache"):
            ns = d["metadata"]["namespace"]
            share = "work" if name == "agent-mesh-work" else "deps"
            pv = "%s-%s" % (name, ns)
            size = d["spec"]["resources"]["requests"]["storage"]
            out.append(static_volume(pv, ns, name, share, size, a))
            d["spec"]["storageClassName"] = ""
            d["spec"]["volumeName"] = pv
        if kind == "NetworkPolicy":
            for rule in d["spec"].get("egress", []):
                for peer in rule.get("to", []):
                    if "ipBlock" in peer:                # the mesh: public HTTPS (Git host, model API, Key Vault)
                        peer["ipBlock"] = dict(NOT_PRIVATE)
                        rule["ports"] = [{"protocol": "TCP", "port": 443}]
                if name == "egress-packages" and any("namespaceSelector" in p and "podSelector" in p and
                                                     p["namespaceSelector"]["matchLabels"].get(
                                                         "kubernetes.io/metadata.name") == "artifacts"
                                                     for p in rule.get("to", [])):
                    if a.package_proxy:
                        ns, app = a.package_proxy.split("/")
                        rule["to"] = [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": ns}},
                                       "podSelector": {"matchLabels": {"app.kubernetes.io/name": app}}}]
                    else:                                # pilot relaxation, stated in the results
                        rule["to"] = [{"ipBlock": dict(NOT_PRIVATE)}]
                        rule["ports"] = [{"protocol": "TCP", "port": 443}]
        out.append(d)
    out.append({"apiVersion": "cilium.io/v2", "kind": "CiliumNetworkPolicy",
                "metadata": {"name": "agent-mesh-to-apiserver", "namespace": "agent-mesh"},
                "spec": {"endpointSelector": {"matchLabels": {"app": "agent-mesh"}},
                         "egress": [{"toEntities": ["kube-apiserver"]}]}})
    print(yaml.safe_dump_all(out, sort_keys=False))


if __name__ == "__main__":
    main()
