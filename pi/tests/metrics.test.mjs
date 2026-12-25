import assert from "node:assert/strict";
import test from "node:test";

process.env.LANGUAGE = "en";
const { default: metrics } = await import("../extensions/metrics.ts");

function session(t) {
  let now = 0;
  t.mock.method(performance, "now", () => now);
  t.mock.timers.enable({ apis: ["setInterval"] });
  const events = new Map();
  const commands = new Map();
  const ui = {
    theme: { fg: (_, value) => value },
    setStatus: (_, text) => { ui.status = text; },
    notify: text => { ui.report = text; },
  };
  const ctx = { mode: "tui", ui };
  metrics({
    on: (name, handler) => events.set(name, handler),
    registerCommand: (name, command) => commands.set(name, command),
  });
  const emit = (name, event = {}) => events.get(name)(event, ctx);
  emit("session_start");
  return {
    ui,
    emit,
    command: (args = "") => commands.get("metrics").handler(args, ctx),
    start() {
      emit("turn_start");
      emit("before_provider_request");
    },
    advance(ms) {
      now += ms;
      t.mock.timers.tick(ms);
    },
    delta(type, output = 0, delta = "x") {
      emit("message_update", { assistantMessageEvent: { type, delta, partial: { usage: { output } } } });
    },
    end(output, stopReason = "stop", provider = "local") {
      emit("message_end", { message: { role: "assistant", provider, model: "demo", stopReason, usage: { output } } });
    },
  };
}

test("separates reasoning, text, stalls and final usage from request duration", async t => {
  const s = session(t);
  s.start();
  s.advance(250);
  assert.match(s.ui.status, /Waiting .*0.25s/);
  s.delta("text_delta", 0, "");
  s.advance(250);
  s.delta("thinking_delta");
  assert.match(s.ui.status, /Thinking .*TTFT 0.50s/);
  s.advance(750);
  s.delta("text_delta", 16);
  assert.match(s.ui.status, /Writing .*20.0 tok\/s · 16 tokens/);
  s.advance(250);
  s.delta("text_delta");
  s.advance(1000);
  s.end(25);
  assert.equal(s.ui.status, "TTFT 0.50s · 24.0 tok/s · 25 tokens · 2.50s · Text 1.25s · Stall 0.75s");
  await s.command();
  assert.match(s.ui.report, /First thinking 0\.50s · First text 1\.25s · Max stall 0\.75s/);
});

test("hiding during a request keeps collecting until the session closes", async t => {
  const s = session(t);
  s.start();
  await s.command("toggle");
  s.advance(500);
  s.delta("toolcall_delta");
  s.end(5, "toolUse");
  assert.equal(s.ui.status, undefined);
  await s.command("toggle");
  assert.match(s.ui.status, /TTFT 0\.50s · — tok\/s · 5 tokens/);
  s.emit("before_provider_request");
  s.advance(500);
  assert.doesNotMatch(s.ui.status, /Waiting/);
  s.start();
  s.emit("session_shutdown");
  s.advance(500);
  assert.equal(s.ui.status, undefined);
  s.emit("session_start");
  await s.command();
  assert.match(s.ui.report, /No requests/);
});

test("groups by provider and excludes failures, cancellations and unavailable rates", async t => {
  const s = session(t);
  for (const reason of ["error", "aborted", "stop"]) {
    s.start();
    s.advance(100);
    s.delta("text_delta");
    s.advance(100);
    s.delta("text_delta");
    s.end(reason === "stop" ? 0 : 99, reason);
  }
  assert.match(s.ui.status, /— tok\/s · — tokens/);
  s.start();
  s.advance(900);
  s.delta("text_delta");
  s.advance(1000);
  s.delta("text_delta");
  s.end(11);
  s.start();
  s.end(0, "error", "other");
  await s.command();
  assert.match(s.ui.report, /local\/demo\nCalls 4 · Failed 1 · Cancelled 1\nTTFT P50 0\.10s · P95 0\.90s · Avg 10\.0 tok\/s/);
  assert.match(s.ui.report, /other\/demo\nCalls 1 · Failed 1 · Cancelled 0/);
});
