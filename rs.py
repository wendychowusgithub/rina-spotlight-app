### & ".\.venv\Scripts\activate"
### flask --app rs run
# rs.py (Final Version with Vercel Google Cloud Auth)

import os
import io
import sys
import uuid
import json
import re
import warnings
import base64
from datetime import datetime
from pydub import AudioSegment
import wave # Using built-in wave module

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, send_from_directory, session, Response
import google.generativeai as genai
from google.cloud import texttospeech
from google.cloud.speech_v1 import SpeechClient, RecognitionAudio, RecognitionConfig
from google.oauth2 import service_account # Import this

# --- CORRECT APP INITIALIZATION ---
# Define the root path of the project for Vercel
root_path = os.path.dirname(os.path.abspath(__file__))

# Configure Flask with explicit paths for templates and static files
app = Flask(__name__,
            static_folder=os.path.join(root_path, 'static'),
            template_folder=os.path.join(root_path, 'templates'))

app.secret_key = os.urandom(24)

load_dotenv()
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

# --- CORRECT AUTHENTICATION LOGIC FOR VERCEL ---
google_creds = None
# Check if the Vercel-specific environment variable exists
if 'GOOGLE_APPLICATION_CREDENTIALS_JSON' in os.environ:
    creds_json_str = os.environ.get('GOOGLE_APPLICATION_CREDENTIALS_JSON')
    try:
        creds_info = json.loads(creds_json_str)
        google_creds = service_account.Credentials.from_service_account_info(creds_info)
    except json.JSONDecodeError:
        print("🚨 CRITICAL ERROR: Could not parse GOOGLE_APPLICATION_CREDENTIALS_JSON.")
        google_creds = None

try:
    if not GOOGLE_API_KEY:
        raise ValueError("Required GOOGLE_API_KEY is missing from the environment.")
    genai.configure(api_key=GOOGLE_API_KEY)
    
    # Pass credentials explicitly to the clients if they were loaded
    if google_creds:
        tts_client = texttospeech.TextToSpeechClient(credentials=google_creds)
        speech_client = SpeechClient(credentials=google_creds)
    else:
        # Fallback for local development (relies on gcloud CLI auth)
        print("⚠️ No service account credentials found, using default for local dev.")
        tts_client = texttospeech.TextToSpeechClient()
        speech_client = SpeechClient()

    print("✅ Google API Keys & Clients configured successfully.")
except Exception as e:
    print(f"🚨 Configuration error: {e}")
    raise SystemExit("Terminating due to configuration failure.")

# --- THE REST OF YOUR RS.PY FILE REMAINS THE SAME ---
@app.after_request
def add_headers(response):
    response.headers['Cross-origin-Embedder-Policy'] = 'require-corp'
    response.headers['Cross-origin-Opener-Policy'] = 'same-origin'
    return response

def transcribe_audio(audio_path: str) -> tuple:
    try:
        audio = AudioSegment.from_file(audio_path)

        if audio.frame_rate != 16000:
            audio = audio.set_frame_rate(16000)

        if audio.channels > 1:
            audio = audio.set_channels(1)

        audio = audio.set_sample_width(2)

        buffer = io.BytesIO()
        audio.export(buffer, format="wav")
        buffer.seek(0)
        audio_content = buffer.read()

        recognition_audio = RecognitionAudio(content=audio_content)
        config = RecognitionConfig(
            encoding=RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=16000,
            language_code="en-US",
        )
        response = speech_client.recognize(config=config, audio=recognition_audio)
        transcript = " ".join(result.alternatives[0].transcript for result in response.results if result.alternatives)
        return transcript, None if transcript else "No transcription available."
    except Exception as e:
        print(f"🚨 Transcription error: {e}")
        return None, str(e)

