/**
 * Basic Load Test
 *
 * Purpose: Standard load test to verify system handles expected traffic
 * Configuration: 50 VUs for 5 minutes with ramp-up/down
 * Thresholds: p95 < 500ms, error rate < 1%
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend } from 'k6/metrics';

// Custom metrics
const errorRate = new Rate('errors');
const orderCreationTrend = new Trend('order_creation_duration');
const orderListTrend = new Trend('order_list_duration');

// Test configuration
export const options = {
    stages: [
        // Ramp-up phase
        { duration: '1m', target: 25 },   // Ramp up to 25 VUs
        { duration: '30s', target: 50 },  // Ramp up to 50 VUs

        // Steady state
        { duration: '3m', target: 50 },   // Stay at 50 VUs for 3 minutes

        // Ramp-down phase
        { duration: '30s', target: 25 },  // Ramp down to 25 VUs
        { duration: '1m', target: 0 },    // Ramp down to 0 VUs
    ],

    thresholds: {
        // Response time thresholds
        'http_req_duration': ['p(95)<500', 'p(99)<1000'],
        'http_req_duration{name:GetOrders}': ['p(95)<300'],
        'http_req_duration{name:CreateOrder}': ['p(95)<500'],

        // Error rate thresholds
        'http_req_failed': ['rate<0.01'],  // Error rate < 1%
        'errors': ['rate<0.01'],

        // Custom metric thresholds
        'order_creation_duration': ['p(95)<500'],
        'order_list_duration': ['p(95)<300'],
    },

    // Tags for result organization
    tags: {
        testType: 'basic-load',
        environment: __ENV.ENVIRONMENT || 'local',
    },
};

// Configuration from environment
const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const API_KEY = __ENV.API_KEY || 'test-api-key';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || 'test-token';

// Common headers
const headers = {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${AUTH_TOKEN}`,
    'X-API-Key': API_KEY,
};

// Test data generators
function generateOrderPayload() {
    const orderId = `order-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
    return JSON.stringify({
        customer_id: `customer-${Math.floor(Math.random() * 1000)}`,
        items: [
            {
                product_id: `product-${Math.floor(Math.random() * 100)}`,
                quantity: Math.floor(Math.random() * 5) + 1,
                price: parseFloat((Math.random() * 100 + 10).toFixed(2)),
            },
            {
                product_id: `product-${Math.floor(Math.random() * 100)}`,
                quantity: Math.floor(Math.random() * 3) + 1,
                price: parseFloat((Math.random() * 50 + 5).toFixed(2)),
            },
        ],
        shipping_address: {
            street: '123 Test Street',
            city: 'Test City',
            state: 'TS',
            zip: '12345',
            country: 'US',
        },
        payment_method: 'credit_card',
        metadata: {
            source: 'load-test',
            test_id: orderId,
        },
    });
}

// Main test function
export default function () {
    // Group: List Orders (GET)
    group('List Orders', function () {
        const params = {
            headers: headers,
            tags: { name: 'GetOrders' },
        };

        const startTime = Date.now();
        const response = http.get(`${BASE_URL}/api/v1/orders?limit=10&offset=0`, params);
        const duration = Date.now() - startTime;

        orderListTrend.add(duration);

        const success = check(response, {
            'GET /orders returns 200': (r) => r.status === 200,
            'GET /orders response has orders array': (r) => {
                try {
                    const body = JSON.parse(r.body);
                    return Array.isArray(body.orders) || Array.isArray(body.data);
                } catch {
                    return false;
                }
            },
            'GET /orders response time < 500ms': (r) => r.timings.duration < 500,
        });

        errorRate.add(!success);
    });

    sleep(1); // Think time between actions

    // Group: Create Order (POST)
    group('Create Order', function () {
        const payload = generateOrderPayload();
        const params = {
            headers: headers,
            tags: { name: 'CreateOrder' },
        };

        const startTime = Date.now();
        const response = http.post(`${BASE_URL}/api/v1/orders`, payload, params);
        const duration = Date.now() - startTime;

        orderCreationTrend.add(duration);

        const success = check(response, {
            'POST /orders returns 201 or 200': (r) => r.status === 201 || r.status === 200,
            'POST /orders returns order ID': (r) => {
                try {
                    const body = JSON.parse(r.body);
                    return body.id || body.order_id;
                } catch {
                    return false;
                }
            },
            'POST /orders response time < 500ms': (r) => r.timings.duration < 500,
        });

        errorRate.add(!success);

        // Store order ID for potential follow-up requests
        if (response.status === 201 || response.status === 200) {
            try {
                const body = JSON.parse(response.body);
                const orderId = body.id || body.order_id;

                // Optionally get the created order
                if (orderId && Math.random() < 0.3) { // 30% chance to fetch created order
                    sleep(0.5);
                    const getResponse = http.get(
                        `${BASE_URL}/api/v1/orders/${orderId}`,
                        { headers: headers, tags: { name: 'GetOrder' } }
                    );

                    check(getResponse, {
                        'GET /orders/{id} returns 200': (r) => r.status === 200,
                    });
                }
            } catch {
                // Ignore JSON parse errors
            }
        }
    });

    sleep(2); // Think time before next iteration
}

// Setup function - runs once before test
export function setup() {
    console.log(`Starting basic load test against ${BASE_URL}`);

    // Health check
    const healthResponse = http.get(`${BASE_URL}/health`, { headers: headers });

    if (healthResponse.status !== 200) {
        console.warn(`Health check returned status ${healthResponse.status}`);
    }

    return {
        startTime: new Date().toISOString(),
        baseUrl: BASE_URL,
    };
}

// Teardown function - runs once after test
export function teardown(data) {
    console.log(`Basic load test completed. Started at: ${data.startTime}`);
    console.log(`Test ran against: ${data.baseUrl}`);
}

// Handle test summary
export function handleSummary(data) {
    const summary = {
        timestamp: new Date().toISOString(),
        testType: 'basic-load',
        metrics: {
            http_req_duration_p95: data.metrics.http_req_duration?.values['p(95)'],
            http_req_duration_p99: data.metrics.http_req_duration?.values['p(99)'],
            http_req_failed_rate: data.metrics.http_req_failed?.values.rate,
            http_reqs_rate: data.metrics.http_reqs?.values.rate,
            vus_max: data.metrics.vus?.values.max,
        },
        thresholds: data.thresholds,
    };

    return {
        'stdout': JSON.stringify(summary, null, 2),
        'results/basic-load-summary.json': JSON.stringify(summary, null, 2),
    };
}
