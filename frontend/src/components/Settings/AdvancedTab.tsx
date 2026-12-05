import { Content } from "@radix-ui/react-tabs";
import { useCallback, useState } from "react";
import { toast } from "sonner";
import { deleteAllDashboards } from "~/api/dashboard.api";
import { Button } from "~/components/ds/atoms/Button";
import { reloadApp } from "~/lib/reloadApp";

// Access and sign-in are the deployment admin's, in the dashboard: this tab
// offers no account deletion, and clearing dashboards signs nobody out.
export default function AdvancedTab() {
  const [isClearing, setIsClearing] = useState(false);

  const clearAllDashboards = useCallback(async () => {
    setIsClearing(true);
    try {
      await deleteAllDashboards();
      reloadApp();
    } catch {
      toast.error("Failed to clear dashboards", {
        description: "Your dashboards were not deleted. Please try again.",
      });
    } finally {
      setIsClearing(false);
    }
  }, []);

  return (
    <Content className="mt-5 text-xs" value="advanced">
      <div className="flex gap-4 flex-col">
        <div className="flex flex-col gap-5 bg-general-bg-primary rounded-md p-4 py-5">
          <p className="body-md-medium text-alert-error">Danger Zone</p>

          <div className="flex flex-col gap-3">
            <div className="flex flex-col gap-1.5">
              <p className="body-sm-medium text-ds-text-heading">Delete Dashboards</p>
              <p className="body-xs-regular text-ds-text-body">
                By selecting this option, you will permanently delete all your
                dashboards.
                <br />
                This action is not reversible.
              </p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              className="w-fit"
              loading={isClearing}
              onClick={clearAllDashboards}
            >
              Clear All Dashboards
            </Button>
          </div>
        </div>
      </div>
    </Content>
  );
}
