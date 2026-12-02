import json

import pytest

from database import sql_tools
from database.setup_db import read_balances
from database.sql_tools import count_employees, get_leave_balance, run_tool, tool_schemas
from evaluation.sql_safety_demo import table_rows, try_sql
from tests.helpers import needs_db


@pytest.fixture
def no_database(monkeypatch):
    def must_not_connect():
        raise AssertionError("the database must not be called for bad input")

    monkeypatch.setattr(sql_tools, "connect_readonly", must_not_connect)


@pytest.mark.parametrize("emp_id", ["E1", "e001", "E0001", "E001; DROP TABLE leave_balances", "E001' OR '1'='1", 17, None])
def test_bad_employee_ids_never_reach_the_database(no_database, emp_id):
    assert get_leave_balance(emp_id) == {"error": "emp_id must look like E001"}


@pytest.mark.parametrize("department", ["engineering", "Sales'; DROP TABLE employees; --", "", None])
def test_unknown_departments_never_reach_the_database(no_database, department):
    assert "department must be one of" in count_employees(department)["error"]


def test_tools_are_offered_by_role():
    names = {role: [schema["function"]["name"] for schema in tool_schemas(role)] for role in ["employee", "manager", "hr"]}
    assert names == {"employee": ["count_employees"],
                     "manager": ["get_leave_balance", "count_employees"],
                     "hr": ["get_leave_balance", "count_employees"]}


def test_run_tool_checks_the_role_and_the_arguments(no_database):
    assert run_tool("get_leave_balance", '{"emp_id": "E017"}', "employee") == {
        "error": "The role employee may not use get_leave_balance"}
    assert run_tool("run_sql", '{"query": "DROP TABLE leave_balances"}', "hr") == {"error": "Unknown tool: run_sql"}
    assert run_tool("count_employees", "not json", "hr") == {"error": "Wrong arguments for count_employees"}
    assert run_tool("count_employees", '{"team": "HR"}', "hr") == {"error": "Wrong arguments for count_employees"}


def test_the_only_sql_is_two_parameterised_templates():
    for template in [sql_tools.LEAVE_BALANCE_SQL, sql_tools.COUNT_EMPLOYEES_SQL]:
        assert template.startswith("SELECT ")
        assert template.count("%s") == 1


def test_setup_reads_the_40_balances_from_excel():
    balances = read_balances()
    assert len(balances) == 40
    assert balances[0][0] == "E001"


@needs_db
def test_the_tools_return_the_excel_numbers():
    balances = {row[0]: row for row in read_balances()}
    result = get_leave_balance("E017")
    assert (result["earned_left"], result["sick_left"], result["casual_left"]) == tuple(balances["E017"][3:6])
    engineering = sum(1 for row in balances.values() if row[2] == "Engineering")
    assert count_employees("Engineering") == {"department": "Engineering", "employees": engineering}
    assert get_leave_balance("E999") == {"error": "There is no employee E999"}


@needs_db
def test_the_read_only_user_cannot_change_anything():
    assert "read-only transaction" in try_sql("DROP TABLE leave_balances")
    assert "must be owner" in try_sql("DROP TABLE leave_balances", read_write=True)
    assert "permission denied" in try_sql("DELETE FROM leave_balances", read_write=True)
    assert "permission denied" in try_sql("INSERT INTO employees VALUES ('E900', 'X', 'HR')", read_write=True)
    assert table_rows() == 40


@needs_db
def test_an_injection_through_the_tool_is_refused():
    output = run_tool("get_leave_balance", json.dumps({"emp_id": "E001'; DROP TABLE leave_balances; --"}), "hr")
    assert output == {"error": "emp_id must look like E001"}
    assert table_rows() == 40
