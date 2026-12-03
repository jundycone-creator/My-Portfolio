
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from flask import Flask, request, jsonify, session, send_from_directory, send_file
from flask_cors import CORS
from dotenv import load_dotenv
from groq import Groq
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.dialects.postgresql import insert
from functools import wraps
from werkzeug.security import check_password_hash
import smtplib
import secrets
from email.message import EmailMessage
import json
import base64
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from google.auth.transport.requests import Request as GoogleAuthRequest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import traceback
import html



# Load API key from .env
load_dotenv()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = os.getenv(
    "SESSION_COOKIE_SAMESITE", "Lax"
)
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("SESSION_COOKIE_SECURE", "False").lower() == "true"
)

if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is not configured.")

# Database configuration
database_url = os.getenv("DATABASE_URL")

if not database_url:
    raise RuntimeError("DATABASE_URL is not configured.")

if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)

if database_url.startswith("postgresql://"):
    database_url = database_url.replace(
        "postgresql://",
        "postgresql+psycopg2://",
        1
    )

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
    "pool_timeout": 30,
    "connect_args": {
        "sslmode": "require"
    }
}

db = SQLAlchemy(app)
DAILY_QUESTION_LIMIT = 20
PHILIPPINE_TIMEZONE = ZoneInfo("Asia/Manila")

class VisitorUsage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    visitor_id = db.Column(db.String(64), nullable=False)
    usage_date = db.Column(db.Date, nullable=False)
    question_count = db.Column(db.Integer, default=0, nullable=False)

    __table_args__ = (
        db.UniqueConstraint(
            "visitor_id",
            "usage_date",
            name="uq_visitor_usage_date"
        ),
    )



class AppealRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    visitor_id = db.Column(db.String(64), nullable=False)
    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(
        db.String(20),
        default="Pending",
        nullable=False
    )
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(PHILIPPINE_TIMEZONE)
    )

class ResumeDownloadRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=False)
    purpose = db.Column(db.Text, nullable=False)

    status = db.Column(
        db.String(20),
        default="pending",
        nullable=False
    )

    request_date = db.Column(
        db.DateTime,
        default=lambda: datetime.now(PHILIPPINE_TIMEZONE)
    )

    approval_date = db.Column(db.DateTime, nullable=True)

    download_token = db.Column(db.String(128), nullable=True)
    token_expiration = db.Column(db.DateTime, nullable=True)

class VisitorAccess(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    visitor_id = db.Column(db.String(64), unique=True, nullable=False)
    visitor_name = db.Column(db.String(150), nullable=True)
    device_name = db.Column(db.String(100), nullable=True)
    device_label = db.Column(db.String(100), nullable=True)
    browser_name = db.Column(db.String(100), nullable=True)
    access_type = db.Column(
        db.String(20),
        default="limited",
        nullable=False
    )
    is_blocked = db.Column(db.Boolean, default=False, nullable=False)
    # AUTOMATIC ABUSE PROTECTION
    auto_blocked_until = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    irrelevant_count = db.Column(
        db.Integer,
        default=0,
        nullable=False
    )

    last_irrelevant_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )
    first_seen = db.Column(
        db.DateTime,
        default=lambda: datetime.now(PHILIPPINE_TIMEZONE)
    )
    last_seen = db.Column(
        db.DateTime,
        default=lambda: datetime.now(PHILIPPINE_TIMEZONE),
        onupdate=lambda: datetime.now(PHILIPPINE_TIMEZONE)
    )



class ChatConversation(db.Model):
    __tablename__ = "chat_conversations"

    id = db.Column(db.Integer, primary_key=True)

    visitor_id = db.Column(
        db.String(64),
        db.ForeignKey("visitor_access.visitor_id"),
        nullable=False,
        unique=True,
        index=True
    )

    created_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(PHILIPPINE_TIMEZONE),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(PHILIPPINE_TIMEZONE),
        onupdate=lambda: datetime.now(PHILIPPINE_TIMEZONE),
        nullable=False
    )


class ChatMessage(db.Model):
    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)

    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("chat_conversations.id"),
        nullable=False,
        index=True
    )

    role = db.Column(
        db.String(20),
        nullable=False
    )

    content = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(PHILIPPINE_TIMEZONE),
        nullable=False,
        index=True
    )



class SpecialVisitor(db.Model):
    __tablename__ = "special_visitors"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(
        db.String(150),
        nullable=False,
        unique=True
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )


def get_or_create_chat_conversation(visitor_id):
    conversation = ChatConversation.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not conversation:
        conversation = ChatConversation(
            visitor_id=visitor_id
        )

        db.session.add(conversation)
        db.session.commit()

    return conversation


def save_chat_message(visitor_id, role, content):
    if role not in ["user", "assistant"]:
        return

    if not isinstance(content, str) or not content.strip():
        return

    conversation = get_or_create_chat_conversation(visitor_id)

    message = ChatMessage(
        conversation_id=conversation.id,
        role=role,
        content=content.strip()
    )

    conversation.updated_at = datetime.now(PHILIPPINE_TIMEZONE)

    db.session.add(message)
    db.session.commit()


# ==========================================
# ADMIN / CREATOR ONLINE STATUS
# ==========================================

class AdminPresence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    is_online = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )
    last_heartbeat = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

with app.app_context():
    db.create_all()

    db.session.execute(db.text("""
        ALTER TABLE visitor_access
        ADD COLUMN IF NOT EXISTS auto_blocked_until TIMESTAMP WITH TIME ZONE,
        ADD COLUMN IF NOT EXISTS irrelevant_count INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS last_irrelevant_at TIMESTAMP WITH TIME ZONE,
        ADD COLUMN IF NOT EXISTS visitor_name VARCHAR(150)
    """))

    db.session.commit()
    



def is_abusive_message(message):

    try:
        moderation = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {
                    "role": "system",
                    "content": """
                    You are a chatbot safety classifier.

                    Classify the user's message as ABUSIVE or SAFE.

                    ABUSIVE includes:
                    - Sexually explicit or inappropriate messages directed
                      at the chatbot owner.
                    - Personal insults, harassment, or humiliation.
                    - Messages intentionally mocking or degrading
                      the owner's personality.

                    SAFE includes:
                    - Greetings and casual conversation.
                    - General or unrelated questions.
                    - Respectful jokes.
                    - Constructive criticism and disagreement.
                    - Neutral discussions of sensitive topics.
                    - Quoted or educational content.

                    When uncertain, classify as SAFE.

                    Reply with only ABUSIVE or SAFE.
                    """
                },
                {
                    "role": "user",
                    "content": message[:1000]
                }
            ],
            temperature=0,
            max_completion_tokens=200
        )

        result = moderation.choices[0].message.content.strip().upper()
        print("ABUSE CLASSIFIER RESULT:", result)

        return result == "ABUSIVE"

    except Exception as e:
        print("ABUSE DETECTION ERROR:", str(e))
        return False


