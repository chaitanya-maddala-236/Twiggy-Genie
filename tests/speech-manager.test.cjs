const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function makeSpeechManager(overrides = {}) {
  const spoken = [];
  let cancelCount = 0;
  let paused = false;
  let current = null;
  const recognitionInstances = [];
  const remoteCalls = [];
  const audioSources = [];
  class Utterance {
    constructor(text) { this.text = text; }
  }
  class Recognition {
    constructor() { recognitionInstances.push(this); }
    start() { this.started = true; this.onstart?.(); }
    stop() { this.stopped = true; this.onend?.(); }
  }
  const synthesis = {
    speaking: false,
    get paused() { return paused; },
    getVoices: () => [
      { name: "English Male", lang: "en-US" },
      { name: "Indian English Female", lang: "en-IN" },
      { name: "Hindi Indian Female", lang: "hi-IN" },
    ],
    speak(utterance) { current = utterance; spoken.push(utterance); this.speaking = true; },
    cancel() { cancelCount += 1; current = null; this.speaking = false; paused = false; },
    pause() { if (this.speaking) paused = true; },
    resume() { paused = false; },
  };
  class Audio {
    constructor(source) { this.src = source; this.paused = false; audioSources.push(source); }
    play() { this.paused = false; setTimeout(() => this.onended?.(), 0); return Promise.resolve(); }
    pause() { this.paused = true; }
  }
  const window = {
    speechSynthesis: synthesis,
    SpeechRecognition: Recognition,
    fetch: overrides.fetch || (async (...args) => { remoteCalls.push(args); throw new Error("not configured"); }),
    URL: { createObjectURL: () => "blob:elevenlabs-audio", revokeObjectURL: () => {} },
    Audio,
  };
  const script = fs.readFileSync(path.join(__dirname, "..", "web", "speech-manager.js"), "utf8");
  vm.runInNewContext(script, { window, SpeechSynthesisUtterance: Utterance, Date, Math });
  return { manager: window.TwiggySpeech, spoken, recognitionInstances, synthesis, remoteCalls, audioSources, cancelCount: () => cancelCount, current: () => current };
}

test("queues sentences in order and selects an installed Indian voice", () => {
  const env = makeSpeechManager();
  assert.equal(env.manager.enqueue("Hello. Welcome back!", { language: "en" }), true);
  assert.equal(env.spoken.length, 1);
  assert.equal(env.spoken[0].text, "Hello.");
  assert.equal(env.spoken[0].lang, "en-IN");
  assert.equal(env.spoken[0].voice.name, "Indian English Female");
  env.current().onend();
  assert.equal(env.spoken.length, 2);
  assert.equal(env.spoken[1].text, "Welcome back!");
});

test("deduplicates automatic speech and cancels queued speech on stop", () => {
  const env = makeSpeechManager();
  assert.equal(env.manager.enqueue("One. Two.", { id: "reply-1" }), true);
  assert.equal(env.manager.enqueue("One. Two.", { id: "reply-1" }), false);
  assert.equal(env.manager.enqueue("Later.", { id: "reply-2" }), true);
  env.manager.stop();
  assert.equal(env.cancelCount(), 1);
  assert.equal(env.manager.enqueue("Fresh response.", { id: "reply-3" }), true);
  assert.equal(env.spoken.at(-1).text, "Fresh response.");
});

test("manual replay interrupts old speech and pause/resume controls work", () => {
  const env = makeSpeechManager();
  env.manager.enqueue("Old response.", { id: "old" });
  assert.equal(env.manager.playNow("Read this message.", { language: "hi", voiceName: "auto" }), true);
  assert.equal(env.current().text, "Read this message.");
  assert.equal(env.current().lang, "hi-IN");
  assert.equal(env.current().voice.name, "Hindi Indian Female");
  env.manager.pause();
  assert.equal(env.synthesis.paused, true);
  env.manager.resume();
  assert.equal(env.synthesis.paused, false);
});

