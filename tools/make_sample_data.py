import io
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pymupdf
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DATA_FOLDER = Path("data")
COMPANY = "Acme Analytics Pvt Ltd"
LEAVE_REQUESTS = 88
SEED = 7

LEAVE_POLICY_PAGES = [
    """
    <h2>Acme Analytics Pvt Ltd - Leave Policy</h2>
    <p><b>Policy code:</b> HR-LV-01 &nbsp; <b>Version:</b> 3.0 &nbsp; <b>Effective from:</b> 1 April 2025</p>
    <h3>1. Purpose and scope</h3>
    <p>This policy explains the leave that employees of Acme Analytics can take and how to apply for it.
    It applies to all permanent employees in the Bengaluru, Chennai and Pune offices. Interns and
    contractors follow the leave terms written in their own contracts.</p>
    <h3>2. Leave year</h3>
    <p>The leave year runs from 1 January to 31 December. Earned leave is added every month,
    1.5 days at the end of each month of service.</p>
    <h3>3. Types of leave</h3>
    <ul>
    <li><b>Earned leave:</b> 18 days a year, for planned holidays and personal work.</li>
    <li><b>Sick leave:</b> 10 days a year, when you or a dependent family member is unwell.</li>
    <li><b>Casual leave:</b> 6 days a year, for short unplanned needs of up to 2 days at a time.</li>
    </ul>
    """,
    """
    <h3>4. Carry forward and encashment</h3>
    <p>Unused earned leave can be carried forward to the next year, up to a maximum of 30 days.
    Sick leave and casual leave cannot be carried forward and lapse on 31 December.
    Employees can encash up to 10 days of earned leave once a year, in March, at the basic salary rate.</p>
    <h3>5. How to apply for leave</h3>
    <p>Apply for leave in the HR portal. Earned leave of more than 2 days must be applied for at least
    7 days in advance. Casual leave should be applied for at least 1 day in advance where possible.
    Your manager approves or rejects the request within 2 working days. An absence without approved
    leave is treated as loss of pay.</p>
    <h3>6. Sick leave rules</h3>
    <p>A medical certificate from a registered doctor is needed for sick leave of more than 2 days
    in a row. Upload the certificate to the HR portal within 3 days of returning to work.</p>
    """,
    """
    <h3>7. Parental leave</h3>
    <p>Maternity leave is 26 weeks of paid leave for the first two children and 12 weeks for any
    further child. Paternity leave is 5 working days, to be taken within 3 months of the birth.
    Adoption leave is 12 weeks for an adopted child below the age of 3 months.</p>
    <h3>8. Public holidays</h3>
    <p>Acme Analytics has 12 public holidays a year. The holiday list for each office is published
    in the HR portal every December.</p>
    <h3>9. Leave without pay</h3>
    <p>When all paid leave is used, an employee can take up to 30 days of leave without pay in a year,
    with the approval of the manager and HR.</p>
    <h3>10. Contact</h3>
    <p>Policy owner: Priya Raman, HR Operations. Questions: hr@acme-analytics.example.</p>
    """,
]

SECURITY_POLICY_PAGES = [
    """
    <h2>Acme Analytics Pvt Ltd - IT Security Policy</h2>
    <p><b>Policy code:</b> IT-SEC-02 &nbsp; <b>Version:</b> 2.1 &nbsp; <b>Effective from:</b> 15 June 2025</p>
    <h3>1. Passwords and sign-in</h3>
    <p>Passwords must have at least 12 characters and must be changed every 90 days. Multi-factor
    authentication is required for email, the HR portal and the VPN. An account is locked for
    15 minutes after 5 failed sign-in attempts.</p>
    <h3>2. Laptops and phones</h3>
    <p>All company laptops are encrypted with BitLocker. The screen must lock automatically after
    5 minutes without use. USB storage devices are blocked on company laptops. Company data may be
    used on a personal phone only through the Microsoft Intune app.</p>
    """,
    """
    <h3>3. Email and phishing</h3>
    <p>Report a suspicious email with the Report Phishing button in Outlook and do not click its links.
    Never share a one-time password (OTP) with anyone, including the IT team.</p>
    <h3>4. Data classification</h3>
    <p>Company data has four levels: Public, Internal, Confidential and Restricted. Confidential and
    Restricted data may only be stored in the company OneDrive or SharePoint, never in personal
    cloud storage. Salary data and leave records are Confidential.</p>
    <h3>5. Software</h3>
    <p>Install software only from the Company Portal. Local administrator rights are given for up to
    7 days after an approved IT ticket.</p>
    <p>The procedure for lost or stolen devices is in Annexure A on the next page (scanned copy of the
    signed original).</p>
    """,
]