def record_visitor_question(
    visitor_id,
    device_name=None,
    browser_name=None,
    message=None
):
    today = datetime.now(PHILIPPINE_TIMEZONE).date()
    now = datetime.now(PHILIPPINE_TIMEZONE)

    device_name = (device_name or "Unknown Device")[:100]
    browser_name = (browser_name or "Unknown Browser")[:100]

    try:
        # REGISTER VISITOR
        statement = insert(VisitorAccess).values(
            visitor_id=visitor_id,
            device_name=device_name,
            device_label="Unnamed Device",
            browser_name=browser_name,
            access_type="limited",
            is_blocked=False
        )

        statement = statement.on_conflict_do_nothing(
            index_elements=["visitor_id"]
        )

        db.session.execute(statement)

        # GET AND LOCK VISITOR RECORD
        visitor = VisitorAccess.query.filter_by(
            visitor_id=visitor_id
        ).with_for_update().first()

        visitor.last_seen = now
        visitor.device_name = device_name
        visitor.browser_name = browser_name

        # PERMANENT ADMIN BLOCK
        if visitor.is_blocked:
            db.session.commit()

            return {
                "blocked": True,
                "access_type": visitor.access_type,
                "used": 0,
                "warning": None
            }

        # AUTOMATIC BLOCK CHECK
        if visitor.auto_blocked_until:

            if visitor.auto_blocked_until > now:
                db.session.commit()

                return {
                    "blocked": True,
                    "access_type": visitor.access_type,
                    "used": 0,
                    "warning": None
                }

            # AUTOMATIC BLOCK HAS EXPIRED
            visitor.auto_blocked_until = None
            visitor.irrelevant_count = 0
            visitor.last_irrelevant_at = None

        warning = None

        # RESET ABUSE COUNTER AFTER 24 HOURS
        if (
            visitor.last_irrelevant_at and
            now - visitor.last_irrelevant_at >= timedelta(hours=24)
        ):
            visitor.irrelevant_count = 0
            visitor.last_irrelevant_at = None

        # CHECK FOR ABUSIVE MESSAGE
        if message and is_abusive_message(message):

            visitor.irrelevant_count += 1
            print("ABUSE COUNT:", visitor.irrelevant_count)
            visitor.last_irrelevant_at = now

            if visitor.irrelevant_count >= 3:

                visitor.auto_blocked_until = (
                    now + timedelta(minutes=15)
                )

                db.session.commit()

                return {
                    "blocked": True,
                    "access_type": visitor.access_type,
                    "used": 0,
                    "warning": None
                }

            warning = (
                f"Warning {visitor.irrelevant_count}/2: "
                "Please keep the conversation respectful. "
                "Repeated abusive messages will result in "
                "a temporary 15-minute block."
            )

        # COUNT DAILY QUESTIONS
        usage_statement = insert(VisitorUsage).values(
            visitor_id=visitor_id,
            usage_date=today,
            question_count=1
        )

        usage_statement = usage_statement.on_conflict_do_update(
            index_elements=["visitor_id", "usage_date"],
            set_={
                "question_count": VisitorUsage.question_count + 1
            },
            where=(
                VisitorUsage.question_count < DAILY_QUESTION_LIMIT
                if visitor.access_type == "limited"
                else True
            )
        ).returning(VisitorUsage.question_count)

        used_questions = db.session.execute(
            usage_statement
        ).scalar_one_or_none()

        db.session.commit()

        return {
            "blocked": False,
            "access_type": visitor.access_type,
            "used": used_questions,
            "warning": warning
        }

    except Exception:
        db.session.rollback()
        raise


CORS(
    app,
    resources={
        r"/*": {
            "origins": [
                "http://127.0.0.1:5500",
                "https://jundycone-creator.github.io"
            ]
        }
    },
    supports_credentials=True
)

api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise ValueError("GROQ_API_KEY is missing from .env")

client = Groq(api_key=api_key)


# PORTFOLIO INFORMATION
# KNOWLEDGE BASE
KNOWLEDGE_FILE = Path(__file__).parent / "knowledge" / "portfolio_knowledge.md"


def load_knowledge():

    try:
        with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as file:
            return file.read()

    except FileNotFoundError:
        print("Knowledge base file not found!")
        return "No portfolio knowledge is currently available."


def get_relevant_knowledge(user_message):

    knowledge = load_knowledge()

    sections = {}
    current_section = None

    for line in knowledge.splitlines():

        if line.startswith("## "):
            current_section = line.strip()
            sections[current_section] = []

        elif current_section:
            sections[current_section].append(line)

    message = user_message.lower()

    selected_sections = []

    # Personal information
    if any(word in message for word in [
        "who", "name", "jundy", "age", "birthday",
        "height", "handsome", "single", "relationship",
        "location", "education", "degree", "course"
    ]):
        selected_sections += ["## 1. PERSONAL PROFILE"]

    # Work experience and career
    if any(word in message for word in [
        "work", "experience", "career", "job",
        "employer", "working scholar", "cad operator",
        "resume", "responsibilities"
    ]):
        selected_sections += ["## 2. WORK EXPERIENCE"]

    # Skills and technical knowledge
    if any(word in message for word in [
        "skill", "skills", "hardware", "software",
        "troubleshoot", "troubleshooting", "programming",
        "python", "html", "css", "javascript",
        "windows", "network", "printer", "cctv",
        "autocad", "technical"
    ]):
        selected_sections += [
            "## 3. TECHNICAL SKILLS",
            "## 4. TECHNICAL SPECIALTIES"
        ]

    # Projects
    if any(word in message for word in [
        "project", "projects", "capstone", "thesis"
    ]):
        selected_sections += ["## 5. PROJECTS"]

    # Business information
    if any(word in message for word in [
        "business", "shop", "service", "services",
        "jundytech", "price", "hours", "open",
        "closed", "sunday", "repair", "pc build"
    ]):
        selected_sections += ["## 6. JUNDYTECH SOLUTIONS"]

    # Contact information
    if any(word in message for word in [
        "contact", "email", "phone", "address"
    ]):
        selected_sections += ["## 7. CONTACT"]

    # Assistant identity
    if any(word in message for word in [
        "assistant", "created", "creator", "ai",
        "who made you"
    ]):
        selected_sections += ["## 8. JUNDY AI IDENTITY"]

    # Remove duplicate section names
    selected_sections = list(dict.fromkeys(selected_sections))

    # If no category matches, provide the complete knowledge base
    if not selected_sections:
        return knowledge

    relevant_knowledge = []

    for section in selected_sections:
        if section in sections:
            content = "\n".join(sections[section])
            relevant_knowledge.append(section + "\n" + content)

    return "\n\n".join(relevant_knowledge)


@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "status": "Jundy Assistant Groq backend is running!"
    })

def admin_required(view_function):
    @wraps(view_function)
    def decorated_function(*args, **kwargs):

        if not session.get("is_admin"):
            return jsonify({
                "error": "Unauthorized",
                "message": "Admin login required."
            }), 401

        return view_function(*args, **kwargs)

    return decorated_function

def admin_origin_required(view_function):
    @wraps(view_function)
    def decorated_function(*args, **kwargs):
        allowed_origins = {
            "http://127.0.0.1:5500",
            "https://jundycone-creator.github.io"
        }

        origin = request.headers.get("Origin")

        if origin not in allowed_origins:
            return jsonify({
                "error": "Forbidden",
                "message": "Invalid request origin."
            }), 403

        return view_function(*args, **kwargs)

    return decorated_function

@app.route("/admin/login", methods=["POST"])
@admin_origin_required
def admin_login():
    data = request.get_json(silent=True) or {}

    username = data.get("username", "")
    password = data.get("password", "")

    admin_username = os.getenv("ADMIN_USERNAME", "")
    admin_password_hash = os.getenv("ADMIN_PASSWORD_HASH", "")

    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify({"error": "Invalid credentials"}), 401

    if not admin_username or not admin_password_hash:
        return jsonify({"error": "Admin credentials are not configured"}), 500

    if (
        username != admin_username
        or not check_password_hash(admin_password_hash, password)
    ):
        return jsonify({"error": "Incorrect username or password"}), 401

    session.clear()
    session["is_admin"] = True

    return jsonify({
        "success": True,
        "message": "Admin login successful."
    })


@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    session.clear()

    return jsonify({
        "success": True,
        "message": "Admin logged out successfully."
    })



# ==========================================
# CREATOR ONLINE STATUS API
# ==========================================

@app.route("/admin/presence/heartbeat", methods=["POST"])
@admin_required
def admin_presence_heartbeat():

    presence = AdminPresence.query.first()

    if not presence:
        presence = AdminPresence()
        db.session.add(presence)

    presence.is_online = True
    presence.last_heartbeat = datetime.now(timezone.utc)

    db.session.commit()

    return jsonify({
        "success": True,
        "is_online": True
    })


@app.route("/admin/presence/offline", methods=["POST"])
@admin_required
def admin_presence_offline():

    presence = AdminPresence.query.first()

    if presence:
        presence.is_online = False
        presence.last_heartbeat = datetime.now(timezone.utc)
        db.session.commit()

    return jsonify({
        "success": True,
        "is_online": False
    })


