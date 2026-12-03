import { expect, test } from "@playwright/test";

test("imports a real demo snapshot and reviews a patch from the architecture inspector", async ({
  page,
  request,
}, testInfo) => {
  let id: string | undefined;
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  try {
    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: "Architecture", exact: true }),
    ).toBeVisible();
    await page
      .getByRole("complementary", { name: "Workspace navigation" })
      .getByRole("button", { name: "Import repository" })
      .click();
    const dialog = page.getByRole("dialog", { name: "Import repository" });
    await dialog.getByRole("button", { name: "Demo", exact: true }).click();
    const ingestion = page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/projects") &&
        response.request().method() === "POST",
    );
    await dialog.getByRole("button", { name: "Import and analyze" }).click();
    const response = await ingestion;
    expect(response.status()).toBe(201);
    id = (await response.json()).id;
    await expect(page.getByText("12 JavaScript files")).toBeVisible();

    const graph = page.locator(".react-flow");
    const file = graph.locator('[data-id="src/utils/reference.js"]');
    await expect(file).toBeVisible();
    await file.click();
    await expect(file.locator(".module-node")).toHaveCSS(
      "background-color",
      "rgb(173, 38, 59)",
    );
    await expect(file.getByText("high risk")).toBeVisible();
    const mediumRisk = graph.locator('[data-id="src/utils/pricing.js"]');
    await expect(mediumRisk.locator(".module-node")).toHaveCSS(
      "background-color",
      "rgb(248, 213, 105)",
    );
    await expect(mediumRisk.getByText("medium risk")).toBeVisible();
    const inspector = page.getByRole("complementary", {
      name: "File inspector",
    });
    await expect(
      inspector.getByRole("heading", { name: "reference.js" }),
    ).toBeVisible();
    await expect(inspector.getByText("Transitive dependents")).toBeVisible();
    await expect(
      inspector.getByText("new Buffer", { exact: false }),
    ).toBeVisible();
    await page.screenshot({
      path: testInfo.outputPath("architecture-desktop.png"),
      animations: "disabled",
    });

    await page.getByRole("button", { name: "Impact", exact: true }).click();
    await expect(graph.locator(".tone-impact")).not.toHaveCount(0);
    await page.getByRole("button", { name: "Module groups" }).click();
    await page.getByLabel("Collapse src/utils").check();
    await expect(graph.locator('[data-id="group:src/utils"]')).toBeVisible();
    await page.getByRole("button", { name: "Module groups" }).click();
    await page.getByRole("textbox", { name: "Search files" }).fill("reference");
    await expect(graph.locator(".react-flow__node")).toHaveCount(1);
    await page.getByRole("textbox", { name: "Search files" }).clear();
    await page
      .getByRole("combobox", { name: "Filter by severity" })
      .selectOption("high");
    await expect(graph.locator(".react-flow__node")).toHaveCount(1);
    await page
      .getByRole("combobox", { name: "Filter by severity" })
      .selectOption("all");

    await inspector.getByRole("button", { name: "Findings 1" }).click();
    await inspector
      .getByRole("button", { name: /Deprecated Buffer constructor/ })
      .click();
    await expect(
      inspector.getByRole("heading", { name: "Deprecated Buffer constructor" }),
    ).toBeVisible();
    await inspector.getByRole("button", { name: "View line" }).click();
    await expect(
      page.getByRole("dialog").locator(".monaco-editor"),
    ).toBeVisible();
    await page.getByRole("button", { name: "Close dialog" }).click();
    await inspector.getByRole("button", { name: "Plan modernization" }).click();
    await page.getByRole("button", { name: "Use demo recipe" }).click();
    await expect(
      page
        .getByRole("heading", { name: "Modernization plan", exact: true })
        .first(),
    ).toBeVisible();
    await page.getByRole("button", { name: "Approve plan" }).click();
    await expect(
      page.getByRole("heading", { name: "Patch review" }),
    ).toBeVisible();
    await expect(page.locator(".monaco-diff-editor")).toBeVisible();
    await expect(
      page.locator(".monaco-diff-editor .line-insert, .monaco-diff-editor .char-insert"),
    ).not.toHaveCount(0);
    await page.screenshot({
      path: testInfo.outputPath("patch-side-by-side.png"),
      animations: "disabled",
    });
    await page.getByRole("button", { name: "Unified diff" }).click();
    await expect(page.locator(".unified")).toContainText("Buffer.from('ORD:')");
    const lines = page.locator(".unified span");
    const firstLine = await lines.nth(0).boundingBox();
    const secondLine = await lines.nth(1).boundingBox();
    expect(secondLine!.y).toBeGreaterThan(firstLine!.y);
    const settings = await (await request.get("/api/settings")).json();
    if (!settings.docker)
      await expect(
        page.getByRole("button", { name: "Apply and verify" }),
      ).toBeDisabled();
    await page.screenshot({
      path: testInfo.outputPath("patch-review.png"),
      animations: "disabled",
    });
    expect(pageErrors).toEqual([]);
  } finally {
    if (id) await request.delete("/api/projects/" + id);
  }
});

test("settings exposes runtime availability and the workspace reflows on mobile", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 400, height: 820 });
  await page.goto("/");
  await page.getByRole("button", { name: "Runtime settings" }).click();
  await expect(
    page.getByRole("heading", { name: "Runtime connections" }),
  ).toBeVisible();
  await expect(page.getByText("Checking the configured model.")).toHaveCount(
    0,
  );
  await page.getByRole("button", { name: "Use dark mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    400,
  );
  await page.screenshot({
    path: testInfo.outputPath("settings-mobile-dark.png"),
    animations: "disabled",
  });
});