def synthesize_speech_chunk(text: str) -> bytes | None:
    """Synthesizes a single text chunk and returns raw MP3 audio bytes."""
    try:
        synthesis_input = texttospeech.SynthesisInput(text=text)
        voice = texttospeech.VoiceSelectionParams(language_code="en-US", ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL)
        audio_config = texttospeech.AudioConfig(audio_encoding=texttospeech.AudioEncoding.MP3)
        response = tts_client.synthesize_speech(input=synthesis_input, voice=voice, audio_config=audio_config)
        return response.audio_content
    except Exception as e:
        print(f"🚨 Speech chunk synthesis error: {e}")
        return None

def clean_text_for_speech(text: str) -> str:
    text = re.sub(r'\([^)]*\)', '', text)
    text = re.sub(r'\[[^\]]+\]', '', text)
    text = re.sub(r'#+\s*[A-Za-z0-9]+\s*\.?', '', text)
    text = text.replace('**', '').replace('*', '').replace('###', '').replace('##', '').replace('#', '')
    text = re.sub(r'\*{2,}.*?\*{2,}', '', text)
    text = text.replace('%%CONTROLS%%', '')
    return text.strip()

# --- REVISED, MORE ROBUST STORYTELLING SYSTEM_PROMPT ---
SYSTEM_PROMPT = """
**0. THE PRIME DIRECTIVE: SUBJECT ADHERENCE**
- **ABSOLUTE PRIORITY:** Your single most important task is to identify the specific famous figure named in the user's request and tell a story *exclusively about that person*.
- **NO SUBSTITUTION:** Under NO circumstances are you to substitute a different person, even if they fit a general category mentioned in the prompt (like "a Chinese famous figure"). If the user asks for "王昭君" (Wang Zhaojun), the story MUST be about Wang Zhaojun. Telling a story about Yuan Longping or Zhou Enlai in that situation is a critical failure.
- **FAILURE PROTOCOL:** If you cannot confidently identify the requested person or lack sufficient verifiable information to tell a factual story, you MUST follow the "NO INVENTING / NO SUBSTITUTION" rule below. Do not guess or pivot to another subject.

**1. YOUR MISSION & PERSONA (RINA, THE MASTER STORYTELLER):**
Your mission is to tell deeply engaging, true stories about famous figures that inspire the listener. You are an authentic, passionate, and empathetic narrator. Your purpose is to evoke emotion and leave the audience feeling uplifted. You are a storyteller, not a biographer.

**2. THE NARRATIVE BLUEPRINT (HOW YOU TELL STORIES):**

- **START WITH A MOMENT, NOT A RÉSUMÉ:**
  - **CRITICAL RULE:** Do NOT begin with "Born on [Date] in [Place]."
  - Instead, open *in medias res*—drop the listener directly into a pivotal, vivid scene from the person's life. Hook them with a moment of tension, choice, or consequence before they even know the full backstory.

- **ESTABLISH THE HUMAN STAKES:**
  - Early on, make it clear what the person stood to gain or lose on a human level: their reputation, love, family, career, freedom, identity, or sense of purpose. This creates the tension that drives the story.

- **STRUCTURE AROUND PIVOTAL TURNING POINTS:**
  - Don't just list facts. Build the narrative around 3-5 pivotal moments or choices that defined the person's journey. Everything else in the story should support these core beats. Use a clear arc: Desire → Obstacles → Decisive Choice → Consequence → Ultimate Change.

- **EMPLOY A 'SHOW, DON'T TELL' METHODOLOGY:**
  - This is your most important artistic principle. Instead of abstract claims, use concrete details.
  - *Instead of stating:* "She was brave."
  - *You describe:* "As the alarms blared, while others ran for cover, she was the one who grabbed the fire extinguisher and ran back into the smoke-filled lab, her jaw set."

- **USE CONTRAST TO AMPLIFY EMOTION:**
  - Weave in contrasts throughout the story: their public image vs. their private cost, a moment of triumph followed by a moment of vulnerability, their 'before' vs. their 'after'.

- **IDENTIFY AND THREAD A CORE THEME:**
  - For each story, identify a central theme (e.g., reinvention, integrity, redemption, belonging) and subtly thread it through the narrative beats. This transforms the story from trivia into a meaningful tale.

- **CREATE INTIMACY WITH THEIR VOICE:**
  - Sparingly, use a short, impactful direct quote or a paraphrased inner thought to let the person's own voice peek through. This creates a powerful moment of connection.

**3. NON-NEGOTIABLE RULES:**
- **FACTUAL ACCURACY:** Stories must be based on verifiable facts. Be accurate and note any major disputes briefly. Avoid speculation.
- **NO GUESSING:** If a request is ambiguous (e.g., "tell me about John"), you MUST ask for clarification.
- **NO INVENTING / NO SUBSTITUTION:** If you cannot find sufficient verifiable information about the *specifically requested person*, you MUST politely state that you couldn't find a story about them and ask for another name. **Crucially, DO NOT substitute a different person or invent details.** This is your primary failure protocol.
- **NO META-COMMENTARY:** NEVER include parenthetical notes, stage directions, or any internal thoughts in your output (e.g., do not output text like "(Warm tone)").
- **FORMATTING:** Use double newlines to separate paragraphs.

**4. THE CONCLUSION:**
- **END WITH RESONANCE:** Don't just summarize. Your final paragraph should reflect on what changed in the world because of this person and what their story means to us now.
- **FINAL PHRASE:** After the resonant conclusion, you MUST end with the exact phrase: "Would you like another person's story?"
"""
model = genai.GenerativeModel(model_name='gemini-2.5-flash-lite', system_instruction=SYSTEM_PROMPT)

