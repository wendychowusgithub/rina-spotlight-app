// main.js (Final Version with "New Story" Button)

document.addEventListener('DOMContentLoaded', () => {
    // --- DOM Elements ---
    const micButton = document.getElementById('mic-button');
    const stopButton = document.getElementById('stop-button');
    const resumeButton = document.getElementById('resume-button');
    const statusDiv = document.getElementById('status');
    const conversationDiv = document.getElementById('conversation');
    const controlsContainer = document.getElementById('controls-container');
    const responseAudio = document.getElementById('response-audio');

    // --- State Management ---
    let appState = 'idle';
    let mediaRecorder;
    let audioChunks = [];

    // --- Streaming and MediaSource variables ---
    let mediaSource;
    let sourceBuffer;
    let audioQueue = [];
    let isAppending = false;
    let eventSource; 

    // Helper to cancel any ongoing streams or audio
    function stopAllAudio() {
        if (eventSource) {
            eventSource.close();
        }
        responseAudio.pause();
        responseAudio.src = ""; // Detach the MediaSource
        if (mediaSource && mediaSource.readyState === 'open') {
            mediaSource.endOfStream();
        }
    }
    
    function setState(newState) {
        appState = newState;
        // Default button states
        micButton.disabled = false;
        micButton.classList.remove('is-recording', 'is-new-story');
        stopButton.style.display = 'none';
        resumeButton.style.display = 'none';

        switch (newState) {
            case 'idle':
                controlsContainer.innerHTML = ''; // Clear any old controls
                statusDiv.textContent = "Tap the button to start a story.";
                micButton.disabled = false;
                break;
            case 'recording':
                micButton.classList.add('is-recording');
                statusDiv.textContent = "Listening... tap again to send.";
                break;
            case 'processing':
                micButton.disabled = true;
                statusDiv.textContent = "Connecting to Rina...";
                break;
            case 'speaking':
                micButton.disabled = true;
                stopButton.style.display = 'block'; 
                statusDiv.textContent = "Rina is speaking...";
                break;
            case 'paused': 
                micButton.disabled = false; // Enable the button
                micButton.classList.add('is-new-story'); // Change to "New Story" mode
                stopButton.style.display = 'block';
                resumeButton.style.display = 'block';
                statusDiv.textContent = "Story paused.";
                break;
        }
    }

    // --- Playback Controls ---
    function stopPlayback() {
        stopAllAudio();
        setState('idle');
    }

    function pausePlayback() {
        responseAudio.pause();
        setState('paused');
    }

    function resumePlayback() {
        responseAudio.play();
        setState('speaking');
    }
    
    function toggleRecording() {
        if (appState === 'recording') {
            if(mediaRecorder) mediaRecorder.stop();
        } else if (appState === 'idle') {
            startRecording();
        } else if (appState === 'paused') {
            // This is the "New Story" button click
            stopPlayback(); // This stops audio and sets state to idle
        }
    }

    function addMessage(text, className) {
        const messageDiv = document.createElement('div');
        messageDiv.className = `message ${className}`;
        messageDiv.innerText = text;
        conversationDiv.appendChild(messageDiv);
        conversationDiv.scrollTop = conversationDiv.scrollHeight;
        return messageDiv;
    }

    // --- Streaming Logic ---
    function base64ToArrayBuffer(base64) {
        const binaryString = window.atob(base64);
        const len = binaryString.length;
        const bytes = new Uint8Array(len);
        for (let i = 0; i < len; i++) {
            bytes[i] = binaryString.charCodeAt(i);
        }
        return bytes.buffer;
    }

    function appendNextAudioChunk() {
        if (isAppending || audioQueue.length === 0 || !sourceBuffer || sourceBuffer.updating) {
            return;
        }
        if (mediaSource && mediaSource.readyState === 'open') {
            isAppending = true;
            const chunk = audioQueue.shift();
            sourceBuffer.appendBuffer(chunk);
        }
    }

    function startStreamingPlayback(prompt) {
        if (eventSource) {
            eventSource.close();
        }

        mediaSource = new MediaSource();
        responseAudio.src = URL.createObjectURL(mediaSource);
        audioQueue = [];
        isAppending = false;
        let rinaMessageDiv = null;

        mediaSource.addEventListener('sourceopen', () => {
            try {
                sourceBuffer = mediaSource.addSourceBuffer('audio/mpeg'); 
                sourceBuffer.addEventListener('updateend', () => {
                    isAppending = false;
                    appendNextAudioChunk();
                });

                const url = `/stream-response?prompt=${encodeURIComponent(prompt)}`;
                eventSource = new EventSource(url);

                setState('speaking');
                responseAudio.play().catch(e => console.error("Audio play failed:", e));

                eventSource.onmessage = (event) => {
                    const payload = JSON.parse(event.data);

                    if (payload.type === 'content') {
                        if (!rinaMessageDiv) {
                            rinaMessageDiv = addMessage(payload.text, 'rina-message');
                        } else {
                            // Append newline for all subsequent chunks (including empty ones for paragraphs)
                            rinaMessageDiv.innerText += `\n${payload.text}`;
                            conversationDiv.scrollTop = conversationDiv.scrollHeight;
                        }

                        if(payload.audio) {
                            const audioChunk = base64ToArrayBuffer(payload.audio);
                            audioQueue.push(audioChunk);
                            appendNextAudioChunk();
                        }

                    } else if (payload.type === 'control' && payload.signal === 'END_OF_STREAM') {
                        eventSource.close();
                        const checkBuffer = setInterval(() => {
                            if (!sourceBuffer.updating && audioQueue.length === 0) {
                                clearInterval(checkBuffer);
                                if (mediaSource.readyState === 'open') {
                                    mediaSource.endOfStream();
                                }
                            }
                        }, 100);
                    }
                };

                eventSource.onerror = (err) => {
                    console.error("EventSource failed:", err);
                    eventSource.close();
                    setState('idle');
                };
            } catch (e) {
                console.error('MediaSource setup error:', e);
                setState('idle');
            }
        });
    }

    // --- Server Communication ---
    async function sendTextCommand(command) {
        addMessage(command, 'user-message');
        setState('processing');

        const formData = new FormData();
        formData.append('text_command', command);

        try {
            const response = await fetch('/process-command', { method: 'POST', body: formData });
            if (!response.ok) {
                throw new Error(`Server responded with status: ${response.status}`);
            }
            const data = await response.json();
            handleServerResponse(data);
        } catch (error) {
            console.error("Fetch error:", error);
            const friendlyMessage = "Hmm, I don't seem to recognize that name. Sometimes spellings can be tricky. Would you mind trying an alternate spelling, or would you like to hear a story about someone else?";
            addMessage(friendlyMessage, 'rina-message');
            setState('idle');
        }
    }

    function sendAudioToServer() {
        setState('processing');
        if (audioChunks.length === 0) {
            setState('idle');
            return;
        }
        const audioBlob = new Blob(audioChunks, { type: 'audio/wav' });
        const formData = new FormData();
        formData.append('audio', audioBlob, 'command.wav');

        fetch('/process-command', { method: 'POST', body: formData })
            .then(response => {
                if (!response.ok) {
                    throw new Error(`Server responded with status: ${response.status}`);
                }
                return response.json();
            })
            .then(data => {
                if (data.user_text && data.user_text.trim()) {
                    addMessage(data.user_text, 'user-message');
                }
                handleServerResponse(data);
            })
            .catch(error => {
                console.error("Fetch error:", error);
                const friendlyMessage = "I'm having a little trouble connecting to my library. Could you please check your connection and try again in a moment?";
                addMessage(friendlyMessage, 'rina-message');
                setState('idle');
            });
    }

    function handleServerResponse(data) {
        if (data.error) {
            addMessage(`Error: ${data.error}`, 'rina-message');
            setState('idle');
            return;
        }

        if (data.status === 'stream_ready') {
            startStreamingPlayback(data.prompt);
        } else if (data.audio_filename) {
            addMessage(data.text, 'rina-message');
            setState('speaking');
            responseAudio.src = `/get-audio/${data.audio_filename}`;
            responseAudio.play();
        } else {
            setState('idle');
        }
    }

    // --- Recording Logic ---
    async function startRecording() {
        if (appState !== 'idle') return;
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            mediaRecorder = new MediaRecorder(stream);
            audioChunks = [];
            mediaRecorder.ondataavailable = event => audioChunks.push(event.data);
            mediaRecorder.onstop = sendAudioToServer;
            mediaRecorder.start();
            setState('recording');
        } catch (error) {
            console.error("Microphone error:", error);
            statusDiv.textContent = "Microphone access denied.";
            setState('idle');
        }
    }

    // --- Event Listeners ---
    micButton.onclick = toggleRecording;
    
    stopButton.onclick = () => {
        if (appState === 'speaking') {
            pausePlayback();
        } else if (appState === 'paused') {
            stopPlayback(); 
        }
    };
    
    resumeButton.onclick = resumePlayback;

    responseAudio.onended = () => setState('idle');
    responseAudio.onerror = () => {
        console.error("Audio playback error.");
        setState('idle');
    };
    
    const welcomeMessage = `Hi! I’m Rina, your cheerful, storyteller. Tap the red button, tell me about a famous figure you'd like to hear about, then tap again to send.\n\nDisclaimer: The stories and voices you hear are generated by an AI. While we strive for accuracy, content may contain errors. The voice is a simulation for narrative effect and not the actual voice of any public figure.`;
    addMessage(welcomeMessage, 'rina-message');
    setState('idle');
});