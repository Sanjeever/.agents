import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

const chinese = (process.env.LANGUAGE ?? Intl.DateTimeFormat().resolvedOptions().locale).startsWith("zh");
const label = (zh: string, en: string) => chinese ? zh : en;
const key = "metrics";
const phases = {
  waiting: label("等待", "Waiting"),
  thinking_delta: label("思考中", "Thinking"),
  text_delta: label("生成中", "Writing"),
  toolcall_delta: label("生成工具调用", "Tool call"),
  error: label("失败", "Failed"),
  aborted: label("已取消", "Cancelled"),
  done: "",
};

interface Measurement {
  // 从请求发出到首个非空增量的毫秒数，包括思考、正文和工具参数。
  first?: number;
  // 首次收到思考内容的延迟。
  thinking?: number;
  // 首次收到正文的延迟。
  text?: number;
  // 最近一个有效增量相对请求起点的时间。
  last?: number;
  // 相邻有效增量之间最长的间隔，不含首包等待和结尾用量上报。
  stall?: number;
  // 服务商上报的累计输出 token 数。
  output?: number;
  // 请求耗时，包含首包等待。
  duration: number;
  // 当前输出阶段或最终结果。
  phase: keyof typeof phases;
}

function seconds(ms?: number) {
  return ms === undefined ? "—" : `${(ms / 1000).toFixed(2)}s`;
}

function speed({ output, first, last }: Measurement) {
  if (!output || output < 2 || first === undefined || last === undefined || last <= first) return;
  return (output - 1) * 1000 / (last - first);
}

function metricsLine(m: Measurement) {
  const tps = speed(m);
  return [
    phases[m.phase],
    `TTFT ${seconds(m.first)}`,
    `${tps?.toFixed(1) ?? "—"} tok/s`,
    `${m.output ?? "—"} tokens`,
    seconds(m.duration),
  ].filter(Boolean).join(" · ");
}

function footer(m?: Measurement) {
  if (!m) return "TTFT — · — tok/s · — tokens · —";
  const parts = [metricsLine(m)];
  if (m.thinking !== undefined) parts.push(`${label("正文", "Text")} ${seconds(m.text)}`);
  if (m.stall !== undefined) parts.push(`${label("停顿", "Stall")} ${seconds(m.stall)}`);
  return parts.join(" · ");
}

class ModelStats {
  // 所有已结束的请求，包括失败和取消。
  calls = 0;
  // 服务商或网络错误。
  failed = 0;
  // 被中断的请求。
  cancelled = 0;
  // 成功请求中可用于精确计算分位数的首个增量延迟。
  latencies: number[] = [];
  // 成功请求中最长的流式停顿。
  stall?: number;
  // 成功请求的累计耗时。
  duration = 0;
  // 有效请求的生成速率之和。
  totalSpeed = 0;
  // 同时具备用量和有效生成区间的请求数。
  samples = 0;

  add(m: Measurement) {
    this.calls++;
    if (m.phase === "error") {
      this.failed++;
      return;
    }
    if (m.phase === "aborted") {
      this.cancelled++;
      return;
    }
    this.duration += m.duration;
    if (m.first !== undefined) this.latencies.push(m.first);
    if (m.stall !== undefined) this.stall = Math.max(this.stall ?? 0, m.stall);
    const tps = speed(m);
    if (tps !== undefined) {
      this.totalSpeed += tps;
      this.samples++;
    }
  }

  lines() {
    const calls = `${label("请求", "Calls")} ${this.calls} · ${label("失败", "Failed")} ${this.failed} · ${label("取消", "Cancelled")} ${this.cancelled}`;
    if (this.calls === this.failed + this.cancelled) return [calls];
    this.latencies.sort((a, b) => a - b);
    const percentile = (p: number) => seconds(this.latencies[Math.ceil(this.latencies.length * p) - 1]);
    const average = this.samples ? (this.totalSpeed / this.samples).toFixed(1) : "—";
    return [
      calls,
      `TTFT P50 ${percentile(0.5)} · P95 ${percentile(0.95)} · ${label("平均", "Avg")} ${average} tok/s`,
      `${label("最长停顿", "Max stall")} ${seconds(this.stall)} · ${label("成功请求总耗时", "Total success time")} ${seconds(this.duration)}`,
    ];
  }
}

