import { useEffect, useState } from "react";

type HealthState =
  | { kind: "loading" }
  | { kind: "healthy"; service: string }
  | { kind: "empty" }
  | { kind: "error" };

function parseHealth(value: unknown): HealthState {
  if (
    typeof value === "object" &&
    value !== null &&
    "status" in value &&
    value.status === "ok" &&
    "service" in value &&
    typeof value.service === "string" &&
    value.service.trim().length > 0
  ) {
    return { kind: "healthy", service: value.service };
  }
  return { kind: "error" };
}

function statusMessage(health: HealthState): string {
  switch (health.kind) {
    case "loading":
      return "Checking service…";
    case "healthy":
      return `${health.service} is healthy.`;
    case "empty":
      return "No status is available yet.";
    case "error":
      return "Could not check the service. Try again.";
  }
}

export function App() {
  const [health, setHealth] = useState<HealthState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    async function checkHealth() {
      try {
        const response = await fetch(import.meta.env.VITE_HEALTH_URL, {
          signal: request.signal,
          cache: "no-store",
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const next =
          response.status === 204
            ? { kind: "empty" as const }
            : parseHealth(await response.json());
        if (!request.signal.aborted) setHealth(next);
      } catch {
        if (!request.signal.aborted) setHealth({ kind: "error" });
      }
    }

    void checkHealth();
    return () => request.abort();
  }, [attempt]);

  return (
    <main>
      <h1>Service status</h1>
      <p role="status">{statusMessage(health)}</p>
      <button
        type="button"
        disabled={health.kind === "loading"}
        onClick={() => {
          setHealth({ kind: "loading" });
          setAttempt((previous) => previous + 1);
        }}
      >
        Check again
      </button>
    </main>
  );
}
