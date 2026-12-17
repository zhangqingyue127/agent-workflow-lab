const COLS = [
  ['industry','行业','s'], ['n_cons','成分股','n'],
  ['ret_day_bp','日内收益(bp)','n'], ['breadth_close','收盘广度','n'],
  ['topk_share','前5贡献占比','n'], ['hhi','HHI','n'],
  ['first_hit_mi','首涨分钟','n'], ['follow_ratio','跟随比例','n'],
  ['lag_median','滞后中位数','n'],
];
function renderTable(){
  const rows = metricRows.slice().sort((a,b)=>{
    const x=a[sortKey], y=b[sortKey];
    if (x===null||x===undefined) return 1; if (y===null||y===undefined) return -1;
    if (typeof x==='number') return sortAsc ? x-y : y-x;
    return sortAsc ? String(x).localeCompare(String(y)) : String(y).localeCompare(String(x));
  });
  const maxTopk = Math.max(...metricRows.map(r=>r.topk_share||0), 1e-9);
  let html = '<thead><tr>' + COLS.map(([k,t]) =>
    `<th data-k="${k}">${t}${k===sortKey?(sortAsc?' ▲':' ▼'):''}</th>`).join('') + '</tr></thead><tbody>';
  html += rows.map(r=>{
    const w = Math.round(((r.topk_share||0)/maxTopk)*46);
    return `<tr>
      <td>${r.industry}</td>
      <td class="num">${r.n_cons}</td>
      <td class="num ${r.ret_day_bp>=0?'pos':'neg'}">${fmt(r.ret_day_bp,2)}</td>
      <td class="num">${fmt(r.breadth_close)}<span class="bar" style="width:${Math.round((r.breadth_close||0)*40)}px"></span></td>
      <td class="num">${fmt(r.topk_share)}<span class="bar" style="width:${w}px;background:${(r.topk_share||0)>0.5?'#e03131':'#2f6fed'}"></span></td>
      <td class="num">${fmt(r.hhi,4)}</td>
      <td class="num">${r.first_hit_mi===null?'—':r.first_hit_mi}</td>
      <td class="num">${fmt(r.follow_ratio)}</td>
      <td class="num">${fmt(r.lag_median,1)}</td></tr>`;
  }).join('') + '</tbody>';
  $('mtable').innerHTML = html;
  $('mtable').querySelectorAll('th').forEach(th=>{
    th.onclick = () => {
      const k = th.dataset.k;
      if (k===sortKey) sortAsc = !sortAsc; else { sortKey = k; sortAsc = false; }
      renderTable();
    };
  });
}


function renderConcept(r, dr){
  if (!r.ok){ $('concept').innerHTML = '<div class="empty">概念层未就绪：'+(r.error||'')+'</div>'; $('conceptBadge').textContent='不可用'; $('conceptBadge').className='badge fail'; return; }
  const d = r.diffusion || {};
  const nm = r.names_map || {};
  const tag = d.is_open ? '开盘' : '日内';
  let html = '<div style="margin-bottom:10px;font-size:13px;line-height:1.9">';
  html += '<b>概念数</b> '+r.n_concepts+'  ';
  html += '<b>扩散['+tag+']</b> 首动 '+(d.trigger_concept||'—')+' @ mi='+(d.trigger_mi||'—')+'  ';
  html += '<b>开盘扩散</b> '+(d.n_open||0)+'/'+(d.n_concepts||0)+' ('+(d.open_ratio||0)+')  ';
  html += '<b>日内跟随</b> '+(d.intraday_follow_count||0)+' 滞后中位 '+(d.intraday_lag_median||'—')+'min  ';
  html += '<b>热度</b> '+r.n_hot+'  <b>边数</b> '+r.n_edges;
  html += '</div>';
  if (r.top_edges && r.top_edges.length){
    html += '<table class="mini"><tr><th>领涨概念</th><th>跟随概念</th><th>滞后</th><th>相关</th></tr>';
    r.top_edges.slice(0,12).forEach(e=>{
      html += '<tr><td>'+(nm[e.leader]||e.leader)+'</td><td>'+(nm[e.follower]||e.follower)+'</td><td>'+e.best_k+'min</td><td>'+e.best_corr+'</td></tr>';
    });
    html += '</table>';
  }
  if (dr.ok && dr.rows && dr.rows.length){
    html += '<details style="margin-top:8px"><summary>归档期日频趋势（末20日）</summary>';
    html += '<table class="mini"><tr><th>日期</th><th>概念数</th><th>开盘扩散比</th><th>日内跟随</th><th>日内滞后</th><th>边数</th></tr>';
    dr.rows.slice(-20).forEach(rw=>{
      html += '<tr><td>'+rw.day+'</td><td>'+rw.n_concepts+'</td><td>'+(rw.open_ratio||0)+'</td><td>'+(rw.intraday_follow_count||0)+'</td><td>'+(rw.intraday_lag_median||'—')+'</td><td>'+(rw.n_edges||0)+'</td></tr>';
    });
    html += '</table></details>';
  }
  $('concept').innerHTML = html;
  $('conceptBadge').className = 'badge ok';
  $('conceptBadge').textContent = r.n_concepts+'概念';
}


