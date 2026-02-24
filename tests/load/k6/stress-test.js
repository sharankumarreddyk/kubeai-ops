/**
 * Stress Test
 *
 * Purpose: Find system breaking point by progressively increasing load
 * Configuration: Increase VUs from 10 to 500 over time
 * Goal: Identify maximum system capacity and failure modes
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend, Counter, Gauge } from 'k6/metrics';

// Custom metrics for stress analysis
const errorRate = new Rate('errors');
const breakingPointErrors = new Rate('breaking_point_errors');
const responseTime = new Trend('response_time_trend');
const errorCounter = new Counter('total_errors');
const currentLoad = new Gauge('current_load_level');

// Stress test configuration - progressive load increase
export const options = {
    stages: [
        // Warm-up phase
        { duration: '2m', target: 10 },    // Start with 10 VUs

        // Progressive increase
        { duration: '3m', target: 50 },    // Increase to 50 VUs
        { duration: '3m', target: 100 },   // Increase to 100 VUs
        { duration: '3m', target: 200 },   // Increase to 200 VUs
        { duration: '3m', target: 300 },   // Increase to 300 VUs
        { duration: '3m', target: 400 },   // Increase to 400 VUs
        { duration: '5m', target: 500 },   // Push to 500 VUs

        // Hold at peak
        { duration: '5m', target: 500 },   // Maintain peak load

        // Recovery phase
        { duration: '5m', target: 0 },     // Ramp down to 0
    ],

    thresholds: {
        // More lenient thresholds for stress testing - we expect degradation
        'http_req_duration': ['p(95)<2000'],  // Accept higher latency
        'http_req_failed': ['rate<0.10'],     // Accept up to 10% errors
        'errors': ['rate<0.15'],

        // Track breaking point metrics
        'breaking_point_errors': ['rate<0.50'], // Alert if > 50% errors
    },

    tags: {
        testType: 'stress',
        environment: __ENV.ENVIRONMENT || 'local',
    },

    // More aggressive timeout for stress testing
    httpDebug: 'false',
    insecureSkipTLSVerify: true,
    noConnectionReuse: false,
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

// Load level tracking
let currentVUs = 0;

// Generate varying complexity payloads
function generatePayload(complexity = 'medium') {
    const itemCount = complexity === 'high' ? 10 : complexity === 'medium' ? 5 : 2;
    const items = [];

    for (let i = 0; i < itemCount; i++) {
        items.push({
            product_id: `product-${Math.floor(Math.random() * 1000)}`,
            quantity: Math.floor(Math.random() * 10) + 1,
            price: parseFloat((Math.random() * 200 + 10).toFixed(2)),
            metadata: {
                stress_test: true,
                complexity: complexity,
            },
        });
    }

    return JSON.stringify({
        customer_id: `stress-customer-${Math.floor(Math.random() * 10000)}`,
        items: items,
        shipping_address: {
            street: `${Math.floor(Math.random() * 9999)} Stress Test Ave`,
            city: 'Load City',
            state: 'ST',
            zip: `${Math.floor(Math.random() * 90000) + 10000}`,
            country: 'US',
        },
        priority: Math.random() > 0.8 ? 'high' : 'normal',
        notes: `Stress test order generated at ${new Date().toISOString()}`,
    });
}

// Main stress test function
export default function () {
    // Update current load gauge
    currentLoad.add(__VU);

    // Vary request types based on load level
    const loadLevel = __VU;
    let complexity = 'low';
    if (loadLevel > 200) complexity = 'high';
    else if (loadLevel > 100) complexity = 'medium';

    // Mix of read and write operations
    group('Stress Test Operations', function () {
        // Heavy read operations (60% of requests)
        if (Math.random() < 0.6) {
            stressReadOperations();
        }

        // Write operations (40% of requests)
        if (Math.random() < 0.4) {
            stressWriteOperations(complexity);
        }
    });

    // Minimal sleep to maximize stress
    sleep(Math.random() * 0.5);
}

function stressReadOperations() {
    // List orders with pagination
    const page = Math.floor(Math.random() * 10);
    const params = {
        headers: headers,
        tags: { name: 'StressGetOrders', operation: 'read' },
        timeout: '30s',
    };

    const startTime = Date.now();
    const listResponse = http.get(
        `${BASE_URL}/api/v1/orders?limit=50&offset=${page * 50}`,
        params
    );
    const duration = Date.now() - startTime;

    responseTime.add(duration);

    const listSuccess = check(listResponse, {
        'List orders status OK': (r) => r.status === 200 || r.status === 429,
        'List orders not server error': (r) => r.status < 500,
    });

    if (!listSuccess) {
        errorCounter.add(1);
        errorRate.add(1);
        if (listResponse.status >= 500) {
            breakingPointErrors.add(1);
        }
    } else {
        errorRate.add(0);
        breakingPointErrors.add(0);
    }

    // Search orders
    const searchResponse = http.get(
        `${BASE_URL}/api/v1/orders/search?status=pending&limit=20`,
        { headers: headers, tags: { name: 'StressSearchOrders' }, timeout: '30s' }
    );

    check(searchResponse, {
        'Search orders not server error': (r) => r.status < 500,
    });
}

function stressWriteOperations(complexity) {
    const payload = generatePayload(complexity);
    const params = {
        headers: headers,
        tags: { name: 'StressCreateOrder', operation: 'write', complexity: complexity },
        timeout: '30s',
    };

    const startTime = Date.now();
    const createResponse = http.post(`${BASE_URL}/api/v1/orders`, payload, params);
    const duration = Date.now() - startTime;

    responseTime.add(duration);

    const createSuccess = check(createResponse, {
        'Create order accepted': (r) => r.status === 200 || r.status === 201 || r.status === 429,
        'Create order not server error': (r) => r.status < 500,
    });

    if (!createSuccess) {
        errorCounter.add(1);
        errorRate.add(1);
        if (createResponse.status >= 500) {
            breakingPointErrors.add(1);
            console.error(`Server error at VU ${__VU}: Status ${createResponse.status}`);
        }
    } else {
        errorRate.add(0);
        breakingPointErrors.add(0);

        // If order created, try to update it (additional stress)
        if (createResponse.status === 201 || createResponse.status === 200) {
            try {
                const body = JSON.parse(createResponse.body);
                const orderId = body.id || body.order_id;

                if (orderId && Math.random() < 0.2) { // 20% chance to update
                    const updatePayload = JSON.stringify({
                        status: 'processing',
                        notes: 'Updated during stress test',
                    });

                    http.patch(
                        `${BASE_URL}/api/v1/orders/${orderId}`,
                        updatePayload,
                        { headers: headers, tags: { name: 'StressUpdateOrder' }, timeout: '30s' }
                    );
                }
            } catch {
                // Ignore parse errors under stress
            }
        }
    }
}

// Setup
export function setup() {
    console.log('='.repeat(60));
    console.log('STRESS TEST STARTING');
    console.log('='.repeat(60));
    console.log(`Target URL: ${BASE_URL}`);
    console.log('This test will progressively increase load to find breaking points.');
    console.log('Expected: Performance degradation and potential errors at high load.');
    console.log('='.repeat(60));

    // Verify service is accessible
    const healthCheck = http.get(`${BASE_URL}/health`, {
        headers: headers,
        timeout: '10s',
    });

    if (healthCheck.status !== 200) {
        console.warn(`Warning: Health check returned ${healthCheck.status}`);
    }

    return {
        startTime: new Date().toISOString(),
        baseUrl: BASE_URL,
    };
}

// Teardown
export function teardown(data) {
    console.log('='.repeat(60));
    console.log('STRESS TEST COMPLETED');
    console.log('='.repeat(60));
    console.log(`Started: ${data.startTime}`);
    console.log(`Ended: ${new Date().toISOString()}`);
    console.log('Review results to identify:');
    console.log('  - Maximum sustainable load (VUs)');
    console.log('  - Breaking point (when errors spike)');
    console.log('  - Recovery behavior');
    console.log('='.repeat(60));
}

// Summary handler
export function handleSummary(data) {
    const summary = {
        timestamp: new Date().toISOString(),
        testType: 'stress',
        analysis: {
            maxVUs: data.metrics.vus?.values.max,
            totalRequests: data.metrics.http_reqs?.values.count,
            avgRequestDuration: data.metrics.http_req_duration?.values.avg,
            p95RequestDuration: data.metrics.http_req_duration?.values['p(95)'],
            p99RequestDuration: data.metrics.http_req_duration?.values['p(99)'],
            maxRequestDuration: data.metrics.http_req_duration?.values.max,
            errorRate: data.metrics.http_req_failed?.values.rate,
            totalErrors: data.metrics.total_errors?.values.count,
            breakingPointErrorRate: data.metrics.breaking_point_errors?.values.rate,
        },
        thresholdResults: data.thresholds,
        recommendations: generateRecommendations(data),
    };

    return {
        'stdout': JSON.stringify(summary, null, 2),
        'results/stress-test-summary.json': JSON.stringify(summary, null, 2),
    };
}

function generateRecommendations(data) {
    const recommendations = [];
    const errorRate = data.metrics.http_req_failed?.values.rate || 0;
    const p95 = data.metrics.http_req_duration?.values['p(95)'] || 0;

    if (errorRate > 0.05) {
        recommendations.push('High error rate detected - consider scaling resources');
    }

    if (p95 > 1000) {
        recommendations.push('High p95 latency - investigate bottlenecks');
    }

    if (errorRate < 0.01 && p95 < 500) {
        recommendations.push('System handled stress well - consider higher load targets');
    }

    return recommendations;
}
