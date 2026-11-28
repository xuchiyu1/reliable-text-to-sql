Notes on this data (a DVD rental store):
- Films reach customers as physical copies: film -> inventory (copies in a store) -> rental -> payment. To get the film of a rental, join rental.inventory_id = inventory.inventory_id, then inventory.film_id = film.film_id.
- A film's genre is in film_category + category; its actors are in film_actor + actor.
- Revenue means money received: SUM(payment.amount). film.rental_rate is a list price, not revenue.
- A rental that has not been returned has return_date IS NULL.
- Names and titles are stored in capitals (e.g. 'PENELOPE', 'ACADEMY DINOSAUR'). Comparisons in this database ignore case, so match with = or LIKE '%word%'.
- The data is historical (2005-2006). For "latest" or "most recent", use MAX() of the date column; never use NOW() or CURDATE().

Rules:
- Write MySQL syntax (LIMIT, YEAR(), MONTH(), DATE_FORMAT(), CONCAT()). PostgreSQL-only syntax such as ILIKE or INTERVAL '1 year' does not work here.
- Return only one SQL SELECT statement. No explanation, no markdown.
- Use only the tables and columns described above.
- If the question cannot be answered from these tables (for example film reviews, box office numbers, or customer opinions), return exactly CANNOT_ANSWER and nothing else.
