import jwt, datetime as dt, os, secrets, bcrypt, re, logging
from functools import wraps
from flask import Flask, request, jsonify, render_template, flash, redirect, url_for
from werkzeug.utils import secure_filename
from pymongo import MongoClient
from bson.objectid import ObjectId
from dotenv import load_dotenv
import sys
import datetime


from gridfs import GridFS
from bson.objectid import ObjectId as OID
import io
import mimetypes


from flask import abort, send_file

    # creates/uses db.photos.files / .chunks

load_dotenv()
logging.basicConfig(level=logging.INFO)

# -----------------------------------------------------------
# Flask
# -----------------------------------------------------------
app = Flask(__name__)
app.secret_key = "anything-you-want"   # <-- add this
# secret for *signing* JWT (NOT flask sessions – we no longer use them)
app.config["JWT_SECRET"] = os.getenv("JWT_SECRET", secrets.token_hex(32))
#app.config["UPLOAD_FOLDER"] = os.path.join(os.getcwd(), "static", "uploads")
#os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
ALLOWED_EXT = {"png", "jpg", "jpeg", "gif"}

# -----------------------------------------------------------
# Mongo
# -----------------------------------------------------------
mongo      = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017/"))
db         = mongo["mydatabase"]
users_col  = db["users"]
proj_col   = db["projects"]


# one-time setup
fs = GridFS(db, collection='photos')   

# -----------------------------------------------------------
# Helpers
# -----------------------------------------------------------
PHONE_RE = re.compile(r'^\+?[0-9]{11,15}$')
def valid_phone(p): return PHONE_RE.fullmatch(p) is not None
def allowed(filename): return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT

# ---------- JWT ----------
def make_token(user_id: str, role: str = "user") -> str:
    payload = {
        "sub": user_id,
        "role": role,
        #"exp": dt.datetime.utcnow() + dt.timedelta(days=7)
    }
    return jwt.encode(payload, app.config["JWT_SECRET"], algorithm="HS256")

def token_required(admin_only=False):
    def wrapper(fn):
        @wraps(fn)
        def decorator(*args, **kwargs):
            token = None
            # 1) Header
            auth_header = request.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                token = auth_header.split(" ")[1]
            # 2) Cookie
            if not token:
                token = request.cookies.get("jwt")
            if not token:
                flash("Token missing!", "danger")
                return redirect(url_for("login"))

            try:
                payload = jwt.decode(token, app.config["JWT_SECRET"], algorithms=["HS256"])
                user_id = payload["sub"]
                role = payload["role"]
                if admin_only and role != "admin":
                    flash("Admin only!", "danger")
                    return redirect(url_for("login"))
            except jwt.ExpiredSignatureError:
                flash("Token expired!", "danger")
                return redirect(url_for("login"))
            except jwt.InvalidTokenError:
                flash("Invalid token!", "danger")
                return redirect(url_for("login"))

            return fn(current_user_id=user_id, is_admin=(role == "admin"), *args, **kwargs)
        return decorator
    return wrapper

# ---------- helpers ----------
def days_since(d):
    if isinstance(d, str):
        d = datetime.datetime.fromisoformat(d).date()
    elif isinstance(d, datetime.datetime):
        d = d.date()
    return (datetime.date.today() - d).days + 1

def feed_level(weight, animal):
    if animal == "goat":
        if weight < 10:
            return 100
        elif weight <= 15:
            return 150
        elif weight < 20:
            return 200
        return 200
    elif animal == "duck":
        if weight < 10:
            return 100
        elif weight <= 15:
            return 150
        elif weight < 20:
            return 200
        return 200
    else:  # cow
        if weight < 150:
            return 1
        elif weight < 280:
            return 2
        return 3
    

def Grass(weight, animal):
    if animal == "goat":
        if weight < 15:
            return 2.5
        elif weight < 18:
            return 2.5
        elif weight < 21:
            return 2.5
        return 2.5
    elif animal == "duck":
        if weight < 15:
            return 0.2
        elif weight < 18:
            return 0.25
        elif weight < 21:
            return 0.3
        return 0.3
    else:  # cow
        if weight < 150:
            return 5
        elif weight < 250:
            return 7.5
        if weight < 400:
            return 12.5
        elif weight < 500:
            return 17.5
        return 17.5
        
    

