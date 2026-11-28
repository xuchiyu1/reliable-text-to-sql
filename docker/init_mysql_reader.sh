#!/bin/sh
# Runs once, when the mysql volume is empty, after the Sakila schema, data and comments are loaded:
# create the read-only user for the second database (safety layer 3, same idea as init_reader.sh).
# Grants are per table, matching allowed_tables in src/databases.py: film_text and the views get nothing.
# staff gets a column-level grant without password and picture. MySQL then refuses those columns
# (even through SELECT *), and information_schema hides them from this user, so the schema
# description built by src/introspect.py never shows them to the model.
set -e
mysql --protocol=socket -uroot -p"$MYSQL_ROOT_PASSWORD" <<SQL
CREATE USER 'text2sql_reader'@'%' IDENTIFIED BY '$MYSQL_READER_PASSWORD';
GRANT SELECT ON sakila.actor TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.address TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.category TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.city TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.country TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.customer TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.film TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.film_actor TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.film_category TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.inventory TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.language TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.payment TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.rental TO 'text2sql_reader'@'%';
GRANT SELECT ON sakila.store TO 'text2sql_reader'@'%';
GRANT SELECT (staff_id, first_name, last_name, address_id, email, store_id, active, username, last_update)
    ON sakila.staff TO 'text2sql_reader'@'%';
SQL
