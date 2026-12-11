import { expect, test } from "@playwright/test";

test("landing page exposes workspace sign-in", async ({ page }) => {
  await page.goto("/");
  const signIn = page.getByTestId("nav-signin-link");
  await expect(signIn).toBeVisible();
  await expect(signIn).toHaveAttribute("href", "/sign-in");
});
