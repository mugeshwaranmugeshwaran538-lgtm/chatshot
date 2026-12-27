/**
 * Multilingual Web Speech API Voice Recognition + Speech Synthesis helper.
 * Supports English, Tamil, Hindi, Telugu, Malayalam, and Kannada.
 */
window.VoiceModule = (() => {
  const SpeechRecognition =
    window.SpeechRecognition || window.webkitSpeechRecognition || null;

  const SPEECH_LOCALE_MAP = {
    en: "en-IN",
    ta: "ta-IN",
    hi: "hi-IN",
    te: "te-IN",
    ml: "ml-IN",
    kn: "kn-IN",
  };

  let activeRecognition = null;

  function isRecognitionSupported() {
    return Boolean(SpeechRecognition);
  }

  function startListening({ lang = "en-IN", onResult, onError, onEnd }) {
    if (!SpeechRecognition) {
      onError(new Error("Speech Recognition is not supported in this browser. Try Chrome or Edge, or tap a sample command."));
      return;
    }
    if (activeRecognition) {
      try {
        activeRecognition.stop();
      } catch (_) {}
    }

    const rec = new SpeechRecognition();
    rec.lang = lang;
    rec.interimResults = false;
    rec.maxAlternatives = 1;

    rec.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || "";
      onResult(transcript.trim());
    };
    rec.onerror = (event) => {
      onError(new Error(`Voice recognition error: ${event.error || "unknown"}`));
    };
    rec.onend = () => {
      activeRecognition = null;
      if (onEnd) onEnd();
    };

    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    activeRecognition = rec;
    try {
      rec.start();
    } catch (err) {
      activeRecognition = null;
      onError(err instanceof Error ? err : new Error("Unable to start voice recognition."));
    }
  }

  function stopListening() {
    if (activeRecognition) {
      try {
        activeRecognition.stop();
      } catch (_) {}
      activeRecognition = null;
    }
  }

  function speak(text, lang = "en") {
    if (!("speechSynthesis" in window) || !text) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    const shortCode = String(lang || "en").split("-")[0].toLowerCase();
    const locale = SPEECH_LOCALE_MAP[shortCode] || "en-IN";
    utterance.lang = locale;
    const voices = window.speechSynthesis.getVoices();
    const match =
      voices.find((v) => v.lang.toLowerCase().startsWith(locale.toLowerCase())) ||
      voices.find((v) => v.lang.toLowerCase().startsWith(shortCode));
    if (match) {
      utterance.voice = match;
    }
    utterance.rate = 0.98;
    window.speechSynthesis.speak(utterance);
  }

  return {
    isRecognitionSupported,
    startListening,
    stopListening,
    speak,
  };
})();
