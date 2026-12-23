/* Browser-only speech adapters. No audio or transcript leaves the browser except
   the transcript a user explicitly submits through the existing chat composer. */
(function installTwiggySpeechManager(global) {
  "use strict";

  const localeFor = (language) => language === "hi" || language === "hinglish" ? "hi-IN" : "en-IN";

  function normalizeForSpeech(value) {
    let text = String(value || "")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/\[(?:\d+|source)\]/gi, " ")
      .replace(/https?:\/\/\S+/g, " ")
      .replace(/\p{Extended_Pictographic}/gu, " ")
      .replace(/[\u200D\uFE0F]/g, "")
      .replace(/^\s{0,3}#{1,6}\s*/gm, "")
      .replace(/^\s*(?:[-*+•]|\d+[.)])\s+/gm, "")
      .replace(/`([^`]+)`/g, "$1")
      .replace(/[\*_~]/g, "")
      .replace(/\r?\n+/g, ". ");

    const monthNames = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
    text = text
      .replace(/₹\s*([\d,]+(?:\.\d+)?)\s*[-–—]\s*₹?\s*([\d,]+(?:\.\d+)?)/g, "$1 to $2 rupees")
      .replace(/₹\s*([\d,]+(?:\.\d+)?)/g, "$1 rupees")
      .replace(/\b(\d{4})-(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])\b/g, (_, year, month, day) => `${Number(day)} ${monthNames[Number(month) - 1]} ${year}`)
      .replace(/(\d)[-–—](?=\d)/g, "$1 to ")
      .replace(/--+/g, ", ")
      .replace(/[—–]/g, ", ")
      .replace(/\s+-\s+/g, ", ")
      .replace(/([\p{L}])-([\p{L}])/gu, "$1 $2")
      .replace(/([\p{L}\d])-(?=[\p{L}\d])/gu, "$1 ")
      .replace(/(^|\s)-(?=\d)/g, "$1minus ")
      .replace(/-/g, " ")
      .replace(/\b(\d{1,2}):(\d{2})(\s*(?:a\.?m\.?|p\.?m\.?))?/gi, "$1 $2$3")
      .replace(/\bMCP\b/gi, "M C P")
      .replace(/\bAPI\b/gi, "A P I")
      .replace(/\bLLM\b/gi, "L L M")
      .replace(/&/g, " and ")
      .replace(/\.{2,}/g, ".")
      .replace(/[|:;]/g, ", ")
      .replace(/[“”]/g, '"')
      .replace(/[‘’]/g, "'")
      .replace(/\s+([,.!?])/g, "$1")
      .replace(/([,!?])\1+/g, "$1")
      .replace(/\s+/g, " ")
      .trim();
    return text;
  }

  class BrowserTTSProvider {
    constructor() {
      this.synthesis = global.speechSynthesis || null;
      this.generation = 0;
      this.queue = [];
      this.current = null;
    }

    voices() { return this.synthesis?.getVoices?.() || []; }

    preferredVoice(language, selectedName = "auto") {
      const voices = this.voices();
      if (selectedName !== "auto") {
        const selected = voices.find((voice) => `${voice.name}::${voice.lang}` === selectedName);
        if (selected) return selected;
      }
      const locale = localeFor(language).slice(0, 2).toLowerCase();
      const languageVoices = voices.filter((voice) => String(voice.lang || "").toLowerCase().startsWith(locale));
      if (!languageVoices.length) return null;
      const femaleHints = /female|woman|swara|kalpana|heera|raveena|aditi|priya|veena|sangeeta|neerja|leela|manjula|shreya|kavya/i;
      const maleHints = /male|man|hemant|ravi|aditya|rahul|arjun|guy/i;
      const naturalHints = /natural|neural|online|premium|enhanced/i;
      const score = (voice) => {
        let value = String(voice.lang || "").toLowerCase().startsWith(locale) ? 80 : 0;
        if (/^(hi|en)-in(?:-|$)/i.test(voice.lang || "")) value += 25;
        if (naturalHints.test(voice.name || "")) value += 35;
        if (femaleHints.test(voice.name || "")) value += 100;
        if (maleHints.test(voice.name || "")) value -= 100;
        return value;
      };
      const preferred = [...languageVoices].sort((left, right) => score(right) - score(left))[0];
      return preferred && score(preferred) > 0 ? preferred : null;
    }

    split(text) {
      const cleaned = normalizeForSpeech(text);
      if (!cleaned) return [];
      const pieces = cleaned.match(/[^.!?।]+[.!?।]*|[^.!?।]+$/g) || [cleaned];
      return pieces.map((piece) => piece.trim()).filter(Boolean);
    }

    enqueue(text, language, voiceName, id) {
      if (!this.synthesis || !text) return false;
      const generation = this.generation;
      const chunks = this.split(text);
      chunks.forEach((chunk, index) => this.queue.push({ chunk, language, voiceName, id: `${id}:${index}`, generation }));
      this._drain();
      return chunks.length > 0;
    }

    playNow(text, language, voiceName) {
      this.stop();
      return this.enqueue(text, language, voiceName, `message-${Date.now()}-${Math.random().toString(36).slice(2)}`);
    }

    _drain() {
      if (!this.synthesis || this.current || this.synthesis.paused) return;
      const next = this.queue.shift();
      if (!next) return;
      if (next.generation !== this.generation) { this._drain(); return; }
      const utterance = new SpeechSynthesisUtterance(next.chunk);
      const voice = this.preferredVoice(next.language, next.voiceName);
      utterance.lang = voice?.lang || localeFor(next.language);
      if (voice) utterance.voice = voice;
      utterance.rate = next.language === "hi" || next.language === "hinglish" ? 0.96 : 0.98;
      utterance.pitch = 1.02;
      utterance.volume = 1;
      this.current = utterance;
      const finished = () => {
        if (this.current === utterance) this.current = null;
        this._drain();
      };
      utterance.onend = finished;
      utterance.onerror = finished;
      this.synthesis.speak(utterance);
    }

    pause() { if (this.synthesis?.speaking) this.synthesis.pause(); }
    resume() { if (this.synthesis?.paused) this.synthesis.resume(); else this._drain(); }
    stop() {
      this.generation += 1;
      this.queue = [];
      this.current = null;
      this.synthesis?.cancel();
    }
  }

  class BrowserSTTProvider {
    constructor() { this.recognition = null; }

    supported() { return Boolean(global.SpeechRecognition || global.webkitSpeechRecognition); }

    start(language, handlers = {}) {
      const Recognition = global.SpeechRecognition || global.webkitSpeechRecognition;
      if (!Recognition) return false;
      this.stop();
      const recognition = new Recognition();
      this.recognition = recognition;
      recognition.lang = localeFor(language);
      recognition.interimResults = true;
      recognition.continuous = false;
      recognition.onstart = () => handlers.onState?.(true);
      recognition.onresult = (event) => {
        let transcript = "";
        for (let index = event.resultIndex; index < event.results.length; index += 1) transcript += event.results[index][0].transcript;
        handlers.onTranscript?.(transcript, Array.from(event.results).some((row) => row.isFinal));
      };
      recognition.onerror = (event) => handlers.onError?.(event.error || "speech recognition failed");
      recognition.onend = () => {
        if (this.recognition === recognition) this.recognition = null;
        handlers.onState?.(false);
      };
      try { recognition.start(); return true; }
      catch (error) { this.recognition = null; handlers.onError?.(error.message || "speech recognition failed"); return false; }
    }

    stop() {
      if (!this.recognition) return;
      const active = this.recognition;
      this.recognition = null;
      try { active.stop(); } catch (_) { /* Browser may have ended it already. */ }
    }
  }

  class SpeechManager {
    constructor() {
      this.tts = new BrowserTTSProvider();
      this.stt = new BrowserSTTProvider();
      this.spokenIds = new Map();
    }

    voices() { return this.tts.voices(); }
    enqueue(text, { language = "en", voiceName = "auto", id } = {}) {
      const fingerprint = id || `${language}:${normalizeForSpeech(text).toLowerCase()}`;
      const now = Date.now();
      for (const [key, timestamp] of this.spokenIds) if (now - timestamp > 120000) this.spokenIds.delete(key);
      if (this.spokenIds.has(fingerprint)) return false;
      this.spokenIds.set(fingerprint, now);
      return this.tts.enqueue(text, language, voiceName, fingerprint);
    }
    playNow(text, options = {}) { return this.tts.playNow(text, options.language || "en", options.voiceName || "auto"); }
    beginStream({ language = "en", voiceName = "auto", id = "" } = {}) {
      const streamId = id || `speech-stream-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      let buffer = "";
      let sequence = 0;
      let closed = false;
      const submit = (text) => {
        if (text.trim()) this.enqueue(text.trim(), { language, voiceName, id: `${streamId}:${sequence++}` });
      };
      return {
        append: (fragment) => {
          if (closed || !fragment) return;
          buffer += String(fragment);
          const complete = buffer.match(/[\s\S]+?[.!?।](?:\s|$)/g) || [];
          const consumed = complete.reduce((total, part) => total + part.length, 0);
          for (const part of complete) submit(part);
          buffer = buffer.slice(consumed);
          while (buffer.length > 180) {
            const boundary = buffer.lastIndexOf(" ", 180);
            if (boundary < 80) break;
            submit(buffer.slice(0, boundary));
            buffer = buffer.slice(boundary + 1);
          }
        },
        finish: () => {
          if (closed) return;
          submit(buffer);
          buffer = "";
          closed = true;
        },
        cancel: () => {
          if (closed) return;
          buffer = "";
          closed = true;
          this.stop();
        },
      };
    }
    pause() { this.tts.pause(); }
    resume() { this.tts.resume(); }
    stop() { this.tts.stop(); }
    listening() { return Boolean(this.stt.recognition); }
    startListening(language, handlers) { return this.stt.start(language, handlers); }
    stopListening() { this.stt.stop(); }
  }

  global.TwiggySpeech = new SpeechManager();
})(window);