def build_schedule(day, weight, animal):
    if animal == "cow":
        return [
            {
                "phase": "সকাল",
                "tasks": [
                    {"description": "গোয়াল ঘর পরিষ্কার করুন, চারি পরিষ্কার করুন, গরুর পা হাঁটু পর্যন্ত ধুয়ে দিন", "time_range": "সকাল ৬ঃ০০ - ৭ঃ০০"},
                    {"description": f"সবুজ ঘাস খাওয়ান ({Grass(weight, animal)} কেজি)", "time_range": "সকাল ৭ঃ০০ - ৮ঃ০০"},
                    {"description": f"দানাদার খাদ্য {feed_level(weight, animal)} কেজি + চিটাগুড় মিশ্রিত পানি খাওয়ান (৫ গ্রাম / ৫ লিটার)", "time_range": "সকাল ৮ঃ০০ - ৯ঃ০০"},
                    {"description": "খড় খাওয়ান (চিটাগুড় মিশ্রিত পানি খড়ের উপর ছিটিয়ে দিন)", "time_range": "সকাল ৯ঃ০০ - ১০ঃ০০"},
                    {"description": "প্রয়োজন অনুযায়ী সবুজ ঘাস প্রদান করুন", "time_range": "সকাল ১০ঃ০০ - ১১ঃ০০"},
                    {"description": "পানি দিয়ে চারি ধুয়ে দিন, গোয়াল ঘর পরিষ্কার করুন", "time_range": "সকাল ১১ঃ০০ - ১২ঃ০০"},
                ]
            },
            {
                "phase": "দুপুর",
                "tasks": [
                    {"description": "গরুকে গোসল করিয়ে দিন (গরমে প্রতিদিন, শীতে ২ দিনে একবার)", "time_range": "দুপুর ১২ঃ০০ - ১ঃ০০"},
                    {"description": "চারিতে পরিষ্কার পানি দিন এবং গরুকে বিশ্রাম নিতে দিন", "time_range": "দুপুর ১ঃ০০ - ৩ঃ০০"},
                ]
            },
            {
                "phase": "বিকাল",
                "tasks": [
                    {"description": f"সবুজ ঘাস খাওয়ান ({Grass(weight, animal)} কেজি)", "time_range": "বিকাল ৩ঃ০০ - ৪ঃ০০"},
                    {"description": f"দানাদার খাদ্য খাওয়ান {feed_level(weight, animal)} কেজি", "time_range": "বিকাল ৪ঃ০০ - ৫ঃ০০"},
                    {"description": "খড় খাওয়ান (চিটাগুড় মিশ্রিত পানি খড়ের উপর ছিটিয়ে দিন)", "time_range": "বিকাল ৫ঃ০০ - ৬ঃ০০"},
                    {"description": "প্রয়োজন অনুযায়ী সবুজ ঘাস প্রদান করুন", "time_range": "বিকাল ৬ঃ০০ - সন্ধ্যা ৬ঃ৪৫"},
                ]
            },
            {
                "phase": "সন্ধ্যা",
                "tasks": [
                    {"description": "গোয়াল ঘর পরিষ্কার করুন, রাতের জন্য কয়েল জ্বালিয়ে দিন, চারি পরিষ্কার করে পানি দিন", "time_range": "সন্ধ্যা ৭ঃ০০ - ৮ঃ০০"}
                ]
            }
        ]

    elif animal == "goat":
        return [
            {
                "phase": "সকাল",
                "tasks": [
                    {"description": "ছাগলের ঘর পরিষ্কার করুন, চারি পরিষ্কার করুন, ছাগলের পা হাঁটু পর্যন্ত ধুয়ে দিন", "time_range": "সকাল ৬ঃ০০ - ৭ঃ০০"},
                    {"description": f"সবুজ ঘাস খাওয়ান {Grass(weight, animal)} কেজি", "time_range": "সকাল ৭ঃ০০ - ৮ঃ০০"},
                    {"description": f"দানাদার খাদ্য {feed_level(weight, animal)} গ্রাম(একটি বাটিতে পরিমাপ করে দিন) + চিটাগুড় মিশ্রিত পানি (৫ গ্রাম / ৫ লিটার)", "time_range": "সকাল ৮ঃ০০ - ৯ঃ০০"},
                    {"description": "খড় খাওয়ান (চিটাগুড় মিশ্রিত পানি খড়ের উপর ছিটিয়ে দিন)", "time_range": "সকাল ৯ঃ০০ - ১০ঃ০০"},
                    {"description": "প্রয়োজন অনুযায়ী সবুজ ঘাস প্রদান করুন", "time_range": "সকাল ১০ঃ০০ - ১১ঃ০০"},
                    {"description": "পানি দিয়ে চারি ধুয়ে দিন, ছাগলের ঘর পরিষ্কার করুন", "time_range": "সকাল ১১ঃ০০ - ১২ঃ০০"},
                ]
            },
            {
                "phase": "দুপুর",
                "tasks": [
                    {"description": "চারিতে পরিষ্কার পানি দিন এবং ছাগলকে বিশ্রাম নিতে দিন", "time_range": "দুপুর ১ঃ০০ - ৩ঃ০০"},
                    {"description": f"সবুজ ঘাস খাওয়ান ({Grass(weight, animal)} কেজি)", "time_range": "দুপুর ৩ঃ০০ - ৪ঃ০০"},
                ]
            },
            {
                "phase": "বিকাল",
                "tasks": [
                    {"description": f"দানাদার খাদ্য {feed_level(weight, animal)} গ্রাম", "time_range": "বিকাল ৪ঃ০০ - ৫ঃ০০"},
                    {"description": "খড় খাওয়ান (চিটাগুড় মিশ্রিত পানি খড়ের উপর ছিটিয়ে দিন)", "time_range": "বিকাল ৫ঃ০০ - ৬ঃ০০"},
                    {"description": "প্রয়োজন অনুযায়ী সবুজ ঘাস দিন", "time_range": "বিকাল ৬ঃ০০ - সন্ধ্যা ৬ঃ৪৫"},
                ]
            },
            {
                "phase": "সন্ধ্যা",
                "tasks": [
                    {"description": "ছাগলের ঘর পরিষ্কার করুন, রাতের জন্য কয়েল জ্বালিয়ে দিন, চারি পরিষ্কার করে পানি দিন", "time_range": "সন্ধ্যা ৭ঃ০০ - ৮ঃ০০"},
                ]
            }
        ]
        
    elif animal == "duck":
        return [
        {
            "phase": "সকাল",
            "tasks": [
                {"description": "ঘর পরিষ্কার করুন। হাঁস এক কোনায় জড় হয়ে আছে কি না খেয়াল করুন। যদি থাকে তাহলে ব্রুডিং লাইট নিচে নামিয়ে দিন যেন তাপমাত্রা বাড়ে। খাবার জার ভরে খাবার দিন।", "time_range": "সকাল ৭ঃ০০ - ৮ঃ০০"},
                {"description": "পানির জারে রেনামক্স ১মিলি/লি + থায়োভিন ১মিলি/লিটার + এনরোটেন ১গ্রাম/লিটার হারে মিশিয়ে দিন। প্রতি জারে ১লিটার করে পানি রাখুন।", "time_range": "সকাল ৮ঃ০০ - ৯ঃ০০"},
                {"description": "হাঁস এক কোনায় জড় হয়ে আছে কি না খেয়াল করুন। খাবার জারে খাবার আছে কি না দেখুন, খাবার না থাকলে খাবার দিন।", "time_range": "সকাল ১০ঃ০০ - ১১ঃ০০"},
            ]
        },
        {
            "phase": "দুপুর",
            "tasks": [
                {"description": "ঘর পরিষ্কার করুন। হাঁস এক কোনায় জড় হয়ে আছে কি না খেয়াল করুন। খাবার জারে খাবার আছে কি না দেখুন, খাবার না থাকলে খাবার দিন।", "time_range": "দুপুর ১ঃ০০ - ২ঃ০০"},
                {"description": "পানির জারে থায়োভিন ১মিলি/লিটার + এনরোটেন ১গ্রাম/লিটার হারে মিশিয়ে দিন। প্রতি জারে ১লিটার করে ওষুধ মিশ্রিত পানি রাখুন।", "time_range": "দুপুর ২ঃ০০ - ৩ঃ০০"},
            ]
        },
        {
            "phase": "বিকাল",
            "tasks": [
                {"description": "হাঁস এক কোনায় জড় হয়ে আছে কি না খেয়াল করুন। খাবার জারে খাবার আছে কি না দেখুন, খাবার না থাকলে খাবার দিন।", "time_range": "বিকাল ৪ঃ০০ - ৫ঃ০০"},
            ]
        },
        {
            "phase": "সন্ধ্যা",
            "tasks": [
                {"description": "ঘর পরিষ্কার করুন। হাঁস এক কোনায় জড় হয়ে আছে কি না খেয়াল করুন। খাবার জারে খাবার আছে কি না দেখুন, খাবার না থাকলে খাবার দিন।", "time_range": "সন্ধ্যা ৭ঃ০০ - ৮ঃ০০"},
                {"description": "পানির জারে এনরোটেন ১গ্রাম/লিটার হারে মিশিয়ে দিন। প্রতি জারে ২লিটার করে ওষুধ মিশ্রিত পানি রাখুন।", "time_range": "সন্ধ্যা ৮ঃ০০ - ৯ঃ০০"},
            ]
        }
    ]
    elif animal == "rice":
        return [
        {
            "phase": "সকাল",
            "tasks": [
                {"description": "প্রতি কেজি বীজের সাথে ১০ গ্রাম ট্রাইকোডার্মা মিশিয়ে নিন।", "time_range": "সকাল ৬ঃ০০ - ৭ঃ০০"},
                {"description": "বীজকে শুকিয়ে নিন (সরাসরি সূর্যের তাপ দেয়া যাবেনা)।", "time_range": "সকাল ৭ঃ০০ - ১০ঃ০০"},
            ]
        },
        {
            "phase": "দুপুর",
            "tasks": [
                {"description": "১ম দিন: সেচ দেয়া। ১০ দিন পর্যন্ত জমিতে দেড় ইঞ্চি পরিমাণ পানি রাখা।", "time_range": "১ম দিন"},
                {"description": "৫ম দিন: সার প্রয়োগ - ইউরিয়া ১০ কেজি।", "time_range": "৫ম দিন"},
                {"description": "১০ম দিন: স্প্রে-১ - বাতির ০.২৫ গ্রাম/লিটার প্রয়োগ করুন।", "time_range": "১০ম দিন"},
                {"description": "১৫ম দিন: ফেরোমোন ফাঁদ স্থাপন করুন।", "time_range": "১৫ম দিন"},
                {"description": "২০তম দিন: স্প্রে-২ - কনটাফ ১ মিলি/লিটার প্রয়োগ করুন।", "time_range": "২০তম দিন"},
                {"description": "২৫তম দিন: সেচ প্রয়োগ। জমিতে ৫-৭ সেমি পানি ধরে রাখা। সার প্রয়োগ - ইউরিয়া ১০ কেজি।", "time_range": "২৫তম দিন"},
                {"description": "৩০তম দিন: স্প্রে-৩ - ইনসিপিও ০.৬ মিলি/লিটার প্রয়োগ করুন।", "time_range": "৩০তম দিন"},
                {"description": "৪০তম দিন: স্প্রে-৪ - ট্রুপার ০.৮ গ্রাম/লিটার প্রয়োগ করুন।", "time_range": "৪০তম দিন"},
            ]
        },
        {
            "phase": "বিকাল",
            "tasks": [
                {"description": "৪৫তম দিন: সেচ প্রয়োগ। জমিতে ৫-৭ সেমি পানি ধরে রাখা। সার প্রয়োগ - ইউরিয়া ১০ কেজি।", "time_range": "৪৫তম দিন"},
                {"description": "৫০তম দিন: স্প্রে-৫ - বাতির ০.২৫ গ্রাম/লিটার প্রয়োগ করুন।", "time_range": "৫০তম দিন"},
                {"description": "৬০তম দিন: স্প্রে-৬ - টিল্ট ২ মিলি/লিটার প্রয়োগ করুন।", "time_range": "৬০তম দিন"},
                {"description": "৬৫তম দিন: সেচ প্রদান এবং জমিতে পানি ধরে রাখা।", "time_range": "৬৫তম দিন"},
                {"description": "৭০তম দিন: স্প্রে-৭ - ইনসিপিও ০.৬ মিলি/লিটার প্রয়োগ করুন।", "time_range": "৭০তম দিন"},
            ]
        },
        {
            "phase": "সন্ধ্যা",
            "tasks": [
                {"description": "৮০তম দিন: স্প্রে-৮ - এমিস্টার টপ ১ মিলি/লিটার প্রয়োগ করুন।", "time_range": "৮০তম দিন"},
                {"description": "৯০তম দিন: স্প্রে-৯ - বাতির ০.২৫ গ্রাম/লিটার প্রয়োগ করুন।", "time_range": "৯০তম দিন"},
                {"description": "১০০তম দিন: স্প্রে-১০ - ট্রুপার ০.৮ গ্রাম/লিটার প্রয়োগ করুন।", "time_range": "১০০তম দিন"},
            ]
        }
    ]

    else:
        return [
            {
                "phase": "default",
                "tasks": [
                    {"description": f"{animal} এর জন্য সাধারণ কাজ", "time_range": "–"}
                ]
            }
        ]
