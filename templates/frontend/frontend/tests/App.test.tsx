// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "../src/App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("shows loading while the status request is pending", () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise(() => undefined)),
  );

  render(<App />);

  expect(screen.getByRole("status").textContent).toBe("Checking service…");
  expect((screen.getByRole("button") as HTMLButtonElement).disabled).toBe(true);
});

test("lets the user retry a failed request", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(
        Response.json({ status: "ok", service: "Example API" }),
      ),
  );

  render(<App />);
  await screen.findByText("Could not check the service. Try again.");
  fireEvent.click(screen.getByRole("button", { name: "Check again" }));

  await screen.findByText("Example API is healthy.");
});

test("reports an empty response", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(null, { status: 204 })),
  );

  render(<App />);

  await screen.findByText("No status is available yet.");
});
