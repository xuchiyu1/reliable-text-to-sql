-- V1.3 step 4c: meanings for the Sakila tables, stored IN MySQL as comments (same idea as sql/comments.sql
-- for Postgres). src/introspect.py reads TABLE_COMMENT / COLUMN_COMMENT from information_schema, so the
-- model sees them without a hand-written schema doc. The official Sakila files stay unchanged; this file
-- runs after them (init order 03), as root.
-- MySQL has no COMMENT ON COLUMN: a column comment is set with MODIFY COLUMN, which must repeat the
-- column's full definition. The definitions below are copied from sql/sakila/sakila-schema.sql.
USE sakila;

ALTER TABLE actor COMMENT = 'One row = one actor.';
ALTER TABLE address COMMENT = 'Street addresses of customers, staff and stores.';
ALTER TABLE category COMMENT = 'Film genres (e.g. Action, Comedy).';
ALTER TABLE city COMMENT = 'One row = one city.';
ALTER TABLE country COMMENT = 'One row = one country.';
ALTER TABLE customer COMMENT = 'One row = one customer. Each customer is registered at one store.';
ALTER TABLE film COMMENT = 'One row = one film title in the catalog (not a physical copy).';
ALTER TABLE film_actor COMMENT = 'Which actors appear in which films (one row per film-actor pair).';
ALTER TABLE film_category COMMENT = 'The genre of each film (one row per film).';
ALTER TABLE inventory COMMENT = 'One row = one physical copy of a film in one store. Rentals point to a copy, not to the film.';
ALTER TABLE language COMMENT = 'Languages a film can be in.';
ALTER TABLE payment COMMENT = 'One row = one payment made by a customer.';
ALTER TABLE rental COMMENT = 'One row = one rental of one copy (inventory item) by one customer.';
ALTER TABLE staff COMMENT = 'One row = one store employee.';
ALTER TABLE store COMMENT = 'One row = one store.';

ALTER TABLE film MODIFY COLUMN rental_duration TINYINT UNSIGNED NOT NULL DEFAULT 3
    COMMENT 'length of the rental period, in days';
ALTER TABLE film MODIFY COLUMN rental_rate DECIMAL(4,2) NOT NULL DEFAULT 4.99
    COMMENT 'list price to rent the film for rental_duration days (not money received; that is payment.amount)';
ALTER TABLE film MODIFY COLUMN length SMALLINT UNSIGNED DEFAULT NULL
    COMMENT 'running time, in minutes';
ALTER TABLE film MODIFY COLUMN replacement_cost DECIMAL(5,2) NOT NULL DEFAULT 19.99
    COMMENT 'charged to the customer if the copy is not returned or is damaged';
ALTER TABLE rental MODIFY COLUMN return_date DATETIME DEFAULT NULL
    COMMENT 'when the copy came back; NULL = not returned yet';
ALTER TABLE payment MODIFY COLUMN amount DECIMAL(5,2) NOT NULL
    COMMENT 'money received in this payment';
ALTER TABLE customer MODIFY COLUMN active BOOLEAN NOT NULL DEFAULT TRUE
    COMMENT '1 = active customer, 0 = inactive';
