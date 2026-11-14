/**
 * Typed API client. Response types mirror backend Pydantic schemas
 * (docs/REPO_STRUCTURE.md boundary rule). Regenerate/mirror on schema change.
 */

export interface DependencyStatus {
  name: string;
  ok: boolean;
  detail: string | null;
}

export interface HealthResponse {
  status: string;
  environment: string;
  version: string;
  dependencies: DependencyStatus[];
}

export interface ReadinessResponse {
  status: string;
  checks: Record<string, { ok: boolean; detail: string | null }>;
}

export interface ProjectRead {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectList {
  items: ProjectRead[];
  total: number;
}

export interface ProjectCreate {
  name: string;
  description?: string | null;
}

class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  readiness: () => request<ReadinessResponse>("/api/health/ready"),
  listProjects: () => request<ProjectList>("/api/projects"),
  createProject: (data: ProjectCreate) =>
    request<ProjectRead>("/api/projects", {
      method: "POST",
      body: JSON.stringify(data),
    }),
};
