#!/bin/sh
# install.sh - One-liner installer for GitOps Platform
# Usage: curl -fsSL https://raw.githubusercontent.com/sharankumarreddyk/kubeai-ops/main/install.sh | sh
#    Or: ./install.sh [--demo|--full]
set -e

# Colors (POSIX-compliant, disabled for non-TTY)
if [ -t 1 ]; then
    RED='\033[0;31m' GREEN='\033[0;32m' YELLOW='\033[1;33m'
    BLUE='\033[0;34m' CYAN='\033[0;36m' BOLD='\033[1m' NC='\033[0m'
else RED='' GREEN='' YELLOW='' BLUE='' CYAN='' BOLD='' NC=''; fi

info()    { printf "${BLUE}[INFO]${NC} %s\n" "$1"; }
success() { printf "${GREEN}[OK]${NC} %s\n" "$1"; }
warn()    { printf "${YELLOW}[WARN]${NC} %s\n" "$1"; }
error()   { printf "${RED}[ERROR]${NC} %s\n" "$1"; exit 1; }
step()    { printf "\n${CYAN}==>${NC} ${BOLD}%s${NC}\n" "$1"; }

# Configuration
REPO_URL="${GITOPS_REPO_URL:-https://github.com/sharankumarreddyk/kubeai-ops.git}"
INSTALL_DIR="${GITOPS_INSTALL_DIR:-$HOME/gitops-platform}"
CLUSTER_NAME="gitops-local"

check_cmd() { command -v "$1" >/dev/null 2>&1; }
get_compose_cmd() { check_cmd docker-compose && echo "docker-compose" || echo "docker compose"; }

check_dependencies() {
    step "Checking dependencies"
    local missing="" mode="$1"
    # Docker
    if ! check_cmd docker; then missing="$missing docker"
    elif ! docker info >/dev/null 2>&1; then error "Docker not running. Please start Docker."
    else success "Docker $(docker --version | cut -d' ' -f3 | tr -d ',')"; fi
    # Docker Compose
    if check_cmd docker-compose || docker compose version >/dev/null 2>&1; then
        success "Docker Compose available"
    else missing="$missing docker-compose"; fi
    # Full mode extras
    if [ "$mode" = "full" ]; then
        check_cmd kubectl && success "kubectl installed" || missing="$missing kubectl"
        check_cmd kind && success "kind installed" || missing="$missing kind"
        check_cmd helm && success "helm installed" || missing="$missing helm"
    fi
    [ -n "$missing" ] && error "Missing:$missing - See https://github.com/sharankumarreddyk/kubeai-ops#prerequisites"
}

ensure_repo() {
    step "Setting up repository"
    # Use current dir if valid
    if [ -f "./local-dev/docker-compose.yaml" ]; then
        INSTALL_DIR="$(pwd)"; success "Using: $INSTALL_DIR"; return 0; fi
    # Use existing install
    if [ -d "$INSTALL_DIR" ] && [ -f "$INSTALL_DIR/local-dev/docker-compose.yaml" ]; then
        success "Found: $INSTALL_DIR"; return 0; fi
    # Clone
    check_cmd git || error "Git required. Clone manually: git clone $REPO_URL $INSTALL_DIR"
    info "Cloning to $INSTALL_DIR..."
    git clone --depth 1 "$REPO_URL" "$INSTALL_DIR" || error "Clone failed"
    success "Repository cloned"
}

install_demo() {
    step "Installing Demo Mode (Docker Compose)"
    cd "$INSTALL_DIR/local-dev"
    COMPOSE_CMD=$(get_compose_cmd)
    mkdir -p prometheus grafana/provisioning/datasources
    # Prometheus config
    [ -f prometheus/prometheus.yml ] || printf '%s\n' \
        "global:" "  scrape_interval: 15s" "scrape_configs:" \
        "  - job_name: prometheus" "    static_configs:" \
        "      - targets: ['localhost:9090']" > prometheus/prometheus.yml
    # Grafana datasource
    [ -f grafana/provisioning/datasources/datasources.yml ] || printf '%s\n' \
        "apiVersion: 1" "datasources:" "  - name: Prometheus" "    type: prometheus" \
        "    access: proxy" "    url: http://prometheus:9090" \
        "    isDefault: true" > grafana/provisioning/datasources/datasources.yml
    info "Starting services..."
    $COMPOSE_CMD -f docker-compose.yaml up -d
    info "Waiting for services..." && sleep 8
    attempts=0; while [ $attempts -lt 20 ]; do
        docker ps --filter "name=gitops-" --filter "health=healthy" 2>/dev/null | grep -q gitops && break
        attempts=$((attempts + 1)); sleep 2
    done
    success "Demo environment ready!"
}

