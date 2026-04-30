from flask import Flask, render_template, request, redirect, session, url_for
from db import get_db_connection
from config import SECRET_KEY
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask import send_file
from datetime import datetime, timedelta
import os
import io
from reportlab.pdfgen import canvas




app = Flask(__name__)
app.secret_key = SECRET_KEY

UPLOAD_FOLDER = "static/uploads"
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# =========================
# SAFE LOGIN CHECK DECORATOR (ADD THIS)
# =========================
def login_required(role=None):
    def wrapper(func):
        def inner(*args, **kwargs):
            if 'user_id' not in session:
                return redirect('/login')

            if role and session.get('role') != role:
                return redirect('/login')

            return func(*args, **kwargs)
        inner.__name__ = func.__name__
        return inner
    return wrapper
# =========================
# SACCO NAME
# =========================
def get_sacco():
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        cursor.execute("SELECT name, logo FROM sacco LIMIT 1")
        data = cursor.fetchone()

        cursor.close()
        db.close()

        if data:
            return {
                "name": data.get("name", "SACCO SYSTEM"),
                "logo": data.get("logo", None)
            }

        return {
            "name": "SACCO SYSTEM",
            "logo": None
        }

    except:
        return {
            "name": "SACCO SYSTEM",
            "logo": None
        }
    
# =========================
# AUDIT LOG (ENHANCED)
# =========================
def log_action(action, description, user):
    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        INSERT INTO audit_logs (action, description, done_by, created_at)
        VALUES (%s,%s,%s,NOW())
    """, (action, description, user))

    db.commit()
    cursor.close()
    db.close()

# =========================
# NOTIFICATIONS (NEW FUNCTION)
# =========================

def add_notification(user_id, message, type="info"):
    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        INSERT INTO notifications (user_id, message, type)
        VALUES (%s, %s, %s)
    """, (user_id, message, type))

    db.commit()
    cursor.close()
    db.close()


# =========================
# LOGIN
# =========================
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        cursor.execute("SELECT * FROM users WHERE username = %s", (request.form['username'],))
        user = cursor.fetchone()

        cursor.close()
        db.close()

        if user and check_password_hash(user['password'], request.form['password']):
            session['user_id'] = user['user_id']
            session['name'] = user['full_name']
            session['role'] = user['role']
            return redirect('/dashboard')

    return render_template('login.html', sacco=get_sacco())


# =========================
# ROUTER DASHBOARD (REDIRECTS BASED ON ROLE)
# =========================
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect('/login')

    role = session.get('role')

    if role == 'admin':
        return redirect('/admin_dashboard')
    elif role == 'staff':
        return redirect('/staff_dashboard')
    else:
        return redirect('/member_dashboard')
    


# =========================
# ADMIN DASHBOARD (FIXED + COMPLETE DATA)
# =========================
@app.route('/admin_dashboard')
def admin_dashboard():
    if session.get('role') != 'admin':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    # STATS
    cursor.execute("SELECT name, logo FROM sacco LIMIT 1")
    data = cursor.fetchone()

    sacco_name = data['name'] if data else "SACCO SYSTEM"
    sacco_logo = data['logo'] if data else None

    cursor.execute("SELECT COUNT(*) AS members FROM users WHERE role='member'")
    members = cursor.fetchone()['members']

    cursor.execute("SELECT COUNT(*) AS staff FROM users WHERE role='staff'")
    staff = cursor.fetchone()['staff']

    cursor.execute("SELECT COUNT(*) AS loans FROM loans")
    loans = cursor.fetchone()['loans']

    # MEMBERS DATA (FIXED SAVINGS + LOANS COUNT)
    cursor.execute("""
        SELECT 
            u.user_id,
            u.full_name,
            u.email,
            COALESCE((SELECT SUM(amount) FROM savings s WHERE s.user_id=u.user_id),0) AS savings,
            COALESCE((SELECT COUNT(*) FROM loans l WHERE l.user_id=u.user_id),0) AS loan_count
        FROM users u
        WHERE u.role='member'
    """)
    members_data = cursor.fetchall()

    # STAFF DATA (ADD BUTTON NOW WORKS BECAUSE ROUTE WILL BE ADDED BELOW)
    cursor.execute("""
        SELECT user_id, full_name, email 
        FROM users 
        WHERE role='staff'
    """)
    staff_data = cursor.fetchall()

    # LOANS DATA (FOR APPROVE/REJECT)
    cursor.execute("""
        SELECT 
            l.loan_id,
            l.amount,
            l.total_amount,
            l.balance,
            l.status,
            u.full_name
        FROM loans l
        JOIN users u ON l.user_id = u.user_id
        ORDER BY l.loan_id DESC
    """)
    loans_data = cursor.fetchall()
    sacco = get_sacco()

    cursor.close()
    db.close()

    return render_template(
        "admin_dashboard.html",
        name=session['name'],
        members=members,
        staff=staff,
        loans=loans,
        members_data=members_data,
        staff_data=staff_data,
        loans_data=loans_data,
        sacco=sacco
    )   # ✅ MUST EXIST

