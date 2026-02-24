#!/bin/sh
# uninstall.sh - Clean uninstaller for GitOps Platform
# Usage: ./uninstall.sh [--force]
set -e

# Colors (POSIX-compliant)
if [ -t 1 ]; then
    RED='\033[0;31m' GREEN='\033[0;32m' YELLOW='\033[1;33m'
    BLUE='\033[0;34m' CYAN='\033[0;36m' BOLD='\033[1m' NC='\033[0m'
else RED='' GREEN='' YELLOW='' BLUE='' CYAN='' BOLD='' NC=''; fi

info()    { printf "${BLUE}[INFO]${NC} %s\n" "$1"; }
success() { printf "${GREEN}[OK]${NC} %s\n" "$1"; }
warn()    { printf "${YELLOW}[WARN]${NC} %s\n" "$1"; }
step()    { printf "\n${CYAN}==>${NC} ${BOLD}%s${NC}\n" "$1"; }

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CLUSTER_NAME="gitops-local"
FORCE="${FORCE:-false}"

check_cmd() { command -v "$1" >/dev/null 2>&1; }
get_compose_cmd() { check_cmd docker-compose && echo "docker-compose" || echo "docker compose"; }
confirm() { [ "$FORCE" = "true" ] && return 0; printf "%s [y/N]: " "$1"; read -r r; case "$r" in [Yy]*) return 0 ;; *) return 1 ;; esac; }

stop_compose() {
    step "Stopping Docker Compose"
    COMPOSE_CMD=$(get_compose_cmd)
    [ -f "$SCRIPT_DIR/local-dev/docker-compose.yaml" ] || { info "No compose file"; return 0; }
    cd "$SCRIPT_DIR/local-dev"
    $COMPOSE_CMD -f docker-compose.yaml down --remove-orphans 2>/dev/null || true
    success "Services stopped"
}

delete_cluster() {
    step "Removing Kind cluster"
    check_cmd kind || { info "Kind not installed"; return 0; }
    if kind get clusters 2>/dev/null | grep -q "^${CLUSTER_NAME}$"; then
        kind delete cluster --name "$CLUSTER_NAME"
        success "Cluster deleted"
    else info "Cluster not found"; fi
    docker network disconnect kind kind-registry 2>/dev/null || true
}

remove_volumes() {
    step "Removing Docker volumes"
    check_cmd docker || return 0
    vols="gitops-postgres-data gitops-redis-data gitops-localstack-data gitops-prometheus-data gitops-grafana-data gitops-registry-data"
    existing=""
    for v in $vols; do docker volume inspect "$v" >/dev/null 2>&1 && existing="$existing $v"; done
    [ -z "$existing" ] && { info "No volumes found"; return 0; }
    if confirm "Remove volumes?$existing"; then
        for v in $existing; do docker volume rm "$v" 2>/dev/null && success "Removed $v" || warn "Failed $v"; done
    else info "Skipped volumes"; fi
}

remove_images() {
    step "Removing Docker images"
    check_cmd docker || return 0
    imgs=$(docker images --format "{{.Repository}}:{{.Tag}}" 2>/dev/null | grep "localhost:5001/" || true)
    [ -z "$imgs" ] && { info "No local images"; return 0; }
    if confirm "Remove local images?"; then
        echo "$imgs" | while read -r i; do docker rmi "$i" 2>/dev/null && success "Removed $i" || true; done
    else info "Skipped images"; fi
}

cleanup_hosts() {
    step "Cleaning /etc/hosts"
    patterns="api.local.gitops.dev grafana.local.gitops.dev prometheus.local.gitops.dev order.local.gitops.dev notification.local.gitops.dev"
    found=false
    for p in $patterns; do grep -q "$p" /etc/hosts 2>/dev/null && found=true && break; done
    [ "$found" = "false" ] && { info "No entries found"; return 0; }
    if confirm "Remove /etc/hosts entries? (sudo)"; then
        sudo cp /etc/hosts "/etc/hosts.bak.$(date +%Y%m%d%H%M%S)"
        for p in $patterns; do
            case "$(uname)" in Darwin) sudo sed -i '' "/$p/d" /etc/hosts ;; *) sudo sed -i "/$p/d" /etc/hosts ;; esac
        done 2>/dev/null
        success "Hosts cleaned"
    else info "Skipped hosts"; fi
}

cleanup_configs() {
    step "Removing config dirs"
    dirs="$SCRIPT_DIR/local-dev/prometheus $SCRIPT_DIR/local-dev/grafana"
    existing=""
    for d in $dirs; do [ -d "$d" ] && existing="$existing $d"; done
    [ -z "$existing" ] && { info "No configs"; return 0; }
    if confirm "Remove configs?$existing"; then
        for d in $existing; do rm -rf "$d" && success "Removed $d"; done
    else info "Skipped configs"; fi
    rm -rf /tmp/kind-registry 2>/dev/null || true
}

main() {
    case "${1:-}" in
        --force|-f) FORCE="true" ;;
        --help|-h) printf "Usage: %s [--force|--help]\n  --force  Skip confirmations\n" "$0"; exit 0 ;;
        "") ;;
        *) printf "${RED}Unknown: %s${NC}\n" "$1"; exit 1 ;;
    esac

    printf "\n${BOLD}${RED}GitOps Platform Uninstaller${NC}\n\n"
    printf "Will remove: Compose services, Kind cluster, volumes, images, /etc/hosts, configs\n\n"
    [ "$FORCE" != "true" ] && { confirm "Proceed?" || { info "Cancelled"; exit 0; }; }

    stop_compose
    delete_cluster
    remove_volumes
    remove_images
    cleanup_hosts
    cleanup_configs

    printf "\n${BOLD}${GREEN}Uninstall complete!${NC}\n"
    printf "Reinstall: ${CYAN}$SCRIPT_DIR/install.sh${NC}\n\n"
}

main "$@"
