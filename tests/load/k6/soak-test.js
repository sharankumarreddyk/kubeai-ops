/**
 * Soak Test
 *
 * Purpose: Extended duration test to detect memory leaks and stability issues
 * Configuration: Moderate load (30 VUs) for 1 hour
 * Goal: Verify system stability over extended periods
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend, Counter, Gauge } from 'k6/metrics';

// Custom metrics for soak analysis
const errorRate = new Rate('errors');
const memoryTrend = new Trend('memory_usage_trend');
const responseTimeTrend = new Trend('response_time_over_time');
const degradationGauge = new Gauge('performance_degradation');
const checkpointCounter = new Counter('checkpoints');

// Soak test configuration - moderate load for extended duration
export const options = {
    stages: [
        // Ramp-up phase
        { duration: '5m', target: 30 },   // Ramp up to 30 VUs

        // Main soak phase - 1 hour at steady load
        { duration: '60m', target: 30 },  // Hold at 30 VUs for 1 hour

        // Ramp-down phase
        { duration: '5m', target: 0 },    // Ramp down to 0
    ],

    thresholds: {
        // Strict thresholds for soak test - expect stability
        'http_req_duration': ['p(95)<500', 'p(99)<1000'],
        'http_req_failed': ['rate<0.01'],  // Very low error tolerance
        'errors': ['rate<0.01'],

        // Check for performance degradation over time
        'performance_degradation': ['value<1.5'], // Max 50% degradation
    },

    tags: {
        testType: 'soak',
        environment: __ENV.ENVIRONMENT || 'local',
    },

    // Long-running test configuration
    noConnectionReuse: false,
    userAgent: 'k6-soak-test/1.0',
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

// Baseline metrics for degradation comparison
let baselineResponseTime = null;
let checkpointInterval = 5 * 60 * 1000; // 5 minutes
let lastCheckpoint = Date.now();

// Generate consistent payloads for soak testing
function generateSoakPayload() {
    return JSON.stringify({
        customer_id: `soak-customer-${__VU}-${__ITER % 100}`,
        items: [
            {
                product_id: `product-${__ITER % 50}`,
                quantity: 2,
                price: 29.99,
            },
        ],
        shipping_address: {
            street: '456 Soak Test Blvd',
            city: 'Stability City',
            state: 'SK',
            zip: '54321',
            country: 'US',
        },
        metadata: {
            test_type: 'soak',
            vu: __VU,
            iteration: __ITER,
        },
    });
}

// Main soak test function
export default function () {
    const iterationStart = Date.now();

    group('Soak Test - Consistent Load', function () {
        // Simulate realistic user behavior with consistent patterns
        performReadOperations();
        sleep(1);

        performWriteOperations();
        sleep(1);

        performMixedOperations();
    });

    // Record response time for degradation analysis
    const iterationDuration = Date.now() - iterationStart;
    responseTimeTrend.add(iterationDuration);

    // Set baseline on first iteration
    if (baselineResponseTime === null && __ITER > 10) {
        baselineResponseTime = iterationDuration;
    }

    // Calculate degradation ratio
    if (baselineResponseTime !== null) {
        const degradation = iterationDuration / baselineResponseTime;
        degradationGauge.add(degradation);
    }

    // Periodic checkpoint logging
    if (Date.now() - lastCheckpoint > checkpointInterval) {
        checkpointCounter.add(1);
        console.log(`[Checkpoint] VU: ${__VU}, Iter: ${__ITER}, Duration: ${iterationDuration}ms`);
        lastCheckpoint = Date.now();
    }

    // Consistent think time for soak testing
    sleep(2);
}

function performReadOperations() {
    // List orders
    const listParams = {
        headers: headers,
        tags: { name: 'SoakListOrders', operation: 'read' },
    };

    const listResponse = http.get(`${BASE_URL}/api/v1/orders?limit=20`, listParams);

    const listSuccess = check(listResponse, {
        'List orders returns 200': (r) => r.status === 200,
        'List orders response time OK': (r) => r.timings.duration < 500,
    });

    errorRate.add(!listSuccess);

    // Get health status (monitors service memory/resources)
    const healthResponse = http.get(`${BASE_URL}/health`, {
        headers: headers,
        tags: { name: 'SoakHealthCheck' },
    });

    // Try to extract memory metrics from health endpoint
    if (healthResponse.status === 200) {
        try {
            const health = JSON.parse(healthResponse.body);
            if (health.memory_mb) {
                memoryTrend.add(health.memory_mb);
            }
        } catch {
            // Health endpoint may not include memory info
        }
    }
}

function performWriteOperations() {
    const payload = generateSoakPayload();
    const createParams = {
        headers: headers,
        tags: { name: 'SoakCreateOrder', operation: 'write' },
    };

    const createResponse = http.post(`${BASE_URL}/api/v1/orders`, payload, createParams);

    const createSuccess = check(createResponse, {
        'Create order returns 201': (r) => r.status === 201 || r.status === 200,
        'Create order response time OK': (r) => r.timings.duration < 500,
    });

    errorRate.add(!createSuccess);

    // Cleanup: Delete created orders to prevent database bloat during soak
    if (createResponse.status === 201 || createResponse.status === 200) {
        try {
            const body = JSON.parse(createResponse.body);
            const orderId = body.id || body.order_id;

            if (orderId && Math.random() < 0.5) { // Delete 50% of created orders
                sleep(0.5);
                http.del(`${BASE_URL}/api/v1/orders/${orderId}`, null, {
                    headers: headers,
                    tags: { name: 'SoakDeleteOrder', operation: 'cleanup' },
                });
            }
        } catch {
            // Ignore cleanup errors
        }
    }
}

function performMixedOperations() {
    // Search operations
    const searchResponse = http.get(
        `${BASE_URL}/api/v1/orders/search?status=pending`,
        { headers: headers, tags: { name: 'SoakSearchOrders' } }
    );

    check(searchResponse, {
        'Search returns OK': (r) => r.status === 200 || r.status === 404,
    });

    // Metrics endpoint (if available)
    const metricsResponse = http.get(`${BASE_URL}/metrics`, {
        headers: headers,
        tags: { name: 'SoakMetrics' },
    });

    // This endpoint may not exist, so we don't check status
}

// Setup
export function setup() {
    console.log('='.repeat(60));
    console.log('SOAK TEST STARTING');
    console.log('='.repeat(60));
    console.log(`Target URL: ${BASE_URL}`);
    console.log('Duration: ~70 minutes (5m ramp-up, 60m soak, 5m ramp-down)');
    console.log('VUs: 30 (constant during soak phase)');
    console.log('');
    console.log('Monitoring for:');
    console.log('  - Memory leaks (response time degradation)');
    console.log('  - Connection pool exhaustion');
    console.log('  - Database connection issues');
    console.log('  - Resource exhaustion');
    console.log('='.repeat(60));

    // Initial health check
    const healthCheck = http.get(`${BASE_URL}/health`, { headers: headers });

    const setupData = {
        startTime: new Date().toISOString(),
        startTimestamp: Date.now(),
        baseUrl: BASE_URL,
        initialHealth: healthCheck.status,
    };

    // Try to capture initial memory state
    if (healthCheck.status === 200) {
        try {
            const health = JSON.parse(healthCheck.body);
            setupData.initialMemory = health.memory_mb;
        } catch {
            setupData.initialMemory = 'unknown';
        }
    }

    return setupData;
}

// Teardown
export function teardown(data) {
    const endTime = new Date();
    const duration = (Date.now() - data.startTimestamp) / 1000 / 60;

    console.log('='.repeat(60));
    console.log('SOAK TEST COMPLETED');
    console.log('='.repeat(60));
    console.log(`Started: ${data.startTime}`);
    console.log(`Ended: ${endTime.toISOString()}`);
    console.log(`Duration: ${duration.toFixed(2)} minutes`);
    console.log('');
    console.log('Check the following for issues:');
    console.log('  - Gradual increase in response times (memory leak)');
    console.log('  - Increasing error rate over time');
    console.log('  - Memory usage trend in application metrics');
    console.log('='.repeat(60));
}

// Summary handler with soak-specific analysis
export function handleSummary(data) {
    const summary = {
        timestamp: new Date().toISOString(),
        testType: 'soak',
        duration: {
            totalSeconds: data.state?.testRunDurationMs / 1000,
            totalMinutes: data.state?.testRunDurationMs / 1000 / 60,
        },
        stability: {
            avgResponseTime: data.metrics.http_req_duration?.values.avg,
            p95ResponseTime: data.metrics.http_req_duration?.values['p(95)'],
            p99ResponseTime: data.metrics.http_req_duration?.values['p(99)'],
            maxResponseTime: data.metrics.http_req_duration?.values.max,
            errorRate: data.metrics.http_req_failed?.values.rate,
            totalRequests: data.metrics.http_reqs?.values.count,
        },
        degradation: {
            maxDegradation: data.metrics.performance_degradation?.values.max,
            avgDegradation: data.metrics.performance_degradation?.values.avg,
        },
        memory: {
            trend: data.metrics.memory_usage_trend?.values,
        },
        checkpoints: data.metrics.checkpoints?.values.count,
        thresholdResults: data.thresholds,
        analysis: analyzeSoakResults(data),
    };

    return {
        'stdout': JSON.stringify(summary, null, 2),
        'results/soak-test-summary.json': JSON.stringify(summary, null, 2),
    };
}

function analyzeSoakResults(data) {
    const analysis = {
        memoryLeak: false,
        performanceDegradation: false,
        connectionIssues: false,
        recommendations: [],
    };

    const maxDegradation = data.metrics.performance_degradation?.values.max || 1;
    const errorRate = data.metrics.http_req_failed?.values.rate || 0;

    // Check for performance degradation (potential memory leak)
    if (maxDegradation > 1.5) {
        analysis.performanceDegradation = true;
        analysis.memoryLeak = true;
        analysis.recommendations.push(
            'Significant performance degradation detected - investigate memory leaks'
        );
    }

    // Check for connection issues
    if (errorRate > 0.005) {
        analysis.connectionIssues = true;
        analysis.recommendations.push(
            'Errors detected during soak - check connection pools and timeouts'
        );
    }

    // Positive indicators
    if (maxDegradation <= 1.1 && errorRate < 0.001) {
        analysis.recommendations.push(
            'System showed excellent stability during soak test'
        );
    }

    return analysis;
}
