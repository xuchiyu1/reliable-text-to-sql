# Second try after an empty result. The database and the model are replaced by small functions, so this runs in CI.
from no_rows import check_queries, no_data, second_try, why_empty
from validate import validate

SQL = """SELECT c.name, lf.value, lf.ddate, lf.qtrs FROM latest_facts AS lf JOIN companies AS c ON c.cik = lf.cik
         WHERE c.name ILIKE '%boston scientific%' AND lf.tag = 'AccountsReceivableNetCurrent'
           AND lf.ddate = '2025-09-30' AND lf.qtrs = 0 ORDER BY lf.value DESC LIMIT 1"""
RIGHT_TAG = "AccountsNotesAndLoansReceivableNetCurrent"


def fake_run(companies=("BOSTON SCIENTIFIC CORP",), tags=(RIGHT_TAG, "InventoryNet"), answer=((2828,),)):
    """Stands in for the database: the company check, the tag check, then the new SQL."""
    def run(sql, db):
        if "DISTINCT" in sql:
            return [(t,) for t in tags]
        if "latest_facts" in sql:
            return list(answer)
        return [(c,) for c in companies] if "WHERE" in sql else [("MASIMO CORP",)]
    return run


def reply(text):
    return lambda question, sql, message, db: text


def test_no_data():
    assert no_data([]) and no_data([(None,)])
    assert not no_data([(0,)])                      # zero is a value, not missing


def test_checks_keep_company_and_period_but_drop_the_tag():
    who, tags = check_queries(SQL)
    assert "latest_facts" not in who and "%boston scientific%" in who
    assert "AccountsReceivableNetCurrent" not in tags
    assert "2025-09-30" in tags and "qtrs = 0" in tags and "LIMIT" not in tags
    assert validate(who) is None and validate(tags) is None


def test_latest_period_subquery_is_dropped():
    sql = SQL.replace("'2025-09-30'", "(SELECT MAX(ddate) FROM latest_facts WHERE tag = 'AccountsReceivableNetCurrent')")
    assert "MAX" not in check_queries(sql)[1]


def test_does_not_guess_on_other_shapes():
    assert check_queries("SELECT value FROM latest_facts WHERE tag = 'Assets'") is None                 # no company
    assert check_queries(SQL.replace("c.name ILIKE '%boston scientific%' AND", "")) is None             # all companies
    assert check_queries(f"WITH x AS ({SQL}) SELECT * FROM x") is None


def test_message_lists_the_tags_the_company_has():
    message = why_empty(SQL, run=fake_run())
    assert RIGHT_TAG in message and "CANNOT_ANSWER" in message


def test_message_lists_companies_when_none_matches():
    message = why_empty(SQL, run=fake_run(companies=()))
    assert "MASIMO CORP" in message and "tag | label" not in message


def test_second_try_uses_the_new_answer():
    good = SQL.replace("AccountsReceivableNetCurrent", RIGHT_TAG)
    sql, rows, tried = second_try("q", SQL, [], reply(good), run=fake_run())
    assert RIGHT_TAG in sql and rows == [(2828,)] and tried


def test_second_try_never_makes_it_worse():
    def broken(*args):
        raise RuntimeError("API down")
    for ask_again in (reply("CANNOT_ANSWER"), reply("DELETE FROM companies"), reply(None), broken):
        assert second_try("q", SQL, [], ask_again, run=fake_run()) == (SQL, [], True)
    assert second_try("q", SQL, [], reply(SQL), run=fake_run(answer=())) == (SQL, [], True)   # still empty


def test_no_model_call_when_there_is_nothing_to_say():
    assert second_try("q", SQL, [], reply("not used"), run=fake_run(tags=())) == (SQL, [], False)
