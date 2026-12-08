const filter = document.getElementById("filter");
const chart = echarts.init(document.getElementById("chart"));
const table = document.getElementById("table");
const options = {
  cross: ["20.0","10.0"],
  atr: ["research_validation","confirmation","frozen_2026_replay"],
};
if(key === "auc") options.auc = [...new Set(tables.auc.histgb.map(r => r.target))];
if(key === "v10") options.v10 = Object.keys(historySeries).reverse();
for (const label of options[key] || []) filter.add(new Option(key==="cross" ? "Top "+Number(label)+"%" : label,label));
filter.hidden = !filter.length;
function showTable(rows) {
  const grid = document.createElement("table");
  const fields = Object.keys(rows[0]).filter(k => k !== "per_fold_mean");
  for(const row of [null,...rows]){
    const tr = grid.insertRow();
    for(const name of fields){
      const cell = document.createElement(row ? "td" : "th");
      const value = row ? row[name] : name;
      cell.textContent = value == null || value === "" ? "—" :
        (Number.isFinite(+value) && String(value).includes(".") ? Number((+value).toFixed(5)) : value);
      tr.append(cell);
    }
  }
  table.replaceChildren(grid);
}
function render() {
  const value = filter.value;
  let rows, labels, fields;
  if(key==="cross"){
    rows=tables.cross.filter(row => row.top_pct===value);
    labels=rows.map(row=>row.estimator);
    fields=["solid_mean_net_pct","solid_median_net_pct"];
  } else if(key==="auc"){
    rows=tables.auc.histgb.filter(row=>row.target===value).map(row=>({
      year:row.fold_year, HistGB:row.oos_auc,
      AutoGluon:tables.auc.autogluon.find(r=>r.target===value && r.fold_year===row.fold_year)?.oos_auc
    }));
    labels=rows.map(row=>row.year);
    fields=["HistGB","AutoGluon"];
  } else if(key==="atr"){
    rows=tables.atr.filter(row=>row.window===value);
    labels=rows.map(row=>row.model);
    fields=["direction_accuracy","mape"];
  } else if(key==="v10"){
    rows=historySeries[value];
    labels=rows.map(r=>r.datetime.slice(11,16));
    fields=["index_close","fitted","p_top","p_bottom"];
  } else {
    rows=reportRows;
    labels=rows.map(r=>r.model || r.valid_month || r.trade_dt || r.variant || r["版本"]+" · "+r["样例"]);
    fields={
      v1:["mean_auc","worst_auc"],v1time:["segment_specialized_auc","allday_matched_auc"],
      v10metrics:["auc_top","auc_bottom"],compare:["precision15","coverage","effective"],
      rotation:["fast_rotation","slow_rotation","top_churn","effective_rotation"]
    }[key];
  }
  const line=["rotation","v10","v10metrics","auc"].includes(key);
  const axes = key==="v10" ? [0,1] : [0];
  const names = {solid_mean_net_pct:"平均净收益率 (%)",solid_median_net_pct:"净收益率中位数 (%)",direction_accuracy:"方向准确率",mape:"MAPE",index_close:"收盘",fitted:"拟合",p_top:"顶部概率",p_bottom:"底部概率",precision15:"确认后命中率",coverage:"确认覆盖率",effective:"全部目标命中率"};
  chart.setOption({
    tooltip:{trigger:"axis"},legend:{type:"scroll"},color:["#136d65","#dd793e","#4972c3","#b75174"],
    grid:axes.map(i=>({left:10,right:20,containLabel:true,top:i?212:44,bottom:axes.length===2&&!i?215:48})),
    xAxis:axes.map(i=>({gridIndex:i,type:"category",data:labels,axisLabel:{hideOverlap:true,rotate:!line&&labels.length>3?18:0}})),
    yAxis:axes.map(i=>({gridIndex:i,type:"value",scale:line})),
    dataZoom:line?[{type:"slider",height:15,xAxisIndex:axes}]:[],
    series:fields.map((f,i)=>({name:names[f]||f,type:line?"line":"bar",showSymbol:rows.length<25,
      xAxisIndex:key==="v10"&&i>=2?1:0,yAxisIndex:key==="v10"&&i>=2?1:0,
      data:rows.map(r=>r[f]==null||r[f]===""?null:Number(r[f]))}))
  },true);
  showTable(rows);
}
filter.onchange=render;
window.addEventListener("resize",()=>chart.resize());
render();