# =========================
# ADMIN UPDATE USERNAME (SAFE)
# =========================

@app.route('/admin_update_username', methods=['POST'])
def admin_update_username():
    if session.get('role') != 'admin':
        return redirect('/login')

    new_username = request.form['username']
    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE users 
        SET username=%s 
        WHERE user_id=%s
    """, (new_username, user_id))

    db.commit()
    cursor.close()
    db.close()

    session['msg'] = "Username updated successfully"
    return redirect('/admin_dashboard')

# =========================
# ADMIN CHANGE PASSWORD (SAFE)
# =========================

@app.route('/admin_change_password', methods=['POST'])
def admin_change_password():
    if session.get('role') != 'admin':
        return redirect('/login')

    old_password = request.form['old_password']
    new_password = request.form['new_password']

    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    # GET CURRENT PASSWORD
    cursor.execute("SELECT password FROM users WHERE user_id=%s", (user_id,))
    user = cursor.fetchone()

    if not user or not check_password_hash(user['password'], old_password):
        session['msg'] = "Old password is incorrect"
        return redirect('/admin_dashboard')

    # UPDATE PASSWORD
    hashed = generate_password_hash(new_password)

    cursor.execute("""
        UPDATE users 
        SET password=%s 
        WHERE user_id=%s
    """, (hashed, user_id))

    db.commit()
    cursor.close()
    db.close()

    session['msg'] = "Password updated successfully"
    return redirect('/admin_dashboard')

  # =========================
# SET SACCO NAME (SAFE)
# =========================
# THIS ROUTE ALLOWS ADMIN TO SET OR UPDATE THE SACCO NAME. IT CHECKS IF A RECORD EXISTS IN THE "sacco" TABLE AND EITHER UPDATES IT OR CREATES A NEW ONE. THIS WAY, YOU CAN EASILY MANAGE YOUR SACCO'S NAME FROM THE DASHBOARD WITHOUT HAVING TO TOUCH THE DATABASE DIRECTLY.
 
@app.route('/set_sacco_name', methods=['POST'])
def set_sacco_name():

    if session.get('role') != 'admin':
        return redirect('/login')

    name = request.form.get('name')

    db = get_db_connection()
    cursor = db.cursor()

    # CHECK IF RECORD EXISTS
    cursor.execute("SELECT * FROM sacco LIMIT 1")
    exists = cursor.fetchone()

    if exists:
        # ✅ UPDATE EXISTING
        cursor.execute("""
            UPDATE sacco 
            SET name=%s
        """, (name,))
    else:
        # ✅ INSERT NEW
        cursor.execute("""
            INSERT INTO sacco (name)
            VALUES (%s)
        """, (name,))

    db.commit()   # 🔥 THIS IS VERY IMPORTANT

    cursor.close()
    db.close()

    return redirect('/admin_dashboard') 


  

# =========================
# UPLOAD LOGO (SAFE)
# =========================



@app.route('/upload_logo', methods=['POST'])
def upload_logo():
    if session.get('role') != 'admin':
        return redirect('/login')

    if 'logo' not in request.files:
        return redirect('/admin_dashboard')

    file = request.files['logo']

    if file.filename == '':
        return redirect('/admin_dashboard')

    filename = secure_filename(file.filename)
    path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(path)

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("SELECT * FROM sacco LIMIT 1")
    existing = cursor.fetchone()

    if existing:
        cursor.execute("UPDATE sacco SET logo=%s", (filename,))
    else:
        cursor.execute("INSERT INTO sacco (name, logo) VALUES ('SACCO', %s)", (filename,))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/admin_dashboard')


# =========================
# PDF REPORT (NEW FEATURE)
# =========================
@app.route('/generate_report')
def generate_report():
    if session.get('role') not in ['admin', 'staff']:
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("SELECT COUNT(*) FROM users")
    users = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM loans")
    loans = cursor.fetchone()[0]

    buffer = io.BytesIO()
    p = canvas.Canvas(buffer)

    p.drawString(100, 800, "SACCO REPORT")
    p.drawString(100, 770, f"Total Users: {users}")
    p.drawString(100, 750, f"Total Loans: {loans}")

    p.save()

    buffer.seek(0)

    return send_file(buffer, as_attachment=True, download_name="report.pdf")




# =========================
# STAFF DASHBOARD (UNCHANGED BUT SAFE)
# =========================
@app.route('/staff_dashboard')
def staff_dashboard():
    if session.get('role') != 'staff':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    # =========================
    # MEMBERS (SAVINGS + LOANS)
    # =========================
    cursor.execute("""
        SELECT 
            u.user_id,
            u.full_name,
            u.email,

            COALESCE((SELECT SUM(amount) 
                      FROM savings s 
                      WHERE s.user_id = u.user_id), 0) AS savings,

            COALESCE((SELECT COUNT(*) 
                      FROM loans l 
                      WHERE l.user_id = u.user_id AND l.status='pending'), 0) AS pending_loans,

            COALESCE((SELECT COUNT(*) 
                      FROM loans l 
                      WHERE l.user_id = u.user_id AND l.status='approved'), 0) AS active_loans,

            COALESCE((SELECT COUNT(*) 
                      FROM loans l 
                      WHERE l.user_id = u.user_id AND l.status='paid'), 0) AS paid_loans

        FROM users u
        WHERE u.role='member'
    """)
    members_data = cursor.fetchall()

    # =========================
    # LOANS TABLE
    # =========================
    cursor.execute("""
        SELECT 
            l.loan_id,
            l.amount,
            l.total_amount,
            l.balance,
            l.status,
            l.due_date,
            u.full_name
        FROM loans l
        JOIN users u ON l.user_id = u.user_id
        ORDER BY l.loan_id DESC
    """)
    loans_data = cursor.fetchall()

    # =========================
    # WITHDRAWALS (IMPORTANT FIX)
    # =========================
    cursor.execute("""
        SELECT 
            w.request_id,
            w.amount,
            w.status,
            u.full_name
        FROM withdrawal_requests w
        JOIN users u ON w.user_id = u.user_id
        ORDER BY w.request_id DESC
    """)
    withdrawals = cursor.fetchall()

    # =========================
    # TOTAL SAVINGS
    # =========================
    cursor.execute("""
        SELECT COALESCE(SUM(amount),0) AS total_savings 
        FROM savings
    """)
    total_savings = cursor.fetchone()['total_savings']

    cursor.close()
    db.close()

    return render_template(
        "staff_dashboard.html",
        members_data=members_data,
        loans_data=loans_data,
        withdrawals=withdrawals,
        total_savings=total_savings,
        name=session['name'],
        sacco=get_sacco()
    )

# =========================
# STAFF DEPOSIT (SAFE)
# =========================

@app.route('/staff_deposit', methods=['POST'])
def staff_deposit():
    if session.get('role') != 'staff':
        return redirect('/login')

    user_id = request.form['user_id']
    amount = float(request.form['amount'])

    db = get_db_connection()
    cursor = db.cursor()

    # 1. ADD TO SAVINGS
    cursor.execute("""
        INSERT INTO savings (user_id, amount, type, date_deposited)
        VALUES (%s,%s,'deposit',NOW())
    """, (user_id, amount))

    # 2. LOG TRANSACTION (FIX)
    cursor.execute("""
        INSERT INTO transactions (member_id, type, amount, done_by)
        VALUES (%s,'deposit',%s,%s)
    """, (user_id, amount, session['name']))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/staff_dashboard')

# =========================
# STAFF WITHDRAW (SAFE) - CHECKS BALANCE FIRST
# ========================= 

@app.route('/staff_withdraw', methods=['POST'])
def staff_withdraw():
    if session.get('role') != 'staff':
        return redirect('/login')

    user_id = request.form['user_id']
    amount = float(request.form['amount'])

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    # CHECK BALANCE
    cursor.execute("""
        SELECT COALESCE(SUM(amount),0) AS total 
        FROM savings WHERE user_id=%s
    """, (user_id,))
    total = cursor.fetchone()['total']

    if amount > total:
        return redirect('/staff_dashboard')

    # 1. DEDUCT
    cursor.execute("""
        INSERT INTO savings (user_id, amount, type, date_deposited)
        VALUES (%s,%s,'withdraw',NOW())
    """, (user_id, -amount))

    # 2. LOG TRANSACTION (FIX)
    cursor.execute("""
        INSERT INTO transactions (member_id, type, amount, done_by)
        VALUES (%s,'withdraw',%s,%s)
    """, (user_id, amount, session['name']))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/staff_dashboard')

# =========================
# STAFF APPROVE WITHDRAWAL (FIXED + CHECKS BALANCE)         
# =========================
@app.route('/approve_withdrawal/<int:request_id>')
def approve_withdrawal(request_id):

    if session.get('role') != 'staff':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    # GET REQUEST
    cursor.execute("""
        SELECT * FROM withdrawal_requests WHERE request_id=%s
    """, (request_id,))
    req = cursor.fetchone()

    if req:

        # CHECK BALANCE
        cursor.execute("""
            SELECT COALESCE(SUM(amount),0) AS total
            FROM savings WHERE user_id=%s
        """, (req['user_id'],))

        balance = cursor.fetchone()['total']

        if balance >= req['amount']:

            # 1. DEDUCT FROM SAVINGS
            cursor.execute("""
                INSERT INTO savings (user_id, amount, type, date_deposited)
                VALUES (%s,%s,'withdraw',NOW())
            """, (req['user_id'], -req['amount']))

            # 2. UPDATE REQUEST STATUS
            cursor.execute("""
                UPDATE withdrawal_requests
                SET status='approved', approved_by=%s
                WHERE request_id=%s
            """, (session['name'], request_id))

            # 3. INSERT INTO TRANSACTIONS (IMPORTANT FIX)
            cursor.execute("""
                INSERT INTO transactions (member_id, type, amount, done_by)
                VALUES (%s,'withdraw',%s,%s)
            """, (req['user_id'], req['amount'], session['name']))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/staff_dashboard')
# =========================
# STAFF REJECT WITHDRAWAL (SAFE)    
# =========================

@app.route('/reject_withdrawal/<int:request_id>')
def reject_withdrawal(request_id):

    if session.get('role') != 'staff':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE withdrawal_requests
        SET status='rejected', approved_by=%s
        WHERE request_id=%s
    """, (session['name'], request_id))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/staff_dashboard')