function summary(groups: Map<string, ModelStats>, latest?: Measurement) {
  if (!latest) return label("本次会话暂无已结束的请求", "No requests have finished in this session");
  const lines = [
    label("会话性能统计", "Session performance"),
    `${label("最近请求", "Latest")} · ${metricsLine(latest)}`,
    [
      `${label("首次思考", "First thinking")} ${seconds(latest.thinking)}`,
      `${label("首次正文", "First text")} ${seconds(latest.text)}`,
      `${label("最长停顿", "Max stall")} ${seconds(latest.stall)}`,
    ].join(" · "),
  ];
  for (const [model, stats] of groups) lines.push("", model, ...stats.lines());
  return lines.join("\n");
}

export default function metrics(pi: ExtensionAPI) {
  const groups = new Map<string, ModelStats>();
  let latest: Measurement | undefined;
  let current: Measurement | undefined;
  let started = 0;
  let awaitingRequest = false;
  let visible = true;
  let timer: ReturnType<typeof setInterval> | undefined;

  function render(ctx: ExtensionContext) {
    if (!visible) return;
    if (current) current.duration = performance.now() - started;
    const m = current ?? latest;
    const color = m?.phase === "error" ? "error" : "muted";
    ctx.ui.setStatus(key, ctx.ui.theme.fg(color, footer(m)));
  }

  function refresh(ctx: ExtensionContext) {
    clearInterval(timer);
    timer = undefined;
    if (!visible) {
      ctx.ui.setStatus(key, undefined);
      return;
    }
    render(ctx);
    if (current) timer = setInterval(() => render(ctx), 250);
  }

  pi.on("session_start", (_event, ctx) => {
    if (ctx.mode !== "tui") return;
    refresh(ctx);
  });

  // 每轮只为主请求启动计时，忽略后台缓存预热等额外请求。
  pi.on("turn_start", (_event, ctx) => {
    awaitingRequest = ctx.mode === "tui";
  });

  pi.on("before_provider_request", (_event, ctx) => {
    if (!awaitingRequest) return;
    awaitingRequest = false;
    started = performance.now();
    current = { phase: "waiting", duration: 0 };
    refresh(ctx);
  });

  pi.on("message_update", ({ assistantMessageEvent: event }, ctx) => {
    if (!current || !("delta" in event) || !event.delta) return;
    const now = performance.now() - started;
    if (current.last !== undefined) current.stall = Math.max(current.stall ?? 0, now - current.last);
    current.first ??= now;
    current.last = now;
    if (event.type === "thinking_delta") current.thinking ??= now;
    if (event.type === "text_delta") current.text ??= now;
    if (event.partial.usage.output > 0) current.output = event.partial.usage.output;
    if (current.phase !== event.type) {
      current.phase = event.type;
      render(ctx);
    }
  });

  pi.on("message_end", ({ message }, ctx) => {
    if (!current || message.role !== "assistant") return;
    const reason = message.stopReason;
    current.duration = performance.now() - started;
    current.phase = reason === "error" || reason === "aborted" ? reason : "done";
    current.output = message.usage.output > 0 ? message.usage.output : undefined;
    const model = `${message.provider}/${message.model}`;
    const stats = groups.get(model) ?? new ModelStats();
    stats.add(current);
    groups.set(model, stats);
    latest = current;
    current = undefined;
    refresh(ctx);
  });

  pi.on("agent_end", (_event, ctx) => {
    awaitingRequest = false;
    if (!current) return;
    current = undefined;
    refresh(ctx);
  });

  pi.on("session_shutdown", (_event, ctx) => {
    if (ctx.mode !== "tui") return;
    clearInterval(timer);
    awaitingRequest = false;
    current = undefined;
    latest = undefined;
    groups.clear();
    ctx.ui.setStatus(key, undefined);
  });

  pi.registerCommand("metrics", {
    description: label("查看会话性能统计，toggle 切换底栏", "Show session performance or toggle the footer"),
    getArgumentCompletions: prefix => "toggle".startsWith(prefix) ? [{ value: "toggle", label: "toggle" }] : null,
    async handler(args, ctx) {
      if (ctx.mode !== "tui") return;
      const action = args.trim();
      if (action === "toggle") {
        visible = !visible;
        refresh(ctx);
      } else if (!action) {
        ctx.ui.notify(summary(groups, latest));
      } else {
        ctx.ui.notify(label("用法 /metrics [toggle]", "Usage /metrics [toggle]"), "warning");
      }
    },
  });
}
