import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const [, , inputPath, outputPath, previewPath] = process.argv;
if (!inputPath || !outputPath) throw new Error("Usage: node build_excel.mjs input.json output.xlsx [preview.png]");
const payload = JSON.parse(await fs.readFile(inputPath, "utf8"));
const applications = payload.applications || [];
const events = payload.events || [];
const runs = payload.runs || [];
const profile = payload.profile || {};

const workbook = Workbook.create();
const summary = workbook.worksheets.add("Summary");
const profileSheet = workbook.worksheets.add("Resume Profile");
const applicationSheet = workbook.worksheets.add("Applications");
const eventSheet = workbook.worksheets.add("Run Activity");
const runSheet = workbook.worksheets.add("Runs");
for (const sheet of [summary, profileSheet, applicationSheet, eventSheet, runSheet]) sheet.showGridLines = false;

const navy = "#10213F", blue = "#2563EB", pale = "#EAF1FF", line = "#DDE4EE", green = "#DCFCE7", amber = "#FEF3C7";

summary.getRange("A1:H2").merge();
summary.getRange("A1").values = [["ApplyPilot · Application Intelligence"]];
summary.getRange("A1:H2").format = { fill: navy, font: { color: "#FFFFFF", bold: true, size: 20 }, verticalAlignment: "center" };
summary.getRange("A3:H3").merge();
summary.getRange("A3").values = [[`Generated locally · ${payload.generated_at || ""}`]];
summary.getRange("A3:H3").format = { fill: navy, font: { color: "#AFC5EC", italic: true, size: 10 } };
summary.getRange("A5:B5").merge(); summary.getRange("D5:E5").merge(); summary.getRange("G5:H5").merge();
summary.getRange("A5").values = [["TOTAL JOBS"]]; summary.getRange("D5").values = [["SUBMITTED"]]; summary.getRange("G5").values = [["AVG. MATCH"]];
summary.getRange("A6:B7").merge(); summary.getRange("D6:E7").merge(); summary.getRange("G6:H7").merge();
summary.getRange("A6").formulas = [["=COUNTA('Applications'!$B$2:$B$5001)"]];
summary.getRange("D6").formulas = [["=COUNTIF('Applications'!$H$2:$H$5001,\"submitted\")"]];
summary.getRange("G6").formulas = [["=IFERROR(AVERAGE('Applications'!$G$2:$G$5001),0)"]];
for (const rangeName of ["A5:B5", "D5:E5", "G5:H5"]) summary.getRange(rangeName).format = { fill: pale, font: { color: blue, bold: true, size: 9 }, horizontalAlignment: "center" };
for (const rangeName of ["A6:B7", "D6:E7", "G6:H7"]) summary.getRange(rangeName).format = { fill: "#FFFFFF", font: { color: navy, bold: true, size: 24 }, horizontalAlignment: "center", verticalAlignment: "center", borders: { preset: "outside", style: "thin", color: line } };
summary.getRange("G6:H7").format.numberFormat = "0\"%\"";
summary.getRange("A10:B16").values = [
  ["Status", "Count"], ["Submitted", null], ["Ready for review", null], ["Skipped", null], ["Needs manual answer", null], ["No Easy Apply", null], ["Other", null],
];
summary.getRange("B11").formulas = [["=COUNTIF('Applications'!$H$2:$H$5001,\"submitted\")"]];
summary.getRange("B12").formulas = [["=COUNTIF('Applications'!$H$2:$H$5001,\"ready_for_review\")"]];
summary.getRange("B13").formulas = [["=COUNTIF('Applications'!$H$2:$H$5001,\"skipped\")"]];
summary.getRange("B14").formulas = [["=COUNTIF('Applications'!$H$2:$H$5001,\"needs_manual_answer\")"]];
summary.getRange("B15").formulas = [["=COUNTIF('Applications'!$H$2:$H$5001,\"no_easy_apply\")"]];
summary.getRange("B16").formulas = [["=MAX(0,$A$6-SUM($B$11:$B$15))"]];
summary.getRange("A10:B10").format = { fill: navy, font: { color: "#FFFFFF", bold: true } };
summary.getRange("A11:B16").format = { borders: { insideHorizontal: { style: "thin", color: line } } };
summary.getRange("A19:H20").merge();
summary.getRange("A19").values = [["This workbook is generated from your local ApplyPilot SQLite history. Use the Applications sheet filters to audit every job and open its LinkedIn URL."]];
summary.getRange("A19:H20").format = { fill: "#F8FAFC", font: { color: "#64748B", size: 10 }, wrapText: true, verticalAlignment: "center" };
summary.getRange("A:H").format.columnWidth = 14;
summary.getRange("A:A").format.columnWidth = 24;
summary.getRange("B:B").format.columnWidth = 12;
summary.freezePanes.freezeRows(3);