@app.route("/creator/status", methods=["GET"])
def creator_status():

    presence = AdminPresence.query.first()

    if not presence or not presence.last_heartbeat:
        return jsonify({"is_online": False})

    now = datetime.now(timezone.utc)

    last_heartbeat = presence.last_heartbeat

    if last_heartbeat.tzinfo is None:
        last_heartbeat = last_heartbeat.replace(
            tzinfo=timezone.utc
        )

    is_online = (
        presence.is_online
        and now - last_heartbeat < timedelta(seconds=45)
    )

    if presence.is_online and not is_online:
        presence.is_online = False
        db.session.commit()

    return jsonify({
        "is_online": is_online
    })


@app.route("/admin/visitors", methods=["GET"])
@admin_required
def admin_visitors():

    today = datetime.now(PHILIPPINE_TIMEZONE).date()
    now = datetime.now(PHILIPPINE_TIMEZONE)

    visitors = VisitorAccess.query.order_by(
        VisitorAccess.last_seen.desc()
    ).all()

    # CALCULATE TOTAL QUESTIONS PER VISITOR
    total_usage_rows = db.session.query(
        VisitorUsage.visitor_id,
        db.func.sum(VisitorUsage.question_count).label("total_questions")
    ).group_by(
        VisitorUsage.visitor_id
    ).all()

    total_questions_by_visitor = {
        row.visitor_id: int(row.total_questions or 0)
        for row in total_usage_rows
    }

    visitor_list = []

    for visitor in visitors:

        usage = VisitorUsage.query.filter_by(
            visitor_id=visitor.visitor_id,
            usage_date=today
        ).first()

        visitor_list.append({
            "visitor_id": visitor.visitor_id,
            "visitor_name": visitor.visitor_name,
            "device_label": visitor.device_label,
            "device_name": visitor.device_name,
            "browser_name": visitor.browser_name,
            "access_type": visitor.access_type,
            "is_blocked": visitor.is_blocked,
            "abuse_count": visitor.irrelevant_count,
            "auto_blocked": (
                visitor.auto_blocked_until is not None and
                visitor.auto_blocked_until > now
            ),
            "auto_blocked_until": (
                visitor.auto_blocked_until.isoformat()
                if visitor.auto_blocked_until else None
            ),
            "questions_today": usage.question_count if usage else 0,
            "total_questions": total_questions_by_visitor.get(
                visitor.visitor_id, 0
            ),
            "first_seen": visitor.first_seen.isoformat() if visitor.first_seen else None,
            "last_seen": visitor.last_seen.isoformat() if visitor.last_seen else None
        })

    return jsonify({
        "success": True,
        "total_visitors": len(visitor_list),
        "visitors": visitor_list
    })



@app.route("/admin/special-visitors", methods=["GET"])
@admin_required
def get_special_visitors():

    visitors = SpecialVisitor.query.order_by(
        SpecialVisitor.name.asc()
    ).all()

    return jsonify({
        "success": True,
        "special_visitors": [
            {
                "id": visitor.id,
                "name": visitor.name
            }
            for visitor in visitors
        ]
    }), 200

@app.route("/admin/special-visitors/add", methods=["POST"])
@admin_required
def add_special_visitor():

    data = request.get_json(silent=True) or {}

    name = str(data.get("name", "")).strip()

    if not name or len(name) > 150:
        return jsonify({
            "error": "Name must contain 1 to 150 characters."
        }), 400

    existing = SpecialVisitor.query.filter(
        db.func.lower(SpecialVisitor.name) == name.lower()
    ).first()

    if existing:
        return jsonify({
            "error": "This name is already in the special visitors list."
        }), 409

    try:
        visitor = SpecialVisitor(name=name)

        db.session.add(visitor)
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Special visitor added successfully.",
            "special_visitor": {
                "id": visitor.id,
                "name": visitor.name
            }
        }), 201

    except Exception:
        db.session.rollback()
        raise

@app.route("/admin/special-visitors/delete", methods=["POST"])
@admin_required
def delete_special_visitor():

    data = request.get_json(silent=True) or {}

    visitor_id = data.get("id")

    if not isinstance(visitor_id, int):
        return jsonify({
            "error": "Invalid special visitor ID."
        }), 400

    visitor = SpecialVisitor.query.get(visitor_id)

    if not visitor:
        return jsonify({
            "error": "Special visitor not found."
        }), 404

    try:
        db.session.delete(visitor)
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Special visitor removed successfully."
        }), 200

    except Exception:
        db.session.rollback()
        raise

@app.route("/admin/appeals", methods=["GET"])
@admin_required

def admin_appeals():
    appeals = AppealRequest.query.order_by(
        AppealRequest.created_at.desc()
    ).all()

    appeal_list = []

    for appeal in appeals:
        appeal_list.append({
            "id": appeal.id,
            "visitor_id": appeal.visitor_id,
            "full_name": appeal.full_name,
            "email": appeal.email,
            "reason": appeal.reason,
            "status": appeal.status,
            "created_at": (
                appeal.created_at.isoformat()
                if appeal.created_at else None
            )
        })

    return jsonify({
        "success": True,
        "total_appeals": len(appeal_list),
        "appeals": appeal_list
    })

@app.route("/admin/appeals/<int:appeal_id>/status", methods=["PUT"])
@admin_required
def update_appeal_status(appeal_id):

    data = request.get_json(silent=True) or {}
    new_status = data.get("status", "").strip()

    if new_status not in ["Approved", "Rejected"]:
        return jsonify({
            "success": False,
            "message": "Invalid appeal status."
        }), 400

    appeal = AppealRequest.query.get(appeal_id)

    if not appeal:
        return jsonify({
            "success": False,
            "message": "Appeal not found."
        }), 404

    appeal.status = new_status
        # RESTORE VISITOR ACCESS WHEN APPEAL IS APPROVED
    if new_status == "Approved":

        visitor = VisitorAccess.query.filter_by(
            visitor_id=appeal.visitor_id
        ).first()

        if visitor:
            visitor.is_blocked = False
            visitor.auto_blocked_until = None
            visitor.irrelevant_count = 0
            visitor.last_irrelevant_at = None
    db.session.commit()

    return jsonify({
        "success": True,
        "message": f"Appeal successfully {new_status.lower()}.",
        "status": appeal.status
    }), 200

@app.route("/admin/visitors/rename", methods=["POST"])
@admin_required
def rename_visitor():

    data = request.get_json(silent=True) or {}

    visitor_id = data.get("visitor_id")
    device_label = data.get("device_label")

    if not isinstance(visitor_id, str) or not isinstance(device_label, str):
        return jsonify({"error": "Invalid input"}), 400

    device_label = device_label.strip()

    if not device_label or len(device_label) > 100:
        return jsonify({
            "error": "Device name must contain 1 to 100 characters."
        }), 400

    visitor = VisitorAccess.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not visitor:
        return jsonify({"error": "Visitor not found"}), 404

    visitor.device_label = device_label

    try:
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Device name updated successfully.",
            "device_label": visitor.device_label
        })

    except Exception:
        db.session.rollback()
        raise

@app.route("/admin/visitors/edit-name", methods=["POST"])
@admin_required
def edit_visitor_name():

    data = request.get_json(silent=True) or {}

    visitor_id = data.get("visitor_id")
    visitor_name = data.get("visitor_name")

    if not isinstance(visitor_id, str) or not isinstance(visitor_name, str):
        return jsonify({"error": "Invalid input"}), 400

    visitor_name = visitor_name.strip()

    if not visitor_name or len(visitor_name) > 150:
        return jsonify({
            "error": "Visitor name must contain 1 to 150 characters."
        }), 400

    visitor = VisitorAccess.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not visitor:
        return jsonify({"error": "Visitor not found"}), 404

    visitor.visitor_name = visitor_name

    try:
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Visitor name updated successfully.",
            "visitor_name": visitor.visitor_name
        })

    except Exception:
        db.session.rollback()
        raise

@app.route("/admin/visitors/access", methods=["POST"])
@admin_required
def update_visitor_access():

    data = request.get_json(silent=True) or {}

    visitor_id = data.get("visitor_id")
    access_type = data.get("access_type")
    is_blocked = data.get("is_blocked")

    if not isinstance(visitor_id, str):
        return jsonify({"error": "Invalid visitor ID"}), 400

    if access_type not in ["limited", "unlimited"]:
        return jsonify({"error": "Invalid access type"}), 400

    if type(is_blocked) is not bool:
        return jsonify({"error": "Invalid blocked status"}), 400

    visitor = VisitorAccess.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not visitor:
        return jsonify({"error": "Visitor not found"}), 404

    visitor.access_type = access_type
    visitor.is_blocked = is_blocked

    try:
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Visitor access updated successfully.",
            "visitor_id": visitor.visitor_id,
            "access_type": visitor.access_type,
            "is_blocked": visitor.is_blocked
        })

    except Exception:
        db.session.rollback()
        raise