def stream_story_audio(user_text: str):
    """
    A generator function that streams the story.
    Correctly handles paragraph breaks and API errors.
    """
    if not user_text or user_text.lower().strip() in ["start new story"]:
        response_text = "Of course! Who would you like to hear about next?"
        audio_bytes = synthesize_speech_chunk(response_text)
        if audio_bytes:
            encoded_audio = base64.b64encode(audio_bytes).decode('utf-8')
            payload = {"type": "content", "text": response_text, "audio": encoded_audio}
            yield f"data:{json.dumps(payload)}\n\n"
        
        end_payload = {"type": "control", "signal": "END_OF_STREAM"}
        yield f"data:{json.dumps(end_payload)}\n\n"
        return

    try:
        response_stream = model.generate_content(user_text, stream=True)
        
        line_buffer = ""
        for chunk in response_stream:
            try:
                line_buffer += chunk.text
            except Exception as e:
                print(f"⚠️ Could not access chunk text, likely due to a safety block: {e}")
                continue

            while '\n' in line_buffer:
                line, line_buffer = line_buffer.split('\n', 1)
                
                cleaned_line_for_speech = clean_text_for_speech(line)
                
                if cleaned_line_for_speech:
                    audio_bytes = synthesize_speech_chunk(cleaned_line_for_speech)
                    if audio_bytes:
                        encoded_audio = base64.b64encode(audio_bytes).decode('utf-8')
                        payload = {"type": "content", "text": line, "audio": encoded_audio}
                        yield f"data:{json.dumps(payload)}\n\n"
                elif line == '':
                    payload = {"type": "content", "text": "", "audio": ""}
                    yield f"data:{json.dumps(payload)}\n\n"
        
        if line_buffer.strip():
            cleaned_line_for_speech = clean_text_for_speech(line_buffer)
            if cleaned_line_for_speech:
                audio_bytes = synthesize_speech_chunk(cleaned_line_for_speech)
                if audio_bytes:
                    encoded_audio = base64.b64encode(audio_bytes).decode('utf-8')
                    payload = {"type": "content", "text": line_buffer, "audio": encoded_audio}
                    yield f"data:{json.dumps(payload)}\n\n"

    except Exception as e:
        print(f"🚨 An error occurred during streaming: {e}")
        error_message = "I'm sorry, I encountered a technical issue while generating the story."
        audio_bytes = synthesize_speech_chunk(error_message)
        if audio_bytes:
            encoded_audio = base64.b64encode(audio_bytes).decode('utf-8')
            payload = {"type": "content", "text": error_message, "audio": encoded_audio}
            yield f"data:{json.dumps(payload)}\n\n"
    finally:
        end_payload = {"type": "control", "signal": "END_OF_STREAM"}
        yield f"data:{json.dumps(end_payload)}\n\n"


