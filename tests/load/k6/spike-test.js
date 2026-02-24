/**
 * Spike Test
 *
 * Purpose: Test system behavior under sudden traffic spikes (10x normal)
 * Configuration: Rapid increase from baseline to 10x traffic
 * Goal: Verify autoscaling response and measure recovery time
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend, Counter, Gauge } from 'k6/metrics';

// Custom metrics for spike analysis
const errorRate = new Rate('errors');
const spikeErrors = new Rate('spike_phase_errors');
const recoveryErrors = new Rate('recovery_phase_errors');
const responseTimeTrend = new Trend('response_time_trend');
const spikeResponseTime = new Trend('spike_response_time');
const recoveryTime = new Gauge('recovery_time_seconds');
const requestsPerPhase = new Counter('requests_per_phase');

// Test phases tracking
const PHASES = {
    BASELINE: 'baseline',
    SPIKE: 'spike',
    RECOVERY: 'recovery',
};

// Spike test configuration - sudden 10x traffic increase
export const options = {
    stages: [
        // Baseline phase - normal traffic (10 VUs)
        { duration: '2m', target: 10 },   // Establish baseline

        // First spike - sudden 10x increase
        { duration: '10s', target: 100 }, // Rapid spike to 10x (100 VUs)
        { duration: '3m', target: 100 },  // Hold spike

        // Recovery phase
        { duration: '10s', target: 10 },  // Rapid drop back to baseline
        { duration: '2m', target: 10 },   // Recovery monitoring

        // Second spike - even more sudden
        { duration: '5s', target: 150 },  // Very rapid spike to 15x
        { duration: '2m', target: 150 },  // Hold spike

        // Final recovery
        { duration: '5s', target: 10 },   // Rapid drop
        { duration: '3m', target: 10 },   // Extended recovery monitoring

        // Ramp down
        { duration: '1m', target: 0 },    // Complete
    ],

    thresholds: {
        // Overall thresholds
        'http_req_duration': ['p(95)<2000'], // Allow higher latency during spikes
        'http_req_failed': ['rate<0.15'],    // Allow some errors during spikes

        // Phase-specific thresholds
        'spike_phase_errors': ['rate<0.20'], // Max 20% errors during spike
        'recovery_phase_errors': ['rate<0.05'], // Max 5% errors during recovery

        // Response time during spike
        'spike_response_time': ['p(95)<3000'], // Max 3s during spike
    },

    tags: {
        testType: 'spike',
        environment: __ENV.ENVIRONMENT || 'local',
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

// Baseline tracking for recovery measurement
let baselineResponseTime = null;
let spikeStartTime = null;
let recoveryStartTime = null;
let recoveryAchieved = false;

// Determine current phase based on VU count
function getCurrentPhase() {
    const activeVUs = __VU;
    if (activeVUs <= 15) return PHASES.BASELINE;
    if (activeVUs >= 80) return PHASES.SPIKE;
    return PHASES.RECOVERY;
}

// Generate spike test payload
function generateSpikePayload() {
    return JSON.stringify({
        customer_id: `spike-customer-${__VU}-${Date.now()}`,
        items: [
            {
                product_id: `product-${Math.floor(Math.random() * 100)}`,
                quantity: Math.floor(Math.random() * 5) + 1,
                price: parseFloat((Math.random() * 100 + 10).toFixed(2)),
            },
        ],
        shipping_address: {
            street: '789 Spike Test Lane',
            city: 'Surge City',
            state: 'SP',
            zip: '98765',
            country: 'US',
        },
        priority: 'high',
        metadata: {
            test_type: 'spike',
            phase: getCurrentPhase(),
            vu: __VU,
            timestamp: new Date().toISOString(),
        },
    });
}

// Main spike test function
export default function () {
    const phase = getCurrentPhase();
    const iterationStart = Date.now();

    requestsPerPhase.add(1, { phase: phase });

    group(`Spike Test - ${phase}`, function () {
        // Mix of operations based on phase
        if (phase === PHASES.SPIKE) {
            // During spike, focus on critical paths
            performSpikeOperations();
        } else {
            // During baseline/recovery, normal operations
            performNormalOperations();
        }
    });

    // Track response times and errors by phase
    const iterationDuration = Date.now() - iterationStart;
    responseTimeTrend.add(iterationDuration);

    if (phase === PHASES.SPIKE) {
        spikeResponseTime.add(iterationDuration);
    }

    // Baseline and recovery tracking
    trackRecovery(phase, iterationDuration);

    // Minimal sleep during spike, normal sleep otherwise
    const sleepTime = phase === PHASES.SPIKE ? 0.1 : 1;
    sleep(sleepTime);
}

function performSpikeOperations() {
    // High-frequency read operations during spike
    const listParams = {
        headers: headers,
        tags: { name: 'SpikeListOrders', phase: PHASES.SPIKE },
        timeout: '30s',
    };

    const listResponse = http.get(`${BASE_URL}/api/v1/orders?limit=10`, listParams);

    const listSuccess = check(listResponse, {
        'Spike: List orders responds': (r) => r.status === 200 || r.status === 429 || r.status === 503,
        'Spike: Not complete failure': (r) => r.status < 500 || r.status === 503,
    });

    if (!listSuccess) {
        spikeErrors.add(1);
        errorRate.add(1);
    } else {
        spikeErrors.add(0);
        errorRate.add(0);
    }

    // Some write operations during spike
    if (Math.random() < 0.3) {
        const payload = generateSpikePayload();
        const createResponse = http.post(
            `${BASE_URL}/api/v1/orders`,
            payload,
            {
                headers: headers,
                tags: { name: 'SpikeCreateOrder', phase: PHASES.SPIKE },
                timeout: '30s',
            }
        );

        const createSuccess = check(createResponse, {
            'Spike: Create order responds': (r) =>
                r.status === 200 || r.status === 201 || r.status === 429 || r.status === 503,
        });

        if (!createSuccess) {
            spikeErrors.add(1);
        } else {
            spikeErrors.add(0);
        }
    }
}

function performNormalOperations() {
    // Standard operations during baseline/recovery
    const listResponse = http.get(`${BASE_URL}/api/v1/orders?limit=20`, {
        headers: headers,
        tags: { name: 'NormalListOrders', phase: getCurrentPhase() },
    });

    const listSuccess = check(listResponse, {
        'Normal: List orders returns 200': (r) => r.status === 200,
        'Normal: Response time acceptable': (r) => r.timings.duration < 500,
    });

    if (!listSuccess) {
        if (getCurrentPhase() === PHASES.RECOVERY) {
            recoveryErrors.add(1);
        }
        errorRate.add(1);
    } else {
        if (getCurrentPhase() === PHASES.RECOVERY) {
            recoveryErrors.add(0);
        }
        errorRate.add(0);
    }

    // Create and verify order
    const payload = generateSpikePayload();
    const createResponse = http.post(`${BASE_URL}/api/v1/orders`, payload, {
        headers: headers,
        tags: { name: 'NormalCreateOrder', phase: getCurrentPhase() },
    });

    check(createResponse, {
        'Normal: Create order succeeds': (r) => r.status === 200 || r.status === 201,
    });
}

function trackRecovery(phase, duration) {
    // Set baseline during baseline phase
    if (phase === PHASES.BASELINE && baselineResponseTime === null && __ITER > 50) {
        baselineResponseTime = duration;
        console.log(`Baseline established: ${baselineResponseTime}ms`);
    }

    // Track spike start
    if (phase === PHASES.SPIKE && spikeStartTime === null) {
        spikeStartTime = Date.now();
        recoveryAchieved = false;
        console.log('Spike phase started');
    }

    // Track recovery
    if (phase === PHASES.RECOVERY && spikeStartTime !== null && !recoveryAchieved) {
        if (recoveryStartTime === null) {
            recoveryStartTime = Date.now();
            console.log('Recovery phase started');
        }

        // Check if recovered to baseline levels
        if (baselineResponseTime !== null && duration < baselineResponseTime * 1.2) {
            const recoveryDuration = (Date.now() - recoveryStartTime) / 1000;
            recoveryTime.add(recoveryDuration);
            recoveryAchieved = true;
            console.log(`Recovery achieved in ${recoveryDuration.toFixed(2)} seconds`);

            // Reset for next spike
            spikeStartTime = null;
            recoveryStartTime = null;
        }
    }
}

// Setup
export function setup() {
    console.log('='.repeat(60));
    console.log('SPIKE TEST STARTING');
    console.log('='.repeat(60));
    console.log(`Target URL: ${BASE_URL}`);
    console.log('');
    console.log('Test Pattern:');
    console.log('  1. Baseline: 10 VUs for 2 minutes');
    console.log('  2. First Spike: 10x increase (100 VUs) for 3 minutes');
    console.log('  3. Recovery: Back to 10 VUs for 2 minutes');
    console.log('  4. Second Spike: 15x increase (150 VUs) for 2 minutes');
    console.log('  5. Final Recovery: Extended monitoring');
    console.log('');
    console.log('Metrics to watch:');
    console.log('  - Response time during spike');
    console.log('  - Error rate during spike');
    console.log('  - Recovery time to baseline');
    console.log('  - Autoscaling behavior (check K8s metrics)');
    console.log('='.repeat(60));

    // Verify service
    const healthCheck = http.get(`${BASE_URL}/health`, { headers: headers });

    return {
        startTime: new Date().toISOString(),
        startTimestamp: Date.now(),
        baseUrl: BASE_URL,
        initialStatus: healthCheck.status,
    };
}

// Teardown
export function teardown(data) {
    const duration = (Date.now() - data.startTimestamp) / 1000 / 60;

    console.log('='.repeat(60));
    console.log('SPIKE TEST COMPLETED');
    console.log('='.repeat(60));
    console.log(`Started: ${data.startTime}`);
    console.log(`Ended: ${new Date().toISOString()}`);
    console.log(`Duration: ${duration.toFixed(2)} minutes`);
    console.log('');
    console.log('Review the following:');
    console.log('  - How quickly did the system respond to spikes?');
    console.log('  - Did autoscaling trigger? (Check K8s HPA)');
    console.log('  - How long did recovery take?');
    console.log('  - Were there any cascading failures?');
    console.log('='.repeat(60));
}

// Summary handler
export function handleSummary(data) {
    const summary = {
        timestamp: new Date().toISOString(),
        testType: 'spike',
        overview: {
            totalRequests: data.metrics.http_reqs?.values.count,
            maxVUs: data.metrics.vus?.values.max,
            overallErrorRate: data.metrics.http_req_failed?.values.rate,
        },
        spikePhase: {
            errorRate: data.metrics.spike_phase_errors?.values.rate,
            p95ResponseTime: data.metrics.spike_response_time?.values['p(95)'],
            p99ResponseTime: data.metrics.spike_response_time?.values['p(99)'],
            maxResponseTime: data.metrics.spike_response_time?.values.max,
        },
        recoveryPhase: {
            errorRate: data.metrics.recovery_phase_errors?.values.rate,
            recoveryTimeSeconds: data.metrics.recovery_time_seconds?.values.max,
        },
        responseTimeOverall: {
            avg: data.metrics.http_req_duration?.values.avg,
            p95: data.metrics.http_req_duration?.values['p(95)'],
            p99: data.metrics.http_req_duration?.values['p(99)'],
            max: data.metrics.http_req_duration?.values.max,
        },
        thresholdResults: data.thresholds,
        analysis: analyzeSpikeResults(data),
    };

    return {
        'stdout': JSON.stringify(summary, null, 2),
        'results/spike-test-summary.json': JSON.stringify(summary, null, 2),
    };
}

function analyzeSpikeResults(data) {
    const analysis = {
        spikeHandling: 'unknown',
        recoverySpeed: 'unknown',
        recommendations: [],
    };

    const spikeErrorRate = data.metrics.spike_phase_errors?.values.rate || 0;
    const recoveryErrorRate = data.metrics.recovery_phase_errors?.values.rate || 0;
    const recoveryTime = data.metrics.recovery_time_seconds?.values.max;

    // Analyze spike handling
    if (spikeErrorRate < 0.05) {
        analysis.spikeHandling = 'excellent';
        analysis.recommendations.push('System handled spikes well');
    } else if (spikeErrorRate < 0.15) {
        analysis.spikeHandling = 'acceptable';
        analysis.recommendations.push('Consider improving autoscaling response time');
    } else {
        analysis.spikeHandling = 'needs_improvement';
        analysis.recommendations.push('System struggled with spike - review capacity planning');
    }

    // Analyze recovery
    if (recoveryTime !== undefined) {
        if (recoveryTime < 30) {
            analysis.recoverySpeed = 'fast';
            analysis.recommendations.push('Excellent recovery time');
        } else if (recoveryTime < 120) {
            analysis.recoverySpeed = 'moderate';
            analysis.recommendations.push('Recovery time acceptable but could be improved');
        } else {
            analysis.recoverySpeed = 'slow';
            analysis.recommendations.push('Slow recovery - investigate resource cleanup and scaling');
        }
    }

    // Check for cascading issues
    if (recoveryErrorRate > 0.05) {
        analysis.recommendations.push(
            'Errors persisted during recovery - check for cascading failures'
        );
    }

    return analysis;
}
