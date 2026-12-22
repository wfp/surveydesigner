import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const statusScript = fs.readFileSync(
  path.resolve(__dirname, "../../static/js/admin/pulldata_status.js"),
  "utf8",
);

function question(prefix, { calculation = "", selected = false } = {}) {
  return `
    <div class="form-row field-calculation">
      <textarea name="${prefix}calculation">${calculation}</textarea>
    </div>
    <div class="form-row field-relevant">
      <input name="${prefix}relevant" />
    </div>
    <div class="form-row field-pulldata_files">
      <select multiple name="${prefix}pulldata_files" data-pulldata-status-url="/status">
        <option value="1"${selected ? " selected" : ""}>growth.csv</option>
      </select>
    </div>
  `;
}

function row(prefix) {
  return document
    .querySelector(`[name="${prefix}pulldata_files"]`)
    .closest(".form-row");
}

function type(name, value) {
  const element = document.querySelector(`[name="${name}"]`);
  element.value = value;
  element.dispatchEvent(new Event("input", { bubbles: true }));
}

beforeAll(() => {
  // No status box in these tests: the server only answers "not found".
  globalThis.fetch = window.fetch = vi.fn().mockResolvedValue({ ok: false });
  document.body.innerHTML = `
    <div id="root">${question("")}</div>
    <div id="inline">${question("sub_questions-0-", { calculation: "pulldata('growth', 'a', 'b', 1)" })}</div>
    <div id="attached">${question("sub_questions-1-", { selected: true })}</div>
    <div id="template">${question("sub_questions-__prefix__-")}</div>
  `;
  window.eval(statusScript);
  document.dispatchEvent(new Event("DOMContentLoaded"));
});

test("hides the field on load unless the question calls pulldata()", () => {
  expect(row("")).not.toBeVisible();
  expect(row("sub_questions-0-")).toBeVisible();
  // New inlines are cloned from the template, so they start hidden too.
  expect(row("sub_questions-__prefix__-")).not.toBeVisible();
});

test("shows the field as soon as an expression calls pulldata()", () => {
  type("calculation", "pulldata('growth', ");
  expect(row("")).toBeVisible();

  type("calculation", "");
  expect(row("")).not.toBeVisible();

  type("relevant", "pulldata ('growth', 'a', 'b', 1) > 0");
  expect(row("")).toBeVisible();

  type("relevant", "${pulldata_done} = 'yes'");
  expect(row("")).not.toBeVisible();
});

test("toggles each inline on its own expressions", () => {
  type("sub_questions-0-calculation", "1 + 1");
  expect(row("sub_questions-0-")).not.toBeVisible();
  expect(row("")).not.toBeVisible();

  type("calculation", "pulldata('growth', 'a', 'b', 1)");
  expect(row("")).toBeVisible();
  expect(row("sub_questions-0-")).not.toBeVisible();
});

test("keeps the field visible while files are attached", () => {
  expect(row("sub_questions-1-")).toBeVisible();

  type("sub_questions-1-calculation", "1 + 1");
  expect(row("sub_questions-1-")).toBeVisible();
});

test("keeps the field visible while it shows an error", () => {
  row("").insertAdjacentHTML(
    "afterbegin",
    '<ul class="errorlist"><li>Select a valid choice.</li></ul>',
  );

  type("calculation", "");
  expect(row("")).toBeVisible();
});
