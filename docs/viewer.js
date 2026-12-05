const byId = id => document.getElementById(id);
const labels = {
  source: "来源", plan: "计划", audit: "审计", work: "执行", artifact: "产物",
  check: "检查", review: "验收", non_empty: "产物非空",
  valid_rectangular_csv: "CSV 行列结构", markdown_heading: "Markdown 标题"
};
for (const item of results.cases.filter(row => row.mode === "good")) {
  byId("task").add(new Option(item.goal, item.case));
}
function renderCase() {
  const row = results.cases.find(item => item.case === byId("task").value && item.mode === byId("mode").value);
  byId("state").textContent = row.state;
  byId("state").className = row.accepted ? "state" : "state paused";
  byId("checks").replaceChildren(...row.checks.map(check => {
    const li = document.createElement("li");
    li.textContent = (labels[check.name] || check.name) + " · " + (check.passed ? "通过" : "未通过");
    return li;
  }));
  byId("detail").textContent = "产物字符数 " + row.artifact_chars + "　｜　未能与来源核对的数字 " + row.unverifiable_numbers.length + " 个";
}
byId("task").onchange = byId("mode").onchange = renderCase;
renderCase();
for (const row of results.ranking) {
  const line = document.createElement("div");
  line.className = "bar";
  const bar = document.createElement("meter");
  bar.max = Math.max(...results.ranking.map(item => item.score));
  bar.value = row.score;
  bar.setAttribute("aria-label", labels[row.node_id] || row.node_id);
  line.append(labels[row.node_id] || row.node_id, bar, row.score.toFixed(3));
  byId("ranking").append(line);
}
for (const node of results.nodes) {
  const tag = document.createElement("span");
  const replay = results.recovery.replay_nodes.includes(node);
  tag.className = replay ? "node replay" : "node";
  tag.textContent = (labels[node] || node) + (replay ? " · 重跑" : "");
  byId("nodes").append(tag);
}
byId("cost").textContent = "局部重跑成本 " + results.recovery.total_cost.toFixed(1) + "　/　完整重跑成本 " + results.full_cost.toFixed(1);