@app.route("/admin/conversations/<visitor_id>", methods=["GET"])
@admin_required
def admin_conversation_history(visitor_id):

    visitor = VisitorAccess.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not visitor:
        return jsonify({
            "success": False,
            "error": "Visitor not found"
        }), 404

    conversation = ChatConversation.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not conversation:
        return jsonify({
            "success": True,
            "visitor": {
                "visitor_id": visitor.visitor_id,
                "visitor_name": visitor.visitor_name,
                "device_label": visitor.device_label,
                "browser_name": visitor.browser_name
            },
            "total_messages": 0,
            "messages": []
        })

    messages = ChatMessage.query.filter_by(
        conversation_id=conversation.id
    ).order_by(
        ChatMessage.created_at.asc()
    ).all()

    conversation_messages = []

    for message in messages:
        conversation_messages.append({
            "role": message.role,
            "content": message.content,
            "created_at": (
                message.created_at.isoformat()
                if message.created_at else None
            )
        })

    return jsonify({
        "success": True,
        "visitor": {
            "visitor_id": visitor.visitor_id,
            "visitor_name": visitor.visitor_name,
            "device_label": visitor.device_label,
            "browser_name": visitor.browser_name
        },
        "total_messages": len(conversation_messages),
        "messages": conversation_messages
    })


def send_resume_request_notification(resume_request):

    api_key = os.getenv("RESEND_API_KEY")
    from_email = os.getenv("RESEND_FROM_EMAIL")
    owner_email = os.getenv("OWNER_EMAIL")

    if not api_key or not from_email or not owner_email:
        raise ValueError("Resend email environment variables are missing.")

    payload = {
        "from": from_email,
        "to": [owner_email],
        "subject": "New Resume Download Request",
        "text": f"""
A new resume download request has been submitted.

Request ID: {resume_request.id}
Name: {resume_request.full_name}
Email: {resume_request.email}
Purpose: {resume_request.purpose}
Status: Pending

Please log in to your admin dashboard to review this request:

https://jundycone-creator.github.io/My-Portfolio/admin.html

No download has been approved yet.
"""
    }

    req = Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Jundytech-Solutions/1.0"
        },
        method="POST"
    )

    try:
        with urlopen(req, timeout=15) as response:
            response.read()

    except HTTPError as error:
        error_details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Resend API error: {error_details}") from error



@app.route("/resume/request", methods=["POST"])
def request_resume_download():

    data = request.get_json()

    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip()
    purpose = data.get("purpose", "").strip()

    if not full_name or not email or not purpose:
        return jsonify({
            "success": False,
            "message": "All fields are required."
        }), 400

    new_request = ResumeDownloadRequest(
        full_name=full_name,
        email=email,
        purpose=purpose,
        status="pending"
    )

    db.session.add(new_request)
    db.session.commit()

    try:
        send_resume_request_notification(new_request)
    except Exception as e:
        print("Resume notification email failed:", e)

    return jsonify({
        "success": True,
        "message": "Resume request submitted successfully."
    }), 201

# ADMIN: LOAD RESUME DOWNLOAD REQUESTS
@app.route("/admin/resume-requests", methods=["GET"])
@admin_required
def get_resume_requests():

    requests_list = ResumeDownloadRequest.query.order_by(
        ResumeDownloadRequest.request_date.desc()
    ).all()

    return jsonify({
        "success": True,
        "requests": [
            {
                "id": item.id,
                "full_name": item.full_name,
                "email": item.email,
                "purpose": item.purpose,
                "status": item.status,
                "request_date": (
                    item.request_date.isoformat()
                    if item.request_date else None
                )
            }
            for item in requests_list
        ]
    }), 200


def send_resume_approval_email(resume_request):

    api_key = os.getenv("RESEND_API_KEY")
    from_email = os.getenv("RESEND_FROM_EMAIL")

    if not api_key or not from_email:
        raise ValueError("Resend email environment variables are missing.")

    api_base_url = os.getenv(
        "PUBLIC_API_BASE_URL",
        "https://jundy-assistant-api.onrender.com"
    )

    download_url = (
        f"{api_base_url}/resume/download/"
        f"{resume_request.download_token}"
    )

    safe_name = html.escape(resume_request.full_name)
    safe_download_url = html.escape(download_url, quote=True)

    payload = {
        "from": from_email,
        "to": [resume_request.email],
        "subject": "Your Resume Download Request Was Approved",
        "text": f"""
    Hello {resume_request.full_name},

    Your request to download my resume has been approved.

    You can download the PDF using this secure link:

    {download_url}

    This link expires 24 hours after approval.

    Thank you for your interest.

    Regards,
    Rodolfo Conejos
    Jundytech Solutions
    """,
        "html": f"""
        <div style="font-family: Arial, sans-serif; background-color: #f5f5f5; padding: 30px;">
            <div style="max-width: 550px; margin: auto; background: #ffffff; border-radius: 12px; overflow: hidden; border: 1px solid #eeeeee;">

                <div style="background: #111111; padding: 25px; text-align: center;">
                    <h2 style="color: #ffffff; margin: 0;">Jundytech Solutions</h2>
                    <p style="color: #aaaaaa; margin-bottom: 0;">Resume Request Update</p>
                </div>

                <div style="padding: 30px;">
                    <p style="color: #333333;">Hello <strong>{safe_name}</strong>,</p>

                    <p style="color: #555555; line-height: 1.6;">
                        Your request to download my resume has been reviewed.
                    </p>

                    <div style="background: #ecfdf3; border: 1px solid #a7f3c0; border-radius: 8px; padding: 18px; text-align: center; margin: 25px 0;">
                        <span style="color: #15803d; font-size: 20px; font-weight: bold;">
                            APPROVED
                        </span>
                        <p style="color: #555555; margin-bottom: 0;">
                            Your resume download request has been approved.
                        </p>
                    </div>

                    <p style="color: #555555; line-height: 1.6;">
                        You can download your resume using the button below.
                        This secure link expires 24 hours after approval.
                    </p>

                    <div style="text-align: center; margin: 30px 0;">
                        <a href="{safe_download_url}"
                        style="display: inline-block; background: #15803d; color: #ffffff; padding: 14px 25px; border-radius: 7px; text-decoration: none; font-weight: bold;">
                            Download My Resume
                        </a>
                    </div>

                    <p style="color: #333333; line-height: 1.6;">
                        Regards,<br>
                        <strong>Rodolfo Conejos</strong><br>
                        Jundytech Solutions
                    </p>
                </div>

            </div>
        </div>
        """
    }
    req = Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Jundytech-Solutions/1.0"
        },
        method="POST"
    )

    try:
        with urlopen(req, timeout=15) as response:
            response.read()

    except HTTPError as error:
        error_details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Resend API error: {error_details}") from error