# ------------------------------------------------------------------
# 1.  PUBLIC ROUTES
# ------------------------------------------------------------------

@app.route("/shop")
def shop():
    return render_template("shop.html")

@app.route("/transport")
def transport():
    return render_template("transport.html")

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        phone = request.form["phone"].strip()
        pwd = request.form["password"]
        user = users_col.find_one({"phone": phone})

        if user and bcrypt.checkpw(pwd.encode(), user["password"]):
            role = user.get("role", "user")
            token = make_token(str(user["_id"]), role)
            resp = redirect(url_for("admin_dashboard") if role == "admin" else url_for("projects"))
            resp.set_cookie("jwt", token, httponly=True, samesite="Lax", secure=False)
            flash("স্বাগতম!", "success")
            return resp

        flash("ফোন নম্বর অথবা পাসওয়ার্ড ভুল!", "danger")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        phone = request.form["phone"].strip()

        if not valid_phone(phone):
            flash("সঠিক ফোন নম্বর দিন!", "warning")
            return redirect(url_for("register"))

        if users_col.find_one({"phone": phone}):
            flash("এই ফোন নম্বর আগে ব্যবহার হেছে!", "warning")
            return redirect(url_for("register"))

        pw_hash = bcrypt.hashpw(request.form["password"].encode(), bcrypt.gensalt())
        user_id = users_col.insert_one({"name": name, "phone": phone, "password": pw_hash}).inserted_id
        token = make_token(str(user_id))
        resp = redirect(url_for("projects"))
        resp.set_cookie("jwt", token, httponly=True, samesite="Lax", secure=False)
        flash("অ্যাকাউন্ট তৈরি হেছে!", "success")
        return resp
    return render_template("register.html")


