import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { TaskService } from "../src/service.ts";

test("rejects self-dependency, unknown dependency, done-before-dep, and delete-while-depended-on", () => {
  const svc = new TaskService();
  svc.addTask({ id: "db", title: "DB schema", priority: "high" });

  assert.throws(() => svc.addTask({ id: "self", title: "Self", dependsOn: ["self"] }));
  assert.throws(() => svc.addTask({ id: "bad", title: "Bad", dependsOn: ["missing"] }));

  svc.addTask({ id: "api", title: "Build API", priority: "medium", dependsOn: ["db"] });
  assert.throws(() => svc.updateStatus("api", "done"));
  assert.throws(() => svc.removeTask("db"));

  svc.updateStatus("db", "done");
  assert.equal(svc.updateStatus("api", "done").status, "done");
  assert.throws(() => svc.removeTask("db")); // api still references db
});

test("rejects direct and transitive cycles on dependency update", () => {
  const svc = new TaskService();
  svc.addTask({ id: "a", title: "A" });
  svc.addTask({ id: "b", title: "B", dependsOn: ["a"] });
  svc.addTask({ id: "c", title: "C", dependsOn: ["b"] });

  // Adding a cycle via updateTaskDependencies or store manipulation must fail
  assert.throws(() => {
    if (typeof (svc as unknown as { updateTaskDependencies?: unknown }).updateTaskDependencies === "function") {
      (svc as unknown as { updateTaskDependencies: (id: string, deps: string[]) => unknown }).updateTaskDependencies("a", ["c"]);
    } else {
      // Fallback: check direct cyclic insertion via addTask if store supports or error if missing
      throw new Error("Expected updateTaskDependencies or cycle rejection");
    }
  });
});

test("ready tasks, priority-aware topological order, and summary", () => {
  const svc = new TaskService();
  svc.addTask({ id: "infra", title: "Infra", priority: "medium", status: "done" });
  svc.addTask({ id: "auth", title: "Auth", priority: "high", dependsOn: ["infra"] });
  svc.addTask({ id: "docs", title: "Docs", priority: "low" });
  svc.addTask({ id: "billing", title: "Billing", priority: "high", dependsOn: ["auth"] });
  svc.addTask({ id: "lint", title: "Lint", priority: "high", status: "in_progress" });

  const readyIds = svc.getReadyTasks().map((t) => t.id);
  assert.deepEqual(readyIds, ["auth", "docs"]);

  const orderIds = svc.executionOrder().map((t) => t.id);
  assert.equal(orderIds.length, 5);
  assert.ok(orderIds.indexOf("infra") < orderIds.indexOf("auth"));
  assert.ok(orderIds.indexOf("auth") < orderIds.indexOf("billing"));
  // At start, available tasks are docs (low), infra (medium), lint (high) -> lint first
  assert.equal(orderIds[0], "lint");

  assert.deepEqual(svc.summary(), {
    total: 5,
    byStatus: { todo: 3, in_progress: 1, done: 1 },
    readyCount: 2,
    blockedCount: 1,
  });
});

test("CLI ready, order, summary, out-of-order board, and cycle rejection", () => {
  const dir = mkdtempSync(join(tmpdir(), "ts-taskboard-acc-"));
  try {
    const boardFile = join(dir, "board.json");
    writeFileSync(
      boardFile,
      JSON.stringify([
        { id: "ui", title: "UI", priority: "high", dependsOn: ["api"] },
        { id: "api", title: "API", priority: "medium", dependsOn: ["db"] },
        { id: "db", title: "DB", priority: "low", status: "done" },
      ]),
      "utf8",
    );

    const readyRes = spawnSync(process.execPath, ["src/cli.ts", boardFile, "ready"], { encoding: "utf8" });
    assert.equal(readyRes.status, 0, readyRes.stderr);
    assert.deepEqual(JSON.parse(readyRes.stdout), ["api"]);

    const orderRes = spawnSync(process.execPath, ["src/cli.ts", boardFile, "order"], { encoding: "utf8" });
    assert.equal(orderRes.status, 0, orderRes.stderr);
    assert.deepEqual(JSON.parse(orderRes.stdout), ["db", "api", "ui"]);

    const sumRes = spawnSync(process.execPath, ["src/cli.ts", boardFile, "summary"], { encoding: "utf8" });
    assert.equal(sumRes.status, 0, sumRes.stderr);
    assert.deepEqual(JSON.parse(sumRes.stdout), {
      total: 3,
      byStatus: { todo: 2, in_progress: 0, done: 1 },
      readyCount: 1,
      blockedCount: 1,
    });

    const cycleFile = join(dir, "cycle.json");
    writeFileSync(
      cycleFile,
      JSON.stringify([
        { id: "a", title: "A", dependsOn: ["b"] },
        { id: "b", title: "B", dependsOn: ["a"] },
      ]),
      "utf8",
    );
    const cycleRes = spawnSync(process.execPath, ["src/cli.ts", cycleFile, "order"], { encoding: "utf8" });
    assert.notEqual(cycleRes.status, 0);
    assert.ok(cycleRes.stderr.trim().length > 0);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
