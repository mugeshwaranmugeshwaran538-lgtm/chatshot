/**
 * Multilingual UI translation dictionary (English, Tamil, Hindi, Telugu, Malayalam, Kannada).
 */
window.I18n = (() => {
  const LOCALES = {
    en: { speech: "en-IN", label: "English" },
    ta: { speech: "ta-IN", label: "தமிழ்" },
    hi: { speech: "hi-IN", label: "हिन्दी" },
    te: { speech: "te-IN", label: "తెలుగు" },
    ml: { speech: "ml-IN", label: "മലയാളം" },
    kn: { speech: "kn-IN", label: "ಕನ್ನಡ" },
  };

  const TRANSLATIONS = {
    en: {
      stat_received: "Total Received",
      stat_sent: "Total Sent",
      stat_pending: "Pending / Processing",
      btn_send: "SEND MONEY",
      btn_receive: "RECEIVE MONEY",
      btn_scan_qr: "SCAN QR",
      btn_my_qr: "MY QR CODE",
      btn_voice: "VOICE ASSISTANT",
      btn_history: "TRANSACTION HISTORY",
      btn_chat: "AI CHAT",
      btn_settings: "PAYMENT SETTINGS",
      title_send: "Send Money via UPI",
      title_receive: "Receive Money via UPI",
      title_scan_qr: "Scan UPI QR Code",
      title_my_qr: "My Personal UPI QR Code",
      title_voice: "Multilingual AI Voice Assistant",
      title_history: "Transaction History",
      title_chat: "AI Payment Assistant (Multilingual)",
      voice_prompt: "Tap microphone and speak in English, Tamil, Hindi, Telugu, Malayalam, or Kannada",
    },
    ta: {
      stat_received: "மொத்த வரவு",
      stat_sent: "மொத்த செலவு",
      stat_pending: "நிலுவையில் உள்ளவை",
      btn_send: "பணம் அனுப்பு",
      btn_receive: "பணம் பெறு",
      btn_scan_qr: "QR ஸ்கேன்",
      btn_my_qr: "என் QR குறியீடு",
      btn_voice: "குரல் உதவியாளர்",
      btn_history: "பரிவர்த்தனை வரலாறு",
      btn_chat: "AI அரட்டை",
      btn_settings: "கட்டண அமைப்புகள்",
      title_send: "UPI மூலம் பணம் அனுப்பு",
      title_receive: "UPI மூலம் பணம் பெறு",
      title_scan_qr: "UPI QR குறியீட்டை ஸ்கேன் செய்",
      title_my_qr: "எனது தனிப்பட்ட UPI QR குறியீடு",
      title_voice: "பன்மொழி AI குரல் உதவியாளர்",
      title_history: "பரிவர்த்தனை வரலாறு",
      title_chat: "AI கட்டண உதவியாளர் (தமிழ் & பிற மொழிகள்)",
      voice_prompt: "மைக்கைத் தட்டி தமிழ், ஆங்கிலம், இந்தி, தெலுங்கு, மலையாளம் அல்லது கன்னடத்தில் பேசுங்கள்",
    },
    hi: {
      stat_received: "कुल प्राप्त राशि",
      stat_sent: "कुल भेजा गया",
      stat_pending: "लंबित / प्रक्रियाधीन",
      btn_send: "पैसे भेजें",
      btn_receive: "पैसे प्राप्त करें",
      btn_scan_qr: "QR स्कैन करें",
      btn_my_qr: "मेरा QR कोड",
      btn_voice: "वॉइस असिस्टेंट",
      btn_history: "लेन-देन इतिहास",
      btn_chat: "AI चैट",
      btn_settings: "पेमेंट सेटिंग्स",
      title_send: "UPI द्वारा पैसे भेजें",
      title_receive: "UPI द्वारा पैसे प्राप्त करें",
      title_scan_qr: "UPI QR कोड स्कैन करें",
      title_my_qr: "मेरा व्यक्तिगत UPI QR कोड",
      title_voice: "बहुभाषी AI वॉइस असिस्टेंट",
      title_history: "लेन-देन इतिहास",
      title_chat: "AI पेमेंट असिस्टेंट (हिन्दी एवं अन्य भाषाएँ)",
      voice_prompt: "माइक दबाएँ और हिन्दी, तमिल, अंग्रेज़ी, तेलुगु, मलयालम या कन्नड़ में बोलें",
    },
    te: {
      stat_received: "మొత్తం స్వీకరించినది",
      stat_sent: "మొత్తం పంపినది",
      stat_pending: "పెండింగ్ / ప్రాసెసింగ్",
      btn_send: "డబ్బు పంపండి",
      btn_receive: "డబ్బు స్వీకరించండి",
      btn_scan_qr: "QR స్కాన్",
      btn_my_qr: "నా QR కోడ్",
      btn_voice: "వాయిస్ అసిస్టెంట్",
      btn_history: "లావాదేవీ చరిత్ర",
      btn_chat: "AI చాట్",
      btn_settings: "చెల్లింపు సెట్టింగ్‌లు",
      title_send: "UPI ద్వారా డబ్బు పంపండి",
      title_receive: "UPI ద్వారా డబ్బు స్వీకరించండి",
      title_scan_qr: "UPI QR కోడ్ స్కాన్ చేయండి",
      title_my_qr: "నా వ్యక్తిగత UPI QR కోడ్",
      title_voice: "బహుభాషా AI వాయిస్ అసిస్టెంట్",
      title_history: "లావాదేవీల చరిత్ర",
      title_chat: "AI పేమెంట్ అసిస్టెంట్",
      voice_prompt: "మైక్ నొక్కి తెలుగు, తమిళం, హిందీ, మలయాళం, కన్నడ లేదా ఇంగ్లీష్‌లో మాట్లాడండి",
    },
    ml: {
      stat_received: "ആകെ ലഭിച്ചത്",
      stat_sent: "ആകെ അയച്ചത്",
      stat_pending: "തീർപ്പാകാത്തവ",
      btn_send: "പണം അയയ്ക്കുക",
      btn_receive: "പണം സ്വീകരിക്കുക",
      btn_scan_qr: "QR സ്കാൻ",
      btn_my_qr: "എന്റെ QR കോഡ്",
      btn_voice: "വോയ്സ് അസിസ്റ്റന്റ്",
      btn_history: "ഇടപാട് ചരിത്രം",
      btn_chat: "AI ചാറ്റ്",
      btn_settings: "പേയ്മെന്റ് ക്രമീകരണങ്ങൾ",
      title_send: "UPI വഴി പണം അയയ്ക്കുക",
      title_receive: "UPI വഴി പണം സ്വീകരിക്കുക",
      title_scan_qr: "UPI QR കോഡ് സ്കാൻ ചെയ്യുക",
      title_my_qr: "എന്റെ സ്വകാര്യ UPI QR കോഡ്",
      title_voice: "ബഹുഭാഷാ AI വോയ്സ് അസിസ്റ്റന്റ്",
      title_history: "ഇടപാട് ചരിത്രം",
      title_chat: "AI പേയ്മെന്റ് അസിസ്റ്റന്റ്",
      voice_prompt: "മൈക്കിൽ ടാപ്പ് ചെയ്ത് മലയാളം, തമിഴ്, ഹിന്ദി, തെലുങ്ക്, കന്നഡ, ഇംഗ്ലീഷ് എന്നിവയിൽ സംസാരിക്കുക",
    },
    kn: {
      stat_received: "ಒಟ್ಟು ಸ್ವೀಕರಿಸಿದ",
      stat_sent: "ಒಟ್ಟು ಕಳುಹಿಸಿದ",
      stat_pending: "ಬಾಕಿ / ಪ್ರಕ್ರಿಯೆ",
      btn_send: "ಹಣ ಕಳುಹಿಸಿ",
      btn_receive: "ಹಣ ಸ್ವೀಕರಿಸಿ",
      btn_scan_qr: "QR ಸ್ಕ್ಯಾನ್",
      btn_my_qr: "ನನ್ನ QR ಕೋಡ್",
      btn_voice: "ಧ್ವನಿ ಸಹಾಯಕ",
      btn_history: "ವಹಿವಾಟು ಇತಿಹಾಸ",
      btn_chat: "AI ಚಾಟ್",
      btn_settings: "ಪಾವತಿ ಸೆಟ್ಟಿಂಗ್‌ಗಳು",
      title_send: "UPI ಮೂಲಕ ಹಣ ಕಳುಹಿಸಿ",
      title_receive: "UPI ಮೂಲಕ ಹಣ ಸ್ವೀಕರಿಸಿ",
      title_scan_qr: "UPI QR ಕೋಡ್ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ",
      title_my_qr: "ನನ್ನ ವೈಯಕ್ತಿಕ UPI QR ಕೋಡ್",
      title_voice: "ಬಹುಭಾಷಾ AI ಧ್ವನಿ ಸಹಾಯಕ",
      title_history: "ವಹಿವಾಟು ಇತಿಹಾಸ",
      title_chat: "AI ಪೇಮೆಂಟ್ ಅಸಿಸ್ಟೆಂಟ್",
      voice_prompt: "ಮೈಕ್ ಒತ್ತಿ ಕನ್ನಡ, ತಮಿಳು, ಹಿಂದಿ, ತೆಲುಗು, ಮಲಯಾಳಂ ಅಥವಾ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಮಾತನಾಡಿ",
    },
  };

  function applyTranslations(langCode) {
    const dict = TRANSLATIONS[langCode] || TRANSLATIONS.en;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (dict[key]) {
        el.textContent = dict[key];
      }
    });
  }

  function getSpeechLocale(langCode) {
    return (LOCALES[langCode] && LOCALES[langCode].speech) || "en-IN";
  }

  return {
    LOCALES,
    applyTranslations,
    getSpeechLocale,
  };
})();
