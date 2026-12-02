DROP TABLE IF EXISTS leave_balances;
DROP TABLE IF EXISTS employees;

CREATE TABLE employees (
    emp_id     TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    department TEXT NOT NULL
);

CREATE TABLE leave_balances (
    emp_id      TEXT PRIMARY KEY REFERENCES employees (emp_id),
    earned_left INTEGER NOT NULL,
    sick_left   INTEGER NOT NULL,
    casual_left INTEGER NOT NULL,
    as_of       DATE NOT NULL
);
