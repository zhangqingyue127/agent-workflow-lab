const $ = id => document.getElementById(id);
const fmt = (v, digits=3) => v == null ? "—" : typeof v === "number" ? v.toFixed(digits) : String(v);
let metricRows = [], sortAsc = false, sortKey = "ret_day_bp";

function table(target, headings, rows, empty) {
  const host = $(target);
  host.replaceChildren();
  if (!rows.length) { host.textContent = empty; return; }
  const grid = document.createElement("table");
  grid.className = "mini";
  for (const [i, values] of [headings,...rows].entries()) {
    const tr = grid.insertRow();
    for (const value of values) {
      const cell = document.createElement(i ? "td" : "th");
      cell.textContent = value ?? "—";
      tr.append(cell);
    }
  }
  host.className = "scroll";
  host.append(grid);
}

async function start() {
  const res = await fetch("archive.json");
  if (!res.ok) throw new Error("HTTP " + res.status);
  const data = await res.json();
  const days = Object.keys(data.industries).sort().reverse();
  for (const day of days) $("day").add(new Option(day, day));
  $("day").value = "2026-09-17";
  function selectDay() {
    const day = $("day").value;
    metricRows = data.industries[day];
    renderTable();
    $("status").textContent = metricRows.length + " 个行业 · 可选 " + days.length + " 个交易日";
    const c = data.concepts.find(row => row.day === day);
    if (c) {
      renderConcept({ok:true, diffusion:c, n_concepts:c.n_concepts, n_hot:c.n_hot, n_edges:c.n_edges,
                     top_edges:data.edges[day] || []}, {ok:true, rows:data.concepts.filter(row => row.day <= day)});
    } else {
      $("concept").textContent = "该交易日没有归档概念数据。";
      $("conceptBadge").textContent = "无快照";
      $("conceptBadge").className = "badge idle";
    }
    const structure = data.structure[day] || [];
    const category = value => value == null ? "—" : value ? "整体走强" : "少数拉动";
    $("structureStatus").textContent = structure.length ? "今日信号与后续结构一致 "+structure.filter(r => r[2]===r[4]).length+" / "+structure.length+" 个行业" : "";
    table("structures", ["行业","开盘排位差","今日信号","上一期类别","后续实际结构"],
      structure.map(([name,gap,today,prior,actual]) => [name,gap,category(today),category(prior),category(actual)]),
      "该日没有足够的历史结构指标。");
    const rows = data.checks.filter(row => row[0] === day)
      .map(([,injected,name,total,passed]) => [injected ? "缺陷注入" : "常规", name, total, passed, total-passed]);
    table("checks", ["情景","检查项","执行","通过","失败"], rows, "该交易日没有归档检查记录。");
  }
  $("day").onchange = selectDay;
  selectDay();
  renderPredict({ok:true, ...data.rf});
  table("candidates", ["候选池","决策","数量"], data.candidates.map(([pool,status,count]) =>
    [pool==="candidates"?"规则候选":"特征候选",status==="accepted"?"已接受":"已拒绝",count]));
  table("rules", ["规则项","登记条数","启用条数"], data.rules);
  table("ablation", ["配置","归档条目","有效条目","命中事实","目标事实","token 中位数"], data.ablation);
  data.runs.forEach(([status], i) => $("run").add(new Option((i+1)+" / "+data.runs.length+" · "+status,i)));
  function selectRun() {
    const [status,calls,repairs,tokens,tools] = data.runs[Number($("run").value)];
    $("rstats").textContent = "状态 "+status+" ｜ 工具调用 "+(calls??"—")+" ｜ 重写 "+(repairs??"—")+" ｜ tokens "+(tokens??"—");
    const [date,,llm,,input,output,elapsed,,unverified]=sectorUsage[Number($("run").value)];
    $("rstats").textContent+= " ｜ "+date+" ｜ 模型调用 "+llm+" ｜ 输入 "+(input??"—")+" ｜ 输出 "+(output??"—")+" ｜ 用时 "+elapsed+" 秒 ｜ 未核对数字 "+unverified;
    const trace = $("trace");
    trace.replaceChildren();
    for (const [i, tool] of tools.entries()) {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.textContent = (i+1)+" · "+tool;
      trace.append(chip);
    }
    if (!tools.length) trace.textContent = "该记录未保存工具步骤。";
  }
  $("run").onchange = selectRun;
  selectRun();
}
start().catch(error => { $("status").textContent = "读取失败 · "+error.message; });
