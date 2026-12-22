import {
  AssistantMessageComponent,
  type ExtensionAPI,
  type ExtensionContext,
  type Theme,
} from "@earendil-works/pi-coding-agent";
import {
  Container,
  replaceControlCharacters,
  stripTerminalSequences,
  truncateToWidth,
  type TUI,
  wrapTextWithAnsi,
} from "@earendil-works/pi-tui";

const widgetKey = "thinking-preview";
const rows = 3;
const chinese = (process.env.LANGUAGE ?? Intl.DateTimeFormat().resolvedOptions().locale).startsWith("zh");
const title = chinese ? "思考中" : "Thinking";

function elapsed(ms: number) {
  const seconds = ms < 1000 ? "<1" : Math.floor(ms / 1000);
  return chinese ? `${seconds} 秒` : `${seconds}s`;
}

// Pi 1.10 的文档容器下包含聊天容器。按消息设置标签，避免全局标签改写之前的耗时。
function currentReply(tui: TUI) {
  const document = tui.children[0];
  if (!(document instanceof Container)) return;
  const chat = document.children.at(-1);
  if (chat instanceof Container) {
    return chat.children.findLast(child => child instanceof AssistantMessageComponent);
  }
}

function previewLines(text: string, width: number, theme: Theme) {
  const prefix = theme.fg("border", " │ ");
  const contentWidth = width - 4;
  const clean = stripTerminalSequences(text).split(/\r\n?|\n/).map(replaceControlCharacters).join("\n");
  const lines = wrapTextWithAnsi(clean.trimEnd(), contentWidth).slice(-rows);
  return Array.from({ length: rows }, (_, i) => prefix + theme.fg("thinkingText", lines[i] ?? ""));
}

export default function thinkingPreview(pi: ExtensionAPI) {
  let started: number | undefined;
  let total = 0;
  let latest = "";
  let reply: AssistantMessageComponent | undefined;
  let timer: ReturnType<typeof setInterval> | undefined;

  function mount(ctx: ExtensionContext) {
    ctx.ui.setWidget(widgetKey, tui => {
      reply = currentReply(tui);
      reply?.setHiddenThinkingLabel(chinese ? "▸ 展开思考" : "▸ Show thinking");
      let body: string[] = [];
      let lastWidth = 0;
      let lastText = "";
      let duration = "";
      let showPreview = false;

      function refresh() {
        if (started === undefined) return;
        const next = elapsed(total + performance.now() - started);
        const collapsed = pi.getSettings().hideThinkingBlock === true;
        if (showPreview === collapsed && (!collapsed || (duration === next && lastText === latest))) return;
        showPreview = collapsed;
        duration = next;
        if (lastText !== latest) {
          lastText = latest;
          lastWidth = 0;
        }
        tui.requestRender();
      }

      refresh();
      timer = setInterval(refresh, 100);
      return {
        render(width) {
          if (!showPreview || width < 6) return [];
          const theme = ctx.ui.theme;
          if (width !== lastWidth) {
            body = previewLines(lastText, width, theme);
            lastWidth = width;
          }
          const heading = theme.getThinkingBorderColor(pi.getThinkingLevel())(title);
          return [truncateToWidth(` ${heading}${theme.fg("muted", " · " + duration)}`, width), ...body];
        },
        invalidate() {
          lastWidth = 0;
        },
        dispose() {
          clearInterval(timer);
        },
      };
    });
  }

  function finish(ctx: ExtensionContext) {
    if (started === undefined) return;
    if (timer) {
      total += performance.now() - started;
      const label = chinese ? `思考用时 ${elapsed(total)}` : `Thought for ${elapsed(total)}`;
      reply?.setHiddenThinkingLabel(`▸ ${label}`);
      ctx.ui.setWidget(widgetKey, undefined);
    }
    started = undefined;
    timer = undefined;
    reply = undefined;
    latest = "";
  }

  pi.on("message_update", ({ assistantMessageEvent: event }, ctx) => {
    if (ctx.mode !== "tui") return;
    if (event.type === "thinking_start" || event.type === "thinking_delta") {
      const block = event.partial.content[event.contentIndex];
      if (block?.type !== "thinking" || block.redacted) {
        finish(ctx);
        return;
      }
      started ??= performance.now();
      if (event.type === "thinking_delta") {
        // 限制每次重排的文本量，完整内容由 Pi 自己保留。
        latest = block.thinking.slice(-4096);
        if (!timer && latest.trim()) mount(ctx);
      }
    } else {
      finish(ctx);
    }
  });

  function reset(_event: unknown, ctx: ExtensionContext) {
    finish(ctx);
    total = 0;
  }

  pi.on("message_end", reset);
  pi.on("agent_end", reset);
  pi.on("session_shutdown", reset);
}