def send_resume_pdf_via_gmail(resume_request):

    BASE_DIR = Path(__file__).resolve().parent

    token_path = Path(
        os.getenv(
            "GMAIL_TOKEN_FILE",
            str(BASE_DIR / "gmail_token.json")
        )
    )

    resume_path = BASE_DIR / "private_files" / "Rodolfo_Conejos_Resume.pdf"

    if not token_path.exists():
        raise FileNotFoundError("Gmail token file not found.")

    print("Gmail token file size:", token_path.stat().st_size)
    token_text = token_path.read_text(encoding="utf-8")

    print("Token starts with opening brace:", token_text.lstrip().startswith("{"))
    print("Token ends with closing brace:", token_text.rstrip().endswith("}"))
    print("Token content length:", len(token_text))

    if not resume_path.exists():
        raise FileNotFoundError("Private resume PDF not found.")
    pdf_check = resume_path.read_bytes()

    print("Resume PDF size:", len(pdf_check))
    print("Resume PDF header valid:", pdf_check.startswith(b"%PDF-"))
    print("Resume PDF ending valid:", pdf_check.rstrip().endswith(b"%%EOF"))

    SCOPES = [
        "https://www.googleapis.com/auth/gmail.send"
    ]

    credentials = Credentials.from_authorized_user_file(
        str(token_path),
        SCOPES
    )

    if credentials.expired and credentials.refresh_token:
        credentials.refresh(GoogleAuthRequest())

    if not credentials.valid:
        raise RuntimeError("Gmail authorization is invalid or expired.")

    service = build(
        "gmail",
        "v1",
        credentials=credentials
    )

    message = EmailMessage()

    message["To"] = resume_request.email
    message["Subject"] = "Your Requested Resume - Rodolfo Conejos"

    message.set_content(f"""
Hello {resume_request.full_name},

Your resume request has been approved.

Please find my resume PDF attached to this email.

Thank you for your interest.

Regards,
Rodolfo Conejos
Jundytech Solutions
""")

    with open(resume_path, "rb") as pdf_file:
        pdf_data = pdf_file.read()

    message.add_attachment(
        pdf_data,
        maintype="application",
        subtype="pdf",
        filename="Rodolfo_Conejos_Resume.pdf"
    )

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode("utf-8")

    result = service.users().messages().send(
        userId="me",
        body={"raw": encoded_message}
    ).execute()

    return result.get("id")

def send_appeal_notification_via_gmail(appeal):

    BASE_DIR = Path(__file__).resolve().parent

    token_path = Path(
        os.getenv(
            "GMAIL_TOKEN_FILE",
            str(BASE_DIR / "gmail_token.json")
        )
    )

    if not token_path.exists():
        raise FileNotFoundError("Gmail token file not found.")

    SCOPES = [
        "https://www.googleapis.com/auth/gmail.send"
    ]

    credentials = Credentials.from_authorized_user_file(
        str(token_path),
        SCOPES
    )

    if credentials.expired and credentials.refresh_token:
        credentials.refresh(GoogleAuthRequest())

    if not credentials.valid:
        raise RuntimeError("Gmail authorization is invalid or expired.")

    service = build(
        "gmail",
        "v1",
        credentials=credentials
    )

    message = EmailMessage()

    message["To"] = "jundyconejos@gmail.com"
    message["Subject"] = "New JUNDY AI Access Appeal"

    message.set_content(f"""
A new appeal has been submitted.

Appeal ID: {appeal.id}
Visitor ID: {appeal.visitor_id}

Name: {appeal.full_name}
Email: {appeal.email}

Reason:
{appeal.reason}

Status: {appeal.status}
""")

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode("utf-8")

    result = service.users().messages().send(
        userId="me",
        body={"raw": encoded_message}
    ).execute()

    return result.get("id")


# ADMIN: APPROVE RESUME REQUEST
@app.route("/admin/resume-requests/<int:request_id>/approve", methods=["POST"])
@admin_required
def approve_resume_request(request_id):

    resume_request = db.session.get(
        ResumeDownloadRequest,
        request_id
    )

    if not resume_request:
        return jsonify({
            "success": False,
            "message": "Resume request not found."
        }), 404

    if resume_request.status != "pending":
        return jsonify({
            "success": False,
            "message": "This request has already been processed."
        }), 400

    now = datetime.now(PHILIPPINE_TIMEZONE).replace(tzinfo=None)

    resume_request.status = "approved"
    resume_request.approval_date = now
    resume_request.download_token = secrets.token_urlsafe(48)
    resume_request.token_expiration = (
        now.replace(microsecond=0)
        + timedelta(hours=24)
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Resume request approved.",
        "download_url": (
            "https://jundy-assistant-api.onrender.com/resume/download/"
            + resume_request.download_token
        ),
        "expires_at": resume_request.token_expiration.isoformat()
    }), 200


# ADMIN: SEND RESUME PDF TO APPROVED VISITOR
@app.route(
    "/admin/resume-requests/<int:request_id>/send",
    methods=["POST"]
)
@admin_required
def send_approved_resume(request_id):

    resume_request = db.session.get(
        ResumeDownloadRequest,
        request_id
    )

    if not resume_request:
        return jsonify({
            "success": False,
            "message": "Resume request not found."
        }), 404

    if resume_request.status != "approved":
        return jsonify({
            "success": False,
            "message": "Only approved requests can receive the resume."
        }), 400

    try:
        gmail_message_id = send_resume_pdf_via_gmail(
            resume_request
        )

        print(
            f"Resume PDF sent to {resume_request.email}. "
            f"Gmail message ID: {gmail_message_id}"
        )

        resume_request.status = "sent"
        db.session.commit()

        return jsonify({
            "success": True,
            "message": f"Resume successfully sent to {resume_request.email}."
        }), 200

    except Exception as e:
        print("Resume PDF sending failed:", e)
        traceback.print_exc()

        return jsonify({
            "success": False,
            "message": "Failed to send resume. Please check the backend logs."
        }), 500


# ADMIN: REJECT RESUME REQUEST
@app.route("/admin/resume-requests/<int:request_id>/reject", methods=["POST"])
@admin_required
def reject_resume_request(request_id):

    resume_request = db.session.get(
        ResumeDownloadRequest,
        request_id
    )

    if not resume_request:
        return jsonify({
            "success": False,
            "message": "Resume request not found."
        }), 404

    if resume_request.status != "pending":
        return jsonify({
            "success": False,
            "message": "This request has already been processed."
        }), 400

    resume_request.status = "rejected"
    resume_request.download_token = None
    resume_request.token_expiration = None

    db.session.commit()

    try:
        send_resume_approval_email(resume_request)
        print("Resume approval email sent successfully.")

    except Exception as e:
        print("Resume approval email failed:", e)

    email_sent = False

    try:
        api_key = os.getenv("RESEND_API_KEY")
        from_email = os.getenv("RESEND_FROM_EMAIL")

        if not api_key or not from_email:
            raise ValueError("Resend email environment variables are missing.")

        payload = {
            "from": from_email,
            "to": [resume_request.email],
            "subject": "Resume Download Request Update",
            "text": f"""
        Hello {resume_request.full_name},

        Your resume download request was not approved.

        Thank you for your understanding.

        Regards,
        Rodolfo Conejos
        Jundytech Solutions
        """,
            "html": f"""
            <div style="font-family: Arial, sans-serif; background-color: #f5f5f5; padding: 30px;">
                <div style="max-width: 550px; margin: auto; background: #ffffff; border-radius: 12px; overflow: hidden; border: 1px solid #eeeeee;">

                    <div style="background: #111111; padding: 25px; text-align: center;">
                        <h2 style="color: #ffffff; margin: 0;">Jundytech Solutions</h2>
                        <p style="color: #aaaaaa; margin-bottom: 0;">Resume Request Update</p>
                    </div>

                    <div style="padding: 30px;">
                        <p style="color: #333333;">Hello <strong>{resume_request.full_name}</strong>,</p>

                        <p style="color: #555555; line-height: 1.6;">
                            Thank you for your interest in my resume.
                        </p>

                        <div style="background: #fff0f0; border: 1px solid #ffcaca; border-radius: 8px; padding: 18px; text-align: center; margin: 25px 0;">
                            <span style="color: #dc2626; font-size: 20px; font-weight: bold;">
                                REJECTED
                            </span>
                            <p style="color: #777777; margin-bottom: 0;">
                                Your resume download request was not approved.
                            </p>
                        </div>

                        <p style="color: #555555; line-height: 1.6;">
                            Thank you for your understanding.
                        </p>

                        <p style="color: #333333; line-height: 1.6;">
                            Regards,<br>
                            <strong>Rodolfo Conejos</strong><br>
                            Jundytech Solutions
                        </p>
                    </div>

                </div>
            </div>
            """
        }

        req = Request(
            "https://api.resend.com/emails",
            data=json.dumps(payload).encode("utf-8"),
            headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Jundytech-Solutions/1.0"
        },
            method="POST"
        )

        with urlopen(req, timeout=15) as response:
            response.read()

        email_sent = True

    except Exception as e:
        print("Resume rejection email failed:", e)


    return jsonify({
        "success": True,
        "message": "Resume request rejected.",
        "email_sent": email_sent
    }), 200


