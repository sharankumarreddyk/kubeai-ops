/**
 * Mixed Workload Scenario
 *
 * Purpose: Simulate realistic production traffic patterns
 * Distribution: 60% reads, 30% writes, 10% complex operations
 * Includes varied user behaviors and concurrent access patterns
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend, Counter, Gauge } from 'k6/metrics';
import { randomString, randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.2.0/index.js';
import { SharedArray } from 'k6/data';

// Custom metrics
const readOps = new Counter('read_operations');
const writeOps = new Counter('write_operations');
const complexOps = new Counter('complex_operations');
const operationErrors = new Rate('operation_errors');
const readLatency = new Trend('read_latency');
const writeLatency = new Trend('write_latency');
const complexLatency = new Trend('complex_latency');
const activeUsers = new Gauge('active_users');

// Shared test data
const testOrders = new SharedArray('orders', function () {
    const orders = [];
    for (let i = 0; i < 100; i++) {
        orders.push({
            id: `test-order-${i}`,
            customer_id: `customer-${i % 20}`,
        });
    }
    return orders;
});

// Scenario configuration - mixed workload
export const options = {
    scenarios: {
        // Read-heavy workload (60%)
        read_workload: {
            executor: 'ramping-vus',
            startVUs: 0,
            stages: [
                { duration: '1m', target: 30 },
                { duration: '8m', target: 30 },
                { duration: '1m', target: 0 },
            ],
            exec: 'readOperations',
            tags: { workload: 'read' },
        },

        // Write workload (30%)
        write_workload: {
            executor: 'ramping-vus',
            startVUs: 0,
            stages: [
                { duration: '1m', target: 15 },
                { duration: '8m', target: 15 },
                { duration: '1m', target: 0 },
            ],
            exec: 'writeOperations',
            tags: { workload: 'write' },
        },

        // Complex operations (10%)
        complex_workload: {
            executor: 'ramping-vus',
            startVUs: 0,
            stages: [
                { duration: '1m', target: 5 },
                { duration: '8m', target: 5 },
                { duration: '1m', target: 0 },
            ],
            exec: 'complexOperations',
            tags: { workload: 'complex' },
        },
    },

    thresholds: {
        // Overall thresholds
        'http_req_duration': ['p(95)<500', 'p(99)<1000'],
        'http_req_failed': ['rate<0.05'],
        'operation_errors': ['rate<0.05'],

        // Workload-specific thresholds
        'read_latency': ['p(95)<200'],
        'write_latency': ['p(95)<500'],
        'complex_latency': ['p(95)<2000'],
    },
};

// Configuration
const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const API_KEY = __ENV.API_KEY || 'test-api-key';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || 'test-token';

const headers = {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${AUTH_TOKEN}`,
    'X-API-Key': API_KEY,
};

// Read Operations (60% of traffic)
export function readOperations() {
    activeUsers.add(__VU);

    group('Read Operations', function () {
        const operation = Math.random();

        if (operation < 0.4) {
            // List orders with pagination (40% of reads)
            listOrders();
        } else if (operation < 0.7) {
            // Get specific order (30% of reads)
            getOrder();
        } else if (operation < 0.85) {
            // Search orders (15% of reads)
            searchOrders();
        } else {
            // Get order history (15% of reads)
            getOrderHistory();
        }
    });

    sleep(randomIntBetween(1, 3));
}

function listOrders() {
    const startTime = Date.now();
    const page = randomIntBetween(0, 10);
    const limit = [10, 20, 50][randomIntBetween(0, 2)];

    const response = http.get(
        `${BASE_URL}/api/v1/orders?limit=${limit}&offset=${page * limit}`,
        {
            headers: headers,
            tags: { operation: 'list_orders' },
        }
    );

    const success = check(response, {
        'List orders OK': (r) => r.status === 200,
        'Response has data': (r) => {
            try {
                const body = JSON.parse(r.body);
                return Array.isArray(body.orders) || Array.isArray(body.data) || body.items;
            } catch {
                return false;
            }
        },
    });

    readLatency.add(Date.now() - startTime);
    readOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

function getOrder() {
    const startTime = Date.now();
    const order = testOrders[randomIntBetween(0, testOrders.length - 1)];

    const response = http.get(
        `${BASE_URL}/api/v1/orders/${order.id}`,
        {
            headers: headers,
            tags: { operation: 'get_order' },
        }
    );

    const success = check(response, {
        'Get order OK or not found': (r) => r.status === 200 || r.status === 404,
    });

    readLatency.add(Date.now() - startTime);
    readOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

function searchOrders() {
    const startTime = Date.now();
    const statuses = ['pending', 'processing', 'shipped', 'delivered', 'cancelled'];
    const status = statuses[randomIntBetween(0, statuses.length - 1)];

    const response = http.get(
        `${BASE_URL}/api/v1/orders/search?status=${status}&limit=20`,
        {
            headers: headers,
            tags: { operation: 'search_orders' },
        }
    );

    const success = check(response, {
        'Search orders OK': (r) => r.status === 200 || r.status === 404,
    });

    readLatency.add(Date.now() - startTime);
    readOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

function getOrderHistory() {
    const startTime = Date.now();
    const order = testOrders[randomIntBetween(0, testOrders.length - 1)];

    const response = http.get(
        `${BASE_URL}/api/v1/customers/${order.customer_id}/orders`,
        {
            headers: headers,
            tags: { operation: 'order_history' },
        }
    );

    check(response, {
        'Order history OK': (r) => r.status === 200 || r.status === 404,
    });

    readLatency.add(Date.now() - startTime);
    readOps.add(1);
}

// Write Operations (30% of traffic)
export function writeOperations() {
    activeUsers.add(__VU);

    group('Write Operations', function () {
        const operation = Math.random();

        if (operation < 0.6) {
            // Create order (60% of writes)
            createOrder();
        } else if (operation < 0.85) {
            // Update order (25% of writes)
            updateOrder();
        } else {
            // Delete/cancel order (15% of writes)
            cancelOrder();
        }
    });

    sleep(randomIntBetween(2, 5));
}

function createOrder() {
    const startTime = Date.now();

    const payload = JSON.stringify({
        customer_id: `customer-${randomString(8)}`,
        items: [
            {
                product_id: `product-${randomIntBetween(1, 100)}`,
                quantity: randomIntBetween(1, 5),
                price: parseFloat((Math.random() * 100 + 10).toFixed(2)),
            },
        ],
        shipping_address: {
            street: `${randomIntBetween(100, 9999)} Main St`,
            city: 'Test City',
            state: 'TC',
            zip: `${randomIntBetween(10000, 99999)}`,
            country: 'US',
        },
        metadata: {
            workload: 'mixed',
            vu: __VU,
        },
    });

    const response = http.post(
        `${BASE_URL}/api/v1/orders`,
        payload,
        {
            headers: headers,
            tags: { operation: 'create_order' },
        }
    );

    const success = check(response, {
        'Create order OK': (r) => r.status === 200 || r.status === 201,
    });

    writeLatency.add(Date.now() - startTime);
    writeOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

function updateOrder() {
    const startTime = Date.now();
    const order = testOrders[randomIntBetween(0, testOrders.length - 1)];

    const payload = JSON.stringify({
        status: 'processing',
        notes: `Updated at ${new Date().toISOString()}`,
    });

    const response = http.patch(
        `${BASE_URL}/api/v1/orders/${order.id}`,
        payload,
        {
            headers: headers,
            tags: { operation: 'update_order' },
        }
    );

    const success = check(response, {
        'Update order OK or not found': (r) => r.status === 200 || r.status === 204 || r.status === 404,
    });

    writeLatency.add(Date.now() - startTime);
    writeOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

function cancelOrder() {
    const startTime = Date.now();
    const order = testOrders[randomIntBetween(0, testOrders.length - 1)];

    const payload = JSON.stringify({
        reason: 'Load test cancellation',
    });

    const response = http.post(
        `${BASE_URL}/api/v1/orders/${order.id}/cancel`,
        payload,
        {
            headers: headers,
            tags: { operation: 'cancel_order' },
        }
    );

    const success = check(response, {
        'Cancel order OK or already cancelled': (r) =>
            r.status === 200 || r.status === 204 || r.status === 404 || r.status === 409,
    });

    writeLatency.add(Date.now() - startTime);
    writeOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

// Complex Operations (10% of traffic)
export function complexOperations() {
    activeUsers.add(__VU);

    group('Complex Operations', function () {
        const operation = Math.random();

        if (operation < 0.4) {
            // Aggregation query
            orderAggregation();
        } else if (operation < 0.7) {
            // Bulk update
            bulkUpdate();
        } else {
            // Report generation
            generateReport();
        }
    });

    sleep(randomIntBetween(3, 8));
}

function orderAggregation() {
    const startTime = Date.now();

    const response = http.get(
        `${BASE_URL}/api/v1/orders/analytics?group_by=status&period=day`,
        {
            headers: headers,
            tags: { operation: 'aggregation' },
            timeout: '30s',
        }
    );

    const success = check(response, {
        'Aggregation OK': (r) => r.status === 200 || r.status === 404,
    });

    complexLatency.add(Date.now() - startTime);
    complexOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

function bulkUpdate() {
    const startTime = Date.now();

    const orderIds = [];
    for (let i = 0; i < 10; i++) {
        orderIds.push(testOrders[randomIntBetween(0, testOrders.length - 1)].id);
    }

    const payload = JSON.stringify({
        order_ids: orderIds,
        update: {
            priority: 'high',
            tags: ['bulk-updated'],
        },
    });

    const response = http.post(
        `${BASE_URL}/api/v1/orders/bulk-update`,
        payload,
        {
            headers: headers,
            tags: { operation: 'bulk_update' },
            timeout: '30s',
        }
    );

    const success = check(response, {
        'Bulk update OK': (r) => r.status === 200 || r.status === 202 || r.status === 404,
    });

    complexLatency.add(Date.now() - startTime);
    complexOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

function generateReport() {
    const startTime = Date.now();

    const response = http.post(
        `${BASE_URL}/api/v1/reports/orders`,
        JSON.stringify({
            date_from: '2024-01-01',
            date_to: '2024-12-31',
            format: 'json',
            include_details: false,
        }),
        {
            headers: headers,
            tags: { operation: 'report' },
            timeout: '60s',
        }
    );

    const success = check(response, {
        'Report generated': (r) => r.status === 200 || r.status === 202 || r.status === 404,
    });

    complexLatency.add(Date.now() - startTime);
    complexOps.add(1);

    if (!success) {
        operationErrors.add(1);
    } else {
        operationErrors.add(0);
    }
}

// Setup
export function setup() {
    console.log('Mixed Workload Scenario Starting');
    console.log(`Target: ${BASE_URL}`);
    console.log('Workload Distribution:');
    console.log('  - Read operations: 60% (30 VUs)');
    console.log('  - Write operations: 30% (15 VUs)');
    console.log('  - Complex operations: 10% (5 VUs)');
    console.log('Duration: 10 minutes');

    return {
        startTime: new Date().toISOString(),
    };
}

// Teardown
export function teardown(data) {
    console.log('Mixed Workload Scenario Completed');
    console.log(`Started: ${data.startTime}`);
    console.log(`Ended: ${new Date().toISOString()}`);
}

// Summary
export function handleSummary(data) {
    const summary = {
        timestamp: new Date().toISOString(),
        scenario: 'mixed-workload',
        operations: {
            read: data.metrics.read_operations?.values.count || 0,
            write: data.metrics.write_operations?.values.count || 0,
            complex: data.metrics.complex_operations?.values.count || 0,
            total: (data.metrics.read_operations?.values.count || 0) +
                   (data.metrics.write_operations?.values.count || 0) +
                   (data.metrics.complex_operations?.values.count || 0),
        },
        latency: {
            read: {
                avg: data.metrics.read_latency?.values.avg,
                p95: data.metrics.read_latency?.values['p(95)'],
            },
            write: {
                avg: data.metrics.write_latency?.values.avg,
                p95: data.metrics.write_latency?.values['p(95)'],
            },
            complex: {
                avg: data.metrics.complex_latency?.values.avg,
                p95: data.metrics.complex_latency?.values['p(95)'],
            },
        },
        errorRate: data.metrics.operation_errors?.values.rate,
        thresholds: data.thresholds,
    };

    return {
        'stdout': JSON.stringify(summary, null, 2),
        'results/mixed-workload-summary.json': JSON.stringify(summary, null, 2),
    };
}
