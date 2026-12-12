import { expect, test } from "@playwright/test";

test("shows the live API status and can check it again", async ({ page }, info) => {
  const browserErrors: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") browserErrors.push(message.text());
  });
  page.on("requestfailed", (request) => {
    // React's development StrictMode aborts its first effect on purpose.
    const failure = request.failure()?.errorText;
    if (failure !== "net::ERR_ABORTED") {
      browserErrors.push(`${failure}: ${new URL(request.url()).pathname}`);
    }
  });
  page.on("response", (response) => {
    if (response.status() >= 400) {
      browserErrors.push(`HTTP ${response.status()}: ${new URL(response.url()).pathname}`);
    }
  });

  try {
    const initialResponse = page.waitForResponse("**/api/health");
    await page.goto("/");
    expect(await (await initialResponse).json()).toEqual({
      status: "ok",
      service: "Starter API",
    });
    await expect(page.getByRole("heading", { name: "Service status" })).toBeVisible();
    await expect(page.getByRole("status")).toHaveText("Starter API is healthy.");

    const refreshedResponse = page.waitForResponse("**/api/health");
    await page.getByRole("button", { name: "Check again" }).click();
    expect((await refreshedResponse).status()).toBe(200);
    await expect(page.getByRole("status")).toHaveText("Starter API is healthy.");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

    if (process.env.DEV_KIT_SCREENSHOTS === "1") {
      await page.screenshot({ path: info.outputPath("service-status.png") });
    }
    expect(browserErrors).toEqual([]);
  } finally {
    await info.attach("browser-errors", {
      contentType: "application/json",
      body: JSON.stringify(browserErrors, null, 2),
    });
  }
});

test("shows loading and empty states, then recovers from a failed request", async ({ page }) => {
  let releaseResponse: () => void = () => {};
  const waitForLoading = new Promise<void>((resolve) => {
    releaseResponse = resolve;
  });
  await page.route("**/api/health", async (route) => {
    await waitForLoading;
    await route.fulfill({ status: 204 });
  });

  try {
    await page.goto("/");
    await expect(page.getByRole("status")).toHaveText("Checking service…");
    await expect(page.getByRole("button", { name: "Check again" })).toBeDisabled();
  } finally {
    releaseResponse();
  }
  await expect(page.getByRole("status")).toHaveText("No status is available yet.");
  await page.unroute("**/api/health");
  await page.route("**/api/health", (route) => route.fulfill({ status: 503 }));

  await page.getByRole("button", { name: "Check again" }).click();
  await expect(page.getByRole("status")).toHaveText("Could not check the service. Try again.");
  await page.unroute("**/api/health");

  await page.getByRole("button", { name: "Check again" }).click();
  await expect(page.getByRole("status")).toHaveText("Starter API is healthy.");
});