# ------------------------------------------------------------------
# 2.  USER ROUTES
# ------------------------------------------------------------------

@app.route("/projects")
@token_required()
def projects(current_user_id, is_admin):
    projs = list(proj_col.find({"owner": current_user_id}))
    days_map = {str(p["_id"]): days_since(p["purchase_date"]) for p in projs}
    return render_template(
        "projects.html",
        projects=projs,
        days=days_map,
        str=str
    )


@app.route("/projects/new", methods=["GET", "POST"])
@token_required()
def new_project(current_user_id, is_admin):
    if request.method == "POST":
        doc = {
            "owner": current_user_id,
            "name": request.form["name"].strip(),
            "type": request.form["type"],
            "purchase_date": request.form["purchase_date"],
            "weight": float(request.form["weight"]),
            "feed_level": feed_level(float(request.form["weight"]), request.form["type"]),
            "target": 24 if request.form["type"] == "goat" else 350,
            "check_period": 30,
            "task_done": {},
            "task_photo": {},
        }
        proj_col.insert_one(doc)
        flash("Project created!", "success")
        return redirect(url_for("projects"))
    return render_template("new_project.html")


@app.route("/projects/<pid>/dashboard")
@token_required()
def dashboard(pid, current_user_id, is_admin):
    proj = proj_col.find_one({"_id": ObjectId(pid), "owner": current_user_id})
    if not proj:
        flash("Not found!", "danger")
        return redirect(url_for("projects"))

    days = days_since(proj["purchase_date"])
    period = proj["check_period"]
    show_weight = (days % period == 0 and days != 0)
    days_left = (period - (days % period)) % period

    if days % period == 0 and days != 0 and proj.get("last_check") != days:
        new_level = feed_level(
            proj["weight"] + (30 if proj["type"] == "cow" else 0),
            proj["type"]
        )
        proj_col.update_one(
            {"_id": proj["_id"]},
            {"$set": {"feed_level": new_level, "last_check": days}}
        )
        proj["feed_level"] = new_level
        proj["last_check"] = days

    schedule = build_schedule(days, proj["weight"], proj["type"])
    today = dt.date.today().isoformat()
    today_done = proj.get("task_done", {}).get(today, {})
    today_photos = proj.get("task_photo", {}).get(today, {})
    return render_template(
        "dashboard02.html",
        project=proj,
        schedule=schedule,
        days=days,
        today_done=today_done,
        today_photos=today_photos,
        today=today,
        show_weight_input=show_weight,
        days_left=days_left
    )

