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
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(workbook["Leave Balances"].iter_rows(min_row=2, values_only=True))
    finally:
        workbook.close()
    return [row for row in rows if row and row[0]]


def load_data(conn, balances):
    for emp_id, name, department, earned, sick, casual, as_of in balances:
        conn.execute("INSERT INTO employees VALUES (%s, %s, %s)", (emp_id, name, department))
        conn.execute("INSERT INTO leave_balances VALUES (%s, %s, %s, %s, %s)", (emp_id, earned, sick, casual, as_of))
    return len(balances)


def create_readonly_user(conn, database, user, password):
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    command = "ALTER ROLE {} LOGIN PASSWORD {}" if exists else "CREATE ROLE {} LOGIN PASSWORD {}"
    conn.execute(sql.SQL(command).format(sql.Identifier(user), sql.Literal(password)))
    conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(sql.Identifier(user)))
    conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), sql.Identifier(user)))
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(user)))
    conn.execute(sql.SQL("GRANT SELECT ON employees, leave_balances TO {}").format(sql.Identifier(user)))
    conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(sql.Identifier(user)))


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
    database, user = readonly["dbname"], readonly["user"]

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
