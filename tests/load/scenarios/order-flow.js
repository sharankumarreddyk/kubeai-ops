/**
 * Order Flow Scenario
 *
 * Purpose: Simulate complete order lifecycle with realistic user behavior
 * Flow: Create order -> Update order -> Get order -> Cancel order
 * Includes realistic think times and user behavior patterns
 */

import http from 'k6/http';
import { check, sleep, group, fail } from 'k6';
import { Rate, Trend, Counter } from 'k6/metrics';
import { randomString, randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.2.0/index.js';

// Custom metrics
const orderCreated = new Counter('orders_created');
const orderUpdated = new Counter('orders_updated');
const orderCancelled = new Counter('orders_cancelled');
const orderCompleted = new Counter('orders_completed');
const flowErrors = new Rate('flow_errors');
const orderLifecycleTime = new Trend('order_lifecycle_duration');

// Scenario configuration
export const options = {
    scenarios: {
        // Standard order flow
        standard_orders: {
            executor: 'ramping-vus',
            startVUs: 0,
            stages: [
                { duration: '1m', target: 20 },
                { duration: '5m', target: 20 },
                { duration: '1m', target: 0 },
            ],
            exec: 'standardOrderFlow',
            tags: { flow: 'standard' },
        },

        // Express orders (faster checkout)
        express_orders: {
            executor: 'constant-vus',
            vus: 5,
            duration: '5m',
            startTime: '1m',
            exec: 'expressOrderFlow',
            tags: { flow: 'express' },
        },

        // Browsing users (may abandon cart)
        browsing_users: {
            executor: 'ramping-vus',
            startVUs: 0,
            stages: [
                { duration: '30s', target: 10 },
                { duration: '5m', target: 10 },
                { duration: '30s', target: 0 },
            ],
            exec: 'browsingFlow',
            tags: { flow: 'browsing' },
        },
    },

    thresholds: {
        'http_req_duration': ['p(95)<500'],
        'http_req_failed': ['rate<0.05'],
        'flow_errors': ['rate<0.05'],
        'order_lifecycle_duration': ['p(95)<30000'], // 30 seconds max lifecycle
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

// Product catalog for realistic orders
const PRODUCTS = [
    { id: 'PROD-001', name: 'Widget A', price: 29.99 },
    { id: 'PROD-002', name: 'Widget B', price: 49.99 },
    { id: 'PROD-003', name: 'Gadget X', price: 99.99 },
    { id: 'PROD-004', name: 'Gadget Y', price: 149.99 },
    { id: 'PROD-005', name: 'Accessory Z', price: 19.99 },
];

// Customer segments
const CUSTOMERS = [
    { type: 'regular', discount: 0 },
    { type: 'premium', discount: 0.1 },
    { type: 'vip', discount: 0.2 },
];

// Generate realistic order payload
function generateOrder(customerType = 'regular') {
    const customer = CUSTOMERS.find(c => c.type === customerType) || CUSTOMERS[0];
    const numItems = randomIntBetween(1, 4);
    const items = [];

    for (let i = 0; i < numItems; i++) {
        const product = PRODUCTS[randomIntBetween(0, PRODUCTS.length - 1)];
        items.push({
            product_id: product.id,
            product_name: product.name,
            quantity: randomIntBetween(1, 3),
            unit_price: product.price,
            total_price: product.price * randomIntBetween(1, 3),
        });
    }

    return {
        customer_id: `customer-${randomString(8)}`,
        customer_type: customer.type,
        items: items,
        shipping_address: {
            street: `${randomIntBetween(100, 9999)} ${randomString(10)} Street`,
            city: ['New York', 'Los Angeles', 'Chicago', 'Houston', 'Phoenix'][randomIntBetween(0, 4)],
            state: ['NY', 'CA', 'IL', 'TX', 'AZ'][randomIntBetween(0, 4)],
            zip: `${randomIntBetween(10000, 99999)}`,
            country: 'US',
        },
        billing_address: {
            same_as_shipping: true,
        },
        payment_method: ['credit_card', 'debit_card', 'paypal'][randomIntBetween(0, 2)],
        discount_percent: customer.discount * 100,
        notes: `Order from ${customer.type} customer via load test`,
        metadata: {
            source: 'order-flow-test',
            session_id: randomString(16),
            user_agent: 'k6-load-test',
        },
    };
}

// Standard Order Flow - Complete lifecycle
export function standardOrderFlow() {
    const flowStart = Date.now();
    let orderId = null;

    group('Standard Order Flow', function () {
        // Step 1: Browse products (simulated)
        group('Browse Products', function () {
            const browseResponse = http.get(`${BASE_URL}/api/v1/products?limit=10`, {
                headers: headers,
                tags: { step: 'browse' },
            });

            check(browseResponse, {
                'Browse products OK': (r) => r.status === 200 || r.status === 404,
            });

            // User thinks about products
            sleep(randomIntBetween(2, 5));
        });

        // Step 2: Create Order
        group('Create Order', function () {
            const orderPayload = JSON.stringify(generateOrder('regular'));

            const createResponse = http.post(`${BASE_URL}/api/v1/orders`, orderPayload, {
                headers: headers,
                tags: { step: 'create' },
            });

            const createSuccess = check(createResponse, {
                'Order created': (r) => r.status === 200 || r.status === 201,
                'Order has ID': (r) => {
                    try {
                        const body = JSON.parse(r.body);
                        orderId = body.id || body.order_id;
                        return orderId !== undefined;
                    } catch {
                        return false;
                    }
                },
            });

            if (createSuccess) {
                orderCreated.add(1);
            } else {
                flowErrors.add(1);
                return; // Exit flow on failure
            }

            // User reviews order confirmation
            sleep(randomIntBetween(1, 3));
        });

        // Step 3: Get Order Details
        if (orderId) {
            group('View Order', function () {
                const getResponse = http.get(`${BASE_URL}/api/v1/orders/${orderId}`, {
                    headers: headers,
                    tags: { step: 'view' },
                });

                check(getResponse, {
                    'Order retrieved': (r) => r.status === 200,
                    'Order ID matches': (r) => {
                        try {
                            const body = JSON.parse(r.body);
                            return (body.id || body.order_id) === orderId;
                        } catch {
                            return false;
                        }
                    },
                });

                sleep(randomIntBetween(1, 2));
            });
        }

        // Step 4: Update Order (add note or change shipping)
        if (orderId) {
            group('Update Order', function () {
                const updatePayload = JSON.stringify({
                    notes: 'Please leave at front door',
                    shipping_method: 'express',
                });

                const updateResponse = http.patch(
                    `${BASE_URL}/api/v1/orders/${orderId}`,
                    updatePayload,
                    {
                        headers: headers,
                        tags: { step: 'update' },
                    }
                );

                const updateSuccess = check(updateResponse, {
                    'Order updated': (r) => r.status === 200 || r.status === 204,
                });

                if (updateSuccess) {
                    orderUpdated.add(1);
                }

                sleep(randomIntBetween(1, 2));
            });
        }

        // Step 5: Randomly cancel some orders (10% cancellation rate)
        if (orderId && Math.random() < 0.1) {
            group('Cancel Order', function () {
                const cancelResponse = http.post(
                    `${BASE_URL}/api/v1/orders/${orderId}/cancel`,
                    JSON.stringify({ reason: 'Changed my mind' }),
                    {
                        headers: headers,
                        tags: { step: 'cancel' },
                    }
                );

                const cancelSuccess = check(cancelResponse, {
                    'Order cancelled': (r) => r.status === 200 || r.status === 204,
                });

                if (cancelSuccess) {
                    orderCancelled.add(1);
                }
            });
        } else if (orderId) {
            orderCompleted.add(1);
        }
    });

    // Record lifecycle duration
    orderLifecycleTime.add(Date.now() - flowStart);

    // Think time before next order flow
    sleep(randomIntBetween(5, 15));
}

// Express Order Flow - Quick checkout
export function expressOrderFlow() {
    const flowStart = Date.now();

    group('Express Order Flow', function () {
        // Direct order creation with saved details
        const orderPayload = JSON.stringify({
            ...generateOrder('premium'),
            use_saved_address: true,
            use_saved_payment: true,
            express_checkout: true,
        });

        const createResponse = http.post(`${BASE_URL}/api/v1/orders`, orderPayload, {
            headers: headers,
            tags: { step: 'express_create' },
        });

        const success = check(createResponse, {
            'Express order created': (r) => r.status === 200 || r.status === 201,
        });

        if (success) {
            orderCreated.add(1);
            orderCompleted.add(1);
        } else {
            flowErrors.add(1);
        }
    });

    orderLifecycleTime.add(Date.now() - flowStart);

    // Shorter think time for express users
    sleep(randomIntBetween(2, 5));
}

// Browsing Flow - May not complete purchase
export function browsingFlow() {
    group('Browsing Flow', function () {
        // Browse products
        group('Browse Catalog', function () {
            for (let i = 0; i < randomIntBetween(2, 5); i++) {
                const page = randomIntBetween(0, 5);
                http.get(`${BASE_URL}/api/v1/products?limit=20&offset=${page * 20}`, {
                    headers: headers,
                    tags: { step: 'browse_catalog' },
                });

                // User looks at product listings
                sleep(randomIntBetween(2, 8));
            }
        });

        // View specific products
        group('View Products', function () {
            for (let i = 0; i < randomIntBetween(1, 3); i++) {
                const productId = PRODUCTS[randomIntBetween(0, PRODUCTS.length - 1)].id;
                http.get(`${BASE_URL}/api/v1/products/${productId}`, {
                    headers: headers,
                    tags: { step: 'view_product' },
                });

                // User reads product details
                sleep(randomIntBetween(3, 10));
            }
        });

        // 30% chance to add to cart and checkout
        if (Math.random() < 0.3) {
            group('Checkout', function () {
                const orderPayload = JSON.stringify(generateOrder('regular'));

                const createResponse = http.post(`${BASE_URL}/api/v1/orders`, orderPayload, {
                    headers: headers,
                    tags: { step: 'browsing_checkout' },
                });

                if (createResponse.status === 200 || createResponse.status === 201) {
                    orderCreated.add(1);
                    orderCompleted.add(1);
                }
            });
        }
        // 70% abandon without purchasing (realistic e-commerce behavior)
    });

    sleep(randomIntBetween(5, 15));
}

// Setup
export function setup() {
    console.log('Order Flow Scenario Starting');
    console.log(`Target: ${BASE_URL}`);
    console.log('Scenarios:');
    console.log('  - Standard Orders: Full lifecycle simulation');
    console.log('  - Express Orders: Quick checkout flow');
    console.log('  - Browsing Users: May abandon cart (realistic)');

    return {
        startTime: new Date().toISOString(),
    };
}

// Teardown
export function teardown(data) {
    console.log('Order Flow Scenario Completed');
    console.log(`Started: ${data.startTime}`);
    console.log(`Ended: ${new Date().toISOString()}`);
}

// Summary
export function handleSummary(data) {
    const summary = {
        timestamp: new Date().toISOString(),
        scenario: 'order-flow',
        orders: {
            created: data.metrics.orders_created?.values.count || 0,
            updated: data.metrics.orders_updated?.values.count || 0,
            cancelled: data.metrics.orders_cancelled?.values.count || 0,
            completed: data.metrics.orders_completed?.values.count || 0,
        },
        performance: {
            avgLifecycleTime: data.metrics.order_lifecycle_duration?.values.avg,
            p95LifecycleTime: data.metrics.order_lifecycle_duration?.values['p(95)'],
            errorRate: data.metrics.flow_errors?.values.rate,
        },
        thresholds: data.thresholds,
    };

    return {
        'stdout': JSON.stringify(summary, null, 2),
        'results/order-flow-summary.json': JSON.stringify(summary, null, 2),
    };
}