# =========================
# STAFF RECOMMEND LOAN
# =========================
@app.route('/staff_recommend_loan', methods=['POST'])
def staff_recommend_loan():
    if session.get('role') != 'staff':
        return redirect('/login')

    loan_id = request.form['loan_id']

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE loans SET staff_action='recommended'
        WHERE loan_id=%s
    """, (loan_id,))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/staff_dashboard')


@app.route('/staff_report')
def staff_report():
    if session.get('role') != 'staff':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    cursor.execute("""
        SELECT action, SUM(amount) as total 
        FROM transactions 
        GROUP BY action
    """)
    report = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template("staff_report.html", report=report)

# =========================
# MEMBER DASHBOARD (SAFE)
# =========================
@app.route('/member_dashboard')
def member_dashboard():
    if session.get('role') != 'member':
        return redirect('/login')

    user_id = session['user_id']
    db = get_db_connection()
    cursor = db.cursor(dictionary=True)
    session.pop('msg', None)
    cursor.execute("""
        SELECT 
            (SELECT COALESCE(SUM(amount),0) FROM savings WHERE user_id=%s) AS savings,
            (SELECT COUNT(*) FROM loans WHERE user_id=%s) AS loans
    """, (user_id, user_id))

    summary = cursor.fetchone()

    cursor.execute("SELECT * FROM loans WHERE user_id=%s ORDER BY loan_id DESC", (user_id,))
    loans = cursor.fetchall()

    cursor.execute("SELECT * FROM savings WHERE user_id=%s ORDER BY savings_id DESC", (user_id,))
    savings = cursor.fetchall()

    
    cursor.execute("""
    SELECT COALESCE(SUM(balance),0) AS outstanding
    FROM loans
    WHERE user_id=%s AND status IN ('approved','overdue')
