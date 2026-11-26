import { api } from "../api/workbench.js";
import { errorText, field } from "../components/common/fields.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { table } from "../components/common/table.js";
import { submit } from "../hooks/submit.js";
import { navigate } from "../router/router.js";
import { el } from "../utils/dom.js";

function queueForm(config, selected) {
  const form = el("form", {class: "queue-form"},
    field(config.parameter_label, el("input", {
      name: "parameter", type: "number", min: 1, max: config.max_parameter, required: true, value: config.default_parameter,
    })),
    el("button", {type: "submit"}, "提交执行"), errorText());
  submit(form, async values => {
    const run = await api.enqueue(selected.id, {parameter: Number(values.get("parameter"))});
    navigate(`runs/${run.id}`);
  });
  return form;
}

function digestLine(selected) {
  const digest = selected.script_digest || selected.archive?.digest;
  return digest ? el("p", {class: "digest-line"}, "剧本校验值：", el("code", {}, digest)) : null;
}

function archiveForm(selected, archived) {
  const pending = ["archiving", "failed"].includes(selected.archive_status);
  const label = archived ? "重新核对归档" : (pending ? "继续/重试归档" : "归档旧剧本");
  const form = el("form", {class: "archive-form"},
    errorText(),
    el("button", {type: "submit"}, label),
    el("small", {}, archived
      ? "重试只更新原归档条目；若副本缺失或校验不符，新批次会被拒绝接单。"
      : "先写入归档副本并读回核对 SHA-256，核对无误后才移除库内原件。中断后可安全重试，不会新增归档条目。"));
  submit(form, async () => {
    await api.archiveCase(selected.id);
    window.location.reload();
  });
  return form;
}

function archivePanel(selected, operator) {
  const archived = Boolean(selected.archived || selected.payload === null);
  const status = el("p", {class: archived ? "archive-status archived" : "archive-status"},
    archived ? "库内原件已移除：剧本已归档" : "剧本仍在库内");
  const children = [status, digestLine(selected)];
  if (operator) children.push(archiveForm(selected, archived));
  return el("div", {class: "archive-panel", "data-archived": archived ? "true" : "false"}, children);
}

function registration(config, selected) {
  const data = selected ? JSON.stringify(selected.payload, null, 2) : "{}";
  const form = el("form", {id: "case-form"},
    field("名称", el("input", {name: "title", required: true, minlength: 2, maxlength: 120, value: selected ? `${selected.title} · 复演` : ""})),
    field("说明", el("input", {name: "description", maxlength: 420, value: selected?.description || ""})),
    field(`${config.unit}内容`, el("textarea", {name: "payload", spellcheck: "false", required: true, rows: 12}, data),
      selected ? "可以保留演示数据，也可以编辑 JSON 后保存。" : "输入业务 JSON。"),
    errorText(), el("button", {type: "submit"}, "保存资料"));
  submit(form, async values => {
    let payload;
    try {
      payload = JSON.parse(values.get("payload"));
    } catch {
      throw new Error("资料 JSON 无法解析，请检查括号、引号和逗号");
    }
    const entry = await api.createCase({title: values.get("title"), description: values.get("description"), payload});
    navigate(`cases/${entry.id}`);
  });
  return form;
}

export async function casesPage(config, user, route) {
  const cases = await api.cases();
  const selected = cases.find(item => item.id === route.id) ?? cases.at(-1);
  const operator = user.role === "operator";
  return el("div", {class: "page"},
    pageHeading(config.modules[1], `${config.unit} · ${config.fixture}`),
    section("资料目录", cases.length ? table(["编号", "名称", "说明", "库内状态", "操作"], cases.map(item =>
      [item.code, item.title, item.description,
        item.archived || item.payload === null ? "已归档" : "在库",
        el("a", {href: `#cases/${item.id}`, "aria-current": item.id === selected?.id ? "true" : null}, "选用")]), "资料目录") :
      empty("这里还没有资料。")),
    el("div", {class: "split case-split"},
      section(selected ? selected.title : "等待选择资料", selected ?
        [el("p", {}, selected.description),
          digestLine(selected),
          operator ? queueForm(config, selected) : empty("当前账号可查看此资料。"),
          archivePanel(selected, operator),
          selected.payload !== null ?
            el("details", {}, el("summary", {}, "查看业务数据"), el("pre", {}, JSON.stringify(selected.payload, null, 2))) :
            el("details", {}, el("summary", {}, "归档信息"),
              el("pre", {}, JSON.stringify(selected.archive || {status: selected.archive_status}, null, 2)))] :
        empty("先登记一条资料，再提交执行。")),
      operator ? section("登记新资料", registration(config, selected)) : null));
}