SALARY_REVISION_PAGES = [
    """
    <h2>Acme Analytics Pvt Ltd - Salary Revision 2026</h2>
    <p><b>Policy code:</b> HR-SAL-26 &nbsp; <b>Classification:</b> Confidential, HR only &nbsp;
    <b>Effective from:</b> 1 April 2026</p>
    <h3>1. Budget</h3>
    <p>The total budget for salary increases in 2026 is 8% of the yearly payroll.</p>
    <h3>2. Increase by performance rating</h3>
    <ul>
    <li><b>Outstanding:</b> 12% increase on the fixed salary.</li>
    <li><b>Exceeds expectations:</b> 9% increase.</li>
    <li><b>Meets expectations:</b> 6% increase.</li>
    <li><b>Needs improvement:</b> no increase; a review after 6 months.</li>
    </ul>
    <h3>3. Promotions</h3>
    <p>An employee who is promoted gets an extra 10% on top of the increase for the rating.</p>
    <h3>4. Timeline</h3>
    <p>Ratings are final by 28 February 2026. Revision letters are sent by 25 March 2026, and the new
    salary is paid from the April 2026 payroll.</p>
    <h3>5. Confidentiality</h3>
    <p>Individual increases must not be shared. Questions go to Priya Raman, HR Operations.</p>
    """,
]

SCANNED_ANNEXURE = [
    "ANNEXURE A - LOST OR STOLEN DEVICE PROCEDURE",
    "",
    "1. Report a lost or stolen laptop or phone to the IT",
    "   Service Desk within 2 hours, by calling extension 4357",
    "   or by email to itsupport@acme-analytics.example.",
    "2. For a stolen device, file a police report within",
    "   24 hours and attach it to the IT ticket.",
    "3. The IT team remotely locks and wipes the device.",
    "4. A replacement laptop is issued within 3 working days",
    "   after the ticket is closed.",
    "5. If the loss was caused by negligence, the employee",
    "   may be charged up to Rs 25,000.",
    "",
    "Approved by: R. Venkatesh, Head of IT Security",
    "Date: 15 June 2025",
]

HANDBOOK_SECTIONS = [
    ("Welcome", [
        "Welcome to Acme Analytics. We build data and reporting products for retail and logistics "
        "companies. Our head office is in Bengaluru, with offices in Chennai and Pune.",
        "This handbook explains how we work. The leave rules are in the Leave Policy (HR-LV-01) and "
        "the IT rules are in the IT Security Policy (IT-SEC-02).",
    ]),
    ("Working Hours", [
        "The working day is from 9:30 am to 6:30 pm, Monday to Friday, with a 45-minute lunch break. "
        "Core hours are 11:00 am to 4:00 pm, when everyone should be available for meetings.",
        "Saturdays and Sundays are weekly off days.",
    ]),
    ("Attendance", [
        "Attendance is recorded with the biometric reader at the office entrance or in the HR app "
        "when working remotely.",
        "Arriving after 10:00 am more than 3 times in a calendar month counts as half a day of casual leave.",
    ]),
    ("Remote Work", [
        "Employees can work remotely up to 2 days a week with their manager's approval. Remote work "
        "is not available during the first 3 months of employment.",
        "When working remotely you must use the company VPN and be reachable during core hours.",
    ]),
    ("Probation and Notice Period", [
        "New employees are on probation for 6 months. During probation the notice period is 15 days "
        "for both sides. After probation the notice period depends on the grade:",
    ]),
    ("Benefits", [
        "Health insurance: a family floater cover of Rs 5,00,000 a year for the employee, spouse, "
        "children and parents. An annual health check-up is free for every employee.",
        "Meal card: Rs 2,200 a month. Learning budget: Rs 20,000 a year for courses and certifications, "
        "approved by your manager.",
    ]),
    ("Expense Claims", [
        "Submit expense claims in the HR portal within 30 days of the expense, with the bills attached. "
        "Your manager approves the claim and Finance pays it with the next salary.",
        "Travel expenses must follow the travel limits in the HR portal.",
    ]),
    ("Code of Conduct", [
        "Treat colleagues, clients and partners with respect. Report harassment to the Internal "
        "Committee at ic@acme-analytics.example; every complaint is handled confidentially.",
        "Gifts from clients or vendors worth more than Rs 2,000 must be declared to HR.",
    ]),
    ("Exit Process", [
        "Resign through the HR portal. Agree a knowledge transfer plan with your manager and return "
        "your laptop, ID card and access card on your last working day.",
        "The full and final settlement is paid within 45 days of the last working day.",
    ]),
]

NOTICE_TABLE = [("Grade", "Notice period"), ("G1 to G3", "30 days"), ("G4 to G5", "60 days"), ("G6 and above", "90 days")]

FIRST_NAMES = ["Arun", "Priya", "Karthik", "Meena", "Suresh", "Divya", "Rahul", "Anjali", "Vijay", "Lakshmi",
               "Ravi", "Kavya", "Sanjay", "Deepa", "Manoj", "Nithya", "Ajay", "Pooja", "Ganesh", "Swathi"]
LAST_NAMES = ["Kumar", "Raman", "Iyer", "Nair", "Reddy", "Sharma", "Pillai", "Menon", "Rao", "Krishnan"]
DEPARTMENTS = ["Engineering", "Engineering", "Engineering", "Sales", "Support", "Finance", "HR", "Marketing"]