""", (user_id,))

    outstanding = cursor.fetchone()['outstanding']
    msg = session.pop('msg', None)
    sacco = get_sacco()

    cursor.close()
    db.close()

    return render_template(
        'member_dashboard.html',
        name=session['name'],
        savings=summary['savings'],
        loans=summary['loans'],
        loans_history=loans,
        savings_history=savings,
        sacco=sacco,
        outstanding=outstanding,
        msg=msg     
    )

# =========================
# MEMBER SETTINGS PAGE
# =========================
@app.route('/member_settings')
@login_required('member')
def member_settings():

    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    cursor.execute("""
        SELECT full_name, email, phone, location
        FROM users
        WHERE user_id=%s
    """, (user_id,))

    user = cursor.fetchone()

    cursor.close()
    db.close()

    return render_template(
        "member_settings.html",
        user=user,
        name=session['name']
    )

# =========================
# UPDATE MEMBER SETTINGS
# =========================
@app.route('/update_member_settings', methods=['POST'])
@login_required('member')
def update_member_settings():

    user_id = session['user_id']

    name = request.form['full_name']
    phone = request.form['phone']
    location = request.form['location']

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE users
        SET full_name=%s, phone=%s, location=%s
        WHERE user_id=%s
    """, (name, phone, location, user_id))

    db.commit()

    # ✅ notification
    add_notification(
        user_id,
        " Your profile was updated successfully",
        "success"
    )

    cursor.close()
    db.close()

    return redirect('/member_settings')