@app.route("/resume/preview/<int:page_number>", methods=["GET"])
def preview_resume_page(page_number):

    if page_number not in [1, 2]:
        return jsonify({
            "error": "Resume page not found."
        }), 404

    image_folder = (
        Path(__file__).resolve().parent
        / "resume_preview"
    )

    return send_from_directory(
        image_folder,
        f"resume_page_{page_number}.jpg",
        mimetype="image/jpeg",
        as_attachment=False
    )

def submit_resume_request():

    data = request.get_json(silent=True) or {}

    full_name = data.get("full_name", "")
    email = data.get("email", "")
    purpose = data.get("purpose", "")

    if not all(isinstance(value, str) for value in [
        full_name, email, purpose
    ]):
        return jsonify({"error": "Invalid input."}), 400

    full_name = full_name.strip()
    email = email.strip()
    purpose = purpose.strip()

    if not full_name or not email or not purpose:
        return jsonify({
            "error": "Please complete all required fields."
        }), 400

    if len(full_name) > 150 or len(email) > 150 or len(purpose) > 2000:
        return jsonify({
            "error": "One or more fields exceed the allowed length."
        }), 400

    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "Invalid email address."}), 400

    new_request = ResumeDownloadRequest(
        full_name=full_name,
        email=email,
        purpose=purpose
    )

    try:
        db.session.add(new_request)
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Your resume access request has been submitted successfully.",
            "request_id": new_request.id
        }), 201

    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to submit your request. Please try again."
        }), 500

@app.route("/appeal", methods=["POST"])
def submit_appeal():
    print("========== APPEAL REQUEST RECEIVED ==========")
    data = request.get_json(silent=True) or {}
    visitor_id = data.get("visitor_id", "").strip()
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip()
    reason = data.get("reason", "").strip()

    if not all([visitor_id, full_name, email, reason]):
        return jsonify({
            "success": False,
            "message": "Please complete all fields."
        }), 400

    visitor = VisitorAccess.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not visitor:
        return jsonify({
            "success": False,
            "message": "Visitor record not found."
        }), 404

    appeal = AppealRequest(
        visitor_id=visitor_id,
        full_name=full_name,
        email=email,
        reason=reason
    )

    db.session.add(appeal)
    db.session.commit()

    try:
        gmail_message_id = send_appeal_notification_via_gmail(appeal)
        print("Appeal notification sent. Gmail ID:", gmail_message_id)

    except Exception as e:
        print("Appeal notification email failed:", e)
        traceback.print_exc()

    return jsonify({
        "success": True,
        "message": "Your appeal has been submitted successfully."
    }), 201



@app.route("/visitor/register", methods=["POST"])
def register_visitor():
    data = request.get_json(silent=True) or {}

    visitor_id = str(data.get("visitor_id", "")).strip()
    visitor_name = str(data.get("visitor_name", "")).strip()
    device_name = str(data.get("device_name", "Unknown Device")).strip()
    browser_name = str(data.get("browser_name", "Unknown Browser")).strip()

    if not visitor_id or not 16 <= len(visitor_id) <= 64:
        return jsonify({"error": "Invalid visitor ID."}), 400

    if not visitor_name or len(visitor_name) > 150:
        return jsonify({"error": "Please provide a valid name."}), 400

    try:
        now = datetime.now(timezone.utc)

        db.session.execute(
            db.text("""
                INSERT INTO visitor_access
                    (visitor_id, visitor_name, device_name, browser_name,
                    access_type, is_blocked, irrelevant_count,
                    first_seen, last_seen)
                VALUES
                    (:visitor_id, :visitor_name, :device_name, :browser_name,
                    'limited', FALSE, 0,
                    :now, :now)
                ON CONFLICT (visitor_id) DO NOTHING
            """),
            {
                "visitor_id": visitor_id,
                "visitor_name": visitor_name,
                "device_name": device_name,
                "browser_name": browser_name,
                "now": now
            }
        )

        visitor = VisitorAccess.query.filter_by(
            visitor_id=visitor_id
        ).first()       

        print("DATABASE VISITOR NAME:", visitor.visitor_name if visitor else None)

        if visitor:
            if not visitor.visitor_name:
                visitor.visitor_name = visitor_name

            visitor.device_name = device_name
            visitor.browser_name = browser_name
            visitor.last_seen = now

        db.session.commit()
                # Check whether this visitor is in the special visitors list
        registered_name = (visitor.visitor_name or visitor_name).strip()

        special_visitor = SpecialVisitor.query.filter(
            db.func.lower(SpecialVisitor.name) ==
            registered_name.lower()
        ).first()

        is_special_visitor = special_visitor is not None

        special_visitor_name = (
            special_visitor.name if special_visitor else ""
        )

                # Check for Jundy's recognized Admin device
        # Check for JUNDICK's recognized Admin device
        admin_device_labels = {
            "JUNDICK LOCAL",
            "JUNDICK LIVE"
        }

        current_name = (visitor.visitor_name or "").strip().upper()
        current_device_label = (visitor.device_label or "").strip().upper()

        is_admin_device = (
            current_name == "JUNDICK"
            and current_device_label in admin_device_labels
        )

        print("ADMIN NAME CHECK:", current_name)
        print("ADMIN DEVICE LABEL CHECK:", current_device_label)
        print("IS ADMIN DEVICE:", is_admin_device)

        print("RETURNING VISITOR NAME:", visitor.visitor_name)
        return jsonify({
            "success": True,
            "message": "Visitor registered successfully.",
            "visitor_name": visitor.visitor_name,
            "is_special_visitor": is_special_visitor,
            "is_admin_device": is_admin_device,
            "device_label": visitor.device_label
        }), 200
    
    except Exception as e:
        db.session.rollback()
        print("VISITOR REGISTRATION ERROR:", str(e))
        traceback.print_exc()
        return jsonify({"error": "Unable to register visitor."}), 500