profileSheet.getRange("A1:B2").merge();
profileSheet.getRange("A1").values = [["Resume-derived Candidate Profile"]];
profileSheet.getRange("A1:B2").format = { fill: navy, font: { color: "#FFFFFF", bold: true, size: 18 }, verticalAlignment: "center" };
const profileRows = [
  ["Field", "Extracted value"],
  ["Name", profile.name || ""],
  ["Headline", profile.headline || ""],
  ["Email", profile.email || ""],
  ["Phone", profile.phone || ""],
  ["Location", profile.location || ""],
  ["Experience", profile.years_of_experience || ""],
  ["Current company", profile.current_company || ""],
  ["Recommended roles", (profile.recommended_roles || []).join(", ")],
  ["Skills", (profile.skills || []).join(", ")],
  ["Summary", profile.summary || ""],
];
profileSheet.getRangeByIndexes(3, 0, profileRows.length, 2).values = profileRows;
profileSheet.getRange("A4:B4").format = { fill: pale, font: { color: blue, bold: true } };
profileSheet.getRange(`A5:A${profileRows.length + 3}`).format.font = { bold: true, color: navy };
profileSheet.getRange(`A4:B${profileRows.length + 3}`).format.borders = { insideHorizontal: { style: "thin", color: line } };
profileSheet.getRange("A:A").format.columnWidth = 22;
profileSheet.getRange("B:B").format.columnWidth = 82;
profileSheet.getRange(`B5:B${profileRows.length + 3}`).format.wrapText = true;
profileSheet.getRange(`A${profileRows.length + 3}:B${profileRows.length + 3}`).format.rowHeight = 72;
profileSheet.freezePanes.freezeRows(4);

const appHeaders = ["Run ID", "Job ID", "Job Title", "Company", "Location", "Search Keywords", "Match Score", "Status", "Matched Keywords", "Notes", "LinkedIn URL", "First Seen", "Last Updated", "Description"];
const appRows = applications.map((item) => [
  item.run_id ?? "", String(item.job_id || ""), item.title || "", item.company || "", item.location || "", item.search_keywords || "",
  Number(item.score || 0), item.status || "", item.matched_keywords || "", item.note || "", item.url || "", item.created_at || "", item.updated_at || "", item.description || "",
]);
applicationSheet.getRangeByIndexes(0, 0, 1, appHeaders.length).values = [appHeaders];
if (appRows.length) applicationSheet.getRangeByIndexes(1, 0, appRows.length, appHeaders.length).values = appRows;
const appEnd = Math.max(2, appRows.length + 1);
const appTable = applicationSheet.tables.add(`A1:N${appEnd}`, true, "ApplicationsTable");
appTable.style = "TableStyleMedium2"; appTable.showFilterButton = true;
applicationSheet.getRange("A1:N1").format = { fill: navy, font: { color: "#FFFFFF", bold: true }, rowHeight: 28 };
applicationSheet.getRange(`G2:G${appEnd}`).format.numberFormat = "0\"%\"";
applicationSheet.getRange(`G2:G${appEnd}`).conditionalFormats.add("colorScale", { colors: ["#FEE2E2", amber, green], thresholds: ["min", "50%", "max"] });
applicationSheet.getRange(`H2:H${appEnd}`).conditionalFormats.add("containsText", { text: "submitted", format: { fill: green, font: { color: "#166534", bold: true } } });
applicationSheet.getRange(`H2:H${appEnd}`).conditionalFormats.add("containsText", { text: "ready_for_review", format: { fill: pale, font: { color: blue, bold: true } } });
applicationSheet.freezePanes.freezeRows(1); applicationSheet.freezePanes.freezeColumns(2);
const appWidths = [9,14,26,22,18,20,12,18,22,32,36,18,18,52];
appWidths.forEach((width, index) => applicationSheet.getRangeByIndexes(0,index,appEnd,1).format.columnWidth = width);
applicationSheet.getRange(`I2:N${appEnd}`).format.wrapText = true;

