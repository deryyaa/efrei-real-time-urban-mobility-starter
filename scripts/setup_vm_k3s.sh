#!/usr/bin/env bash
# =============================================================================
# Installation rapide de la VM Ubuntu Linux (rôle serveur distant K3s)
# Prérequis VM : Ubuntu 22.04/24.04 LTS, >= 4 vCPU, >= 8 Go RAM, 30 Go disque
# Exécution : bash scripts/setup_vm_k3s.sh
# =============================================================================
set -euo pipefail

echo "=== 1. Mise à jour système et installation des outils de base ==="
sudo apt-get update
sudo apt-get install -y curl ca-certificates git openssh-server jq

echo "=== 2. Activation du service SSH ==="
sudo systemctl enable --now ssh

echo "=== 3. Installation de K3s (Kubernetes léger) ==="
if ! command -v k3s >/dev/null 2>&1; then
  curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="--write-kubeconfig-mode 644" sh -
else
  echo "K3s est déjà installé."
fi

echo "=== 4. Configuration de kubectl pour l'utilisateur courant (${USER}) ==="
mkdir -p "${HOME}/.kube"
sudo cp /etc/rancher/k3s/k3s.yaml "${HOME}/.kube/config"
sudo chown "$(id -u):$(id -g)" "${HOME}/.kube/config"
chmod 600 "${HOME}/.kube/config"

echo "=== 5. Vérification du cluster K3s ==="
kubectl get nodes -o wide

VM_IP=$(hostname -I | awk '{print $1}')
echo ""
echo "============================================================================="
echo "  VM Linux K3s prête !"
echo "  IP de la VM : ${VM_IP}"
echo "  Prochaine étape : créer le Secret Kubernetes 'mobility-secrets' (hors Git) :"
echo ""
echo "    kubectl create namespace urban-mobility --dry-run=client -o yaml | kubectl apply -f -"
echo "    kubectl create secret generic mobility-secrets \\"
echo "      -n urban-mobility \\"
echo "      --from-literal=POSTGRES_PASSWORD='<MOT_DE_PASSE_FORT>' \\"
echo "      --from-literal=GF_SECURITY_ADMIN_PASSWORD='<MOT_DE_PASSE_GRAFANA>' \\"
echo "      --dry-run=client -o yaml | kubectl apply -f -"
echo "============================================================================="
