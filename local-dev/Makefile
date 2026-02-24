# GitOps Platform - Local Development Makefile
# Provides common commands for local development workflow

.PHONY: help setup teardown build deploy logs test reset \
        status clean docker-up docker-down kind-up kind-down \
        build-api build-order build-notification \
        shell-api shell-order shell-notification \
        db-shell redis-cli localstack-shell \
        port-forward restart-pods lint format

# =====================================================
# Configuration
# =====================================================

SHELL := /bin/bash
.DEFAULT_GOAL := help

# Directories
SCRIPT_DIR := $(shell pwd)
PROJECT_ROOT := $(shell cd .. && pwd)
SERVICES_DIR := $(PROJECT_ROOT)/services
K8S_DIR := $(PROJECT_ROOT)/kubernetes

# Cluster
CLUSTER_NAME := gitops-local
NAMESPACE := development

# Docker
COMPOSE_FILE := docker-compose.yaml
REGISTRY := localhost:5001

# Colors
CYAN := \033[0;36m
GREEN := \033[0;32m
YELLOW := \033[1;33m
RED := \033[0;31m
NC := \033[0m
BOLD := \033[1m

# =====================================================
# Help
# =====================================================

help: ## Show this help message
	@echo ""
	@echo "$(BOLD)GitOps Platform - Local Development$(NC)"
	@echo ""
	@echo "$(BOLD)Usage:$(NC)"
	@echo "  make $(CYAN)<target>$(NC)"
	@echo ""
	@echo "$(BOLD)Main Targets:$(NC)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(CYAN)%-20s$(NC) %s\n", $$1, $$2}'
	@echo ""
	@echo "$(BOLD)Examples:$(NC)"
	@echo "  make setup          # Set up complete local environment"
	@echo "  make build          # Build all service images"
	@echo "  make logs           # Tail logs from all pods"
	@echo "  make teardown       # Clean up everything"
	@echo ""

# =====================================================
# Main Targets
# =====================================================

setup: ## Set up complete local development environment
	@echo "$(GREEN)Setting up local development environment...$(NC)"
	@chmod +x ./setup.sh
	@./setup.sh

teardown: ## Tear down local development environment
	@echo "$(RED)Tearing down local development environment...$(NC)"
	@chmod +x ./teardown.sh
	@./teardown.sh

reset: teardown setup ## Reset environment (teardown + setup)

# =====================================================
# Build Targets
# =====================================================

build: ## Build all service images
	@echo "$(GREEN)Building all service images...$(NC)"
	@for service in $$(ls -d $(SERVICES_DIR)/*/ 2>/dev/null | xargs -n1 basename); do \
		if [ -f "$(SERVICES_DIR)/$$service/Dockerfile" ]; then \
			echo "$(CYAN)Building $$service...$(NC)"; \
			docker build -t $(REGISTRY)/$$service:latest $(SERVICES_DIR)/$$service; \
			docker push $(REGISTRY)/$$service:latest; \
		fi; \
	done
	@echo "$(GREEN)All images built and pushed!$(NC)"

build-api: ## Build API Gateway service
	@echo "$(CYAN)Building api-gateway...$(NC)"
	@docker build -t $(REGISTRY)/api-gateway:latest $(SERVICES_DIR)/api-gateway
	@docker push $(REGISTRY)/api-gateway:latest

build-order: ## Build Order service
	@echo "$(CYAN)Building order-service...$(NC)"
	@docker build -t $(REGISTRY)/order-service:latest $(SERVICES_DIR)/order-service
	@docker push $(REGISTRY)/order-service:latest

build-notification: ## Build Notification service
	@echo "$(CYAN)Building notification-service...$(NC)"
	@docker build -t $(REGISTRY)/notification-service:latest $(SERVICES_DIR)/notification-service
	@docker push $(REGISTRY)/notification-service:latest

# =====================================================
# Deploy Targets
# =====================================================

deploy: ## Apply Kubernetes manifests
	@echo "$(GREEN)Deploying to Kubernetes...$(NC)"
	@if [ -d "$(K8S_DIR)/overlays/local" ]; then \
		kubectl apply -k $(K8S_DIR)/overlays/local; \
	elif [ -d "$(K8S_DIR)/local" ]; then \
		kubectl apply -f $(K8S_DIR)/local/ --recursive; \
	else \
		echo "$(YELLOW)No Kubernetes manifests found$(NC)"; \
	fi

deploy-dev: ## Deploy to development namespace
	@echo "$(GREEN)Deploying to development namespace...$(NC)"
	@kubectl apply -k $(K8S_DIR)/overlays/local -n $(NAMESPACE)

rollout: build deploy ## Build and deploy (rolling update)
	@echo "$(GREEN)Rolling out updates...$(NC)"
	@kubectl rollout restart deployment -n $(NAMESPACE)

restart-pods: ## Restart all pods in development namespace
	@echo "$(YELLOW)Restarting pods in $(NAMESPACE)...$(NC)"
	@kubectl rollout restart deployment -n $(NAMESPACE)

# =====================================================
# Logs
# =====================================================

logs: ## Tail logs from all pods
	@echo "$(CYAN)Tailing logs from $(NAMESPACE) namespace...$(NC)"
	@kubectl logs -f -n $(NAMESPACE) --all-containers=true -l app --max-log-requests=10 --tail=50

logs-api: ## Tail logs from API Gateway
	@kubectl logs -f -n $(NAMESPACE) -l app=api-gateway --tail=100

logs-order: ## Tail logs from Order service
	@kubectl logs -f -n $(NAMESPACE) -l app=order-service --tail=100

logs-notification: ## Tail logs from Notification service
	@kubectl logs -f -n $(NAMESPACE) -l app=notification-service --tail=100

# =====================================================
# Testing
# =====================================================

test: ## Run integration tests
	@echo "$(GREEN)Running integration tests...$(NC)"
	@if [ -f "$(PROJECT_ROOT)/tests/integration/run.sh" ]; then \
		chmod +x $(PROJECT_ROOT)/tests/integration/run.sh; \
		$(PROJECT_ROOT)/tests/integration/run.sh; \
	else \
		echo "$(YELLOW)No integration tests found$(NC)"; \
		echo "Create tests in $(PROJECT_ROOT)/tests/integration/"; \
	fi

test-unit: ## Run unit tests for all services
	@echo "$(GREEN)Running unit tests...$(NC)"
	@for service in $$(ls -d $(SERVICES_DIR)/*/ 2>/dev/null | xargs -n1 basename); do \
		if [ -f "$(SERVICES_DIR)/$$service/pytest.ini" ] || [ -d "$(SERVICES_DIR)/$$service/tests" ]; then \
			echo "$(CYAN)Testing $$service...$(NC)"; \
			cd $(SERVICES_DIR)/$$service && python -m pytest tests/ -v; \
		fi; \
	done

test-e2e: ## Run end-to-end tests
	@echo "$(GREEN)Running E2E tests...$(NC)"
	@if [ -d "$(PROJECT_ROOT)/tests/e2e" ]; then \
		cd $(PROJECT_ROOT)/tests/e2e && npm test; \
	else \
		echo "$(YELLOW)No E2E tests found$(NC)"; \
	fi

# =====================================================
# Status and Info
# =====================================================

status: ## Show status of all components
	@echo "$(BOLD)=== Docker Compose Services ===$(NC)"
	@docker compose -f $(COMPOSE_FILE) ps 2>/dev/null || docker-compose -f $(COMPOSE_FILE) ps 2>/dev/null || echo "Not running"
	@echo ""
	@echo "$(BOLD)=== Kind Cluster ===$(NC)"
	@kind get clusters 2>/dev/null | grep -q $(CLUSTER_NAME) && echo "Cluster: $(GREEN)Running$(NC)" || echo "Cluster: $(RED)Not running$(NC)"
	@echo ""
	@echo "$(BOLD)=== Kubernetes Pods ===$(NC)"
	@kubectl get pods -A 2>/dev/null | head -20 || echo "Cannot connect to cluster"
	@echo ""
	@echo "$(BOLD)=== Services ===$(NC)"
	@kubectl get svc -n $(NAMESPACE) 2>/dev/null || echo "Cannot connect to cluster"

info: status ## Alias for status

pods: ## Show pods in development namespace
	@kubectl get pods -n $(NAMESPACE) -o wide

services: ## Show services in development namespace
	@kubectl get svc -n $(NAMESPACE)

events: ## Show recent Kubernetes events
	@kubectl get events -n $(NAMESPACE) --sort-by='.lastTimestamp' | tail -20

# =====================================================
# Docker Compose
# =====================================================

docker-up: ## Start Docker Compose services only
	@echo "$(GREEN)Starting Docker Compose services...$(NC)"
	@docker compose -f $(COMPOSE_FILE) up -d 2>/dev/null || docker-compose -f $(COMPOSE_FILE) up -d

docker-down: ## Stop Docker Compose services
	@echo "$(YELLOW)Stopping Docker Compose services...$(NC)"
	@docker compose -f $(COMPOSE_FILE) down 2>/dev/null || docker-compose -f $(COMPOSE_FILE) down

docker-logs: ## Tail Docker Compose logs
	@docker compose -f $(COMPOSE_FILE) logs -f 2>/dev/null || docker-compose -f $(COMPOSE_FILE) logs -f

# =====================================================
# Kind Cluster
# =====================================================

kind-up: ## Create Kind cluster only
	@echo "$(GREEN)Creating Kind cluster...$(NC)"
	@kind create cluster --config kind-config.yaml

kind-down: ## Delete Kind cluster
	@echo "$(YELLOW)Deleting Kind cluster...$(NC)"
	@kind delete cluster --name $(CLUSTER_NAME)

kind-load: ## Load images into Kind cluster
	@echo "$(CYAN)Loading images into Kind...$(NC)"
	@for img in $$(docker images --format "{{.Repository}}:{{.Tag}}" | grep "$(REGISTRY)/"); do \
		echo "Loading $$img..."; \
		kind load docker-image $$img --name $(CLUSTER_NAME); \
	done

# =====================================================
# Shell Access
# =====================================================

shell-api: ## Open shell in API Gateway pod
	@kubectl exec -it -n $(NAMESPACE) $$(kubectl get pod -n $(NAMESPACE) -l app=api-gateway -o jsonpath='{.items[0].metadata.name}') -- /bin/sh

shell-order: ## Open shell in Order service pod
	@kubectl exec -it -n $(NAMESPACE) $$(kubectl get pod -n $(NAMESPACE) -l app=order-service -o jsonpath='{.items[0].metadata.name}') -- /bin/sh

shell-notification: ## Open shell in Notification service pod
	@kubectl exec -it -n $(NAMESPACE) $$(kubectl get pod -n $(NAMESPACE) -l app=notification-service -o jsonpath='{.items[0].metadata.name}') -- /bin/sh

db-shell: ## Open PostgreSQL shell
	@docker exec -it gitops-postgres psql -U postgres -d gitops

redis-cli: ## Open Redis CLI
	@docker exec -it gitops-redis redis-cli

localstack-shell: ## Open LocalStack shell
	@docker exec -it gitops-localstack /bin/bash

# =====================================================
# Port Forwarding
# =====================================================

port-forward: ## Port forward common services
	@echo "$(CYAN)Starting port forwards...$(NC)"
	@echo "API Gateway: localhost:8080"
	@echo "Press Ctrl+C to stop"
	@kubectl port-forward -n $(NAMESPACE) svc/api-gateway 8080:80

port-forward-all: ## Port forward all services (background)
	@echo "$(CYAN)Starting port forwards in background...$(NC)"
	@kubectl port-forward -n $(NAMESPACE) svc/api-gateway 8080:80 &
	@kubectl port-forward -n $(NAMESPACE) svc/order-service 8081:80 &
	@kubectl port-forward -n $(NAMESPACE) svc/notification-service 8082:80 &
	@echo "$(GREEN)Port forwards started:$(NC)"
	@echo "  API Gateway:         localhost:8080"
	@echo "  Order Service:       localhost:8081"
	@echo "  Notification Service: localhost:8082"

# =====================================================
# Code Quality
# =====================================================

lint: ## Run linters on all services
	@echo "$(CYAN)Running linters...$(NC)"
	@for service in $$(ls -d $(SERVICES_DIR)/*/ 2>/dev/null | xargs -n1 basename); do \
		if [ -f "$(SERVICES_DIR)/$$service/pyproject.toml" ]; then \
			echo "Linting $$service (Python)..."; \
			cd $(SERVICES_DIR)/$$service && python -m ruff check . 2>/dev/null || python -m flake8 . 2>/dev/null || true; \
		fi; \
	done

format: ## Format code in all services
	@echo "$(CYAN)Formatting code...$(NC)"
	@for service in $$(ls -d $(SERVICES_DIR)/*/ 2>/dev/null | xargs -n1 basename); do \
		if [ -f "$(SERVICES_DIR)/$$service/pyproject.toml" ]; then \
			echo "Formatting $$service (Python)..."; \
			cd $(SERVICES_DIR)/$$service && python -m black . 2>/dev/null || true; \
		fi; \
	done

# =====================================================
# Cleanup
# =====================================================

clean: ## Clean build artifacts and caches
	@echo "$(YELLOW)Cleaning build artifacts...$(NC)"
	@find $(PROJECT_ROOT) -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find $(PROJECT_ROOT) -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	@find $(PROJECT_ROOT) -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	@find $(PROJECT_ROOT) -type f -name "*.pyc" -delete 2>/dev/null || true
	@echo "$(GREEN)Clean complete!$(NC)"

clean-images: ## Remove local Docker images
	@echo "$(YELLOW)Removing local Docker images...$(NC)"
	@docker images --format "{{.Repository}}:{{.Tag}}" | grep "$(REGISTRY)/" | xargs -r docker rmi
	@echo "$(GREEN)Images removed!$(NC)"

clean-all: clean clean-images ## Clean everything (artifacts + images)