@app.route("/projects/<pid>/comment", methods=["POST"])
@token_required()
def add_comment(pid, current_user_id, is_admin):
    text = request.form["comment"].strip()
    date = request.form["date"]

    if not text:
        flash("Empty comment!", "warning")
        return redirect(url_for("dashboard", pid=pid))

    proj = proj_col.find_one({"_id": ObjectId(pid), "owner": current_user_id})
    if not proj:
        flash("Project not found", "danger")
        return redirect(url_for("projects"))

    # append the comment under comments.<date>
    comment_doc = {
        "text": text,
        "timestamp": datetime.datetime.now().strftime("%d-%m-%Y %H:%M")
    }
    proj_col.update_one(
        {"_id": ObjectId(pid)},
        {"$push": {f"comments.{date}": comment_doc}}
    )
    flash("Comment saved!", "success")
    return redirect(url_for("dashboard", pid=pid))




@app.route("/projects/<pid>/delete", methods=["POST"])
@token_required()
def delete_project(pid, current_user_id, is_admin):
    proj = proj_col.find_one({"_id": ObjectId(pid), "owner": current_user_id})
    if not proj:
        flash("Project not found!", "danger")
        return redirect(url_for("projects"))

    for task_idx, photos in proj.get("task_photo", {}).items():
        for photo in photos:
            photo_path = os.path.join(app.config["UPLOAD_FOLDER"], photo)
            if os.path.exists(photo_path):
                os.remove(photo_path)

    proj_col.delete_one({"_id": ObjectId(pid)})
    flash("Project and associated photos deleted!", "success")
    return redirect(url_for("projects"))


@app.route("/projects/<pid>/weight", methods=["POST"])
@token_required()
def update_weight(pid, current_user_id, is_admin):
    weight = float(request.form["weight"])
    proj = proj_col.find_one({"_id": ObjectId(pid), "owner": current_user_id})
    if not proj:
        flash("Project not found!", "danger")
        return redirect(url_for("projects"))

    proj_col.update_one(
        {"_id": ObjectId(pid), "owner": current_user_id},
        {"$set": {"weight": weight}}
    )
    new_level = feed_level(weight, proj["type"])
    proj_col.update_one(
        {"_id": ObjectId(pid), "owner": current_user_id},
        {"$set": {"feed_level": new_level}}
    )
    flash("Weight & feed level updated!", "success")
    return redirect(url_for("dashboard", pid=pid))


@app.route("/projects/<pid>/tasks/save", methods=["POST"])
@token_required()
def save_tasks(pid, current_user_id, is_admin):
    proj = proj_col.find_one({"_id": ObjectId(pid), "owner": current_user_id})
    if not proj:
        flash("Project not found!", "danger")
        return redirect(url_for("projects"))

    schedule = build_schedule(days_since(proj["purchase_date"]), proj.get("weight", 0), proj["type"])
    today = dt.date.today().isoformat()
    done_dict = {}
    for phase_dict in schedule:
        phase = phase_dict["phase"]
        for i, _ in enumerate(phase_dict["tasks"]):
            key = f"{phase}.{i}"
            done_dict[key] = (request.form.get(f"done_{key}") == "yes")

    proj_col.update_one(
        {"_id": proj["_id"]},
        {"$set": {f"task_done.{today}": done_dict}}
    )
    flash("Tasks updated!", "success")
    return redirect(url_for("dashboard", pid=pid))

