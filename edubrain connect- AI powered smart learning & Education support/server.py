import google.generativeai as genai
import re
import base64
from PIL import Image
import json

from flask import Flask, request, redirect, url_for, session, render_template, jsonify, Response, stream_with_context
import sqlite3
import PyPDF2
import os
from werkzeug.utils import secure_filename
from groq import Groq
import uuid
current_questions_data = []


# ---------------- CONFIG ----------------

app = Flask(__name__)
app.secret_key = 'a_very_secret_key_for_sessions'
DATABASE = 'user_auth.db'
PORT = 8000

# 🔑 GROQ API KEY
GROQ_API_KEY = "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"
client = Groq(api_key=GROQ_API_KEY)

# 🔑 GEMINI API KEY (New Integration)
genai.configure(api_key="AIzaSyDEEBfYmXUrGCqIpQA0YdY-fLyWSzBmiOY")
gemini_model = genai.GenerativeModel('gemini-3-flash-preview')
quiz_specialist_model = genai.GenerativeModel('gemini-2.5-flash-lite')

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
                        
                        phone_number TEXT)''')
    
    # Donations Table - CHANGED id to TEXT
    conn.execute('''CREATE TABLE IF NOT EXISTS donations (
                        id TEXT PRIMARY KEY,
                        donor_name TEXT,
                        resource_title TEXT,
                        category TEXT,
                        condition TEXT,
                        pickup_address TEXT,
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
@app.route('/ai_dashboard')
def ai_dashboard():
    if 'email' in session:
        # Pass the username so the dashboard can welcome the user
        name = session.get('full_name', 'Scholar')
        return render_template('ai_dashboard.html', username=name)
    return redirect(url_for('index'))

@app.route('/ai_platform')
def ai_platform():
    if 'email' in session:
        return render_template('ai_platform.html')
    return redirect(url_for('index'))
@app.route('/donation')
def donation():
    if 'email' in session:
        return render_template('donation.html')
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
@app.route('/lumina_notes')
def lumina_notes():
    if 'email' in session:
        return render_template('lumina_notes.html')
    return redirect(url_for('index'))
@app.route('/diagram')
def diagram():
    if 'email' in session:
        return render_template('diagram.html')
    return redirect(url_for('index'))
@app.route('/syllabus_notes')
def syllabus_notes():
    if 'email' in session:
        return render_template('syllabus_notes.html')
    return redirect(url_for('index'))
@app.route('/final_feature')
def final_feature():
    if 'email' in session:
        return render_template('final_feature.html')
    return redirect(url_for('index'))
@app.route('/timed_quiz')
def timed_quiz():
    if 'email' in session:
        return render_template('timed_quiz.html')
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

        conn = get_db_connection()
        # Inserting the string unique_id into the TEXT id column
        conn.execute('''INSERT INTO donations 
                        (id, donor_name, resource_title, category, condition, pickup_address) 
                        VALUES (?, ?, ?, ?, ?, ?)''', 
                     (unique_id, donor_name, title, category, condition, address))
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

    phone_number = data.get('phone_number')

    conn = get_db_connection()
    try:
        conn.execute(
            "INSERT INTO users (email, password, full_name, phone_number) VALUES (?, ?, ?, ?)",
            (email, password, full_name,phone_number)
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
    

    conn = get_db_connection()
    user = conn.execute(
        "SELECT email, password, full_name FROM users WHERE email=? AND password=?",
        (email, password)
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
# ---------------- SYLLABUS ARCHITECT ROUTES (GEMINI) ----------------

@app.route('/visual_studio')
def visual_studio():
    if 'email' in session:
        return render_template('visual_studio.html')
    return redirect(url_for('index'))

@app.route('/process_visual', methods=['POST'])
def process_visual():
    if 'email' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    try:
        file = request.files.get('file')
        viz_type = request.form.get('type')
        if not file:
            return jsonify({"error": "No file uploaded"}), 400

        file_data = file.read()
        mime_type = file.content_type

        # The prompt from your visual_studio.py
        prompt = f"""
ACT AS: A Senior Curriculum Architect.
GOAL: Create an EXHAUSTIVE, COLORFUL {viz_type} of the attached syllabus.

STRICT REQUIREMENTS:
1. NO SUMMARIZATION: If there are 50 sub-topics, I want 50 nodes. Map every single week, module, and learning objective.
2. COLOR CODING: 
   - Use 'classDef' to define colors: 'green' for Fundamentals, 'blue' for Core Modules, 'orange' for Advanced, and 'red' for Assessments.
   - Apply these classes to every node.
3. SYNTAX:
   - For 'Mind Map': Use 'mindmap' syntax with bracket shapes like 'node((Text))' or 'node{{Text}}'.
   - For 'Flowchart': Use 'graph TD'.
   - For 'Concept Tree': Use 'graph LR'.
4. DEPTH: Go at least 4 levels deep (Course -> Module -> Topic -> Sub-topic).

Return ONLY the raw Mermaid code. Use vibrant colors.
"""
        
        response = gemini_model.generate_content([
            prompt,
            {"mime_type": mime_type, "data": file_data}
        ])

        # Your robust cleaning logic
        raw_output = response.text
        match = re.search(r"```(?:mermaid)?\n?(.*?)```", raw_output, re.DOTALL)
        clean_code = match.group(1).strip() if match else raw_output.strip()
        
        return jsonify({"code": clean_code})

    except Exception as e:
        print(f"Visual Studio Backend Error: {str(e)}")
        return jsonify({"error": str(e)}), 500
    
@app.route('/process_syllabus', methods=['POST'])
def process_syllabus():
    try:
        data = request.get_json()
        base64_data = data.get('image', "")
        if "," in base64_data:
            base64_data = base64_data.split(",")[1]
        image_bytes = base64.b64decode(base64_data)

        # FIX: Safety settings to prevent the "Finish Reason 2" / API Error
        safety_settings = [
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
        ]

        def generate():
            try:
                model = genai.GenerativeModel(
                    model_name='gemini-2.5-flash-lite', 
                    system_instruction=(
                        "You are an Elite Senior Professor. Your goal is to generate a 'Master Course Guide'. "
                        "You must strictly follow this structure for the entire response:\n"
                        "1. **CHAPTER OVERVIEW**: A high-level summary of the uploaded syllabus chapter.\n"
                        "2. **DETAILED TOPIC BREAKDOWN**: For every topic provide:\n"
                        "   - **Heading** (H2)\n"
                        "   - **Definition**: Formal academic definition.\n"
                        "   - **Deep Description**: Explain concepts deeply. Include an 'ELI5' (Explain Like I'm Five) analogy box for the hardest concept.\n"
                        "   - **Features/Characteristics**: 5-7 key features.\n"
                        "   - **Advantages & Disadvantages**: Markdown Table.\n"
                        "   - **Real-Time Life Example**: Concrete modern scenario (e.g. Tesla, Google).\n"
                        "   - **Mermaid Diagram**: graph TD flowchart. Use ALPHANUMERIC labels only. DO NOT use brackets () or [] inside nodes.\n"
                        "3. **CHAPTER CONCLUSION**: Final summary.\n"
                        "4. **FLASHCARDS**: End with [FLASHCARDS_START], 10 cards in 'Q: [Question] | A: [Answer]' format, then [FLASHCARDS_END]."
                    )
                )
                
                prompt = "Analyze this syllabus image. Follow the structure strictly. Provide deep descriptions."

                response = model.generate_content(
                    [{'mime_type': 'image/jpeg', 'data': image_bytes}, prompt],
                    stream=True,
                    safety_settings=safety_settings,
                    generation_config={"temperature": 0.3, "max_output_tokens": 8192}
                )
                
                for chunk in response:
                    if chunk.text:
                        yield chunk.text
            except Exception as e:
                yield f"\n\n[API Error]: {str(e)}"

        return Response(
            stream_with_context(generate()), 
            mimetype='text/plain',
            headers={
                'X-Accel-Buffering': 'no',
                'Cache-Control': 'no-cache',
                'Transfer-Encoding': 'chunked',
                'Connection': 'keep-alive'
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# NEW FEATURE: Lumina Mentor Socratic Chat
# NEW FEATURE: Lumina Mentor Socratic Chat (Optimized for simplicity)
@app.route('/tutor', methods=['POST'])
def tutor_chat():
    try:
        data = request.get_json()
        user_query = data.get('query', "")
        
        tutor_model = genai.GenerativeModel(
            model_name='gemini-2.5-flash-lite',
            system_instruction=(
                "You are the Lumina Mentor, a brilliant and concise Socratic tutor. "
                "Your goal is to answer the user's question clearly and accurately. "
                "STRICT RULE: Keep your response very short, ideally 2 sentences. "
                "Do not use headings, tables, or complex formatting. Just provide a direct, "
                "friendly, and academic answer."
            )
        )

        # Safety settings (keep these as they were)
        safety_settings = [
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
        ]

        response = tutor_model.generate_content(
            user_query, 
            safety_settings=safety_settings
        )
        
        return jsonify({"response": response.text})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    
@app.route('/auditor', methods=['POST'])
def academic_auditor():
    try:
        data = request.get_json()
        topic = data.get('topic', "the material")
        # We limit the context to 1500 characters to keep the API call fast
        context = data.get('context', "")[:1500] 
        
        auditor_model = genai.GenerativeModel(
            model_name='gemini-2.5-flash-lite',
            system_instruction=(
                "You are the 'Academic Saboteur'. Create a short challenge paragraph based ONLY on the provided notes. "
                "Include exactly 2 subtle factual errors. "
                "You MUST use this format: [CHALLENGE_START] paragraph [CHALLENGE_END] [REVEAL_START] truth [REVEAL_END]"
            )
        )

        # A more direct prompt helps the model respond faster
        prompt = f"Topic: {topic}\nNotes Context: {context}\nTask: Create the sabotage challenge now."
        
        response = auditor_model.generate_content(prompt)
        
        if not response.text:
             return jsonify({"error": "Empty response from AI"}), 500
             
        return jsonify({"challenge_raw": response.text})
    except Exception as e:
        print(f"Auditor Error: {str(e)}") # This helps you see the error in your terminal
        return jsonify({"error": str(e)}), 500


# ---------------- AI & PDF APIs (Groq) ----------------

@app.route('/api/generate-exam', methods=['POST'])
def generate_exam():
    try:
        data = request.get_json()
        text_context = data.get('text', "")
        q_type = data.get('type', "MCQ") 

        # 30,000 characters is the "Safe Zone" for Llama-4-Scout's 30K TPM limit.
        safe_text = text_context[:30000]

        completion = client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            messages=[
                {
                    "role": "system", 
                    "content": "You are a Master Academic Examiner. Your MISSION is to scan the provided text for ALL chapter/module headers and generate high-quality exam questions for EACH one. Do not skip any sections."
                },
                {
                    "role": "user", 
                    "content": f"Generate a full set of {q_type.upper()} questions for the following chapters:\n\n{safe_text}"
                }
            ],
            temperature=0.3,
            max_tokens=5000
        )
        return jsonify({"result": completion.choices[0].message.content})
    except Exception as e:
        # Professional error handling for your review
        if "rate_limit" in str(e).lower():
            return jsonify({"error": "Neural Link Busy. Please wait 20 seconds and retry."}), 429
        return jsonify({"error": str(e)}), 500

def get_system_prompt(task):
    """Deep-Synthesis prompts for chapter-wise extraction and maximum detail."""
    prompts = {
        "summary": (
            "Act as a Senior Academic Professor. I want an EXHAUSTIVE CHAPTER-BY-CHAPTER summary. "
            "Scan the text for Chapter titles or major section headers. For EVERY chapter found: "
            "1. Provide the Chapter Name as a bold header. "
            "2. Write a detailed summary (min 200 words) of its core logic. "
            "3. List 5 'Advanced Takeaways'. "
            "Do not skip any chapters. Ensure a high volume of content."
        ),
        "terms": (
            "ACT AS A TERMINOLOGY ARCHITECT. "
            "1. Scan the ENTIRE document and identify every chapter. "
            "2. Extract technical terms from EVERY chapter found. "
            "3. Format the output as ONE continuous Markdown table. "
            "4. Columns: [Chapter # | Term | Comprehensive Definition]. "
            "5. CRITICAL: Sort the entire table ALPHABETICALLY (A-Z) by the 'Term' column. "
            "6. If the text is long, do not stop at Chapter 1; provide a representative list from the beginning to the end of the provided content."
        ),
        "concept_map": (
            "Create a relational concept map for EVERY chapter. "
            "Structure: Chapter [X] -> Primary Concept -> Secondary Concepts -> Practical Application. "
            "Use nested bullet points to show how the logic builds from start to finish."
        ),
        "diagrams": (
            "For EVERY chapter, describe the logical flow or process. "
            "Represent this using Markdown arrows (e.g., [Input] --> [Process] --> [Result]). "
            "Ensure each chapter has a distinct visual logic representation."
        ),
        "neural_exam": (
            "Act as a Master Examiner. Generate a full exam covering ALL chapters: "
            "1. **MCQs:** 10 difficult Multiple Choice Questions with an Answer Key at the bottom. "
            "2. **Core Definitions:** A 'Master Glossary' of the 15 most vital terms across all chapters. "
            "3. **Critical Analysis:** 3 Short-Answer questions and 2 Long-Answer (Essay) questions. "
            "Provide a 'Model Answer' for the Long-Answer questions to help the student."
        )
    }
    return prompts.get(task, "Provide a comprehensive chapter-by-chapter analysis.")
@app.route('/api/analyze-pdf', methods=['POST'])
def analyze_pdf():
    try:
        file = request.files.get('file')
        task = request.form.get('task')
        if not file: return jsonify({"result": "❌ No file received."})

        reader = PyPDF2.PdfReader(file)
        full_text = "\n".join([page.extract_text() for page in reader.pages if page.extract_text()])

        # With 30K TPM, we can safely send 35,000 characters (approx 9k tokens).
        # This is enough for ~15 pages of text.
        text_context = full_text[:35000] 

        system_instruction = get_system_prompt(task)

        completion = client.chat.completions.create(
            # UPDATED TO THE SCOUT MODEL FROM YOUR SCREENSHOT
            model="meta-llama/llama-4-scout-17b-16e-instruct", 
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": f"Context:\n{text_context}\n\nTask: Analyze all chapters."}
            ],
            temperature=0.2,
            max_tokens=4000 
        )
        
        return jsonify({"result": completion.choices[0].message.content})
        
    except Exception as e:
        # Professional fallback for your presentation
        if "rate_limit" in str(e).lower():
            return jsonify({"result": "⚠️ **System Refresh**: The AI is finalizing its analysis. Please try again in 15 seconds."})
        return jsonify({"result": f"❌ Error: {str(e)}"})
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


def clean_string(s):
    if not s: return ""
    # Removes "A) ", "1. ", etc. and lowercases for comparison
    s = re.sub(r'^[A-D][\.\)\-\s]+', '', str(s)) 
    return s.strip().lower()
@app.route('/generate_test', methods=['POST'])
def generate_test():
    global current_questions_data
    file = request.files.get('syllabus_image')
    if not file: return jsonify({"error": "No image uploaded"}), 400

    try:
        img = Image.open(file.stream)
        
        # Explicit prompt to prevent formatting errors
        prompt = """
        ACT AS: Elite Academic Examiner.
        TASK: Generate 15 difficult MCQs based on the syllabus image.
        FORMAT: Return ONLY a valid JSON array. No markdown, no backticks.
        JSON STRUCTURE: [{"id": "1", "q": "Question text?", "options": ["A", "B", "C", "D"], "ans": "Correct Option Value"}]
        """
        
        response = quiz_specialist_model.generate_content([prompt, img])
        text = response.text
        
        # Clean the response in case AI includes ```json ... ```
        clean_json = re.sub(r'```json|```', '', text).strip()
        
        # Extract the array part
        start_index = clean_json.find('[')
        end_index = clean_json.rfind(']') + 1
        
        if start_index == -1 or end_index == 0:
            return jsonify({"error": "AI failed to generate a valid question list"}), 500

        current_questions_data = json.loads(clean_json[start_index:end_index])
        
        # Ensure we only send 15 and that IDs are strings for the JS front-end
        current_questions_data = current_questions_data[:15]
        
        # We send the question and options to the user, but HIDE the answer ('ans')
        client_qs = []
        for q in current_questions_data:
            client_qs.append({
                "id": str(q['id']), 
                "q": q['q'], 
                "options": q['options']
            })
            
        return jsonify(client_qs)

    except Exception as e:
        print(f"Error in generate_test: {e}")
        return jsonify({"error": "Internal Server Error during generation"}), 500
@app.route('/submit_test', methods=['POST'])
def submit():
    user_ans = request.json.get('answers', {})
    review_summary = []
    correct_count = 0
    
    # Calculate score (4 points per correct, -1 per wrong)
    for q in current_questions_data:
        qid = str(q['id'])
        u_val = user_ans.get(qid, "Not Answered")
        
        # Use your clean_string helper
        is_correct = clean_string(u_val) == clean_string(q['ans'])
        
        if is_correct:
            correct_count += 1
            
        review_summary.append({
            "q": q['q'], 
            "user": u_val, 
            "correct": q['ans'], 
            "is_correct": is_correct
        })

    score = (correct_count * 4) - (len(current_questions_data) - correct_count)
    if score < 0: score = 0 # Prevent negative total score

    # AI Coach Logic
    wrong_topics = [r['q'] for r in review_summary if not r['is_correct']]
    coach_advice = "Outstanding performance. You have mastered this curriculum."
    
    if wrong_topics:
        try:
            advice_res = quiz_specialist_model.generate_content(f"A student failed questions on these topics: {wrong_topics[:2]}. Give a 1-sentence elite academic motivation.")
            coach_advice = advice_res.text
        except:
            coach_advice = "Analyze your errors in the review section to refine your mental models."

    return jsonify({
        "score": score, 
        "total": 60, 
        "correct": correct_count, 
        "accuracy": round((correct_count / len(current_questions_data)) * 100, 1), 
        "review": review_summary,
        "coach": coach_advice
    })
if __name__ == '__main__':
    app.run(debug=True, port=PORT)