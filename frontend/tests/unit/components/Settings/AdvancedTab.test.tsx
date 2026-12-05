import * as TabsPrimitive from "@radix-ui/react-tabs";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AdvancedTab from "~/components/Settings/AdvancedTab";

const { mockDeleteAllDashboards, mockReloadApp, mockToastError } = vi.hoisted(() => ({
  mockDeleteAllDashboards: vi.fn(),
  mockReloadApp: vi.fn(),
  mockToastError: vi.fn(),
}));

vi.mock("~/api/dashboard.api", () => ({
  deleteAllDashboards: mockDeleteAllDashboards,
}));

vi.mock("~/lib/reloadApp", () => ({ reloadApp: mockReloadApp }));

vi.mock("sonner", () => ({
  toast: { error: mockToastError, success: vi.fn() },
}));

const renderComponent = () =>
  render(
    <TabsPrimitive.Root value="advanced">
      <AdvancedTab />
    </TabsPrimitive.Root>,
  );

describe("AdvancedTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("offers no account deletion", () => {
    renderComponent();

    expect(screen.queryByRole("button", { name: /delete account/i })).toBeNull();
    expect(screen.queryByText(/delete account/i)).toBeNull();
  });

  describe("Clear All Dashboards", () => {
    it("says nothing about logging in again", () => {
      renderComponent();

      expect(
        screen.getByText(/permanently delete all your dashboards/i),
      ).toBeInTheDocument();
      expect(screen.queryByText(/log ?in/i)).toBeNull();
    });

    it("reloads the app after the dashboards are cleared", async () => {
      const user = userEvent.setup();
      mockDeleteAllDashboards.mockResolvedValue(undefined);
      renderComponent();

      await user.click(screen.getByRole("button", { name: "Clear All Dashboards" }));

      await waitFor(() => expect(mockReloadApp).toHaveBeenCalledTimes(1));
      expect(mockToastError).not.toHaveBeenCalled();
    });

    it("shows an error toast and stays when clearing dashboards fails", async () => {
      const user = userEvent.setup();
      mockDeleteAllDashboards.mockRejectedValue(new Error("network error"));
      renderComponent();

      await user.click(screen.getByRole("button", { name: "Clear All Dashboards" }));

      await waitFor(() =>
        expect(mockToastError).toHaveBeenCalledWith(
          "Failed to clear dashboards",
          expect.objectContaining({ description: expect.any(String) }),
        ),
      );
      expect(mockReloadApp).not.toHaveBeenCalled();
    });
  });
});