@app.route("/projects/<pid>/photos/upload", methods=["POST"])
@token_required()
def upload_photos(pid, current_user_id, is_admin):
    proj = proj_col.find_one({"_id": ObjectId(pid), "owner": current_user_id})
    if not proj:
        flash("Project not found!", "danger")
        return redirect(url_for("projects"))

    phase = request.form.get("phase")
    files = request.files.getlist("photos")
    if not phase or not files:
        flash("Phase or photos missing.", "warning")
        return redirect(url_for("dashboard", pid=pid))

    today = datetime.date.today().isoformat()
    today_photos = proj.get("task_photo", {}).get(today, {})
    phase_photos = today_photos.get(phase, [])

    for f in files:
        if f and allowed(f.filename):
            content_type, _ = mimetypes.guess_type(f.filename)
            fid = fs.put(
                f.read(),
                filename=f.filename,
                content_type=content_type or 'application/octet-stream'
            )
            phase_photos.append(str(fid))

    proj_col.update_one(
        {"_id": proj["_id"]},
        {"$set": {f"task_photo.{today}.{phase}": phase_photos}}
    )
    flash(f"Uploaded {len(files)} photo(s) to {phase} on {today}!", "success")
    return redirect(url_for("dashboard", pid=pid)) 

@app.route("/image/<file_id>")
def serve_image(file_id):
    try:
        grid_out = fs.get(ObjectId(file_id))
    except Exception:
        abort(404)
    return send_file(
        io.BytesIO(grid_out.read()),
        mimetype=grid_out.content_type,
        download_name=grid_out.filename
    )

# ------------------------------------------------------------------
# 3.  ADMIN ROUTES
# ------------------------------------------------------------------

@app.route("/admin/dashboard")
@token_required(admin_only=True)
def admin_dashboard(current_user_id, is_admin):
    projects = list(proj_col.find())
    for p in projects:
        p["days"] = days_since(p["purchase_date"])
        p["schedule"] = build_schedule(p["days"], p["weight"], p["type"])
    return render_template(
        "admin02.html",
        zip=zip,
        projects=projects,
        today=dt.date.today().isoformat()
    )


@app.route("/admin/users")
@token_required(admin_only=True)
def admin_users(current_user_id, is_admin):
    users = list(users_col.find({}, {"password": 0}))
    return render_template("admin_users.html", users=users)


@app.route("/admin/user/<uid>")
@token_required(admin_only=True)
def admin_user_detail(uid, current_user_id, is_admin):
    user = users_col.find_one({"_id": ObjectId(uid)})
    if not user:
        flash("User not found", "danger")
        return redirect(url_for("admin_users"))

    projects = list(proj_col.find({"owner": uid}))
    today = datetime.date.today()
    for p in projects:
        purchase = datetime.datetime.fromisoformat(p["purchase_date"]).date()
        p["days"]        = (today - purchase).days + 1
        p["today_day"]   = p["days"]               # used for the “Next” button
        p["schedule"]    = build_schedule(p["days"], p["weight"], p["type"])
    return render_template(
        "admin_user_detail.html",
        user=user,
        projects=projects,
        today=today.isoformat()
    )

@app.route("/admin/user/<uid>/project/<pid>/days")
@token_required(admin_only=True)
def admin_user_days(uid, pid, current_user_id, is_admin):
    user = users_col.find_one({"_id": ObjectId(uid)})
    if not user:
        flash("User not found", "danger")
        return redirect(url_for("admin_users"))

    proj = proj_col.find_one({"_id": ObjectId(pid), "owner": uid})
    if not proj:
        flash("Project not found", "danger")
        return redirect(url_for("admin_user_detail", uid=uid))

    # Which day?  (default = current day)
    purchase = datetime.datetime.fromisoformat(proj["purchase_date"]).date()
    today_day = (datetime.date.today() - purchase).days + 1
    requested_day = int(request.args.get("day", today_day))

    # Clamp to valid range
    if requested_day < 1:
        requested_day = 1
    if requested_day > today_day:
        requested_day = today_day

    # Build schedule for that single day
    schedule = build_schedule(requested_day, proj["weight"], proj["type"])
    target_date = (purchase + datetime.timedelta(days=requested_day - 1)).isoformat()

    # Tasks & photos for that exact date
    done   = proj.get("task_done", {}).get(target_date, {})
    photos = proj.get("task_photo", {}).get(target_date, {})

    return render_template(
        "admin_user_days.html",
        user=user,
        project=proj,
        day=requested_day,
        today_day=today_day,
        schedule=schedule,
        done=done,
        photos=photos,
        date=target_date
    )

@app.route("/admin/search-work", methods=["GET", "POST"])
@token_required(admin_only=True)
def admin_search_work(current_user_id, is_admin):
    if request.method == "POST":
        pid = request.form["project"]
        day_number = int(request.form["day"])

        # validate project
        proj = proj_col.find_one({"_id": ObjectId(pid)})
        if not proj:
            flash("Project not found", "danger")
            return redirect(url_for("admin_search_work"))

        # build schedule for requested day
        schedule = build_schedule(day_number, proj["weight"], proj["type"])

        # compute the exact calendar date
        purchase = datetime.datetime.fromisoformat(proj["purchase_date"]).date()
        target_date = (purchase + datetime.timedelta(days=day_number - 1)).isoformat()

        # tasks & photos for that date
        done   = proj.get("task_done", {}).get(target_date, {})
        photos = proj.get("task_photo", {}).get(target_date, {})

        return render_template(
            "admin_search_work.html",
            projects=[],               # empty on result page
            project=proj,
            day=day_number,
            date=target_date,
            schedule=schedule,
            done=done,
            photos=photos
        )

    # GET – show dropdowns
    all_projects = list(proj_col.find({}, {"name": 1, "type": 1}))
    return render_template("admin_search_work.html", projects=all_projects, project=None)


