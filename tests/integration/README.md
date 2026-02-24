# Integration Tests

This directory contains integration tests for the GitOps Platform services.

## Overview

Integration tests verify that multiple components work together correctly. These tests require running services and may interact with databases, message queues, and external APIs.

## Prerequisites

- Python 3.9+
- pytest and pytest-asyncio
- Running services (or mocks)
- Environment variables configured

## Installation

```bash
pip install -r requirements.txt
```

## Running Tests

### Run all integration tests

```bash
pytest tests/integration/ -v
```

### Run specific test file

```bash
pytest tests/integration/test_api_gateway.py -v
pytest tests/integration/test_order_service.py -v
pytest tests/integration/test_notification_service.py -v
pytest tests/integration/test_ai_agent.py -v
pytest tests/integration/test_end_to_end.py -v
```

### Run with coverage

```bash
pytest tests/integration/ --cov=app --cov-report=html
```

### Run specific test

```bash
pytest tests/integration/test_api_gateway.py::test_authentication_success -v
```

## Test Files

### test_api_gateway.py

Tests for the API Gateway service:
- Authentication and authorization
- Rate limiting behavior
- Circuit breaker patterns
- Request routing to backend services
- Header propagation

### test_order_service.py

Tests for the Order Service:
- CRUD operations (Create, Read, Update, Delete)
- Business logic validation
- Event publishing to message queue
- Database transactions

### test_notification_service.py

Tests for the Notification Service:
- Multi-channel notifications (email, SMS, push)
- Delivery tracking
- Template rendering
- Retry logic

### test_ai_agent.py

Tests for the AI Incident Agent:
- Alert webhook processing
- Incident creation and management
- AI analysis (with mocked LLM)
- Remediation execution (dry-run mode)

### test_end_to_end.py

Full end-to-end flow tests:
- Order creation -> Alert trigger -> AI analysis -> Remediation
- Complete user journeys
- Cross-service communication

## Configuration

### Environment Variables

```bash
# Service URLs
export API_GATEWAY_URL=http://localhost:8000
export ORDER_SERVICE_URL=http://localhost:8001
export NOTIFICATION_SERVICE_URL=http://localhost:8002
export AI_AGENT_URL=http://localhost:8003

# Authentication
export TEST_API_KEY=test-api-key
export TEST_AUTH_TOKEN=test-token

# Database
export DATABASE_URL=postgresql://user:pass@localhost:5432/testdb

# Message Queue
export RABBITMQ_URL=amqp://guest:guest@localhost:5672

# AI Agent
export OPENAI_API_KEY=test-key  # Use mock in tests
export DRY_RUN=true
```

### pytest.ini options

```ini
[pytest]
testpaths = tests/integration
python_files = test_*.py
python_classes = Test*
python_functions = test_*
asyncio_mode = auto
markers =
    slow: marks tests as slow
    smoke: marks tests as smoke tests
    requires_db: marks tests that require database
    requires_queue: marks tests that require message queue
```

## Fixtures

Common fixtures are defined in `conftest.py`:

- `api_client`: HTTP client for API requests
- `db_session`: Database session for direct DB access
- `mock_ai_client`: Mocked AI/LLM client
- `test_order`: Pre-created test order
- `test_user`: Test user credentials

## Writing Tests

### Basic test structure

```python
import pytest
from httpx import AsyncClient

@pytest.mark.asyncio
async def test_example(api_client: AsyncClient):
    response = await api_client.get("/api/v1/resource")
    assert response.status_code == 200
    assert "data" in response.json()
```

### Using markers

```python
@pytest.mark.slow
@pytest.mark.requires_db
async def test_complex_operation():
    # Long-running test that needs database
    pass
```

## CI/CD Integration

```yaml
integration-tests:
  stage: test
  services:
    - postgres:13
    - rabbitmq:3
  variables:
    DATABASE_URL: postgresql://postgres:postgres@postgres:5432/test
    RABBITMQ_URL: amqp://guest:guest@rabbitmq:5672
  script:
    - pip install -r requirements.txt
    - pytest tests/integration/ -v --junitxml=report.xml
  artifacts:
    reports:
      junit: report.xml
```

## Troubleshooting

### Connection refused errors

Ensure all required services are running:
```bash
docker-compose up -d postgres rabbitmq redis
```

### Authentication failures

Verify environment variables are set correctly:
```bash
echo $TEST_API_KEY
echo $TEST_AUTH_TOKEN
```

### Timeout errors

Increase timeout in conftest.py or for specific tests:
```python
@pytest.mark.timeout(60)
async def test_slow_operation():
    pass
```
