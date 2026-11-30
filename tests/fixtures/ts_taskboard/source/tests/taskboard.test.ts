import test from "node:test";
import assert from "node:assert/strict";
import { TaskService } from "../src/service.ts";

test("basic CRUD and list tasks", () => {
  const service = new TaskService();
  const created = service.addTask({ id: "t1", title: "Initialize repo", priority: "high" });
  assert.equal(created.id, "t1");
  assert.equal(created.status, "todo");
  assert.equal(created.priority, "high");

  const updated = service.updateStatus("t1", "in_progress");
  assert.equal(updated.status, "in_progress");

  const done = service.updateStatus("t1", "done");
  assert.equal(done.status, "done");
  assert.equal(service.listTasks().length, 1);

  assert.equal(service.removeTask("t1"), true);
  assert.equal(service.listTasks().length, 0);
});
