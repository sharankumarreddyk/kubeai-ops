-- PostgreSQL Initialization Script
-- Creates databases and users for all microservices

-- =====================================================
-- Database Configuration
-- =====================================================

-- Create databases for each service
CREATE DATABASE api_gateway;
CREATE DATABASE order_service;
CREATE DATABASE notification_service;
CREATE DATABASE user_service;
CREATE DATABASE inventory_service;

-- =====================================================
-- User Configuration
-- =====================================================

-- Create application users with limited privileges
CREATE USER api_gateway_user WITH ENCRYPTED PASSWORD 'api_gateway_pass';
CREATE USER order_service_user WITH ENCRYPTED PASSWORD 'order_service_pass';
CREATE USER notification_service_user WITH ENCRYPTED PASSWORD 'notification_pass';
CREATE USER user_service_user WITH ENCRYPTED PASSWORD 'user_service_pass';
CREATE USER inventory_service_user WITH ENCRYPTED PASSWORD 'inventory_pass';

-- Create a read-only user for monitoring/reporting
CREATE USER readonly_user WITH ENCRYPTED PASSWORD 'readonly_pass';

-- =====================================================
-- Grant Privileges
-- =====================================================

-- API Gateway Database
GRANT ALL PRIVILEGES ON DATABASE api_gateway TO api_gateway_user;
\c api_gateway
GRANT ALL ON SCHEMA public TO api_gateway_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO api_gateway_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO api_gateway_user;

-- Order Service Database
\c postgres
GRANT ALL PRIVILEGES ON DATABASE order_service TO order_service_user;
\c order_service
GRANT ALL ON SCHEMA public TO order_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO order_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO order_service_user;

-- Create orders table schema
CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    order_number VARCHAR(50) UNIQUE NOT NULL,
    customer_id INTEGER NOT NULL,
    status VARCHAR(20) DEFAULT 'pending',
    total_amount DECIMAL(10, 2),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS order_items (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_orders_customer_id ON orders(customer_id);
CREATE INDEX idx_orders_status ON orders(status);
CREATE INDEX idx_order_items_order_id ON order_items(order_id);

-- Notification Service Database
\c postgres
GRANT ALL PRIVILEGES ON DATABASE notification_service TO notification_service_user;
\c notification_service
GRANT ALL ON SCHEMA public TO notification_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO notification_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO notification_service_user;

-- Create notifications table schema
CREATE TABLE IF NOT EXISTS notifications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL,
    type VARCHAR(50) NOT NULL,
    channel VARCHAR(20) NOT NULL,
    subject VARCHAR(255),
    content TEXT,
    status VARCHAR(20) DEFAULT 'pending',
    sent_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS notification_templates (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) UNIQUE NOT NULL,
    type VARCHAR(50) NOT NULL,
    subject_template TEXT,
    body_template TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_notifications_user_id ON notifications(user_id);
CREATE INDEX idx_notifications_status ON notifications(status);
CREATE INDEX idx_notifications_type ON notifications(type);

-- User Service Database
\c postgres
GRANT ALL PRIVILEGES ON DATABASE user_service TO user_service_user;
\c user_service
GRANT ALL ON SCHEMA public TO user_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO user_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO user_service_user;

-- Create users table schema
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    username VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    first_name VARCHAR(100),
    last_name VARCHAR(100),
    is_active BOOLEAN DEFAULT true,
    is_verified BOOLEAN DEFAULT false,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_roles (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_username ON users(username);
CREATE INDEX idx_user_roles_user_id ON user_roles(user_id);

-- Inventory Service Database
\c postgres
GRANT ALL PRIVILEGES ON DATABASE inventory_service TO inventory_service_user;
\c inventory_service
GRANT ALL ON SCHEMA public TO inventory_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO inventory_service_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO inventory_service_user;

-- Create inventory table schema
CREATE TABLE IF NOT EXISTS products (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    price DECIMAL(10, 2) NOT NULL,
    quantity INTEGER DEFAULT 0,
    reserved_quantity INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS inventory_transactions (
    id SERIAL PRIMARY KEY,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    transaction_type VARCHAR(20) NOT NULL,
    quantity INTEGER NOT NULL,
    reference_id VARCHAR(100),
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_products_sku ON products(sku);
CREATE INDEX idx_inventory_transactions_product_id ON inventory_transactions(product_id);
CREATE INDEX idx_inventory_transactions_type ON inventory_transactions(transaction_type);

-- =====================================================
-- Read-only User Configuration
-- =====================================================

\c postgres

-- Grant read-only access to all databases
GRANT CONNECT ON DATABASE api_gateway TO readonly_user;
GRANT CONNECT ON DATABASE order_service TO readonly_user;
GRANT CONNECT ON DATABASE notification_service TO readonly_user;
GRANT CONNECT ON DATABASE user_service TO readonly_user;
GRANT CONNECT ON DATABASE inventory_service TO readonly_user;

-- Grant SELECT on all tables in each database
\c api_gateway
GRANT USAGE ON SCHEMA public TO readonly_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO readonly_user;

\c order_service
GRANT USAGE ON SCHEMA public TO readonly_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO readonly_user;

\c notification_service
GRANT USAGE ON SCHEMA public TO readonly_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO readonly_user;

\c user_service
GRANT USAGE ON SCHEMA public TO readonly_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO readonly_user;

\c inventory_service
GRANT USAGE ON SCHEMA public TO readonly_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO readonly_user;

-- =====================================================
-- Extension Installation
-- =====================================================

\c postgres

-- Install useful extensions in each database
DO $$
DECLARE
    db_name TEXT;
    databases TEXT[] := ARRAY['api_gateway', 'order_service', 'notification_service', 'user_service', 'inventory_service'];
BEGIN
    FOREACH db_name IN ARRAY databases
    LOOP
        EXECUTE format('
            SELECT dblink_exec(''dbname=%s'', ''CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'');
        ', db_name);
    END LOOP;
EXCEPTION
    WHEN OTHERS THEN
        -- dblink might not be available, skip extension installation
        RAISE NOTICE 'Could not install extensions via dblink: %', SQLERRM;
END $$;

-- Log completion
DO $$
BEGIN
    RAISE NOTICE '========================================';
    RAISE NOTICE 'Database initialization completed!';
    RAISE NOTICE 'Created databases: api_gateway, order_service, notification_service, user_service, inventory_service';
    RAISE NOTICE 'Created service users with appropriate privileges';
    RAISE NOTICE 'Created read-only user for monitoring';
    RAISE NOTICE '========================================';
END $$;