# =========================
# CHANGE PASSWORD
# =========================
@app.route('/change_password', methods=['POST'])
@login_required('member')
def change_password():

    user_id = session['user_id']
    old_password = request.form['old_password']
    new_password = request.form['new_password']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    cursor.execute("SELECT password FROM users WHERE user_id=%s", (user_id,))
    user = cursor.fetchone()

    if not check_password_hash(user['password'], old_password):
        return redirect('/member_settings')

    new_hash = generate_password_hash(new_password)

    cursor.execute("""
        UPDATE users SET password=%s WHERE user_id=%s
    """, (new_hash, user_id))

    db.commit()

    add_notification(
        user_id,
        " Your password was changed successfully",
        "success"
    )

    cursor.close()
    db.close()

    return redirect('/member_settings')

# =========================
# GET USER NOTIFICATIONS (NEW)
# =========================
@app.route('/notifications')
@login_required('member')
def notifications():

    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    cursor.execute("""
        SELECT *
        FROM notifications
        WHERE user_id=%s
        ORDER BY notification_id DESC
        LIMIT 20
    """, (user_id,))

    data = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        "notifications.html",
        notifications=data,
        name=session['name']
    )

# =========================
# FIXED: ADMIN APPROVE LOAN (MISSING BEFORE)
# =========================
@app.route('/admin_approve_loan/<int:loan_id>')
def approve_loan(loan_id):
    if session.get('role') != 'admin':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE loans SET status='approved' WHERE loan_id=%s
    """, (loan_id,))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/admin_dashboard')


# =========================
# FIXED: ADMIN REJECT LOAN
# =========================
@app.route('/admin_reject_loan/<int:loan_id>')
def reject_loan(loan_id):
    if session.get('role') != 'admin':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE loans SET status='rejected' WHERE loan_id=%s
    """, (loan_id,))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/admin_dashboard')