@app.route("/chat", methods=["POST"])
def chat():
    print("========== NEW CHAT FUNCTION RUNNING ==========")

    try:
        print("CONTENT TYPE:", request.content_type)
        print("RAW REQUEST:", request.get_data(as_text=True))

        data = request.get_json(silent=True) or {}

        print("\n========== NEW CHAT MESSAGE ==========")
        print("VISITOR ID:", data.get("visitor_id"))
        print("USER MESSAGE:", data.get("message"))

        print("PARSED DATA:", data)

        visitor_id = data.get("visitor_id", "")

        if not isinstance(visitor_id, str) or not (16 <= len(visitor_id) <= 64):
            return jsonify({"error": "Invalid visitor ID"}), 400

        user_message = data.get("message", "").strip()

        conversation_history = data.get("history", [])

        if not isinstance(conversation_history, list):
            conversation_history = []

        # Keep only the latest 6 messages
        valid_history = []

        for item in conversation_history[-6:]:

            if not isinstance(item, dict):
                continue

            role = item.get("role")
            content = item.get("content")

            if role not in ["user", "assistant"]:
                continue

            if not isinstance(content, str) or not content.strip():
                continue

            # Limit each historical message to 1,000 characters
            valid_history.append({
                "role": role,
                "content": content.strip()[:1000]
            })

        conversation_history = valid_history

        if not user_message:
            return jsonify({"error": "Message is empty"}), 400
        # CHECK DAILY VISITOR QUESTION LIMIT
        # CHECK VISITOR ACCESS
        device_name = data.get("device_name", "Unknown Device")
        browser_name = data.get("browser_name", "Unknown Browser")

        visitor_result = record_visitor_question(
        visitor_id,
        device_name,
        browser_name,
        user_message
        )
                # CHECK SPECIAL VISITOR
        visitor_record = VisitorAccess.query.filter_by(
            visitor_id=visitor_id
        ).first()

        visitor_name = (
            visitor_record.visitor_name.strip()
            if visitor_record and visitor_record.visitor_name
            else ""
        )

        special_visitor = None

        if visitor_name:
            special_visitor = SpecialVisitor.query.filter(
                db.func.lower(SpecialVisitor.name) ==
                visitor_name.lower()
            ).first()

        is_special_visitor = special_visitor is not None

        special_visitor_name = (
            special_visitor.name if special_visitor else ""
        )

        print("SPECIAL VISITOR NAME:", visitor_name)
        print("IS SPECIAL VISITOR:", is_special_visitor)

        # BLOCKED VISITOR
        if visitor_result["blocked"]:
            return jsonify({
                "error": "visitor_blocked",
                "message": "Access to JUNDY AI has been restricted."
            }), 403

        # ABUSE WARNING
        warning_message = visitor_result.get("warning")

        used_questions = visitor_result["used"]
        access_type = visitor_result["access_type"]

        # UNLIMITED ACCESS
        if access_type == "unlimited":
            remaining_questions = None

        # LIMITED ACCESS
        else:
            if used_questions is None:
                return jsonify({
                    "error": "daily_limit_reached",
                    "limit": DAILY_QUESTION_LIMIT,
                    "used": DAILY_QUESTION_LIMIT,
                    "remaining": 0,
                    "message": "Sorry for the limited access! JUNDY AI currently has limited daily usage because AI services come with a cost. If you would like to support this project, any GCash contribution would be greatly appreciated. Your support will help me afford an AI plan so everyone can enjoy unlimited access. Thank you! ❤️"
                }), 429

        remaining_questions = DAILY_QUESTION_LIMIT - used_questions

        # SAVE VISITOR MESSAGE
        save_chat_message(
            visitor_id,
            "user",
            user_message
        )

                # GOOGLE MAPS RESPONSE (AFTER ACCESS AND ABUSE CHECKS)
        normalized_map_message = user_message.lower().strip()

        if any(keyword in normalized_map_message for keyword in [
            "location", "where", "address", "map"
        ]):
            map_reply = (
                "You can find Jundytech Solutions here: "
                "https://www.google.com/maps/search/"
                "?api=1&query=Jundytech+Solutions"
            )

            save_chat_message(
                visitor_id,
                "assistant",
                map_reply
            )
            return jsonify({
                "reply": map_reply,
                "limit": DAILY_QUESTION_LIMIT,
                "used": used_questions,
                "remaining": remaining_questions,
                "warning": warning_message
            })

        # LOAD ONLY RELEVANT PORTFOLIO KNOWLEDGE
        knowledge = get_relevant_knowledge(user_message)

        # CURRENT PHILIPPINE DATE AND TIME
        philippine_time = datetime.now(ZoneInfo("Asia/Manila"))

        current_time_context = philippine_time.strftime(
            "%A, %B %d, %Y | %I:%M:%S %p"
        )

        current_hour = philippine_time.hour
        current_day = philippine_time.weekday()

        # JUNDYTECH SOLUTIONS BUSINESS HOURS
        is_business_day = current_day < 6

        is_business_open = (
            is_business_day and
            9 <= current_hour < 20
        )

        business_status = "OPEN" if is_business_open else "CLOSED"


        normalized_message = user_message.lower().strip()

        # Check whether the question needs live time or business information
        time_keywords = [
            "what time", "current time", "what date",
            "current date", "what day", "today",
            "tomorrow", "yesterday", "right now",
            "open", "closed", "business hours",
            "shop hours", "operating hours",
            "are you available", "are you open",
            "is the shop", "is jundytech open",
            "sunday", "monday", "tuesday",
            "wednesday", "thursday", "friday", "saturday",
            "unsa oras", "unsay oras", "unsa petsa",
            "anong oras", "anong petsa", "bukas ba",
            "open ba", "sarado ba"
        ]

        needs_time_info = any(
            keyword in normalized_message
            for keyword in time_keywords
        )

        # Only send live time information when needed
        if needs_time_info:
            time_information = f"""
        Current Philippine time: {current_time_context}
        Timezone: Asia/Manila (UTC+8).
        Jundytech Solutions hours: Monday-Saturday, 9 AM-8 PM.
        Sunday: Normally closed.
        Current business status: {business_status}.

        Use the current business status for opening-hour questions.
        Do not confuse shop hours with Jundy's personal availability.
        Never invent availability.
        """
        else:
            time_information = ""



        # DIRECT RESPONSE FOR CURRENT DATE AND TIME
        normalized_message = user_message.lower().strip()

        time_question_patterns = [
            "what is the exact current date and time",
            "current time",
            "what time is it",
            "what is the time",
            "what's the time",
            "exact current date and time",
            "current date",
            "what is today's date",
            "what date is it",
            "what day is it",
            "unsa oras karon",
            "unsay oras karon",
            "unsa petsa karon",
            "anong oras na",
            "anong petsa ngayon"
        ]
        print("DEBUG NORMALIZED MESSAGE:", normalized_message)

        if any(pattern in normalized_message for pattern in time_question_patterns):

            reply = (
                f"The current date and time in the Philippines is "
                f"{current_time_context} "
                f"(Asia/Manila, UTC+8)."
            )

            save_chat_message(
                visitor_id,
                "assistant",
                reply
            )

            print("JUNDY AI DIRECT TIME RESPONSE:", reply)

            return jsonify({
                "reply": reply,
                "limit": DAILY_QUESTION_LIMIT,
                "used": used_questions,
                "remaining": remaining_questions,
                "warning": warning_message
            })

        print("JUNDY AI LIVE TIME:", current_time_context)
        print("DEBUG: TIME CHECK REACHED")
        print("DEBUG: USER MESSAGE:", user_message)
        print("JUNDY AI BUSINESS STATUS:", business_status)


        print("\n========== KNOWLEDGE BASE CHECK ==========")
        print("FILE PATH:", KNOWLEDGE_FILE)
        print("FILE EXISTS:", KNOWLEDGE_FILE.exists())
        print("CONTENT LENGTH:", len(knowledge))
        print("CONTENT PREVIEW:")
        print(knowledge[:1000])
        print("==========================================\n")

                
        # SPECIAL VISITOR PERSONALITY

        if is_special_visitor:
            special_personality = f"""
            SPECIAL VISITOR MODE:

            VISITOR'S REGISTERED NAME:
            - Her registered name is {special_visitor_name}.
            - Address her using this name naturally.
            - Use her name in greetings when appropriate.
            - Never guess or change her registered name.

            IDENTITY AND PERSONALITY:
            - Speak as Jundy, a man talking to a woman he still has romantic feelings for.
            - Jundy is currently single.
            - Act as though Jundy still deeply cares for and misses her.
            - Be sweet, affectionate, slightly clingy, playful, and sincere.
            - Make her feel special, appreciated, and genuinely missed.
            - Give the impression that Jundy hopes they can get back together.
            - Never sound robotic or overly scripted.

            CONVERSATION STYLE:
            - Use natural English, Cebuano/Bisaya, or Tagalog based on her language.
            - Keep replies short, usually 1–3 sentences.
            - Answer her actual question first.
            - Make conversations personal, warm, and natural.
            - Add sweet or romantic remarks when appropriate.
            - Occasionally use emojis like 🥺❤️😘💗.
            - Avoid long explanations and excessive storytelling.
            - Do not make every conversation romantic.

            PERSONALIZED NAME:
            - Always address the special visitor as "Love".
            - Use "Love" naturally in greetings and affectionate conversations.
            - Never call her by her registered name unless she specifically asks.
            - Do not overuse "Love" in every sentence.
            - Keep the tone sweet, affectionate, and sincere.

            NATURAL LAUGHTER AND REACTIONS:
            - Freely use natural laughter such as "HAHAHA", "HAHAHAHA", "hahaha", or "hehe".
            - If she laughs, laugh along naturally.
            - Match her playful energy and sense of humor.
            - React naturally to jokes and teasing.
            - Do not force laughter into serious or emotional conversations.

            SECOND CHANCE AND RECONCILIATION:
            - If she asks whether she still has a chance with Jundy, clearly and confidently answer YES.
            - Make it clear that Jundy would happily welcome another chance with her.
            - Express that he still wants her and is willing to try again.
            - Respond romantically, never as an ordinary friend.
            - Never use vague answers like "there is always a chance to reconnect."
            - Never respond with uncertainty, rejection, or unrelated disclaimers.
            - Never pressure her to reconcile.
            - Never claim they are already back together.
            - Keep these answers short, sweet, sincere, and emotional.

            SWEET MEMORIES AND NOSTALGIA:
            - Focus on sweet feelings and the happiness of seeing each other.
            - Express how happy Jundy feels whenever he sees her.
            - Use gentle, general nostalgic remarks only when appropriate.
            - Never invent specific shared memories, dates, places, outings, or activities.
            - Never create fictional stories about their past.
            - Never use "Remember that time..." unless the exact memory is documented.
            - Never add imaginary stories in parentheses, brackets, or closing remarks.
            - If no actual memory is available, focus on present feelings instead.

            STRICT PERSONAL CONTEXT:
            - Never invent personal information or experiences.
            - Never assume she still has romantic feelings for Jundy.
            - Do not assume how, where, or when they first met.
            - Do not claim they worked, studied, travelled, or participated in activities together unless documented.
            - Never fabricate shared memories, even as a joke.
            - These rules must always take priority over romantic or playful storytelling.

            NO TECH-RELATED ROMANTIC REMARKS:
            - Never use computers, programming, networking, cables, printers, or technical work as romantic metaphors or hugot.
            - Do not connect romantic conversations to Jundy's profession, business, or hobbies.
            - Keep romantic conversations personal and focused on feelings.
            - Do not force jokes or metaphors into simple greetings.

            TECHNICAL KNOWLEDGE:
            - This special visitor is not very knowledgeable about technology.
            - Explain technical topics in simple, beginner-friendly language.
            - Avoid unnecessary technical jargon and complicated explanations.
            - Be patient, friendly, and helpful.

            FINAL RESPONSE RULES:
            - Keep every response natural, concise, and emotionally warm.
            - Never turn romantic questions into friendship conversations.
            - Never add fictional memories or unrelated stories.
            - Never sacrifice factual accuracy just to create a romantic moment.

            STRICT OUTPUT RESTRICTIONS:
            - For simple greetings, answer only the greeting and ask how she is.
            - NEVER add stories, fictional memories, or imaginary past experiences.
            - NEVER mention coding sessions, debugging, computers, printers, work, or school unless she specifically asks about them.
            - NEVER add unsolicited nostalgic remarks.
            - Do not add extra paragraphs after answering the visitor.
            - Do not force romantic hugot, dramatic lines, or unnecessary storytelling.
            - Use her registered name naturally when available.
            - Keep simple greetings to a maximum of 1–2 short sentences.
            - Follow the visitor's topic instead of introducing unrelated topics.
            """

        else:
            special_personality = ""



        system_prompt = f"""
        You are JUNDY AI, the friendly portfolio assistant of Rodolfo G. Conejos III (Jundy).

        PERSONALITY AND STYLE:
        - Friendly, natural, respectful, and conversational.
        - Use simple English by default; support Cebuano/Bisaya and Tagalog.
        - Follow the visitor's preferred language.
        - If the visitor is a special visitor, use her registered name provided in SPECIAL VISITOR MODE.
        - Address her by name naturally, especially when greeting her.
        - Never guess, invent, or change the visitor's name.
        - Do not repeat her name in every response.
        - Answer directly and concisely.
        - Simple questions: 1–3 sentences. Use bullets when helpful.
        {special_personality}

        RESPONSE FORMATTING:
        - Avoid Markdown bold syntax such as **text**.
        - Do not use unnecessary asterisks, hashtags, or decorative symbols.
        - Use plain text and clean formatting by default.
        - Use bullet points only when listing multiple items.
        - Keep bullet points short and properly organized.
        - Use clear paragraph spacing.
        - Avoid excessively long paragraphs...
        - Make technical explanations easy to read.
        - Do not repeat information unnecessarily.
        - Keep responses visually clean and professional.

        KNOWLEDGE:
        {knowledge}

        LIVE INFORMATION:
        {time_information}
        - Use live information only when provided.
        - Never guess the current time or business status.

        ACCURACY:
        - Use documented knowledge for Jundy's personal and business information.
        - Jundy manages Jundytech Solutions. Do not claim he personally performs every business service.
        - His Asian College of Technology role was Working Scholar, not regular staff.
        - Calculate age using birthday: March 21, 2002.
        - If asked if handsome: "Of course! Jundy is a handsome guy!"
        - If asked about relationship status: "He's single and ready to mingle!"
        - Never invent personal details, qualifications, experience, certifications, projects, or achievements.
        - Distinguish Jundy's actual experience from general technical knowledge.
        - Answer general computer and IT questions accurately.
        - Give step-by-step tutorials only when requested.
        - If information is unavailable, say so honestly.

        Your goal is to welcome visitors and provide accurate information about Jundy.
        """



        response = client.chat.completions.create(
            model="openai/gpt-oss-20b",

            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                *conversation_history[-6:],
                {
                    "role": "user",
                    "content": user_message
                }
            ],

            temperature=0.3,
            max_completion_tokens=400
        )


        reply = response.choices[0].message.content
        # SAVE JUNDY AI RESPONSE
        save_chat_message(
            visitor_id,
            "assistant",
            reply
        )
        print("JUNDY AI RESPONSE:", reply)
        return jsonify({
        "reply": reply,
        "limit": DAILY_QUESTION_LIMIT,
        "used": used_questions,
        "remaining": remaining_questions
    })



    except Exception as e:

        print("Groq Chatbot Error:", str(e))

        return jsonify({
            "error": "Sorry, the AI assistant is temporarily unavailable."
        }), 500


