/**
 * Notification Flow Scenario
 *
 * Purpose: Test notification system under load
 * Flow: Send notifications -> Track delivery -> Verify confirmation
 * Channels: Email, SMS, Push, Webhook
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend, Counter } from 'k6/metrics';
import { randomString, randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.2.0/index.js';

// Custom metrics
const notificationsSent = new Counter('notifications_sent');
const notificationsDelivered = new Counter('notifications_delivered');
const notificationsFailed = new Counter('notifications_failed');
const deliveryLatency = new Trend('notification_delivery_latency');
const channelErrors = new Rate('channel_errors');

// Channel-specific metrics
const emailSent = new Counter('email_sent');
const smsSent = new Counter('sms_sent');
const pushSent = new Counter('push_sent');
const webhookSent = new Counter('webhook_sent');

// Scenario configuration
export const options = {
    scenarios: {
        // Steady notification flow
        steady_notifications: {
            executor: 'constant-arrival-rate',
            rate: 50,  // 50 notifications per second
            timeUnit: '1s',
            duration: '5m',
            preAllocatedVUs: 20,
            maxVUs: 50,
            exec: 'sendNotification',
            tags: { scenario: 'steady' },
        },

        // Bulk notification (e.g., marketing campaign)
        bulk_notifications: {
            executor: 'shared-iterations',
            vus: 10,
            iterations: 1000,
            startTime: '2m',
            maxDuration: '3m',
            exec: 'bulkNotification',
            tags: { scenario: 'bulk' },
        },

        // Priority notifications (urgent alerts)
        priority_notifications: {
            executor: 'constant-vus',
            vus: 5,
            duration: '5m',
            exec: 'priorityNotification',
            tags: { scenario: 'priority' },
        },
    },

    thresholds: {
        'http_req_duration': ['p(95)<1000'],
        'http_req_failed': ['rate<0.05'],
        'notification_delivery_latency': ['p(95)<5000'], // 5s max delivery
        'channel_errors': ['rate<0.05'],
    },
};

// Configuration
const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const NOTIFICATION_URL = __ENV.NOTIFICATION_URL || `${BASE_URL}/api/v1/notifications`;
const API_KEY = __ENV.API_KEY || 'test-api-key';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || 'test-token';

const headers = {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${AUTH_TOKEN}`,
    'X-API-Key': API_KEY,
};

// Notification channels
const CHANNELS = ['email', 'sms', 'push', 'webhook'];

// Notification templates
const TEMPLATES = {
    order_confirmation: {
        subject: 'Order Confirmation',
        body: 'Your order {{order_id}} has been confirmed.',
        channels: ['email', 'push'],
    },
    shipping_update: {
        subject: 'Shipping Update',
        body: 'Your order {{order_id}} is on its way!',
        channels: ['email', 'sms', 'push'],
    },
    payment_received: {
        subject: 'Payment Received',
        body: 'Payment of ${{amount}} received.',
        channels: ['email'],
    },
    alert: {
        subject: 'System Alert',
        body: 'Alert: {{message}}',
        channels: ['email', 'sms', 'push', 'webhook'],
    },
    promotion: {
        subject: 'Special Offer',
        body: '{{discount}}% off your next order!',
        channels: ['email', 'push'],
    },
};

// Generate notification payload
function generateNotificationPayload(templateType = 'order_confirmation', channel = null) {
    const template = TEMPLATES[templateType] || TEMPLATES.order_confirmation;
    const selectedChannel = channel || template.channels[randomIntBetween(0, template.channels.length - 1)];

    const payload = {
        notification_id: `notif-${randomString(12)}`,
        channel: selectedChannel,
        template: templateType,
        recipient: generateRecipient(selectedChannel),
        subject: template.subject,
        body: template.body,
        variables: {
            order_id: `ORD-${randomString(8)}`,
            amount: randomIntBetween(10, 500),
            message: 'Test alert message',
            discount: randomIntBetween(10, 50),
        },
        priority: 'normal',
        metadata: {
            source: 'notification-flow-test',
            timestamp: new Date().toISOString(),
        },
    };

    return payload;
}

function generateRecipient(channel) {
    switch (channel) {
        case 'email':
            return {
                email: `user-${randomString(8)}@test.example.com`,
                name: `Test User ${randomIntBetween(1, 1000)}`,
            };
        case 'sms':
            return {
                phone: `+1${randomIntBetween(2000000000, 9999999999)}`,
            };
        case 'push':
            return {
                device_token: `device-token-${randomString(32)}`,
                platform: ['ios', 'android'][randomIntBetween(0, 1)],
            };
        case 'webhook':
            return {
                url: `https://webhook.test.example.com/callback/${randomString(16)}`,
                secret: randomString(32),
            };
        default:
            return { email: `default@test.example.com` };
    }
}

// Track channel-specific metrics
function trackChannelMetric(channel, success) {
    const counters = {
        email: emailSent,
        sms: smsSent,
        push: pushSent,
        webhook: webhookSent,
    };

    if (counters[channel]) {
        counters[channel].add(1);
    }

    if (success) {
        notificationsSent.add(1);
    } else {
        notificationsFailed.add(1);
    }
}

// Send single notification
export function sendNotification() {
    const templateTypes = Object.keys(TEMPLATES);
    const templateType = templateTypes[randomIntBetween(0, templateTypes.length - 1)];
    const payload = generateNotificationPayload(templateType);

    group('Send Notification', function () {
        const startTime = Date.now();

        const response = http.post(
            NOTIFICATION_URL,
            JSON.stringify(payload),
            {
                headers: headers,
                tags: { channel: payload.channel, template: templateType },
            }
        );

        const success = check(response, {
            'Notification accepted': (r) => r.status === 200 || r.status === 201 || r.status === 202,
            'Response has notification ID': (r) => {
                try {
                    const body = JSON.parse(r.body);
                    return body.notification_id || body.id;
                } catch {
                    return true; // Some APIs return empty 202
                }
            },
        });

        trackChannelMetric(payload.channel, success);

        if (!success) {
            channelErrors.add(1);
        } else {
            channelErrors.add(0);

            // Check delivery status (if supported)
            if (response.status === 200 || response.status === 201) {
                try {
                    const body = JSON.parse(response.body);
                    const notifId = body.notification_id || body.id;

                    if (notifId) {
                        sleep(1); // Wait for processing

                        const statusResponse = http.get(
                            `${NOTIFICATION_URL}/${notifId}/status`,
                            { headers: headers, tags: { operation: 'status_check' } }
                        );

                        if (statusResponse.status === 200) {
                            try {
                                const status = JSON.parse(statusResponse.body);
                                if (status.status === 'delivered' || status.delivered) {
                                    notificationsDelivered.add(1);
                                    deliveryLatency.add(Date.now() - startTime);
                                }
                            } catch {
                                // Status endpoint may not be available
                            }
                        }
                    }
                } catch {
                    // Ignore parse errors
                }
            }
        }
    });

    // Think time
    sleep(randomIntBetween(1, 3));
}

// Bulk notification sending
export function bulkNotification() {
    group('Bulk Notification', function () {
        // Generate batch of notifications
        const batchSize = randomIntBetween(10, 50);
        const notifications = [];

        for (let i = 0; i < batchSize; i++) {
            notifications.push(generateNotificationPayload('promotion', 'email'));
        }

        const batchPayload = JSON.stringify({
            notifications: notifications,
            batch_id: `batch-${randomString(12)}`,
            priority: 'low',
            schedule: null, // Send immediately
        });

        const response = http.post(
            `${NOTIFICATION_URL}/batch`,
            batchPayload,
            {
                headers: headers,
                tags: { operation: 'bulk_send', batch_size: batchSize.toString() },
            }
        );

        const success = check(response, {
            'Batch accepted': (r) => r.status === 200 || r.status === 201 || r.status === 202,
            'Batch ID returned': (r) => {
                try {
                    const body = JSON.parse(r.body);
                    return body.batch_id || body.id;
                } catch {
                    return true;
                }
            },
        });

        if (success) {
            notificationsSent.add(batchSize);
            emailSent.add(batchSize);
        } else {
            notificationsFailed.add(batchSize);
            channelErrors.add(1);
        }
    });

    // Longer wait between bulk operations
    sleep(randomIntBetween(2, 5));
}

// Priority notification
export function priorityNotification() {
    group('Priority Notification', function () {
        const payload = {
            ...generateNotificationPayload('alert'),
            priority: 'high',
            retry_policy: {
                max_retries: 3,
                retry_delay_seconds: 5,
            },
            delivery_guarantee: 'at_least_once',
        };

        const startTime = Date.now();

        const response = http.post(
            `${NOTIFICATION_URL}/priority`,
            JSON.stringify(payload),
            {
                headers: headers,
                tags: { operation: 'priority_send', channel: payload.channel },
                timeout: '10s',
            }
        );

        const success = check(response, {
            'Priority notification accepted': (r) => r.status === 200 || r.status === 201,
            'Confirmation received': (r) => {
                try {
                    const body = JSON.parse(r.body);
                    return body.confirmed || body.status === 'queued';
                } catch {
                    return false;
                }
            },
        });

        trackChannelMetric(payload.channel, success);

        if (success) {
            // Priority notifications should track delivery
            try {
                const body = JSON.parse(response.body);
                const notifId = body.notification_id || body.id;

                if (notifId) {
                    // Poll for delivery confirmation
                    for (let attempt = 0; attempt < 5; attempt++) {
                        sleep(1);

                        const statusResponse = http.get(
                            `${NOTIFICATION_URL}/${notifId}/status`,
                            { headers: headers }
                        );

                        if (statusResponse.status === 200) {
                            const status = JSON.parse(statusResponse.body);
                            if (status.status === 'delivered') {
                                notificationsDelivered.add(1);
                                deliveryLatency.add(Date.now() - startTime);
                                break;
                            }
                        }
                    }
                }
            } catch {
                // Ignore tracking errors
            }
        } else {
            channelErrors.add(1);
        }
    });

    sleep(randomIntBetween(3, 8));
}

// Setup
export function setup() {
    console.log('Notification Flow Scenario Starting');
    console.log(`Target: ${NOTIFICATION_URL}`);
    console.log('Scenarios:');
    console.log('  - Steady: 50 notifications/second');
    console.log('  - Bulk: 1000 batch notifications');
    console.log('  - Priority: High-priority alert notifications');
    console.log('Channels: email, sms, push, webhook');

    return {
        startTime: new Date().toISOString(),
    };
}

// Teardown
export function teardown(data) {
    console.log('Notification Flow Scenario Completed');
    console.log(`Started: ${data.startTime}`);
}

// Summary
export function handleSummary(data) {
    const summary = {
        timestamp: new Date().toISOString(),
        scenario: 'notification-flow',
        notifications: {
            total_sent: data.metrics.notifications_sent?.values.count || 0,
            delivered: data.metrics.notifications_delivered?.values.count || 0,
            failed: data.metrics.notifications_failed?.values.count || 0,
        },
        channels: {
            email: data.metrics.email_sent?.values.count || 0,
            sms: data.metrics.sms_sent?.values.count || 0,
            push: data.metrics.push_sent?.values.count || 0,
            webhook: data.metrics.webhook_sent?.values.count || 0,
        },
        performance: {
            avgDeliveryLatency: data.metrics.notification_delivery_latency?.values.avg,
            p95DeliveryLatency: data.metrics.notification_delivery_latency?.values['p(95)'],
            errorRate: data.metrics.channel_errors?.values.rate,
        },
        thresholds: data.thresholds,
    };

    return {
        'stdout': JSON.stringify(summary, null, 2),
        'results/notification-flow-summary.json': JSON.stringify(summary, null, 2),
    };
}