# ------------------------------------------------------------------
# 4.  LOGOUT ROUTES
# ------------------------------------------------------------------

@app.route("/logout")
def logout():
    resp = redirect(url_for("login"))
    resp.delete_cookie("jwt")
    flash("Logged out!", "info")
    return resp


@app.route("/admin/logout")
def admin_logout():
    resp = redirect(url_for("login"))
    resp.delete_cookie("jwt")
    flash("Admin logged out.", "info")
    return resp


# ------------------------------------------------------------------
# 5.  WAIT PAGE
# ------------------------------------------------------------------

@app.route("/wait")
def wait():
    return render_template("wait.html")


#=======

# Add these imports at the top of your file (with other imports)
import requests

# Add this configuration near your other app configs
app.config["OPENWEATHER_API_KEY"] = os.getenv("OPENWEATHER_API_KEY", "1bd0be556664fb2dcaa474e56927746d")

# ------------------------------------------------------------------
# WEATHER API ROUTE
# ------------------------------------------------------------------

@app.route("/weather")
@token_required()
def weather(current_user_id, is_admin):
    """
    Weather page - shows current weather and 5-day forecast
    """
    # Get user's location from query params or use default (Dhaka, Bangladesh)
    lat = request.args.get("lat", "23.8103")  # Dhaka latitude
    lon = request.args.get("lon", "90.4125")  # Dhaka longitude
    city = request.args.get("city", "Dhaka")
    
    api_key = app.config["OPENWEATHER_API_KEY"]
    
    if not api_key:
        flash("Weather API key not configured!", "warning")
        return render_template("weather.html", error="API key missing")
    
    try:
        # Current Weather API
        current_url = f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}&appid={api_key}&units=metric&lang=bn"
        current_response = requests.get(current_url, timeout=5)
        current_data = current_response.json()
        
        # 5 Day Forecast API (3-hour intervals)
        forecast_url = f"https://api.openweathermap.org/data/2.5/forecast?lat={lat}&lon={lon}&appid={api_key}&units=metric&lang=bn"
        forecast_response = requests.get(forecast_url, timeout=5)
        forecast_data = forecast_response.json()
        
        if current_response.status_code == 200 and forecast_response.status_code == 200:
            # Process current weather
            current_weather = {
                "temp": round(current_data["main"]["temp"]),
                "feels_like": round(current_data["main"]["feels_like"]),
                "humidity": current_data["main"]["humidity"],
                "pressure": current_data["main"]["pressure"],
                "wind_speed": round(current_data["wind"]["speed"] * 3.6, 1),  # Convert m/s to km/h
                "description": current_data["weather"][0]["description"],
                "icon": current_data["weather"][0]["icon"],
                "main": current_data["weather"][0]["main"],
                "sunrise": datetime.datetime.fromtimestamp(current_data["sys"]["sunrise"]).strftime("%H:%M"),
                "sunset": datetime.datetime.fromtimestamp(current_data["sys"]["sunset"]).strftime("%H:%M"),
                "visibility": current_data.get("visibility", 0) / 1000,  # Convert to km
                "clouds": current_data["clouds"]["all"],
            }
            
            # Process forecast data - group by day
            daily_forecast = {}
            for item in forecast_data["list"]:
                date = datetime.datetime.fromtimestamp(item["dt"]).date()
                if date not in daily_forecast:
                    daily_forecast[date] = {
                        "temps": [],
                        "humidity": [],
                        "descriptions": [],
                        "icons": [],
                        "rain": 0,
                        "wind": []
                    }
                
                daily_forecast[date]["temps"].append(item["main"]["temp"])
                daily_forecast[date]["humidity"].append(item["main"]["humidity"])
                daily_forecast[date]["descriptions"].append(item["weather"][0]["description"])
                daily_forecast[date]["icons"].append(item["weather"][0]["icon"])
                daily_forecast[date]["wind"].append(item["wind"]["speed"])
                
                if "rain" in item:
                    daily_forecast[date]["rain"] += item["rain"].get("3h", 0)
            
            # Summarize daily data
            forecast_summary = []
            for date, data in sorted(daily_forecast.items())[:5]:  # Next 5 days
                forecast_summary.append({
                    "date": date.strftime("%A, %d %B"),
                    "date_short": date.strftime("%d/%m"),
                    "temp_max": round(max(data["temps"])),
                    "temp_min": round(min(data["temps"])),
                    "humidity": round(sum(data["humidity"]) / len(data["humidity"])),
                    "description": max(set(data["descriptions"]), key=data["descriptions"].count),
                    "icon": max(set(data["icons"]), key=data["icons"].count),
                    "rain": round(data["rain"], 1),
                    "wind": round(sum(data["wind"]) / len(data["wind"]) * 3.6, 1)
                })
            
            # Agricultural recommendations based on weather
            recommendations = generate_farming_recommendations(current_weather, forecast_summary)
            
            return render_template(
                "weather.html",
                current=current_weather,
                forecast=forecast_summary,
                city=city,
                recommendations=recommendations,
                error=None
            )
        else:
            error_msg = current_data.get("message", "Unable to fetch weather data")
            flash(f"Weather API Error: {error_msg}", "danger")
            return render_template("weather.html", error=error_msg)
            
    except requests.exceptions.Timeout:
        flash("Weather service timeout. Please try again.", "warning")
        return render_template("weather.html", error="Service timeout")
    except requests.exceptions.RequestException as e:
        flash(f"Weather service error: {str(e)}", "danger")
        return render_template("weather.html", error=str(e))
    except Exception as e:
        flash(f"Unexpected error: {str(e)}", "danger")
        return render_template("weather.html", error=str(e))