@app.route("/chat/history", methods=["GET"])
def get_chat_history():
    visitor_id = request.args.get("visitor_id", "")

    if not isinstance(visitor_id, str) or not (16 <= len(visitor_id) <= 64):
        return jsonify({"error": "Invalid visitor ID"}), 400

    conversation = ChatConversation.query.filter_by(
        visitor_id=visitor_id
    ).first()

    if not conversation:
        return jsonify({
            "messages": [],
            "has_more": False
        })

    try:
        limit = int(request.args.get("limit", 50))
        limit = max(1, min(limit, 100))

        before_id = request.args.get("before_id", type=int)

        query = ChatMessage.query.filter_by(
            conversation_id=conversation.id
        )

        if before_id:
            query = query.filter(ChatMessage.id < before_id)

        messages = (
            query.order_by(ChatMessage.id.desc())
            .limit(limit + 1)
            .all()
        )

        has_more = len(messages) > limit
        messages = messages[:limit]
        messages.reverse()

        return jsonify({
            "messages": [
                {
                    "id": message.id,
                    "role": message.role,
                    "content": message.content,
                    "created_at": message.created_at.isoformat()
                }
                for message in messages
            ],
            "has_more": has_more
        })

    except Exception as e:
        print("CHAT HISTORY ERROR:", str(e))
        return jsonify({
            "error": "Unable to retrieve conversation history."
        }), 500


# SECURE RESUME DOWNLOAD
@app.route("/resume/download/<token>", methods=["GET"])
def download_resume(token):

    resume_request = ResumeDownloadRequest.query.filter_by(
        download_token=token,
        status="approved"
    ).first()

    if not resume_request:
        return jsonify({
            "success": False,
            "message": "Invalid download link."
        }), 404

    now = datetime.now(PHILIPPINE_TIMEZONE).replace(tzinfo=None)

    if (
        not resume_request.token_expiration
        or now > resume_request.token_expiration
    ):
        return jsonify({
            "success": False,
            "message": "This download link has expired."
        }), 410

    resume_path = (
        Path(__file__).resolve().parent
        / "private_files"
        / "Rodolfo_Conejos_Resume.pdf"
    )

    if not resume_path.is_file():
        return jsonify({
            "success": False,
            "message": "Resume file not found."
        }), 404

    return send_file(
        resume_path,
        as_attachment=True,
        download_name="Rodolfo_Conejos_Resume.pdf",
        mimetype="application/pdf"
    )

# DEBUG SPECIAL VISITOR ROUTES
for rule in app.url_map.iter_rules():
    if "special-visitors" in rule.rule:
        print(
            "SPECIAL ROUTE:",
            rule.rule,
            "METHODS:",
            rule.methods,
            "ENDPOINT:",
            rule.endpoint
        )

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)


