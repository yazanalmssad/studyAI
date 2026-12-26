import type { Link, Root, Text } from "mdast";

import type { ChatMessage, ChatSource } from "../services/api.ts";

export interface NumberedChatSource {
  id: string;
  label: string;
  legacyLabel?: string;
  source: ChatSource;
}

export function numberChatSources(message: ChatMessage): NumberedChatSource[] {
  let pdf = 0;
  let web = 0;
  return message.sources.map((source) => {
    const isWeb = source.type === "web";
    const number = isWeb ? ++web : ++pdf;
    return {
      id: `chat-${message.chat_id}-message-${message.id}-${isWeb ? "web" : "pdf"}-${number}`,
      label: `${isWeb ? "Web" : "PDF"} ${number}`,
      legacyLabel: isWeb ? undefined : `Quelle ${number}`,
      source,
    };
  });
}

export function safeSourceUrl(value: string): URL | null {
  try {
    const url = new URL(value);
    return (url.protocol === "https:" || url.protocol === "http:") && !url.username && !url.password
      ? url
      : null;
  } catch {
    return null;
  }
}

const reference = /\[((?:PDF|Web|Quelle) [1-9]\d*)\]/g;

function linkCitations(text: Text, targets: ReadonlyMap<string, string>): (Text | Link)[] {
  const nodes: (Text | Link)[] = [];
  let cursor = 0;
  for (const match of text.value.matchAll(reference)) {
    const target = targets.get(match[1]);
    if (!target) continue;
    if (cursor < match.index) nodes.push({ type: "text", value: text.value.slice(cursor, match.index) });
    nodes.push({
      type: "link",
      url: `#${target}`,
      children: [{ type: "text", value: match[0] }],
    });
    cursor = match.index + match[0].length;
  }
  if (!nodes.length) return [text];
  if (cursor < text.value.length) nodes.push({ type: "text", value: text.value.slice(cursor) });
  return nodes;
}

export function remarkChatCitations(sources: NumberedChatSource[]) {
  const targets = new Map<string, string>();
  for (const source of sources) {
    targets.set(source.label, source.id);
    if (source.legacyLabel) targets.set(source.legacyLabel, source.id);
  }

  // Im Markdown-Baum nur Textknoten ersetzen. Code, HTML und bestehende
  // Links bleiben erhalten, auch wenn sie wie ein Quellenmarker aussehen.
  return function transform(tree: Root) {
    function visit(node: Root["children"][number] | Root | Text | Link) {
      if (node.type === "link" || node.type === "linkReference" || node.type === "definition") return;
      if (!("children" in node)) return;
      const children = node.children as (Root["children"][number] | Text | Link)[];
      for (let i = 0; i < children.length; i++) {
        const child = children[i];
        if (child.type === "text") {
          const replacement = linkCitations(child, targets);
          children.splice(i, 1, ...replacement);
          i += replacement.length - 1;
        } else {
          visit(child);
        }
      }
    }
    visit(tree);
  };
}
