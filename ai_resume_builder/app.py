import os
import sqlite3
from functools import wraps
from flask import Flask, render_template, request, make_response, redirect, url_for, session
from dotenv import load_dotenv
from groq import Groq
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib import colors
from io import BytesIO

load_dotenv()

app = Flask(__name__)
app.secret_key = "resume-builder-secret"


def init_db():
    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


init_db()


def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return func(*args, **kwargs)
    return wrapper


def get_custom_fields():
    titles = request.form.getlist("custom_title[]")
    values = request.form.getlist("custom_value[]")

    custom_fields = []
    for title, value in zip(titles, values):
        if title.strip() and value.strip():
            custom_fields.append({
                "title": title.strip(),
                "value": value.strip()
            })

    return custom_fields


def generate_ai_summary(name, education, skills, projects):
    groq_api_key = os.getenv("GROQ_API_KEY")

    fallback_summary = (
        f"{name} is a Computer Science student with knowledge of {skills}. "
        f"She has worked on projects like {projects}. "
        f"She is interested in building practical software solutions and improving technical skills."
    )

    if not groq_api_key:
        return fallback_summary

    prompt = f"""
Write ONLY the professional summary based strictly on the provided details.

Rules:
- Return only the summary.
- Do not write "Here's the summary" or quotation marks.
- Write exactly 3-4 lines.
- Use simple and professional English.
- Make it suitable according to the user's skills and projects.
- Do not force AI/ML if skills and projects are not related to AI/ML.
- Do not use bullet points.

Name: {name}
Education: {education}
Skills: {skills}
Projects: {projects}
"""

    try:
        client = Groq(api_key=groq_api_key)
        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": "You are a professional resume writing assistant."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.4,
            max_tokens=120
        )

        summary = response.choices[0].message.content.strip()
        for phrase in ["Here's the summary:", "Here is the summary:", "Professional Summary:", "Summary:", '"']:
            summary = summary.replace(phrase, "")

        return summary.strip()

    except Exception:
        return fallback_summary


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    error = ""

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()

        if not name or not email or not password:
            error = "All fields are required."
            return render_template("register.html", error=error)

        hashed_password = generate_password_hash(password)

        try:
            conn = sqlite3.connect("users.db")
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                (name, email, hashed_password)
            )
            conn.commit()
            conn.close()

            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            error = "Email already registered."
            return render_template("register.html", error=error)

    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()

        conn = sqlite3.connect("users.db")
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, email, password FROM users WHERE email = ?", (email,))
        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user[3], password):
            session["user_id"] = user[0]
            session["user_name"] = user[1]
            session["user_email"] = user[2]
            return redirect(url_for("create_resume"))

        error = "Invalid email or password."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/create", methods=["GET", "POST"])
@login_required
def create_resume():
    if request.method == "POST":
        resume_data = {
            "name": request.form.get("name", ""),
            "email": request.form.get("email", ""),
            "phone": request.form.get("phone", ""),
            "education": request.form.get("education", ""),
            "skills": request.form.get("skills", ""),
            "projects": request.form.get("projects", ""),
            "experience": request.form.get("experience", ""),
            "custom_fields": get_custom_fields()
        }

        resume_data["summary"] = generate_ai_summary(
            resume_data["name"],
            resume_data["education"],
            resume_data["skills"],
            resume_data["projects"]
        )

        return render_template("preview.html", resume=resume_data)

    return render_template("create_resume.html", resume=None, custom_fields=[])


@app.route("/edit", methods=["POST"])
@login_required
def edit_resume():
    resume_data = {
        "name": request.form.get("name", ""),
        "email": request.form.get("email", ""),
        "phone": request.form.get("phone", ""),
        "education": request.form.get("education", ""),
        "skills": request.form.get("skills", ""),
        "projects": request.form.get("projects", ""),
        "experience": request.form.get("experience", "")
    }

    custom_fields = get_custom_fields()

    return render_template(
        "create_resume.html",
        resume=resume_data,
        custom_fields=custom_fields
    )


@app.route("/download", methods=["POST"])
@login_required
def download_pdf():
    resume_data = {
        "name": request.form.get("name", ""),
        "email": request.form.get("email", ""),
        "phone": request.form.get("phone", ""),
        "education": request.form.get("education", ""),
        "skills": request.form.get("skills", ""),
        "projects": request.form.get("projects", ""),
        "experience": request.form.get("experience", ""),
        "summary": request.form.get("summary", ""),
        "custom_fields": get_custom_fields()
    }

    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=45,
        leftMargin=45,
        topMargin=40,
        bottomMargin=40
    )

    styles = getSampleStyleSheet()

    name_style = ParagraphStyle(
        "Name",
        parent=styles["Heading1"],
        alignment=TA_CENTER,
        fontSize=18,
        textColor=colors.black,
        spaceAfter=4
    )

    contact_style = ParagraphStyle(
        "Contact",
        parent=styles["Normal"],
        alignment=TA_CENTER,
        fontSize=9,
        textColor=colors.black,
        spaceAfter=14
    )

    heading_style = ParagraphStyle(
        "Heading",
        parent=styles["Heading2"],
        fontSize=11,
        textColor=colors.black,
        spaceBefore=10,
        spaceAfter=4
    )

    normal_style = ParagraphStyle(
        "NormalText",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        alignment=TA_LEFT,
        textColor=colors.black
    )

    story = []

    story.append(Paragraph(resume_data["name"], name_style))
    story.append(Paragraph(f'{resume_data["email"]} | {resume_data["phone"]}', contact_style))

    sections = [
        ("PROFESSIONAL SUMMARY", resume_data["summary"]),
        ("EDUCATION", resume_data["education"]),
        ("TECHNICAL SKILLS", resume_data["skills"]),
        ("PROJECTS", resume_data["projects"]),
        ("EXPERIENCE / INTERNSHIP", resume_data["experience"])
    ]

    for title, content in sections:
        if content:
            story.append(Paragraph(title, heading_style))
            story.append(HRFlowable(width="100%", thickness=0.7, color=colors.black))
            story.append(Spacer(1, 5))
            story.append(Paragraph(content, normal_style))

    for field in resume_data["custom_fields"]:
        story.append(Paragraph(field["title"].upper(), heading_style))
        story.append(HRFlowable(width="100%", thickness=0.7, color=colors.black))
        story.append(Spacer(1, 5))
        story.append(Paragraph(field["value"], normal_style))

    doc.build(story)

    buffer.seek(0)

    response = make_response(buffer.getvalue())
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'attachment; filename={resume_data["name"]}_Resume.pdf'

    return response


if __name__ == "__main__":
    app.run(debug=True)
