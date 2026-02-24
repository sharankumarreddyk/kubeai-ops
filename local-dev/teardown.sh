#!/usr/bin/env bash
# teardown.sh - Cleanup script for local development environment
# This script removes all local development resources including:
# - Kind Kubernetes cluster
# - Docker Compose services
# - Docker volumes (optional)
# - /etc/hosts entries

set -euo pipefail

# =====================================================
# Configuration
# =====================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLUSTER_NAME="gitops-local"

# Host entries to remove
HOSTS_PATTERNS=(
    "api.local.gitops.dev"
    "grafana.local.gitops.dev"
    "prometheus.local.gitops.dev"
    "order.local.gitops.dev"
    "notification.local.gitops.dev"
)

# =====================================================
# Colors and Output Functions
# =====================================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m' # No Color

print_header() {
    echo ""
    echo -e "${BOLD}${RED}╔════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BOLD}${RED}║${NC} ${BOLD}$1${NC}"
    echo -e "${BOLD}${RED}╚════════════════════════════════════════════════════════════╝${NC}"
}

print_step() {
    echo -e "${CYAN}▶${NC} $1"
}

print_success() {
    echo -e "${GREEN}✔${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

print_error() {
    echo -e "${RED}✖${NC} $1"
}

print_info() {
    echo -e "${MAGENTA}ℹ${NC} $1"
}

# =====================================================
# Command Detection
# =====================================================

detect_compose_command() {
    if command -v docker-compose &> /dev/null; then
        COMPOSE_CMD="docker-compose"
    elif docker compose version &> /dev/null; then
        COMPOSE_CMD="docker compose"
    else
        print_warning "Docker Compose not found, skipping container cleanup"
        COMPOSE_CMD=""
    fi
}

# =====================================================
# Cleanup Functions
# =====================================================

delete_kind_cluster() {
    print_header "Deleting Kind Cluster"

    if ! command -v kind &> /dev/null; then
        print_warning "Kind not found, skipping cluster deletion"
        return 0
    fi

    if kind get clusters 2>/dev/null | grep -q "^${CLUSTER_NAME}$"; then
        print_step "Deleting Kind cluster '${CLUSTER_NAME}'..."
        kind delete cluster --name "${CLUSTER_NAME}"
        print_success "Kind cluster deleted!"
    else
        print_info "Kind cluster '${CLUSTER_NAME}' does not exist"
    fi

    # Clean up registry network connection
    print_step "Disconnecting registry from Kind network..."
    docker network disconnect kind kind-registry 2>/dev/null || true

    # Clean up local registry mount
    if [ -d "/tmp/kind-registry" ]; then
        print_step "Cleaning up registry mount directory..."
        rm -rf /tmp/kind-registry
    fi
}

stop_docker_services() {
    print_header "Stopping Docker Compose Services"

    if [ -z "${COMPOSE_CMD}" ]; then
        return 0
    fi

    cd "${SCRIPT_DIR}"

    if [ -f "docker-compose.yaml" ]; then
        print_step "Stopping Docker Compose services..."
        ${COMPOSE_CMD} -f docker-compose.yaml down --remove-orphans
        print_success "Docker Compose services stopped!"
    else
        print_warning "docker-compose.yaml not found"
    fi
}

remove_volumes() {
    print_header "Removing Docker Volumes"

    local volumes=(
        "gitops-postgres-data"
        "gitops-redis-data"
        "gitops-localstack-data"
        "gitops-prometheus-data"
        "gitops-grafana-data"
        "gitops-registry-data"
    )

    # Check which volumes exist
    local existing_volumes=()
    for vol in "${volumes[@]}"; do
        if docker volume inspect "$vol" &>/dev/null; then
            existing_volumes+=("$vol")
        fi
    done

    if [ ${#existing_volumes[@]} -eq 0 ]; then
        print_info "No volumes to remove"
        return 0
    fi

    print_info "The following volumes will be removed:"
    for vol in "${existing_volumes[@]}"; do
        echo "    - ${vol}"
    done
    echo ""

    print_warning "This will permanently delete all data in these volumes!"
    read -p "  Are you sure you want to remove these volumes? (y/N) " -n 1 -r
    echo

    if [[ $REPLY =~ ^[Yy]$ ]]; then
        for vol in "${existing_volumes[@]}"; do
            print_step "Removing volume '${vol}'..."
            docker volume rm "$vol" 2>/dev/null || print_warning "Could not remove ${vol}"
        done
        print_success "Volumes removed!"
    else
        print_info "Skipping volume removal"
    fi
}

cleanup_hosts() {
    print_header "Cleaning up /etc/hosts"

    # Check if any entries exist
    local has_entries=false
    for pattern in "${HOSTS_PATTERNS[@]}"; do
        if grep -q "${pattern}" /etc/hosts 2>/dev/null; then
            has_entries=true
            break
        fi
    done

    if [ "$has_entries" = false ]; then
        print_info "No matching entries found in /etc/hosts"
        return 0
    fi

    print_info "The following entries will be removed from /etc/hosts:"
    for pattern in "${HOSTS_PATTERNS[@]}"; do
        grep "${pattern}" /etc/hosts 2>/dev/null | while read -r line; do
            echo "    ${line}"
        done
    done
    echo ""

    read -p "  Do you want to remove these entries? (requires sudo) (y/N) " -n 1 -r
    echo

    if [[ $REPLY =~ ^[Yy]$ ]]; then
        print_step "Removing entries from /etc/hosts..."

        # Backup hosts file
        sudo cp /etc/hosts /etc/hosts.backup.$(date +%Y%m%d%H%M%S)

        for pattern in "${HOSTS_PATTERNS[@]}"; do
            # Use different sed syntax based on OS
            if [[ "$OSTYPE" == "darwin"* ]]; then
                sudo sed -i '' "/${pattern}/d" /etc/hosts
            else
                sudo sed -i "/${pattern}/d" /etc/hosts
            fi
        done

        print_success "Hosts file cleaned up!"
    else
        print_info "Skipping hosts file cleanup"
    fi
}

cleanup_docker_images() {
    print_header "Cleaning up Docker Images"

    # Find local service images
    local images=$(docker images --format "{{.Repository}}:{{.Tag}}" | grep "localhost:5001/" || true)

    if [ -z "$images" ]; then
        print_info "No local service images found"
        return 0
    fi

    print_info "The following images can be removed:"
    echo "$images" | while read -r img; do
        echo "    - ${img}"
    done
    echo ""

    read -p "  Do you want to remove these images? (y/N) " -n 1 -r
    echo

    if [[ $REPLY =~ ^[Yy]$ ]]; then
        print_step "Removing local service images..."
        echo "$images" | xargs -r docker rmi 2>/dev/null || true
        print_success "Images removed!"
    else
        print_info "Skipping image removal"
    fi
}

cleanup_config_dirs() {
    print_header "Cleaning up Configuration Directories"

    local dirs=(
        "${SCRIPT_DIR}/prometheus"
        "${SCRIPT_DIR}/grafana"
    )

    local existing_dirs=()
    for dir in "${dirs[@]}"; do
        if [ -d "$dir" ]; then
            existing_dirs+=("$dir")
        fi
    done

    if [ ${#existing_dirs[@]} -eq 0 ]; then
        print_info "No configuration directories to clean"
        return 0
    fi

    print_info "The following directories will be removed:"
    for dir in "${existing_dirs[@]}"; do
        echo "    - ${dir}"
    done
    echo ""

    read -p "  Do you want to remove these directories? (y/N) " -n 1 -r
    echo

    if [[ $REPLY =~ ^[Yy]$ ]]; then
        for dir in "${existing_dirs[@]}"; do
            print_step "Removing '${dir}'..."
            rm -rf "$dir"
        done
        print_success "Configuration directories removed!"
    else
        print_info "Skipping directory cleanup"
    fi
}

# =====================================================
# Main
# =====================================================

main() {
    echo ""
    echo -e "${BOLD}${RED}╔════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BOLD}${RED}║     GitOps Platform - Teardown Local Environment           ║${NC}"
    echo -e "${BOLD}${RED}╚════════════════════════════════════════════════════════════╝${NC}"
    echo ""

    print_warning "This will tear down the local development environment!"
    echo ""
    read -p "Are you sure you want to continue? (y/N) " -n 1 -r
    echo

    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_info "Teardown cancelled"
        exit 0
    fi

    # Track start time
    local start_time=$(date +%s)

    # Detect compose command
    detect_compose_command

    # Run teardown steps
    delete_kind_cluster
    stop_docker_services
    remove_volumes
    cleanup_hosts
    cleanup_docker_images
    cleanup_config_dirs

    # Calculate elapsed time
    local end_time=$(date +%s)
    local elapsed=$((end_time - start_time))

    print_header "Teardown Complete"
    echo ""
    echo -e "${GREEN}${BOLD}Environment torn down in ${elapsed}s!${NC}"
    echo ""
    print_info "To set up again, run: ${CYAN}./setup.sh${NC}"
    echo ""
}

# Handle command line arguments
case "${1:-}" in
    --force|-f)
        # Skip confirmations
        export REPLY="y"
        ;;
    --help|-h)
        echo "Usage: $0 [OPTIONS]"
        echo ""
        echo "Options:"
        echo "  -f, --force    Skip all confirmation prompts"
        echo "  -h, --help     Show this help message"
        exit 0
        ;;
esac

# Run main function
main "$@"