# =========================
# ADD STAFF (THIS WAS MISSING — NOW FIXED)
# =========================
@app.route('/add_staff', methods=['POST'])
def add_staff():
    if session.get('role') != 'admin':
        return redirect('/login')

    name = request.form['name']
    username = request.form['username']
    email = request.form['email']
    password = generate_password_hash(request.form['password'])

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        INSERT INTO users (full_name, username, email, password, role)
        VALUES (%s, %s, %s, %s, %s)
    """, (name, username, email, password, 'staff'))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/admin_dashboard')



# =========================
# DELETE MEMBER
# =========================
@app.route('/delete_member/<int:user_id>')
def delete_member(user_id):
    if session.get('role') != 'admin':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("DELETE FROM users WHERE user_id=%s", (user_id,))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/admin_dashboard')


# =========================
# DELETE STAFF
# =========================
@app.route('/delete_staff/<int:user_id>')
def delete_staff(user_id):
    if session.get('role') != 'admin':
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("DELETE FROM users WHERE user_id=%s", (user_id,))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/admin_dashboard')

# =========================
# MEMBER DASHBOARD - APPLY LOAN
# =========================
@app.route('/apply_loan', methods=['POST'])
@login_required('member')
def apply_loan():

    # 1. GET INPUTS FIRST (IMPORTANT FIX)
    amount = float(request.form['amount'])
    months = int(request.form.get('months', 2))
    user_id = session['user_id']

    # 2. INTEREST CALCULATION (YOUR SACCO RULE)
    rate = 10 / 100

    monthly_interest = amount * rate
    interest = monthly_interest * months
    total = amount + interest

    due_date = datetime.today() + timedelta(days=30 * months)

    # 3. DATABASE INSERT
    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
    INSERT INTO loans 
    (user_id, amount, interest_rate, total_amount, balance, due_date, status)
    VALUES (%s,%s,%s,%s,%s,%s,'pending')
""", (
    user_id,
    amount,
    rate,        # 👈 THIS FIXES YOUR ERROR
    total,
    total,
    due_date
))
    db.commit()
    cursor.close()
    db.close()

    return redirect('/member_dashboard')

# =========================
# DEPOSIT SAVINGS
# =========================
@app.route('/deposit', methods=['POST'])
@login_required('member')
def deposit():
    amount = float(request.form['amount'])
    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True, buffered=True)

    # SAVE SAVINGS
    cursor.execute("""
        INSERT INTO savings (user_id, amount, type, date_deposited)
        VALUES (%s,%s,'deposit',NOW())
    """, (user_id, amount))

    # TRANSACTION LOG (FIXED COLUMN: type not action)
    cursor.execute("""
        INSERT INTO transactions (member_id, type, amount)
        VALUES (%s,'deposit',%s)
    """, (user_id, amount))

    db.commit()

    add_notification(
    user_id,
    f" You deposited UGX {amount:,.0f} successfully",
    "success"
    )

    cursor.close()
    db.close()

    return redirect('/member_dashboard')

