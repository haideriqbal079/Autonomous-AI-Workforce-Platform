/**
 * Live workflow event stream (mirrors the WebSocket contract in
 * app/api/workflows.py): audit replay arrives first, then live pub/sub
 * messages; both share one envelope shape and are deduped by event id.
 * Reconnects a bounded number of times if the socket drops before a
 * terminal event (e.g. API restart mid-run).
 */
import { useEffect, useRef, useState } from "react";
import {
  AUTH_UNAUTHORIZED_EVENT,
  workflowEventsUrl,
  type WorkflowEventMessage,
} from "../../api/client";

const TERMINAL_EVENTS = new Set(["research_completed", "research_failed"]);
const MAX_RECONNECTS = 5;

export type StreamStatus = "connecting" | "open" | "closed" | "reconnecting";

interface StreamState {
  events: WorkflowEventMessage[];
  status: StreamStatus;
  terminal: boolean;
}

export function useWorkflowEvents(workflowId: string): StreamState {
  const [state, setState] = useState<StreamState>({ events: [], status: "connecting", terminal: false });
  const seen = useRef<Set<string>>(new Set());

  useEffect(() => {
    seen.current = new Set();
    setState({ events: [], status: "connecting", terminal: false });

    let socket: WebSocket | null = null;
    let retries = 0;
    let disposed = false;

    function connect(): void {
      if (disposed) return;
      setState((s) => ({ ...s, status: retries === 0 ? "connecting" : "reconnecting" }));
      socket = new WebSocket(workflowEventsUrl(workflowId));

      socket.onopen = () => setState((s) => ({ ...s, status: "open" }));
      socket.onmessage = (message) => {
        let event: WorkflowEventMessage;
        try {
          event = JSON.parse(message.data as string) as WorkflowEventMessage;
        } catch {
          return;
        }
        if (seen.current.has(event.id)) return;
        seen.current.add(event.id);
        const terminal = TERMINAL_EVENTS.has(event.event_type);
        setState((s) => ({ events: [...s.events, event], status: "open", terminal }));
      };
      socket.onclose = (event) => {
        if (disposed) return;
        // 4401: authentication failed/expired. 4404: workflow not found or not
        // visible to this user. Neither is recoverable by reconnecting.
        if (event.code === 4401) {
          window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT));
          setState((s) => ({ ...s, status: "closed" }));
          return;
        }
        if (event.code === 4404) {
          setState((s) => ({ ...s, status: "closed" }));
          return;
        }
        setState((s) => {
          if (s.terminal) return { ...s, status: "closed" };
          if (retries < MAX_RECONNECTS) {
            retries += 1;
            window.setTimeout(connect, 1000 * retries);
            return { ...s, status: "reconnecting" };
          }
          return { ...s, status: "closed" };
        });
      };
    }

    connect();
    return () => {
      disposed = true;
      socket?.close();
    };
  }, [workflowId]);

  return state;
}
