#!/usr/bin/env bash
# setup.sh - One-command local development environment setup
# This script sets up the complete local development stack including:
# - Kind Kubernetes cluster
# - Docker Compose services (PostgreSQL, Redis, LocalStack, Prometheus, Grafana)
# - Ingress controller
# - Service images and deployments

set -euo pipefail

# =====================================================
# Configuration
# =====================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CLUSTER_NAME="gitops-local"
NAMESPACE_LIST=("default" "development" "monitoring" "ingress-nginx")
SERVICES_DIR="${PROJECT_ROOT}/services"
K8S_MANIFESTS_DIR="${PROJECT_ROOT}/kubernetes/overlays/local"

# Host entries to add
HOSTS_ENTRIES=(
    "127.0.0.1 api.local.gitops.dev"
    "127.0.0.1 grafana.local.gitops.dev"
    "127.0.0.1 prometheus.local.gitops.dev"
    "127.0.0.1 order.local.gitops.dev"
    "127.0.0.1 notification.local.gitops.dev"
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
    echo -e "${BOLD}${BLUE}╔════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BOLD}${BLUE}║${NC} ${BOLD}$1${NC}"
    echo -e "${BOLD}${BLUE}╚════════════════════════════════════════════════════════════╝${NC}"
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
# Prerequisite Checks
# =====================================================

check_prerequisites() {
    print_header "Checking Prerequisites"

    local missing_deps=()

    # Check Docker
    print_step "Checking Docker..."
    if command -v docker &> /dev/null; then
        if docker info &> /dev/null; then
            print_success "Docker is installed and running ($(docker --version | cut -d' ' -f3 | tr -d ','))"
        else
            print_error "Docker is installed but not running"
            missing_deps+=("docker (not running)")
        fi
    else
        print_error "Docker is not installed"
        missing_deps+=("docker")
    fi

    # Check Kind
    print_step "Checking Kind..."
    if command -v kind &> /dev/null; then
        print_success "Kind is installed ($(kind version | head -1))"
    else
        print_error "Kind is not installed"
        missing_deps+=("kind")
    fi

    # Check kubectl
    print_step "Checking kubectl..."
    if command -v kubectl &> /dev/null; then
        print_success "kubectl is installed ($(kubectl version --client --short 2>/dev/null || kubectl version --client -o json | jq -r '.clientVersion.gitVersion'))"
    else
        print_error "kubectl is not installed"
        missing_deps+=("kubectl")
    fi

    # Check Helm
    print_step "Checking Helm..."
    if command -v helm &> /dev/null; then
        print_success "Helm is installed ($(helm version --short 2>/dev/null | cut -d'+' -f1))"
    else
        print_error "Helm is not installed"
        missing_deps+=("helm")
    fi

    # Check docker-compose or docker compose
    print_step "Checking Docker Compose..."
    if command -v docker-compose &> /dev/null; then
        print_success "docker-compose is installed ($(docker-compose version --short 2>/dev/null || docker-compose --version))"
        COMPOSE_CMD="docker-compose"
    elif docker compose version &> /dev/null; then
        print_success "docker compose is installed ($(docker compose version --short 2>/dev/null))"
        COMPOSE_CMD="docker compose"
    else
        print_error "Docker Compose is not installed"
        missing_deps+=("docker-compose")
    fi

    # Optional: Check jq
    print_step "Checking jq (optional)..."
    if command -v jq &> /dev/null; then
        print_success "jq is installed"
    else
        print_warning "jq is not installed (optional, but recommended)"
    fi

    if [ ${#missing_deps[@]} -ne 0 ]; then
        echo ""
        print_error "Missing dependencies: ${missing_deps[*]}"
        echo ""
        echo "Please install the missing dependencies:"
        echo "  - Docker: https://docs.docker.com/get-docker/"
        echo "  - Kind: https://kind.sigs.k8s.io/docs/user/quick-start/#installation"
        echo "  - kubectl: https://kubernetes.io/docs/tasks/tools/"
        echo "  - Helm: https://helm.sh/docs/intro/install/"
        echo "  - Docker Compose: https://docs.docker.com/compose/install/"
        exit 1
    fi

    print_success "All prerequisites satisfied!"
}

# =====================================================
# Docker Compose Services
# =====================================================

start_docker_services() {
    print_header "Starting Docker Compose Services"

    cd "${SCRIPT_DIR}"

    # Create necessary directories
    print_step "Creating configuration directories..."
    mkdir -p prometheus grafana/provisioning/datasources grafana/provisioning/dashboards

    # Create Prometheus configuration
    print_step "Creating Prometheus configuration..."
    cat > prometheus/prometheus.yml << 'EOF'
global:
  scrape_interval: 15s
  evaluation_interval: 15s

alerting:
  alertmanagers: []

rule_files: []

scrape_configs:
  - job_name: 'prometheus'
    static_configs:
      - targets: ['localhost:9090']

  - job_name: 'docker-containers'
    static_configs:
      - targets: ['host.docker.internal:9323']

  - job_name: 'node-exporter'
    static_configs:
      - targets: ['host.docker.internal:9100']

  # Kubernetes service discovery will be added when cluster is ready
EOF

    # Create Grafana datasource provisioning
    print_step "Creating Grafana datasource configuration..."
    cat > grafana/provisioning/datasources/datasources.yml << 'EOF'
apiVersion: 1

datasources:
  - name: Prometheus
    type: prometheus
    access: proxy
    url: http://prometheus:9090
    isDefault: true
    editable: false
EOF

    # Start services
    print_step "Starting Docker Compose services..."
    ${COMPOSE_CMD} -f docker-compose.yaml up -d

    # Wait for services to be healthy
    print_step "Waiting for services to be healthy..."

    local max_attempts=60
    local attempt=0

    while [ $attempt -lt $max_attempts ]; do
        local all_healthy=true

        for service in postgres redis localstack prometheus grafana; do
            local health=$(docker inspect --format='{{.State.Health.Status}}' "gitops-${service}" 2>/dev/null || echo "unknown")
            if [ "$health" != "healthy" ]; then
                all_healthy=false
                break
            fi
        done

        if [ "$all_healthy" = true ]; then
            break
        fi

        attempt=$((attempt + 1))
        echo -ne "\r  Waiting for services... (${attempt}/${max_attempts})"
        sleep 2
    done
    echo ""

    if [ $attempt -ge $max_attempts ]; then
        print_warning "Some services may not be fully healthy yet, continuing anyway..."
    else
        print_success "All Docker Compose services are healthy!"
    fi

    # Show service status
    print_step "Service status:"
    ${COMPOSE_CMD} -f docker-compose.yaml ps
}

# =====================================================
# Kind Cluster
# =====================================================

create_kind_cluster() {
    print_header "Creating Kind Cluster"

    # Check if cluster already exists
    if kind get clusters 2>/dev/null | grep -q "^${CLUSTER_NAME}$"; then
        print_warning "Cluster '${CLUSTER_NAME}' already exists"
        read -p "  Do you want to delete and recreate it? (y/N) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            print_step "Deleting existing cluster..."
            kind delete cluster --name "${CLUSTER_NAME}"
        else
            print_info "Using existing cluster"
            kubectl cluster-info --context "kind-${CLUSTER_NAME}"
            return 0
        fi
    fi

    # Create registry directory
    print_step "Creating local registry mount directory..."
    mkdir -p /tmp/kind-registry

    # Create cluster
    print_step "Creating Kind cluster '${CLUSTER_NAME}'..."
    kind create cluster --config "${SCRIPT_DIR}/kind-config.yaml"

    # Connect registry to cluster network
    print_step "Connecting local registry to Kind network..."
    if docker network connect kind kind-registry 2>/dev/null; then
        print_success "Registry connected to Kind network"
    else
        print_info "Registry already connected to Kind network"
    fi

    # Configure registry in cluster
    print_step "Configuring local registry in cluster..."
    kubectl apply -f - <<EOF
apiVersion: v1
kind: ConfigMap
metadata:
  name: local-registry-hosting
  namespace: kube-public
data:
  localRegistryHosting.v1: |
    host: "localhost:5001"
    help: "https://kind.sigs.k8s.io/docs/user/local-registry/"
EOF

    print_success "Kind cluster created successfully!"
    kubectl cluster-info --context "kind-${CLUSTER_NAME}"
}

# =====================================================
# Ingress Controller
# =====================================================

install_ingress() {
    print_header "Installing Ingress Controller"

    print_step "Adding ingress-nginx Helm repository..."
    helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx 2>/dev/null || true
    helm repo update

    print_step "Installing ingress-nginx..."
    helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
        --namespace ingress-nginx \
        --create-namespace \
        --set controller.hostPort.enabled=true \
        --set controller.service.type=NodePort \
        --set controller.watchIngressWithoutClass=true \
        --set controller.nodeSelector."kubernetes\.io/os"=linux \
        --set controller.admissionWebhooks.enabled=false \
        --wait \
        --timeout 300s

    print_success "Ingress controller installed!"

    # Wait for ingress controller to be ready
    print_step "Waiting for ingress controller to be ready..."
    kubectl wait --namespace ingress-nginx \
        --for=condition=ready pod \
        --selector=app.kubernetes.io/component=controller \
        --timeout=120s

    print_success "Ingress controller is ready!"
}

# =====================================================
# Namespaces
# =====================================================

create_namespaces() {
    print_header "Creating Namespaces"

    for ns in "${NAMESPACE_LIST[@]}"; do
        print_step "Creating namespace '${ns}'..."
        kubectl create namespace "${ns}" --dry-run=client -o yaml | kubectl apply -f -
    done

    print_success "All namespaces created!"
}

# =====================================================
# Build and Load Service Images
# =====================================================

build_and_load_images() {
    print_header "Building and Loading Service Images"

    if [ ! -d "${SERVICES_DIR}" ]; then
        print_warning "Services directory not found at ${SERVICES_DIR}"
        print_info "Skipping image build. Create services in ${SERVICES_DIR} and run 'make build' later."
        return 0
    fi

    local services=($(ls -d "${SERVICES_DIR}"/*/ 2>/dev/null | xargs -n1 basename))

    if [ ${#services[@]} -eq 0 ]; then
        print_warning "No services found in ${SERVICES_DIR}"
        return 0
    fi

    for service in "${services[@]}"; do
        local service_dir="${SERVICES_DIR}/${service}"
        local dockerfile="${service_dir}/Dockerfile"

        if [ -f "${dockerfile}" ]; then
            print_step "Building ${service}..."

            # Build image
            docker build -t "localhost:5001/${service}:latest" "${service_dir}"

            # Push to local registry
            print_step "Pushing ${service} to local registry..."
            docker push "localhost:5001/${service}:latest"

            print_success "${service} built and pushed!"
        else
            print_warning "No Dockerfile found for ${service}, skipping..."
        fi
    done
}

# =====================================================
# Apply Kubernetes Manifests
# =====================================================

apply_manifests() {
    print_header "Applying Kubernetes Manifests"

    if [ ! -d "${K8S_MANIFESTS_DIR}" ]; then
        print_warning "Kubernetes manifests directory not found at ${K8S_MANIFESTS_DIR}"
        print_info "Skipping manifest application. Create manifests and run 'make deploy' later."
        return 0
    fi

    print_step "Applying manifests from ${K8S_MANIFESTS_DIR}..."

    if command -v kustomize &> /dev/null; then
        kustomize build "${K8S_MANIFESTS_DIR}" | kubectl apply -f -
    elif [ -f "${K8S_MANIFESTS_DIR}/kustomization.yaml" ]; then
        kubectl apply -k "${K8S_MANIFESTS_DIR}"
    else
        kubectl apply -f "${K8S_MANIFESTS_DIR}/" --recursive
    fi

    print_success "Kubernetes manifests applied!"
}

# =====================================================
# Configure /etc/hosts
# =====================================================

configure_hosts() {
    print_header "Configuring /etc/hosts"

    print_info "The following entries will be added to /etc/hosts:"
    for entry in "${HOSTS_ENTRIES[@]}"; do
        echo "    ${entry}"
    done
    echo ""

    read -p "  Do you want to add these entries? (requires sudo) (y/N) " -n 1 -r
    echo

    if [[ $REPLY =~ ^[Yy]$ ]]; then
        print_step "Adding entries to /etc/hosts..."

        # Backup hosts file
        sudo cp /etc/hosts /etc/hosts.backup.$(date +%Y%m%d%H%M%S)

        for entry in "${HOSTS_ENTRIES[@]}"; do
            local host=$(echo "$entry" | awk '{print $2}')
            # Remove existing entry if present
            sudo sed -i.bak "/${host}/d" /etc/hosts 2>/dev/null || sudo sed -i '' "/${host}/d" /etc/hosts
            # Add new entry
            echo "$entry" | sudo tee -a /etc/hosts > /dev/null
        done

        print_success "Hosts file updated!"
    else
        print_warning "Skipping hosts file configuration"
        print_info "You can manually add the entries later or access services via localhost"
    fi
}

# =====================================================
# Print Access URLs
# =====================================================

print_access_urls() {
    print_header "Setup Complete! Access URLs"

    echo ""
    echo -e "${BOLD}Docker Compose Services:${NC}"
    echo -e "  ${GREEN}PostgreSQL:${NC}     localhost:5432 (user: postgres, pass: postgres)"
    echo -e "  ${GREEN}Redis:${NC}          localhost:6379"
    echo -e "  ${GREEN}LocalStack:${NC}     http://localhost:4566"
    echo -e "  ${GREEN}Prometheus:${NC}     http://localhost:9090"
    echo -e "  ${GREEN}Grafana:${NC}        http://localhost:3000 (admin/admin)"
    echo -e "  ${GREEN}Registry:${NC}       localhost:5001"
    echo ""
    echo -e "${BOLD}Kubernetes Cluster:${NC}"
    echo -e "  ${GREEN}Context:${NC}        kind-${CLUSTER_NAME}"
    echo -e "  ${GREEN}API Server:${NC}     $(kubectl cluster-info 2>/dev/null | grep 'control plane' | awk '{print $NF}' || echo 'N/A')"
    echo ""
    echo -e "${BOLD}Ingress URLs (if hosts configured):${NC}"
    echo -e "  ${GREEN}API Gateway:${NC}    http://api.local.gitops.dev"
    echo -e "  ${GREEN}Grafana:${NC}        http://grafana.local.gitops.dev"
    echo -e "  ${GREEN}Prometheus:${NC}     http://prometheus.local.gitops.dev"
    echo ""
    echo -e "${BOLD}Useful Commands:${NC}"
    echo -e "  ${CYAN}make logs${NC}       - Tail service logs"
    echo -e "  ${CYAN}make build${NC}      - Rebuild service images"
    echo -e "  ${CYAN}make deploy${NC}     - Redeploy Kubernetes manifests"
    echo -e "  ${CYAN}make teardown${NC}   - Stop and clean up everything"
    echo ""
    echo -e "${BOLD}AWS CLI with LocalStack:${NC}"
    echo -e "  ${CYAN}aws --endpoint-url=http://localhost:4566 s3 ls${NC}"
    echo ""
}

# =====================================================
# Main
# =====================================================

main() {
    echo ""
    echo -e "${BOLD}${MAGENTA}╔════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BOLD}${MAGENTA}║     GitOps Platform - Local Development Environment        ║${NC}"
    echo -e "${BOLD}${MAGENTA}╚════════════════════════════════════════════════════════════╝${NC}"
    echo ""

    # Track start time
    local start_time=$(date +%s)

    # Run setup steps
    check_prerequisites
    start_docker_services
    create_kind_cluster
    create_namespaces
    install_ingress
    build_and_load_images
    apply_manifests
    configure_hosts

    # Calculate elapsed time
    local end_time=$(date +%s)
    local elapsed=$((end_time - start_time))
    local minutes=$((elapsed / 60))
    local seconds=$((elapsed % 60))

    print_access_urls

    echo -e "${GREEN}${BOLD}Setup completed in ${minutes}m ${seconds}s!${NC}"
    echo ""
}

# Run main function
main "$@"
