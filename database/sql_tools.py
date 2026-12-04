import json
import os
import re

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

DEPARTMENTS = ["Engineering", "Finance", "HR", "Marketing", "Sales", "Support"]

LEAVE_BALANCE_SQL = "SELECT emp_id, earned_left, sick_left, casual_left, as_of FROM leave_balances WHERE emp_id = %s"
COUNT_EMPLOYEES_SQL = "SELECT count(*) AS employees FROM employees WHERE department = %s"


def connect_readonly():
    conn = psycopg.connect(os.getenv("READONLY_DATABASE_URL", ""), connect_timeout=5, row_factory=dict_row)
    conn.read_only = True
    return conn


def get_leave_balance(emp_id):
    if not isinstance(emp_id, str) or re.fullmatch(r"E\d{3}", emp_id) is None:
        return {"error": "emp_id must look like E001"}
    with connect_readonly() as conn:
        row = conn.execute(LEAVE_BALANCE_SQL, (emp_id,)).fetchone()
    if row is None:
        return {"error": f"There is no employee {emp_id}"}
    return row


def count_employees(department):
    if department not in DEPARTMENTS:
        return {"error": f"department must be one of {DEPARTMENTS}"}
    with connect_readonly() as conn:
        row = conn.execute(COUNT_EMPLOYEES_SQL, (department,)).fetchone()
    return {"department": department, "employees": row["employees"]}


TOOLS = {
    "get_leave_balance": {
        "function": get_leave_balance,
        "roles": ["manager", "hr"],
        "description": "Get how many earned, sick and casual leave days one employee has left.",
        "parameters": {"emp_id": {"type": "string", "description": "Employee id like E001"}},
    },
    "count_employees": {
        "function": count_employees,
        "roles": ["employee", "manager", "hr"],
        "description": "Count the employees in one department.",
        "parameters": {"department": {"type": "string", "enum": DEPARTMENTS}},
    },
}


def tool_schemas(role):
    schemas = []
    for name in TOOLS:
        tool = TOOLS[name]
        if role not in tool["roles"]:
            continue
        required = list(tool["parameters"].keys())
        schemas.append({
            "type": "function",
            "function": {
                "name": name,
                "description": tool["description"],
                "parameters": {"type": "object", "properties": tool["parameters"], "required": required},
            },
        })
    return schemas


def run_tool(name, arguments_text, role):
    if name not in TOOLS:
        return {"error": f"Unknown tool: {name}"}
    if role not in TOOLS[name]["roles"]:
        return {"error": f"The role {role} may not use {name}"}
    try:
        arguments = json.loads(arguments_text or "{}")
        return TOOLS[name]["function"](**arguments)
    except (json.JSONDecodeError, TypeError):
        return {"error": f"Wrong arguments for {name}"}
    except psycopg.OperationalError:
        return {"error": "The HR database is not available"}
