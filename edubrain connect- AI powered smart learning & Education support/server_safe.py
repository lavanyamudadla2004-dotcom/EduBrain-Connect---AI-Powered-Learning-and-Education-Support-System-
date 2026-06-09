from flask import Flask, request, redirect, url_for, session, render_template, jsonify
import sqlite3
import PyPDF2
import os
from werkzeug.utils import secure_filename
from groq import Groq
import uuid

# ---------------- CONFIG ----------------

app = Flask(__name__)
app.secret_key = 'a_very_secret_key_for_sessions'
DATABASE = 'user_auth.db'
PORT = 8000

# Folder for donation images
UPLOAD_FOLDER = 'static/uploads/donations'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# 🔑 GROQ API KEY
GROQ_API_KEY = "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"
client = Groq(api_key=GROQ_API_KEY)

def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

# ---------------- DATABASE INIT ----------------

def init_db():
    conn = get_db_connection()
    # Users Table
    conn.execute('''CREATE TABLE IF NOT EXISTS users (
                        email TEXT PRIMARY KEY, 
                        password TEXT, 
                        full_name TEXT, 
                        user_type TEXT, 
                        phone_number TEXT)''')
    
    # Donations Table - CHANGED id to TEXT
    conn.execute('''CREATE TABLE IF NOT EXISTS donations (
                        id TEXT PRIMARY KEY,
                        donor_name TEXT,
                        resource_title TEXT,
                        category TEXT,
                        condition TEXT,
                        pickup_address TEXT,
                        image_path TEXT,
                        status TEXT DEFAULT 'Pending',
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS student_requests (
                        id TEXT PRIMARY KEY,
                        full_name TEXT,
                        email TEXT,
                        phone TEXT,
                        student_id TEXT,
                        major TEXT,
                        category TEXT,
                        resource_title TEXT,
                        reason TEXT,
                        status TEXT DEFAULT 'Open',
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    conn.commit()
    conn.close()
init_db()

# ---------------- NAVIGATION ROUTES ----------------

@app.route('/')
def index():
    return render_template('index.html')
@app.route('/auth_page')
def auth_page():
    return render_template('auth_page.html')

@app.route('/dashboard')
def dashboard():
    if 'email' in session:
        name = session.get('full_name', 'Explorer')
        return render_template('dashboard.html', username=name)
    return redirect(url_for('index'))

@app.route('/ai_platform')
def ai_platform():
    if 'email' in session:
        return render_template('ai_platform.html')
    return redirect(url_for('index'))

@app.route('/support_relay')
def support_relay():
    if 'email' in session:
        return render_template('support_relay.html')
    return redirect(url_for('index'))

@app.route('/donor')
def donor():
    if 'email' in session:
        return render_template('donor.html')
    return redirect(url_for('index'))
@app.route('/student')
def student():
    if 'email' in session:
        return render_template('student.html')
    return redirect(url_for('index'))


@app.route('/subjects')
def subjects():
    if 'email' in session:
        return render_template('subjects.html')
    return redirect(url_for('index'))

@app.route('/subject/<name>')
def open_subject(name):
    if 'email' in session:
        return render_template(f'{name}.html')
    return redirect(url_for('index'))

@app.route('/assessment')
def assessment_page():
    if 'email' in session:
        return render_template('assessment.html')
    return redirect(url_for('index'))

@app.route('/analytics')
def analytics():
    if 'email' not in session:
        return redirect(url_for('index'))
        
    conn = get_db_connection()
    
    # Get demand data (Student Requests)
    req_data = conn.execute("SELECT category, COUNT(*) as count FROM student_requests GROUP BY category").fetchall()
    
    # Get supply data (Donations)
    don_data = conn.execute("SELECT category, COUNT(*) as count FROM donations GROUP BY category").fetchall()
    
    conn.close()
    
    return render_template('analytics.html', req_data=req_data, don_data=don_data)
@app.route('/verification_ledger')
def verification_ledger():
    if 'email' not in session:
        return redirect(url_for('index'))
    
    conn = get_db_connection()
    # Logic: Group all matching donors for a specific student request ID
    query = """
    SELECT 
        s.full_name AS student_name, 
        s.resource_title AS requested_item, 
        s.major,
        s.category,
        GROUP_CONCAT(d.donor_name, '||') AS donor_names,
        GROUP_CONCAT(d.resource_title, '||') AS donated_items,
        GROUP_CONCAT(d.pickup_address, '||') AS pickup_locations,
        COUNT(d.id) AS match_count
    FROM student_requests s
    JOIN donations d ON LOWER(s.category) = LOWER(d.category)
    WHERE d.status = 'Pending' AND s.status = 'Open'
    GROUP BY s.id
    """
    try:
        matches = conn.execute(query).fetchall()
    except Exception as e:
        print(f"Database Error: {e}")
        matches = []
    finally:
        conn.close()
        
    return render_template('verification_ledger.html', matches=matches)


# ---------------- RESOURCE / DONATION API ----------------

@app.route('/api/submit_donation', methods=['POST'])
def submit_donation():
    if 'email' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    try:
        # Generate a short unique ID (This is a string)
        unique_id = f"EDU-{uuid.uuid4().hex[:5].upper()}"
        
        donor_name = request.form.get('donor_name')
        title = request.form.get('resource_title')
        category = request.form.get('category')
        condition = request.form.get('condition')
        address = request.form.get('pickup_address')
        
        file = request.files.get('item_photo')
        image_filename = "default.png"
        if file and file.filename != '':
            image_filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))

        conn = get_db_connection()
        # Inserting the string unique_id into the TEXT id column
        conn.execute('''INSERT INTO donations 
                        (id, donor_name, resource_title, category, condition, pickup_address, image_path) 
                        VALUES (?, ?, ?, ?, ?, ?, ?)''', 
                     (unique_id, donor_name, title, category, condition, address, image_filename))
        conn.commit()
        conn.close()

        # Update frontend with correct key names
        return jsonify({
            'success': True, 
            'contribution_id': unique_id, # Make sure this matches donor.html JS
            'data': {
                'title': title,
                'donor': donor_name,
                'address': address
            }
        })
    except Exception as e:
        print(f"Error: {e}") # Log the error to your terminal
        return jsonify({'success': False, 'message': str(e)}), 500
# ---------------- AUTH APIs ----------------
@app.route('/api/submit_request', methods=['POST'])
def submit_request():
    if 'email' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    try:
        # Create a unique ID for the request
        request_id = f"REQ-{uuid.uuid4().hex[:5].upper()}"
        
        # Get data from the form (using request.json for AJAX)
        data = request.get_json()
        
        conn = get_db_connection()
        conn.execute('''INSERT INTO student_requests 
                        (id, full_name, email, phone, student_id, major, category, resource_title, reason) 
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''', 
                     (request_id, data['name'], data['email'], data['phone'], 
                      data['student_id'], data['major'], data['category'], 
                      data['title'], data['reason']))
        conn.commit()
        conn.close()

        return jsonify({'success': True, 'request_id': request_id})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')
    full_name = data.get('full_name')
    user_type = data.get('user_type')
    phone_number = data.get('phone_number')

    conn = get_db_connection()
    try:
        conn.execute(
            "INSERT INTO users (email, password, full_name, user_type, phone_number) VALUES (?, ?, ?, ?, ?)",
            (email, password, full_name, user_type, phone_number)
        )
        conn.commit()
        return jsonify({'success': True, 'message': 'Registration successful!'}), 201
    except sqlite3.IntegrityError:
        return jsonify({'success': False, 'message': 'Email already exists.'}), 409
    finally:
        conn.close()

@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')
    user_type = data.get('user_type')

    conn = get_db_connection()
    user = conn.execute(
        "SELECT email, password, full_name FROM users WHERE email=? AND password=? AND user_type=?",
        (email, password, user_type)
    ).fetchone()
    conn.close()

    if user:
        session['email'] = user['email']
        session['full_name'] = user['full_name']
        return jsonify({'success': True, 'redirect': '/dashboard'}), 200
    else:
        return jsonify({'success': False, 'message': 'Invalid Email or Password'}), 401

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

# ---------------- AI & PDF APIs (Groq) ----------------

@app.route('/api/generate-exam', methods=['POST'])
def generate_exam():
    try:
        data = request.get_json()
        text_context = data.get('text')
        q_type = data.get('type') 

        prompt = f"Act as a Master Academic Examiner. Identify EVERY chapter. Generate ALL {q_type.upper()} questions. TEXT: {text_context[:15000]}"

        completion = client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3
        )
        return jsonify({"result": completion.choices[0].message.content})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/analyze-pdf', methods=['POST'])
def analyze_pdf():
    text = ""
    try:
        file = request.files.get('file')
        task = request.form.get('task')
        if not file: return jsonify({"result": "❌ No file received."})

        reader = PyPDF2.PdfReader(file)
        for page in reader.pages:
            content = page.extract_text()
            if content: text += content + "\n"

        text_context = text[:12000]
        prompt = f"Task: {task}. Content: {text_context}"

        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3
        )
        return jsonify({"result": completion.choices[0].message.content, "raw_text": text[:15000]})
    except Exception as e:
        return jsonify({"result": f"❌ Error: {str(e)}", "raw_text": text[:15000]})
@app.route('/donors_hall')
def donors_hall():
    if 'email' not in session:
        return redirect(url_for('index'))
    
    conn = get_db_connection()
    
    # 1. Fetch all contributions for the "Live Uplinks" table
    # We fetch ID, Donor, Title, and Date
    recent_donations = conn.execute('''
        SELECT id, donor_name, resource_title, timestamp 
        FROM donations 
        ORDER BY timestamp DESC
    ''').fetchall()

    # 2. Leaderboard Logic: Group by donor_name to calculate points
    # Points = Number of entries for that name * 10
    leaderboard = conn.execute('''
        SELECT donor_name, COUNT(*) as count, (COUNT(*) * 10) as points
        FROM donations
        GROUP BY donor_name
        ORDER BY points DESC
    ''').fetchall()
    
    conn.close()
    
    # Passing the data to the HTML template
    return render_template('donors_hall.html', 
                           donations=recent_donations, 
                           leaderboard=leaderboard)

if __name__ == '__main__':
    app.run(debug=True, port=PORT)