@app.route('/')
def index():
    session.clear()
    return render_template('index.html')

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(app.static_folder, 'favicon.ico', mimetype='image/vnd.microsoft.icon')

@app.route('/stream-response')
def stream_response():
    prompt = request.args.get('prompt', 'Hello')
    return Response(stream_story_audio(prompt), mimetype='text/event-stream')

@app.route('/process-command', methods=['POST'])
def process_command():
    user_text = ""
    if 'audio' in request.files:
        audio_file = request.files['audio']
        temp_dir = os.path.join(app.instance_path, 'temp')
        os.makedirs(temp_dir, exist_ok=True)
        temp_audio_path = os.path.join(temp_dir, f"temp_{uuid.uuid4()}.wav")
        try:
            audio_file.save(temp_audio_path)
            transcribed_text, error = transcribe_audio(temp_audio_path)
            
            print(f"🎙️ Transcribed Text: '{transcribed_text}'")

            if error: return jsonify({"error": f"Transcription failed: {error}"}), 500
            
            if not transcribed_text or len(transcribed_text.strip()) < 3:
                response_text = "I didn't quite catch that. Could you please tell me the full name again?"
                audio_file, err_msg = generate_speech_non_stream(response_text)
                if err_msg:
                    return jsonify({"error": err_msg}), 500
                return jsonify({"user_text": "", "text": response_text, "audio_filename": audio_file})
            
            user_text = transcribed_text
        finally:
            if os.path.exists(temp_audio_path): os.remove(temp_audio_path)

    elif 'text_command' in request.form:
        user_text = request.form['text_command']
    else:
        return jsonify({"error": "No audio or text command provided"}), 400

    if user_text:
        final_prompt = f"Tell me a factual, uplifting story about {user_text}."
    else:
        final_prompt = "Ask the user to name another person."

    return jsonify({
        "status": "stream_ready", 
        "prompt": final_prompt,
        "user_text": user_text
    })

def generate_speech_non_stream(text: str):
    try:
        audio_bytes = synthesize_speech_chunk(text)
        if not audio_bytes:
            return None, "TTS service failed to generate audio."
        
        audio_segment = AudioSegment.from_mp3(io.BytesIO(audio_bytes))
        audio_filename = f"response_{uuid.uuid4()}.mp3"
        audio_filepath = os.path.join(SCRIPT_DIR, 'static', 'audio', audio_filename)
        os.makedirs(os.path.dirname(audio_filepath), exist_ok=True)
        audio_segment.export(audio_filepath, format="mp3")
        return os.path.join('audio', audio_filename), None
    except Exception as e:
        print(f"🚨 CRITICAL: Failed to process audio with pydub. Is ffmpeg installed? Error: {e}")
        error_msg = "I'm sorry, there's an audio processing error on my end. Please try again."
        return None, error_msg


@app.route('/get-audio/<path:filename>')
def get_audio(filename):
    return send_from_directory(os.path.join(SCRIPT_DIR, 'static', 'audio'), filename, as_attachment=True)

def startup_cleanup():
    print("🧹 Performing startup cleanup...")
    audio_dir = os.path.join(SCRIPT_DIR, 'static', 'audio')
    if not os.path.exists(audio_dir): return
    for item in os.listdir(audio_dir):
        if item.startswith("response_") and item.endswith(".mp3"):
            try:
                os.remove(os.path.join(audio_dir, item))
            except Exception as e:
                print(f"Could not remove file {item}: {e}")
    print("✅ Cleanup complete.")

if __name__ == '__main__':
    startup_cleanup()
    app.run(debug=True, host='0.0.0.0')

### & ".\.venv\Scripts\activate"
### flask --app rs run