import { useEffect, useState } from "react";
import type { WorkflowCreatedResponse } from "./api/client";
import ProjectsView from "./features/projects/ProjectsView";
import WorkflowDetailView from "./features/workflows/WorkflowDetailView";

// Minimal hash router (#/workflows/:id) — no routing dependency yet; swap for
// a real router when views multiply (Phase 2 approvals inbox etc.).
function routeFromHash(): { view: "projects" } | { view: "workflow"; id: string } {
  const match = /^#\/workflows\/([\w-]+)$/.exec(window.location.hash);
  return match ? { view: "workflow", id: match[1] } : { view: "projects" };
}

export default function App() {
  const [route, setRoute] = useState(routeFromHash);

  useEffect(() => {
    const onHashChange = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  if (route.view === "workflow") {
    return (
      <WorkflowDetailView
        workflowId={route.id}
        onBack={() => {
          window.location.hash = "";
        }}
      />
    );
  }
  return (
    <ProjectsView
      onWorkflowCreated={(workflow: WorkflowCreatedResponse) => {
        window.location.hash = `#/workflows/${workflow.workflow_id}`;
      }}
    />
  );
}