const eventHeaders = ["Event ID", "Run ID", "Job ID", "Job Title", "Company", "Location", "Search Keywords", "Match Score", "Status", "Matched Keywords", "Notes", "LinkedIn URL", "Processed At", "Description"];
const eventRows = events.map((item) => [
  item.id ?? "", item.run_id ?? "", String(item.job_id || ""), item.title || "", item.company || "", item.location || "", item.search_keywords || "",
  Number(item.score || 0), item.status || "", item.matched_keywords || "", item.note || "", item.url || "", item.created_at || "", item.description || "",
]);
eventSheet.getRangeByIndexes(0, 0, 1, eventHeaders.length).values = [eventHeaders];
if (eventRows.length) eventSheet.getRangeByIndexes(1, 0, eventRows.length, eventHeaders.length).values = eventRows;
const eventEnd = Math.max(2, eventRows.length + 1);
const eventTable = eventSheet.tables.add(`A1:N${eventEnd}`, true, "RunActivityTable");
eventTable.style = "TableStyleMedium2"; eventTable.showFilterButton = true;
eventSheet.getRange("A1:N1").format = { fill: navy, font: { color: "#FFFFFF", bold: true }, rowHeight: 28 };
eventSheet.getRange(`H2:H${eventEnd}`).format.numberFormat = "0\"%\"";
eventSheet.getRange(`H2:H${eventEnd}`).conditionalFormats.add("colorScale", { colors: ["#FEE2E2", amber, green], thresholds: ["min", "50%", "max"] });
eventSheet.freezePanes.freezeRows(1); eventSheet.freezePanes.freezeColumns(3);
[10,9,14,26,22,18,20,12,18,22,32,36,18,52].forEach((width,index) => eventSheet.getRangeByIndexes(0,index,eventEnd,1).format.columnWidth = width);
eventSheet.getRange(`J2:N${eventEnd}`).format.wrapText = true;

const runHeaders = ["Run ID", "Profile", "Mode", "Status", "Processed", "Matched", "Submitted", "Started", "Finished", "Message"];
const runRows = runs.map((run) => [run.id, run.profile_name || "", run.mode || "", run.status || "", run.processed_count || 0, run.matched_count || 0, run.submitted_count || 0, run.started_at || "", run.finished_at || "", run.message || ""]);
runSheet.getRangeByIndexes(0, 0, 1, runHeaders.length).values = [runHeaders];
if (runRows.length) runSheet.getRangeByIndexes(1, 0, runRows.length, runHeaders.length).values = runRows;
const runEnd = Math.max(2, runRows.length + 1);
const runTable = runSheet.tables.add(`A1:J${runEnd}`, true, "RunsTable"); runTable.style = "TableStyleMedium2";
runSheet.getRange("A1:J1").format = { fill: navy, font: { color: "#FFFFFF", bold: true }, rowHeight: 28 };
runSheet.freezePanes.freezeRows(1);
[9,20,14,16,12,12,12,18,18,42].forEach((width,index) => runSheet.getRangeByIndexes(0,index,runEnd,1).format.columnWidth = width);
runSheet.getRange(`J2:J${runEnd}`).format.wrapText = true;

await fs.mkdir(path.dirname(path.resolve(outputPath)), { recursive: true });
const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(outputPath);
if (previewPath) {
  const preview = await workbook.render({ sheetName: "Summary", range: "A1:H20", scale: 1.5, format: "png" });
  await fs.writeFile(previewPath, new Uint8Array(await preview.arrayBuffer()));
  const applicationPreview = await workbook.render({ sheetName: "Applications", range: `A1:N${Math.min(appEnd, 12)}`, scale: 1, format: "png" });
  await fs.writeFile(previewPath.replace(/\.png$/i, "-applications.png"), new Uint8Array(await applicationPreview.arrayBuffer()));
  const runPreview = await workbook.render({ sheetName: "Runs", range: `A1:J${Math.min(runEnd, 12)}`, scale: 1.2, format: "png" });
  await fs.writeFile(previewPath.replace(/\.png$/i, "-runs.png"), new Uint8Array(await runPreview.arrayBuffer()));
  const profilePreview = await workbook.render({ sheetName: "Resume Profile", range: `A1:B${profileRows.length + 3}`, scale: 1.2, format: "png" });
  await fs.writeFile(previewPath.replace(/\.png$/i, "-profile.png"), new Uint8Array(await profilePreview.arrayBuffer()));
  const eventPreview = await workbook.render({ sheetName: "Run Activity", range: `A1:N${Math.min(eventEnd, 12)}`, scale: 1, format: "png" });
  await fs.writeFile(previewPath.replace(/\.png$/i, "-events.png"), new Uint8Array(await eventPreview.arrayBuffer()));
}
const check = await workbook.inspect({ kind: "table", range: "Summary!A1:H20", include: "values,formulas", tableMaxRows: 20, tableMaxCols: 8 });
const errors = await workbook.inspect({ kind: "match", searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A", options: { useRegex: true, maxResults: 100 }, summary: "formula error scan" });
process.stdout.write(JSON.stringify({ outputPath, rows: appRows.length, eventRows: eventRows.length, check: check.ndjson, errors: errors.ndjson }));