@app.route("/weather/search", methods=["POST"])
@token_required()
def weather_search(current_user_id, is_admin):
    """
    Search weather by city name
    """
    city_name = request.form.get("city", "").strip()
    api_key = app.config["OPENWEATHER_API_KEY"]
    
    if not city_name:
        flash("Please enter a city name", "warning")
        return redirect(url_for("weather"))
    
    try:
        # Geocoding API to get coordinates from city name
        geo_url = f"http://api.openweathermap.org/geo/1.0/direct?q={city_name},BD&limit=1&appid={api_key}"
        geo_response = requests.get(geo_url, timeout=5)
        geo_data = geo_response.json()
        
        if geo_data and len(geo_data) > 0:
            lat = geo_data[0]["lat"]
            lon = geo_data[0]["lon"]
            city = geo_data[0]["name"]
            return redirect(url_for("weather", lat=lat, lon=lon, city=city))
        else:
            flash(f"City '{city_name}' not found!", "warning")
            return redirect(url_for("weather"))
            
    except Exception as e:
        flash(f"Error searching city: {str(e)}", "danger")
        return redirect(url_for("weather"))


def generate_farming_recommendations(current, forecast):
    """
    Generate farming recommendations based on weather data
    """
    recommendations = []
    
    # Temperature-based recommendations
    temp = current["temp"]
    if temp > 35:
        recommendations.append({
            "icon": "🌡️",
            "title": "উচ্চ তাপমাত্রা সতর্কতা",
            "description": "গবাদি পশুকে ছায়াযুক্ত স্থানে রাখুন এবং পর্যাপ্ত পানি সরবরাহ নিশ্চিত করুন। দুপুরে কাজ কমিয়ে দিন।"
        })
    elif temp < 15:
        recommendations.append({
            "icon": "❄️",
            "title": "শীতের যত্ন",
            "description": "পশুর ঘর উষ্ণ রাখুন এবং ঠান্ডা বাতাস থেকে রক্ষা করুন। অতিরিক্ত খড় ব্যবহার করুন।"
        })
    
    # Rain-based recommendations
    total_rain = sum([day["rain"] for day in forecast])
    if total_rain > 20:
        recommendations.append({
            "icon": "🌧️",
            "title": "বৃষ্টির প্রস্তুতি",
            "description": "আগামী দিনগুলিতে বৃষ্টির সম্ভাবনা। নিষ্কাশন ব্যবস্থা পরীক্ষা করুন এবং ছাদ/আচ্ছাদন মেরামত করুন।"
        })
    elif total_rain < 5 and current["humidity"] < 50:
        recommendations.append({
            "icon": "☀️",
            "title": "শুষ্ক আবহাওয়া",
            "description": "পানির সরবরাহ বৃদ্ধি করুন। ফসলের জন্য সেচের ব্যবস্থা করুন।"
        })
    
    # Humidity-based
    if current["humidity"] > 80:
        recommendations.append({
            "icon": "💧",
            "title": "উচ্চ আর্দ্রতা",
            "description": "ছত্রাক ও রোগ প্রতিরোধে বাড়তি সতর্কতা অবলম্বন করুন। বায়ু চলাচল নিশ্চিত করুন।"
        })
    
    # Wind-based
    if current["wind_speed"] > 40:
        recommendations.append({
            "icon": "💨",
            "title": "প্রবল বাতাস",
            "description": "ঘরের দরজা-জানালা ভালোভাবে বন্ধ করুন। হালকা কাঠামো নিরাপদ করুন।"
        })
    
    # Default recommendation if no specific conditions
    if not recommendations:
        recommendations.append({
            "icon": "✅",
            "title": "অনুকূল আবহাওয়া",
            "description": "আবহাওয়া কৃষিকাজের জন্য অনুকূল। নিয়মিত কাজ চালিয়ে যান।"
        })
    
    return recommendations

# ---------- shutdown ----------
def shutdown(signum, frame):
    logging.info("Shutting down …")
    sys.exit(0)

#mongodb+srv://<db_username>:<db_password>@cluster0.i2kzviw.mongodb.net/
 
#for check
if __name__ == "__main__":
     app.run(host="0.0.0.0", port=5000, debug=True)
