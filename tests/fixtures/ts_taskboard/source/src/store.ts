import type { Task, TaskInput, TaskStatus } from "./types.ts";

export class TaskStore {
  private readonly tasks = new Map<string, Task>();

  addTask(input: TaskInput): Task {
    if (this.tasks.has(input.id)) {
      throw new Error(`Duplicate task id: ${input.id}`);
    }
    const task: Task = {
      id: input.id,
      title: input.title,
      priority: input.priority ?? "medium",
      status: input.status ?? "todo",
      dependsOn: [...(input.dependsOn ?? [])],
    };
    this.tasks.set(task.id, task);
    return { ...task, dependsOn: [...task.dependsOn] };
  }

  getTask(id: string): Task | undefined {
    const task = this.tasks.get(id);
    return task ? { ...task, dependsOn: [...task.dependsOn] } : undefined;
  }

  listTasks(): Task[] {
    return Array.from(this.tasks.values()).map((t) => ({
      ...t,
      dependsOn: [...t.dependsOn],
    }));
  }

  updateStatus(id: string, status: TaskStatus): Task {
    const task = this.tasks.get(id);
    if (!task) {
      throw new Error(`Unknown task id: ${id}`);
    }
    task.status = status;
    return { ...task, dependsOn: [...task.dependsOn] };
  }

  removeTask(id: string): boolean {
    return this.tasks.delete(id);
  }
}