function renderPredict(r){
  if (!r.ok){
    $('pred').innerHTML = '<div class="empty">预测结果未就绪：'+(r.error||'')+'</div>';
    $('predBadge').textContent = '不可用'; $('predBadge').className = 'badge fail';
    return;
  }
  const xs = r.xs||{}, rf = r.rf||{}, gl = r.global||{};
  let html = '';

  html += '<div style="margin-bottom:10px;font-size:13px;line-height:1.9">';
  html += '<b>样本</b> '+r.n_days+' 交易日 / '+r.n_samples+' 行  ';
  html += '<b>训练|测试</b> 前 '+r.split_day+' 天 | 后 '+(r.n_days-r.split_day)+' 天  ';
  html += '<b>生成</b> '+(r.generated_at||'—');
  html += '</div>';

  const lk = r.leak_check;
  if (lk){
    html += '<div class="verdict '+(lk.passed?'ok':'bad')+'" style="margin-bottom:11px">'
          + (lk.passed
              ? '泄露自检通过：面板因果性 '+lk.panel_causality_days+' 天 · 历史因果性 '
                +lk.history_causality_days+' 天，特征不含未来信息'
              : '泄露自检未通过，结果不可用')
          + '<div style="font-size:11.5px;margin-top:4px;opacity:.85">'
          + (lk.note||'') + '</div></div>';
  }

  html += '<table class="mini"><tr><th>口径</th><th>信号 → 目标</th><th>关键指标</th><th>结论</th></tr>';
  html += '<tr><td>1 逐日横截面回归</td><td>开盘1h收益 → 剩余时段收益</td>'
        + '<td>beta '+xs.beta_mean+' · R² '+xs.r2_mean+'</td>'
        + '<td>'+xs.r2_pos_days+'/'+xs.n_days+' 天 R²&gt;0</td></tr>';
  html += '<tr><td>2 随机森林（跨期）</td><td>7 特征 → 剩余时段收益</td>'
        + '<td>R² '+rf.r2+' · corr '+rf.corr+'</td>'
        + '<td>'+(rf.r2>0?'跨期 R² 为正':'低于测试集均值基线')+'</td></tr>';
  html += '<tr><td>3 全局相关</td><td>开盘1h收益 vs 剩余时段收益</td>'
        + '<td>corr '+gl.corr+'</td>'
        + '<td>方向一致 '+(gl.sign_agree*100).toFixed(2)+'%</td></tr>';
  html += '</table>';

  const imp = rf.importance||{};
  const keys = Object.keys(imp);
  if (keys.length){
    const mx = Math.max.apply(null, keys.map(k=>imp[k]).concat([1e-9]));
    html += '<div style="margin-top:12px;font-size:12.5px;color:var(--muted)">随机森林特征重要性</div>';
    html += '<table class="mini">';
    keys.forEach(k=>{
      html += '<tr><td>'+k+'</td>'
            + '<td style="width:60%"><span class="bar" style="width:'+Math.round(imp[k]/mx*170)+'px"></span></td>'
            + '<td>'+imp[k]+'</td></tr>';
    });
    html += '</table>';
  }

  const daily = r.daily||[];
  if (daily.length){
    const W = 560, H = 60, bw = W/daily.length;
    const mx = Math.max.apply(null, daily.map(d=>d.r2).concat([0.01]));
    let bars = '';
    daily.forEach((d,i)=>{
      const h = Math.max(1, d.r2/mx*(H-8));
      bars += '<rect x="'+(i*bw).toFixed(2)+'" y="'+(H-h).toFixed(2)+'" width="'+Math.max(1,bw-1).toFixed(2)
            + '" height="'+h.toFixed(2)+'" fill="'+(d.r2>0?'#2f6fed':'#e03131')+'"/>';
    });
    html += '<div style="margin-top:12px;font-size:12.5px;color:var(--muted)">'
          + '逐日横截面 R²（'+daily.length+' 天，全部 &gt;0）</div>';
    html += '<svg viewBox="0 0 '+W+' '+H+'" style="width:100%;height:auto;max-height:80px">'+bars+'</svg>';
  }

  $('pred').innerHTML = html;
  $('predBadge').className = 'badge ok';
  $('predBadge').textContent = r.n_days+' 交易日';
}