install_full() {
    step "Installing Full Platform (Kind + K8s)"
    install_demo
    step "Setting up Kubernetes"
    if kind get clusters 2>/dev/null | grep -q "^${CLUSTER_NAME}$"; then
        warn "Cluster '$CLUSTER_NAME' exists, reusing"
    else
        info "Creating Kind cluster..."
        kind create cluster --config "$INSTALL_DIR/local-dev/kind-config.yaml" --name "$CLUSTER_NAME"
        success "Cluster created"
    fi
    step "Installing ingress"
    helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx 2>/dev/null || true
    helm repo update >/dev/null 2>&1
    helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
        --namespace ingress-nginx --create-namespace \
        --set controller.hostPort.enabled=true --set controller.service.type=NodePort \
        --set controller.watchIngressWithoutClass=true \
        --set controller.admissionWebhooks.enabled=false --wait --timeout 180s >/dev/null 2>&1
    success "Ingress installed"
    for ns in development monitoring; do
        kubectl create namespace "$ns" --dry-run=client -o yaml 2>/dev/null | kubectl apply -f - >/dev/null 2>&1
    done
    [ -d "$INSTALL_DIR/kubernetes/overlays/local" ] && \
        kubectl apply -k "$INSTALL_DIR/kubernetes/overlays/local" 2>/dev/null || true
    success "Full platform ready!"
}

print_urls() {
    printf "\n${BOLD}${GREEN}=== Installation Complete! ===${NC}\n\n"
    printf "${BOLD}Services:${NC}\n"
    printf "  ${GREEN}Grafana:${NC}      http://localhost:3000  (admin/admin)\n"
    printf "  ${GREEN}Prometheus:${NC}   http://localhost:9090\n"
    printf "  ${GREEN}PostgreSQL:${NC}   localhost:5432 (postgres/postgres)\n"
    printf "  ${GREEN}Redis:${NC}        localhost:6379\n"
    printf "  ${GREEN}LocalStack:${NC}   http://localhost:4566\n"
    [ "$1" = "full" ] && printf "\n${BOLD}Kubernetes:${NC}\n  ${GREEN}Context:${NC} kind-${CLUSTER_NAME}\n"
    printf "\n${BOLD}Quick commands:${NC}\n"
    printf "  cd $INSTALL_DIR/local-dev && make logs\n"
    printf "  $INSTALL_DIR/uninstall.sh  # to remove\n\n"
}

select_mode() {
    printf "\n${BOLD}${BLUE}GitOps Platform Installer${NC}\n\n"
    printf "Select mode:\n  ${CYAN}1)${NC} Demo  (Docker Compose only)\n  ${CYAN}2)${NC} Full  (Kind + K8s)\n  ${CYAN}q)${NC} Quit\n\n"
    printf "Choice [1/2/q]: "; read -r choice
    case "$choice" in 1|demo) echo "demo" ;; 2|full) echo "full" ;; q|Q) echo "quit" ;; *) echo "demo" ;; esac
}

main() {
    case "${1:-}" in
        --demo|-d) mode="demo" ;;
        --full|-f) mode="full" ;;
        --help|-h) printf "Usage: %s [--demo|--full|--help]\n  --demo  Docker Compose only\n  --full  Kind + K8s stack\n" "$0"; exit 0 ;;
        "") mode=$(select_mode) ;;
        *) error "Unknown: $1. Use --help" ;;
    esac
    [ "$mode" = "quit" ] && { info "Cancelled"; exit 0; }
    printf "\n"; step "GitOps Platform ($mode mode)"
    check_dependencies "$mode"
    ensure_repo
    case "$mode" in demo) install_demo ;; full) install_full ;; esac
    print_urls "$mode"
}

main "$@"
