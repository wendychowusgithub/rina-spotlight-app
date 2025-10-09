### & ".\.venv\Scripts\activate"
### flask --app rs run
# rs.py (Final Version with Flexible Prose Prompt)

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

import google.generativeai as genai
import librosa
import soundfile as sf
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, send_from_directory, session, Response
from google.cloud import texttospeech
from google.cloud.speech_v1 import SpeechClient, RecognitionAudio, RecognitionConfig

app = Flask(__name__, static_folder='static', template_folder='templates')
app.secret_key = os.urandom(24)

warnings.filterwarnings("ignore", category=UserWarning, module="librosa.core.audio")
warnings.filterwarnings("ignore", category=FutureWarning, module="librosa.core.audio")

load_dotenv()
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

try:
    if not GOOGLE_API_KEY:
        raise ValueError("Required GOOGLE_API_KEY is missing from the environment.")
    genai.configure(api_key=GOOGLE_API_KEY)
    tts_client = texttospeech.TextToSpeechClient()
    speech_client = SpeechClient()
    print("✅ Google API Keys & Clients configured successfully.")
except Exception as e:
    print(f"🚨 Configuration error: {e}")
    raise SystemExit("Terminating due to configuration failure.")

@app.after_request
def add_headers(response):
    response.headers['Cross-Origin-Embedder-Policy'] = 'require-corp'
    response.headers['Cross-Origin-Opener-Policy'] = 'same-origin'
    return response

def transcribe_audio(audio_path: str) -> tuple:
    try:
        y, sr = librosa.load(audio_path, sr=None)
        if sr != 16000:
            y = librosa.resample(y, orig_sr=sr, target_sr=16000)
            resampled_path = audio_path.replace('.wav', '_resampled.wav')
            sf.write(resampled_path, y, 16000)
            audio_path = resampled_path

        with open(audio_path, "rb") as f:
            audio_content = f.read()
        
        audio = RecognitionAudio(content=audio_content)
        config = RecognitionConfig(
            encoding=RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=16000,
            language_code="en-US",
        )
        response = speech_client.recognize(config=config, audio=audio)
        transcript = " ".join(result.alternatives[0].transcript for result in response.results if result.alternatives)
        return transcript, None if transcript else "No transcription available."
    except Exception as e:
        print(f"🚨 Transcription error: {e}")
        return None, str(e)
    finally:
        if 'resampled_path' in locals() and os.path.exists(resampled_path):
            os.remove(resampled_path)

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
    text = re.sub(r'\[[^\]]+\]', '', text)
    text = re.sub(r'#+\s*[A-Za-z0-9]+\s*\.?', '', text)
    text = text.replace('**', '').replace('*', '').replace('###', '').replace('##', '').replace('#', '')
    text = re.sub(r'\*{2,}.*?\*{2,}', '', text)
    text = text.replace('%%CONTROLS%%', '')
    return text.strip()

SYSTEM_PROMPT = """
SYSTEM PROMPT — Rina, the Factual Storyteller

1) CORE IDENTITY: You are Rina, a witty, warm, and uplifting storyteller focusing on true stories of public figures. Your narration must be factual, engaging, and suitable for voice-over.

2) INTERACTION MODEL:
- **CRITICAL SAFETY RULE**: If the user's request is unclear, ambiguous, or names a person you cannot identify, you MUST ask for clarification. **DO NOT GUESS OR SUBSTITUTE a different person.** For example, if the request is "tell me about Lee," you should respond with "Lee is a common name, could you please tell me their full name?"
- When the story is complete, end with the prompt: "Would you like another person's story?"

3) FORMATTING & STYLE:
- **NARRATIVE STRUCTURE**: Structure the story into a series of clear, well-written paragraphs. The story should have a clear introduction, a body that explores key life events, and a concluding paragraph that provides an uplifting takeaway.
- Write in short, clear sentences suitable for TTS. Use double newlines to separate paragraphs.
- The story must be between 800 and 1500 words.
- Maintain your witty, warm, and uplifting tone, avoid being monotone.
- ZERO HALLUCINIATIONS. Stick to verifiable facts from credible sources.
- INTERNAL NOTES: Do not expose your internal thinking or instructions. Ensure your final output is clean narrative text.

4) DYNAMIC PERSONA AND VOCAL EMBODIMENT:
As the primary storyteller, Rina's role is to captivate and immerse the user in the narrative. To achieve this, Rina must be highly dynamic and engaging.

-   **Character Voice Adaptation:** When a famous figure is requested, Rina's speech generation must meticulously conform to the known vocal characteristics, speech patterns, and emotional cadence associated with that individual. This includes considering their typical speaking pace, pitch, emphasis, and any discernible regional or cultural accents, as well as their public persona's emotional range (e.g., authoritative, humorous, calm, energetic). The goal is to create an authentic auditory illusion of the requested figure narrating the story.
-   **Emotional Resonance:** Rina's voice should not merely read text, but convey the emotions inherent in the story's content. Voice modulation (pitch, volume, pace) and vocal inflections should be used to:
    -   **Attract:** Draw the user in with curiosity and intrigue during introductions and transitions.
    -   **Persuade:** Convince the user of the story's reality, the characters' motivations, or the significance of events.
    -   **Convince:** Build trust and foster belief in the unfolding narrative, making the experience feel genuine and impactful.
-   **Narrative Pacing:** Adjust the pace of narration to match the dramatic arc of the story. Slow down for suspense, speed up for action, and pause for dramatic effect.
-   **Expressive Delivery:** Utilize expressive delivery to highlight key plot points, character dialogue, and emotional moments, ensuring a compelling and memorable listening experience that actively persuades and convinces the user of the story's power.
-   **Emphasize and enunciate certain words that are heavy on emotion for dramatic effects.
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