# =========================
# WITHDRAW SAVINGS (FIXED)
# =========================
@app.route('/withdraw', methods=['POST'])
@login_required('member')
def withdraw():
    amount = float(request.form['amount'])
    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True, buffered=True)

    # GET BALANCE
    cursor.execute("""
        SELECT COALESCE(SUM(amount),0) AS total 
        FROM savings 
        WHERE user_id=%s
    """, (user_id,))

    total_savings = float(cursor.fetchone()['total'])

    if amount > total_savings:
        session['msg'] = " Insufficient balance for withdrawal"

        cursor.close()
        db.close()

        return redirect('/member_dashboard')

    # CREATE WITHDRAWAL REQUEST (NOT IMMEDIATE PAYMENT)
    cursor.execute("""
        INSERT INTO withdrawal_requests (user_id, amount)
        VALUES (%s,%s)
    """, (user_id, amount))

    db.commit()
    add_notification(
        user_id,
        f" Your withdrawal request of UGX {amount:,.0f} was submitted for approval",
            "info"
    )

    cursor.close()
    db.close()

    session['msg'] = " Withdrawal request sent for approval"

    return redirect('/member_dashboard')

# =========================
# REPAY LOAN (FIXED BALANCE HANDLING + STATUS UPDATE)
# ========================= 
@app.route('/repay_loan', methods=['POST'])
@login_required('member')
def repay_loan():

    amount = float(request.form['amount'])
    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True, buffered=True)

    # GET LOAN
    cursor.execute("""
        SELECT * FROM loans 
        WHERE user_id=%s 
        AND status='approved'
        ORDER BY loan_id DESC 
        LIMIT 1
    """, (user_id,))

    loan = cursor.fetchone()
    
    
    if not loan:
        session['msg'] = " No active loan found"

        cursor.close()
        db.close()


        return redirect('/member_dashboard')

    # SAFE BALANCE
    balance = loan['balance']
    if balance is None:
        balance = loan['total_amount']

    new_balance = float(balance) - amount

    # UPDATE LOAN
    if new_balance <= 0:
        cursor.execute("""
            UPDATE loans 
            SET balance=0, status='paid'
            WHERE loan_id=%s
        """, (loan['loan_id'],))
    else:
        cursor.execute("""
            UPDATE loans 
            SET balance=%s
            WHERE loan_id=%s
        """, (new_balance, loan['loan_id']))

       

    # SAVE TO SAVINGS LOG (NEGATIVE ENTRY)
    cursor.execute("""
       # INSERT INTO savings (user_id, amount, type, date_deposited)
        #VALUES (%s,%s,'repay',NOW())
    """, (user_id, -amount))

    cursor.execute("""
        INSERT INTO transactions (member_id, type, amount)
        VALUES (%s,'repayment',%s)
    """, (user_id, -amount))

    db.commit()
    add_notification(
        user_id,
        f" Loan request of UGX {amount:,.0f} submitted. Awaiting approval.",
            "info"
    )
    session['msg'] = " Repayment successful"

    cursor.close()
    db.close()

    return redirect('/member_dashboard')

@app.route('/repay_loan_page')
@login_required('member')
def repay_page():
    return render_template("repay.html")

