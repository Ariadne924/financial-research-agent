import { FileBlob, SpreadsheetFile } from "file:///C:/Users/Lenovo/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs";

const workbookPath = process.argv[2];
if (!workbookPath) {
  throw new Error("Usage: node tools/finalize_model_workbook.mjs <workbook.xlsx>");
}

const input = await FileBlob.load(workbookPath);
const workbook = await SpreadsheetFile.importXlsx(input);
workbook.worksheets.getItem("Cover").getRange("B7").values = [["2026-08-31"]];
workbook.worksheets.getItem("Income Statement").getRange("B24:D24").values = [[6.5312, 6.5312, 6.5312]];
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(workbookPath);
