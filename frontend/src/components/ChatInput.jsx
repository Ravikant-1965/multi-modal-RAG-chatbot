import { useState, useRef, useEffect } from 'react'
// --- [PREVIOUS: supersimpledev mock package] ---
// import { Chatbot } from 'supersimpledev'  // manual package by supersimple deb, for the Chatbot API

import { API_BASE } from '../config'
import './ChatInput.css'

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onloadend = () => resolve(reader.result)
    reader.onerror = reject
    reader.readAsDataURL(blob)
  })
}

function getSupportedRecorderMimeType() {
  if (typeof MediaRecorder === 'undefined') return ''
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/mp4',
    'audio/ogg;codecs=opus',
    'audio/ogg',
  ]
  return candidates.find((type) => MediaRecorder.isTypeSupported?.(type)) || ''
}

export function ChatInput({ setChatMessages, isLoading, setIsLoading, onMessageComplete }){
    const [inputText, setInputText] = useState('');
    const [isRecording, setIsRecording] = useState(false);
    const [isTranscribing, setIsTranscribing] = useState(false);
    const [micError, setMicError] = useState('');

    const recognitionRef = useRef(null);
    const baseTextRef = useRef('');
    const hasSpeechResultRef = useRef(false);
    const switchingToWhisperRef = useRef(false);

    const mediaRecorderRef = useRef(null);
    const audioChunksRef = useRef([]);
    const streamRef = useRef(null);

    const stopAllMic = () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.onresult = null;
          recognitionRef.current.onerror = null;
          recognitionRef.current.onend = null;
          recognitionRef.current.stop();
        } catch {
          // ignore if already stopped
        }
        recognitionRef.current = null;
      }
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        try {
          mediaRecorderRef.current.stop();
        } catch {
          // ignore if already stopped
        }
      }
      if (streamRef.current) {
        streamRef.current.getTracks().forEach(track => track.stop());
        streamRef.current = null;
      }
    };

    useEffect(() => {
      return () => stopAllMic();
    }, []);

    async function startWhisperRecorder() {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
        setMicError('Microphone recording is not supported in this browser.');
        setIsRecording(false);
        return;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        streamRef.current = stream;
        audioChunksRef.current = [];

        const preferredMime = getSupportedRecorderMimeType();
        const recorder = preferredMime
          ? new MediaRecorder(stream, { mimeType: preferredMime })
          : new MediaRecorder(stream);
        mediaRecorderRef.current = recorder;

        recorder.ondataavailable = (event) => {
          if (event.data && event.data.size > 0) {
            audioChunksRef.current.push(event.data);
          }
        };

        recorder.onstop = async () => {
          stream.getTracks().forEach(track => track.stop());
          streamRef.current = null;
          mediaRecorderRef.current = null;

          const mimeType = recorder.mimeType || preferredMime || 'audio/webm';
          const audioBlob = new Blob(audioChunksRef.current, { type: mimeType });
          if (audioBlob.size === 0) return;

          setIsTranscribing(true);
          try {
            const audioBase64 = await blobToBase64(audioBlob);
            const res = await fetch(`${API_BASE}/api/transcribe`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ audio_base64: audioBase64, mime_type: mimeType })
            });

            if (!res.ok) {
              const errData = await res.json().catch(() => ({}));
              throw new Error(errData.detail || `Server returned HTTP ${res.status}`);
            }

            const data = await res.json();
            const transcript = (data.text || '').trim();
            if (transcript) {
              setInputText(prev => (prev.trim() ? `${prev.trim()} ${transcript}` : transcript));
            }
          } catch (error) {
            console.error('Speech-to-text error:', error);
            setMicError(`Voice error: ${error.message}`);
          } finally {
            setIsTranscribing(false);
          }
        };

        recorder.start(250);
        setIsRecording(true);
      } catch (error) {
        console.error('Microphone access error:', error);
        setMicError('Microphone permission denied or no microphone found.');
        setIsRecording(false);
      }
    }

    function startLiveSpeechRecognition() {
      const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRecognition) {
        return false;
      }

      const recognition = new SpeechRecognition();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = 'en-IN';

      baseTextRef.current = inputText;
      hasSpeechResultRef.current = false;
      switchingToWhisperRef.current = false;
      recognitionRef.current = recognition;

      recognition.onresult = (event) => {
        hasSpeechResultRef.current = true;
        let spoken = '';
        for (let i = 0; i < event.results.length; i++) {
          spoken += event.results[i][0].transcript;
        }
        const cleaned = spoken.trim();
        const prefix = baseTextRef.current.trim();
        setInputText(prefix && cleaned ? `${prefix} ${cleaned}` : (prefix || cleaned));
      };

      recognition.onerror = (event) => {
        if (event.error === 'aborted') return;

        // If browser SpeechRecognition is blocked (e.g., Brave/offline), seamlessly switch to Groq Whisper
        if ((event.error === 'network' || event.error === 'service-not-allowed') && !hasSpeechResultRef.current) {
          switchingToWhisperRef.current = true;
          try {
            recognition.stop();
          } catch {
            // ignore
          }
          recognitionRef.current = null;
          startWhisperRecorder();
          return;
        }

        if (event.error === 'not-allowed' || event.error === 'audio-capture') {
          setMicError('Microphone permission denied or no microphone found.');
        } else if (event.error !== 'no-speech') {
          setMicError(`Voice input error: ${event.error}`);
        }
        setIsRecording(false);
        recognitionRef.current = null;
      };

      recognition.onend = () => {
        recognitionRef.current = null;
        if (!switchingToWhisperRef.current) {
          setIsRecording(false);
        }
      };

      try {
        recognition.start();
        setIsRecording(true);
        return true;
      } catch {
        recognitionRef.current = null;
        return false;
      }
    }

    async function toggleMic() {
      if (isLoading || isTranscribing) return;
      setMicError('');

      if (isRecording) {
        setIsRecording(false);
        if (recognitionRef.current) {
          try {
            recognitionRef.current.stop();
          } catch {
            // ignore
          }
          recognitionRef.current = null;
        }
        if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
          mediaRecorderRef.current.stop();
        }
        return;
      }

      // Prefer live streaming dictation (GPT-style); fall back to Groq Whisper if unsupported
      const startedLive = startLiveSpeechRecognition();
      if (!startedLive) {
        await startWhisperRecorder();
      }
    }

    // Stream response from FastAPI backend in real-time token-by-token
    async function sendMessage(){
      if (!inputText.trim() || isLoading || isTranscribing) return;

      if (isRecording) {
        stopAllMic();
        setIsRecording(false);
      }

      const userText = inputText;
      setInputText('');  // after entering replace it with an empty string immediately
      setMicError('');

      // --- [NEW: Real-Time Token Streaming with ReadableStream] ---
      const botMessageId = crypto.randomUUID();

      // 1. Render the user's message AND an empty robot message placeholder immediately
      setChatMessages(prev => [
        ...prev,
        {
          message: userText,
          sender: 'user',
          id: crypto.randomUUID()
        },
        {
          message: '',
          sender: 'robot',
          id: botMessageId
        }
      ]);

      setIsLoading(true);

      // 2. Stream tokens from FastAPI backend as they are generated
      try {
        const res = await fetch(`${API_BASE}/api/chat`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({ message: userText })
        });

        if (!res.ok) {
          throw new Error(`Server returned HTTP ${res.status}`);
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let accumulatedBotText = '';

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          const chunk = decoder.decode(value, { stream: true });
          accumulatedBotText += chunk;

          // Update the robot message bubble live with each streamed chunk
          setChatMessages(prev =>
            prev.map(msg =>
              msg.id === botMessageId
                ? { ...msg, message: accumulatedBotText }
                : msg
            )
          );
        }
      } catch (error) {
        console.error("Error connecting to AI backend:", error);
        setChatMessages(prev =>
          prev.map(msg =>
            msg.id === botMessageId
              ? { ...msg, message: "Error: Unable to connect to AI backend. Make sure FastAPI server is running on port 8000." }
              : msg
          )
        );
      } finally {
        setIsLoading(false);
        if (onMessageComplete) {
          onMessageComplete();
        }
      }
    }

    let inputPlaceholder = "Send a message to the Chatbot";
    if (isLoading) inputPlaceholder = "AI is thinking...";
    else if (isRecording) inputPlaceholder = "Listening live... speak now";
    else if (isTranscribing) inputPlaceholder = "Transcribing voice...";

    return (
        <div className="chat-input-wrapper">
          {micError && <div className="mic-error-text">{micError}</div>}
          <div className="chat-input-container">
            <input
                placeholder={inputPlaceholder}
                size="30"
                disabled={isLoading || isTranscribing}
                onChange={e => setInputText(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') sendMessage(); }}
                value={inputText}
                className={`chat-input ${isRecording ? 'listening' : ''}`}
            />

            <button
              type="button"
              onClick={toggleMic}
              disabled={isLoading || isTranscribing}
              className={`mic-btn ${isRecording ? 'recording' : ''}`}
              title={isRecording ? 'Stop listening' : 'Speak a message'}
              aria-label={isRecording ? 'Stop listening' : 'Start voice input'}
            >
              {isTranscribing ? (
                '...'
              ) : isRecording ? (
                <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
                  <rect x="3.5" y="3.5" width="9" height="9" rx="1.5" />
                </svg>
              ) : (
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <rect x="9" y="2" width="6" height="11" rx="3" />
                  <path d="M5 10a7 7 0 0 0 14 0" />
                  <line x1="12" y1="17" x2="12" y2="21" />
                  <line x1="8" y1="21" x2="16" y2="21" />
                </svg>
              )}
            </button>

            <button
              onClick={sendMessage}
              disabled={isLoading || isTranscribing || !inputText.trim()}
              className="send-btn"
            >
              {isLoading ? "..." : "Send"}
            </button>
          </div>
        </div>
    );
}