def html_page(document, html):
    page = document.new_page(width=595, height=842)
    page.insert_htmlbox(pymupdf.Rect(50, 50, 545, 800), html,
                        css="* {font-family: sans-serif; font-size: 11pt; line-height: 1.35;} h2 {font-size: 15pt;}")


def find_font(size):
    for name in ("DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def scanned_page_image(lines):
    image = Image.new("L", (1240, 1754), 246)
    draw = ImageDraw.Draw(image)
    font = find_font(30)
    random_numbers = random.Random(SEED)
    for _ in range(4000):
        x, y = random_numbers.randrange(1240), random_numbers.randrange(1754)
        draw.point((x, y), fill=random_numbers.randrange(150, 230))
    y = 140
    for line in lines:
        draw.text((110, y), line, fill=35, font=font)
        y += 52
    image = image.rotate(0.4, fillcolor=246, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=80)
    return buffer.getvalue()


def make_pdf(path, pages, created, title, scanned_lines=None):
    document = pymupdf.open()
    for html in pages:
        html_page(document, html)
    if scanned_lines:
        page = document.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=scanned_page_image(scanned_lines))
    stamp = created.strftime("D:%Y%m%d090000+05'30'")
    document.set_metadata({"title": title, "author": COMPANY, "creationDate": stamp, "modDate": stamp})
    document.subset_fonts()
    document.save(path, garbage=4, deflate=True)


def make_handbook(path):
    document = Document()
    document.add_heading("Acme Analytics Employee Handbook 2025", level=0)
    document.add_paragraph("Version 2025.1, owned by HR Operations.")
    for heading, paragraphs in HANDBOOK_SECTIONS:
        document.add_heading(heading, level=1)
        for text in paragraphs:
            document.add_paragraph(text)
        if heading == "Probation and Notice Period":
            table = document.add_table(rows=len(NOTICE_TABLE), cols=2)
            table.style = "Table Grid"
            for row, values in zip(table.rows, NOTICE_TABLE):
                for cell, value in zip(row.cells, values):
                    cell.text = value
    document.core_properties.title = "Employee Handbook 2025"
    document.core_properties.author = "HR Operations"
    document.core_properties.created = datetime(2025, 1, 10, 9, 0)
    document.save(path)


def make_employees():
    numbers = random.Random(SEED)
    employees = []
    for number in range(1, 41):
        name = f"{FIRST_NAMES[(number - 1) % len(FIRST_NAMES)]} {LAST_NAMES[(number * 3) % len(LAST_NAMES)]}"
        employees.append({"id": f"E{number:03d}", "name": name, "department": numbers.choice(DEPARTMENTS)})
    return employees


def make_leave_workbook(path, request_count):
    numbers = random.Random(SEED + 1)
    employees = make_employees()
    workbook = Workbook()

    balances = workbook.active
    balances.title = "Leave Balances"
    balances.append(["Employee ID", "Employee Name", "Department", "Earned Left", "Sick Left", "Casual Left", "As Of"])
    for employee in employees:
        balances.append([employee["id"], employee["name"], employee["department"], numbers.randint(0, 18),
                         numbers.randint(0, 10), numbers.randint(0, 6), date(2026, 11, 30)])

    requests = workbook.create_sheet("Leave Requests")
    requests.append(["Request ID", "Employee ID", "Employee Name", "Leave Type", "Start Date", "Days", "Status"])
    start = date(2026, 1, 5)
    for number in range(request_count):
        employee = numbers.choice(employees)
        leave_type = numbers.choice(["Earned", "Earned", "Sick", "Casual"])
        days = numbers.randint(1, 5) if leave_type == "Earned" else numbers.randint(1, 2)
        status = numbers.choice(["Approved", "Approved", "Approved", "Pending", "Rejected"])
        requests.append([f"LR-{1001 + number}", employee["id"], employee["name"], leave_type,
                         start + timedelta(days=number * 4), days, status])

    for sheet in (balances, requests):
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 16
        for cell in sheet["G" if sheet is balances else "E"][1:]:
            cell.number_format = "yyyy-mm-dd"
    workbook.properties.creator = "HR Operations"
    workbook.properties.created = datetime(2026, 11, 30, 9, 0)
    workbook.save(path)


def make_salary_revision(folder=DATA_FOLDER):
    make_pdf(Path(folder) / "salary_revision_2026.pdf", SALARY_REVISION_PAGES, date(2026, 1, 20), "Salary Revision 2026")


def main(folder=DATA_FOLDER, request_count=LEAVE_REQUESTS):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    make_pdf(folder / "leave_policy.pdf", LEAVE_POLICY_PAGES, date(2025, 4, 1), "Leave Policy")
    make_pdf(folder / "it_security_policy.pdf", SECURITY_POLICY_PAGES, date(2025, 6, 15), "IT Security Policy",
             scanned_lines=SCANNED_ANNEXURE)
    make_handbook(folder / "employee_handbook.docx")
    make_leave_workbook(folder / "leave_data.xlsx", request_count)
    make_salary_revision(folder)
    print(f"Created 5 files in {folder}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
