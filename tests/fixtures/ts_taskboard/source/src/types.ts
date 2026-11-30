export type Priority = "high" | "medium" | "low";

export type TaskStatus = "todo" | "in_progress" | "done";

export interface Task {
  id: string;
  title: string;
  priority: Priority;
  status: TaskStatus;
  dependsOn: string[];
}

export interface TaskInput {
  id: string;
  title: string;
  priority?: Priority;
  status?: TaskStatus;
  dependsOn?: string[];
}