# =========================
# VIEW ALL LOANS (STAFF)
# =========================
@app.route('/loans')
def view_loans():
    if session.get('role') not in ['staff', 'admin']:
        return redirect('/login')

    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    cursor.execute("""
        SELECT 
            l.loan_id,
            l.amount,
            l.total_amount,
            l.balance,
            l.status,
            l.due_date,
            u.full_name
        FROM loans l
        JOIN users u ON l.user_id = u.user_id
        ORDER BY l.loan_id DESC
    """)

    loans = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        'loans.html',
        loans=loans,
        name=session['name']
    )
    

    # =========================
    # YOUR REQUIRED FIX (IMPORTANT)
    # =========================
    if loan['balance'] is None:
        loan['balance'] = loan['total_amount']

    # CURRENT BALANCE AFTER PAYMENT
    new_balance = loan['balance'] - amount

    cursor2 = db.cursor()

    # IF LOAN FULLY PAID
    if new_balance <= 0:
        cursor2.execute("""
            UPDATE loans 
            SET balance=0, status='paid'
            WHERE loan_id=%s
        """, (loan['loan_id'],))
    else:
        cursor2.execute("""
            UPDATE loans 
            SET balance=%s
            WHERE loan_id=%s
        """, (new_balance, loan['loan_id']))

    db.commit()
    cursor2.close()
    cursor.close()
    db.close()

    return redirect('/member_dashboard')

# =========================
# STAFF APPROVE LOAN
# =========================
@app.route('/staff_approve_loan', methods=['POST'])
def staff_approve_loan():
    if session.get('role') != 'staff':
        return redirect('/login')

    loan_id = request.form['loan_id']

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE loans 
        SET status='approved', staff_action=%s
        WHERE loan_id=%s
    """, (session['name'], loan_id))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/staff_dashboard')


# =========================
# STAFF REJECT LOAN
# =========================
@app.route('/staff_reject_loan', methods=['POST'])
def staff_reject_loan():
    if session.get('role') != 'staff':
        return redirect('/login')

    loan_id = request.form['loan_id']

    db = get_db_connection()
    cursor = db.cursor()

    cursor.execute("""
        UPDATE loans 
        SET status='rejected', staff_action=%s
        WHERE loan_id=%s
    """, (session['name'], loan_id))

    db.commit()
    cursor.close()
    db.close()

    return redirect('/staff_dashboard')

# =========================
# MEMBER TRANSACTION HISTORY
# =========================
@app.route('/transaction_history')
@login_required('member')
def transaction_history():

    user_id = session['user_id']

    db = get_db_connection()
    cursor = db.cursor(dictionary=True, buffered=True)

    cursor.execute("""
        SELECT 
            t.transaction_id,
            t.type,
            t.amount,
            t.date,
            t.done_by
        FROM transactions t
        WHERE t.member_id=%s
        ORDER BY t.transaction_id DESC
    """, (user_id,))
       
    transactions = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        "transaction_history.html",
        transactions=transactions,
        name=session['name']
    )

# =========================
# SIGNUP (CREATE ACCOUNT)
# =========================
@app.route('/signup', methods=['GET', 'POST'])
def signup():

    if request.method == 'POST':

        # 🔥 CLEAN INPUTS FIRST
        full_name = request.form.get('full_name')
        username = request.form.get('username')
        email = request.form.get('email').strip().lower()
        password = generate_password_hash(request.form.get('password'))
        phone = request.form.get('phone')
        location = request.form.get('location')
        nin = request.form.get('nin')

        db = get_db_connection()
        cursor = db.cursor()

        # 🔍 CHECK EMAIL ONLY ONCE (PROPER PLACE)
        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        if cursor.fetchone():
            cursor.close()
            db.close()
            return render_template(
                "signup.html",
                error="Email already exists. Please use another email.",
                sacco=get_sacco()
            )

        # 🔐 INSERT USER (ONLY ONCE)
        cursor.execute("""
            INSERT INTO users 
            (full_name, username, email, password, phone, location, nin, role)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'member')
        """, (
            full_name,
            username,
            email,
            password,
            phone,
            location,
            nin
        ))

        db.commit()
        cursor.close()
        db.close()

        return redirect('/login')

    return render_template("signup.html", sacco=get_sacco())
    






# =========================
# LOGOUT
# =========================
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')


if __name__ == '__main__':
    app.run(debug=True)