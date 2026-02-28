from flask import Flask, render_template, request, redirect, url_for, jsonify
from datetime import datetime
import os
import json
import base64
import requests
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

from connections import SessionLocal
from models import Plan, ClientSession, Purchase

# =========================================================
# 1) LOAD ENV (must be BEFORE reading env vars)
# =========================================================
load_dotenv()

MPESA_ENV = os.getenv("MPESA_ENV", "sandbox").strip().lower()

MPESA_CONSUMER_KEY = os.getenv("MPESA_CONSUMER_KEY", "").strip()
MPESA_CONSUMER_SECRET = os.getenv("MPESA_CONSUMER_SECRET", "").strip()

MPESA_SHORTCODE = os.getenv("MPESA_SHORTCODE", "174379").strip()
MPESA_PASSKEY = os.getenv("MPESA_PASSKEY", "").strip()
MPESA_CALLBACK_URL = os.getenv("MPESA_CALLBACK_URL", "").strip()

BASE_URL = "https://sandbox.safaricom.co.ke" if MPESA_ENV == "sandbox" else "https://api.safaricom.co.ke"

# =========================================================
# 2) FLASK APP
# =========================================================
app = Flask(__name__)
app.secret_key = "wifi_secret_key"


# =========================================================
# 3) DB CLEANUP
# =========================================================
@app.teardown_appcontext
def remove_session(exception=None):
    SessionLocal.remove()


# =========================================================
# 4) HELPERS
# =========================================================
def normalize_phone(phone: str) -> str:
    phone = (phone or "").strip().replace(" ", "")
    if phone.startswith("0"):
        phone = "254" + phone[1:]
    if phone.startswith("+"):
        phone = phone[1:]
    return phone


def missing_mpesa_config():
    missing = []
    if not MPESA_CONSUMER_KEY:
        missing.append("MPESA_CONSUMER_KEY")
    if not MPESA_CONSUMER_SECRET:
        missing.append("MPESA_CONSUMER_SECRET")
    if not MPESA_PASSKEY:
        missing.append("MPESA_PASSKEY")
    if not MPESA_CALLBACK_URL:
        missing.append("MPESA_CALLBACK_URL")
    if not MPESA_SHORTCODE:
        missing.append("MPESA_SHORTCODE")
    return missing


def get_access_token():
    url = f"{BASE_URL}/oauth/v1/generate"
    params = {"grant_type": "client_credentials"}

    r = requests.get(
        url,
        params=params,
        auth=HTTPBasicAuth(MPESA_CONSUMER_KEY, MPESA_CONSUMER_SECRET),
        headers={"Accept": "application/json"},
        timeout=30,
    )

    # Debug prints
    print("REQUESTING TOKEN FROM:", r.url)
    print("TOKEN STATUS:", r.status_code)
    print("TOKEN BODY:", r.text)

    if r.status_code != 200:
        return None, r.text

    return r.json().get("access_token"), None


def stk_password(timestamp: str) -> str:
    raw = f"{MPESA_SHORTCODE}{MPESA_PASSKEY}{timestamp}"
    return base64.b64encode(raw.encode()).decode("utf-8")


# =========================================================
# 5) ROUTES (ORDERED)
# =========================================================
@app.route("/")
def home():
    return "WiFi Billing Server Running"


@app.route("/portal")
def portal():
    db = SessionLocal()
    try:
        user_ip = request.args.get("ip")
        user_mac = request.args.get("mac")

        if not user_ip:
            return "Missing IP address", 400

        plans = db.query(Plan).all()
        return render_template("portal.html", plans=plans, ip=user_ip, mac=user_mac)
    finally:
        db.close()


@app.route("/select_plan", methods=["POST"])
def select_plan():
    db = SessionLocal()
    try:
        ip = request.form.get("ip")
        mac = request.form.get("mac")
        plan_id = request.form.get("plan_id")

        if not ip or not plan_id:
            return "Invalid request", 400

        # Create client session
        client = ClientSession(ip=ip, mac=mac, created_at=datetime.utcnow())
        db.add(client)
        db.commit()

        # Create purchase
        purchase = Purchase(client_session_id=client.id, plan_id=int(plan_id), status="pending")
        db.add(purchase)
        db.commit()

        return redirect(url_for("enter_phone", purchase_id=purchase.id))
    finally:
        db.close()


@app.route("/enter_phone/<int:purchase_id>")
def enter_phone(purchase_id):
    return render_template("enter_phone.html", purchase_id=purchase_id)


@app.route("/pay", methods=["POST"])
def pay():
    missing = missing_mpesa_config()
    if missing:
        return jsonify({"error": "Missing .env config", "missing": missing}), 400

    # show env status (safe)
    print("ENV:", MPESA_ENV, "BASE_URL:", BASE_URL, "KEY?", bool(MPESA_CONSUMER_KEY), "SECRET?", bool(MPESA_CONSUMER_SECRET))

    db = SessionLocal()
    try:
        purchase_id = request.form.get("purchase_id")
        phone = normalize_phone(request.form.get("phone"))

        if not phone.startswith("254") or len(phone) != 12:
            return jsonify({"error": "Invalid phone. Use 07XXXXXXXX or 2547XXXXXXXX"}), 400

        purchase = db.query(Purchase).filter_by(id=purchase_id).first()
        if not purchase:
            return jsonify({"error": "Purchase not found"}), 404

        plan = purchase.plan
        amount = int(plan.amount_ksh)

        access_token, err = get_access_token()
        if err or not access_token:
            return jsonify({"error": "TOKEN ERROR", "details": err, "base_url": BASE_URL}), 400

        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        password = stk_password(timestamp)

        stk_url = f"{BASE_URL}/mpesa/stkpush/v1/processrequest"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }

        payload = {
            "BusinessShortCode": MPESA_SHORTCODE,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": amount,
            "PartyA": phone,
            "PartyB": MPESA_SHORTCODE,
            "PhoneNumber": phone,
            "CallBackURL": MPESA_CALLBACK_URL,
            "AccountReference": f"Purchase{purchase_id}",
            "TransactionDesc": "WiFi Payment"
        }

        r = requests.post(stk_url, json=payload, headers=headers, timeout=30)

        print("STK STATUS:", r.status_code)
        print("STK BODY:", r.text)

        try:
            return jsonify(r.json()), r.status_code
        except Exception:
            return r.text, r.status_code
    finally:
        db.close()


@app.route("/mpesa/callback", methods=["POST"])
def mpesa_callback():
    data = request.get_json(force=True)
    print("MPESA CALLBACK:\n", json.dumps(data, indent=2))
    return "OK", 200


@app.route("/success/<int:purchase_id>")
def success(purchase_id):
    db = SessionLocal()
    try:
        purchase = db.query(Purchase).filter_by(id=purchase_id).first()
        if not purchase:
            return "Purchase not found", 404
        return render_template("success.html", purchase=purchase)
    finally:
        db.close()
@app.route("/test_token")
def test_token():
    token, err = get_access_token()
    return jsonify({"token_ok": bool(token), "token_start": (token[:10] if token else None), "err": err})


# =========================================================
# 6) RUN
# =========================================================
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)