test("Hindi speech input uses hi-IN and forwards the transcript to the caller", () => {
  const env = makeSpeechManager();
  let finalTranscript = "";
  assert.equal(env.manager.startListening("hi", {
    onTranscript: (value) => { finalTranscript = value; },
  }), true);
  const recognition = env.recognitionInstances[0];
  assert.equal(recognition.lang, "hi-IN");
  recognition.onresult({ resultIndex: 0, results: [{ 0: { transcript: "दो मसाला डोसा" }, isFinal: true }] });
  assert.equal(finalTranscript, "दो मसाला डोसा");
  env.manager.stopListening();
  assert.equal(recognition.stopped, true);
});

test("prepares natural speech without reading markdown, URLs, or hyphen dashes aloud", () => {
  const env = makeSpeechManager();
  assert.equal(env.manager.enqueue("**Update** [menu](https://example.com) — use step-by-step or 3-5 minutes.", { language: "hinglish", id: "clean-1" }), true);
  assert.equal(env.spoken[0].text, "Update menu, use step by step or 3 to 5 minutes.");
  assert.equal(env.spoken[0].rate, 0.96);
  assert.equal(env.spoken[0].pitch, 1.02);
});

test("speaks prices and dash-separated ranges as words", () => {
  const env = makeSpeechManager();
  env.manager.enqueue("Please check 3–5 items — step-by-step, not item--item. Price ₹250–₹300.", { language: "en", id: "clean-2" });
  assert.equal(env.spoken[0].text, "Please check 3 to 5 items, step by step, not item, item.");
  env.current().onend();
  assert.equal(env.spoken[1].text, "Price 250 to 300 rupees.");
  assert.equal(env.spoken[1].rate, 0.98);
});

test("keeps spoken time readable and skips decorative emoji", () => {
  const env = makeSpeechManager();
  env.manager.enqueue("✨ Your order arrives at 8:30 PM — enjoy!", { language: "en", id: "clean-3" });
  assert.equal(env.spoken[0].text, "Your order arrives at 8 30 PM, enjoy!");
});

test("removes hyphens from identifiers and speaks ISO dates naturally", () => {
  const env = makeSpeechManager();
  env.manager.enqueue("Ticket TG-1234 arrives 2026-12-23.", { language: "en", id: "clean-4" });
  assert.equal(env.spoken[0].text, "Ticket TG 1234 arrives 23 December 2026.");
});

test("ElevenLabs speaks the completed reply through the authenticated server endpoint", async () => {
  const calls = [];
  const env = makeSpeechManager({
    fetch: async (...args) => {
      calls.push(args);
      return { ok: true, blob: async () => ({ type: "audio/mpeg" }) };
    },
  });
  env.manager.getAuthToken = () => "session-token";
  const stream = env.manager.beginStream({ language: "hinglish", voiceName: "elevenlabs", id: "remote-1" });
  stream.append("Aapka order ready hai. ");
  assert.equal(calls.length, 0);
  stream.finish();
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], "/api/voice/speech");
  assert.equal(calls[0][1].headers.Authorization, "Bearer session-token");
  assert.equal(calls[0][1].credentials, "same-origin");
  assert.deepEqual(JSON.parse(calls[0][1].body), { text: "Aapka order ready hai." });
  assert.deepEqual(env.audioSources, ["blob:elevenlabs-audio"]);
});

test("ElevenLabs failure announces fallback and uses a device voice", async () => {
  const env = makeSpeechManager({ fetch: async () => ({ ok: false, status: 503 }) });
  let fallbackCount = 0;
  env.manager.onFallback = () => { fallbackCount += 1; };
  env.manager.enqueue("Hello from Genie.", { language: "en", voiceName: "elevenlabs", id: "fallback-1" });
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(fallbackCount, 1);
  assert.equal(env.spoken[0].text, "Hello from Genie.");
  assert.equal(env.spoken[0].voice.name, "Indian English Female");
});
