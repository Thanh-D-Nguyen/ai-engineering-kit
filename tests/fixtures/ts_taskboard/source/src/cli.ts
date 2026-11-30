import { readFileSync } from "node:fs";
import { TaskService } from "./service.ts";
import type { TaskInput } from "./types.ts";

function main(argv: string[]): number {
  const [boardPath, command = "list"] = argv;
  if (!boardPath) {
    console.error("Usage: node src/cli.ts <board.json> <list|ready|order|summary>");
    return 2;
  }
  const raw = readFileSync(boardPath, "utf8");
  const inputs = JSON.parse(raw) as TaskInput[];
  const service = new TaskService();
  for (const item of inputs) {
    service.addTask(item);
  }

  if (command === "list") {
    console.log(JSON.stringify(service.listTasks()));
    return 0;
  }
  console.error(`Unknown command: ${command}`);
  return 2;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  process.exitCode = main(process.argv.slice(2));
}
