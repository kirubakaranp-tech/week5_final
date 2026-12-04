import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openpyxl import load_workbook
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

load_dotenv()

SCHEMA_FILE = Path("database") / "hr_db.sql"
EXCEL_FILE = Path("data") / "leave_data.xlsx"


def read_balances(path=EXCEL_FILE):
    balances = []
    workbook = load_workbook(path, read_only=True, data_only=True)
    for row in workbook["Leave Balances"].iter_rows(min_row=2, values_only=True):
        if row and row[0]:
            balances.append(row)
    workbook.close()
    return balances


def load_data(conn, balances):
    for row in balances:
        emp_id, name, department, earned, sick, casual, as_of = row
        conn.execute("INSERT INTO employees VALUES (%s, %s, %s)", (emp_id, name, department))
        conn.execute("INSERT INTO leave_balances VALUES (%s, %s, %s, %s, %s)", (emp_id, earned, sick, casual, as_of))
    return len(balances)


def create_readonly_user(conn, database, user, password):
    user_name = sql.Identifier(user)
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    if exists:
        conn.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(user_name, sql.Literal(password)))
    else:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(user_name, sql.Literal(password)))
    conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(user_name))
    conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), user_name))
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(user_name))
    conn.execute(sql.SQL("GRANT SELECT ON employees, leave_balances TO {}").format(user_name))
    conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(user_name))


def main():
    admin_url = os.getenv("DATABASE_ADMIN_URL")
    readonly_url = os.getenv("READONLY_DATABASE_URL")
    if not admin_url or not readonly_url:
        print("Please set DATABASE_ADMIN_URL and READONLY_DATABASE_URL in your .env file first.")
        return
    readonly = conninfo_to_dict(readonly_url)
    if not readonly.get("password") or readonly["password"] == "CHOOSE_A_PASSWORD":
        print("Please choose a password for the read-only user in READONLY_DATABASE_URL.")
        return
    database = readonly["dbname"]
    user = readonly["user"]

    with psycopg.connect(admin_url, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (database,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            print(f"Created database {database}")

    with psycopg.connect(make_conninfo(admin_url, dbname=database), autocommit=True) as conn:
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
        count = load_data(conn, read_balances())
        print(f"Loaded {count} employees and their leave balances from {EXCEL_FILE}")
        create_readonly_user(conn, database, user, readonly["password"])
        print(f"User {user} can only read the employees and leave_balances tables")


if __name__ == "__main__":
    main()
