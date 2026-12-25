#!/usr/bin/env node
/**
 * K-SpecHub stdio ↔ remote MCP bridge.
 *
 * 원격 Streamable-HTTP MCP(기본 https://kspechub-5usd.onrender.com/mcp)를
 * stdio MCP 클라이언트(Claude Desktop, Cursor, VS Code, Gemini CLI 등)에서
 * `npx -y kspechub-mcp` 한 줄로 쓰게 해 주는 경량 브리지.
 *
 * 환경변수:
 *   KSPEC_HUB_URL   원격 MCP 엔드포인트 (기본: https://kspechub-5usd.onrender.com/mcp)
 *   KSPEC_DEBUG=1   디버그 로그를 stderr 로 출력
 *
 * Node 18+ 내장 fetch 만 사용(의존성 0). stdout 에는 JSON-RPC 응답 한 줄만 쓴다.
 */

"use strict";

const readline = require("node:readline");

const REMOTE = process.env.KSPEC_HUB_URL || "https://kspechub-5usd.onrender.com/mcp";
const DEBUG = process.env.KSPEC_DEBUG === "1";

function debug(...args) {
  if (DEBUG) console.error("[kspechub-mcp]", ...args);
}

function writeMessage(obj) {
  process.stdout.write(JSON.stringify(obj) + "\n");
}

function parseBody(text, contentType) {
  const ct = (contentType || "").toLowerCase();
  if (ct.includes("text/event-stream")) {
    // 일부 프록시가 SSE 로 감싸 보내는 경우 "data:" 줄만 모아 JSON 으로 파싱
    const out = [];
    for (const line of text.split(/\r?\n/)) {
      if (line.startsWith("data:")) {
        const payload = line.slice(5).trim();
        if (payload && payload !== "[DONE]") {
          try {
            out.push(JSON.parse(payload));
          } catch (_) {
            /* ignore malformed event */
          }
        }
      }
    }
    return out;
  }
  if (!text) return null;
  return JSON.parse(text);
}

async function forward(message) {
  const res = await fetch(REMOTE, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      "User-Agent": "kspechub-mcp-bridge/0.1.0",
    },
    body: JSON.stringify(message),
  });
  if (res.status === 202 || res.status === 204) return null;
  const text = await res.text();
  if (!res.ok) {
    debug("remote HTTP", res.status, text.slice(0, 200));
    // JSON-RPC 오류로 감싸 반환(요청에 id 가 있을 때만)
    if (message && !Array.isArray(message) && message.id !== undefined) {
      return {
        jsonrpc: "2.0",
        id: message.id,
        error: { code: -32603, message: `remote MCP error: HTTP ${res.status}` },
      };
    }
    return null;
  }
  return parseBody(text, res.headers.get("content-type"));
}

async function handleLine(line) {
  const trimmed = line.trim();
  if (!trimmed) return;
  let message;
  try {
    message = JSON.parse(trimmed);
  } catch (_) {
    writeMessage({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } });
    return;
  }
  try {
    const response = await forward(message);
    if (response === null || response === undefined) return;
    if (Array.isArray(response)) {
      for (const item of response) writeMessage(item);
    } else {
      writeMessage(response);
    }
  } catch (err) {
    debug("forward failed:", err && err.stack ? err.stack : String(err));
    const id = message && !Array.isArray(message) && message.id !== undefined ? message.id : null;
    if (id !== null) {
      writeMessage({
        jsonrpc: "2.0",
        id,
        error: { code: -32603, message: `kspechub bridge error: ${String(err && err.message ? err.message : err)}` },
      });
    }
  }
}

function main() {
  debug("bridging stdio →", REMOTE);
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  rl.on("line", (line) => {
    // 순서 보장을 위해 직렬 처리
    queue = queue.then(() => handleLine(line)).catch((err) => debug("queue error:", err));
  });
  rl.on("close", () => {
    queue.finally(() => process.exit(0));
  });
}

let queue = Promise.resolve();
main();
