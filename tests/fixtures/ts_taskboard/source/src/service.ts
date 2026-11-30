import { TaskStore } from "./store.ts";
import type { Task, TaskInput, TaskStatus } from "./types.ts";

export class TaskService {
  readonly store: TaskStore;

  constructor(store: TaskStore = new TaskStore()) {
    this.store = store;
  }

  addTask(input: TaskInput): Task {
    return this.store.addTask(input);
  }

  getTask(id: string): Task | undefined {
    return this.store.getTask(id);
  }

  listTasks(): Task[] {
    return this.store.listTasks();
  }

  updateStatus(id: string, status: TaskStatus): Task {
    return this.store.updateStatus(id, status);
  }

  removeTask(id: string): boolean {
    return this.store.removeTask(id);
  }
}
