(()=>{
 const box=document.getElementById('ledgerBox'),num=n=>n.toLocaleString('en-US'),sum=(a,f)=>a.reduce((t,x)=>t+f(x),0);
 const days=[...new Set([...companyUsage,...sectorUsage].map(a=>a[0]))].sort();
 const models=[...new Set(companyUsage.map(a=>a[1]))];
 box.innerHTML=`<div class="spread"><h2>API 调用与成本台账</h2><label>运行日期　<select id="costDay"><option value="">全部日期</option>${days.map(d=>'<option>'+d+'</option>').join('')}</select></label></div>
 <div class="figures" id="figures"></div><div id="daily"></div>
 <details open><summary>分模型用量与费用估算</summary>
 <div class="overflow"><table><thead><tr><th>来源 / 模型</th><th>模型调用</th><th>输入 token</th><th>输出 token</th><th>估算费用</th></tr></thead><tbody id="breakdown"></tbody></table></div>
 <p>按每百万 token 输入同一币种的历史单价。只在浏览器中计算，不发送数据。缺少价格或用量时不推算账单。</p>
 <div class="overflow"><table><thead><tr><th>模型</th><th>输入单价</th><th>输出单价</th></tr></thead><tbody>${models.map((m,i)=>'<tr><td>'+m+'</td>'+['输入','输出'].map((label,j)=>'<td><input type="number" step="any" min="0" placeholder="未填写" aria-label="'+m+label+'单价" id="price'+i+j+'"></td>').join('')+'</tr>').join('')}</tbody></table></div>
 <p>已记录用量的估算合计　<output id="estimate" aria-live="polite"></output></p></details>
 <details><summary>板块联动 · 运行耗时、状态与预算分布</summary><div id="dist"></div>
 <p>独立归档评测共 ${evaluation.n_cases} 例，通过 ${evaluation.n_pass} 例，失败 ${evaluation.n_fail} 例。归档待人工确认队列为空。评测用量未另行累加。</p></details>
 <p>范围仅含一人公司 model_calls 和板块联动 agent_usage 两份历史账本。工具调用单列，不计入模型调用。未纳入独立研究实验、缓存折扣或供应商账单。</p>`;
 const get=id=>box.querySelector('#'+id),tok=x=>(x[4]??0)+(x[5]??0);
 function render(){
  const day=get('costDay').value,filter=x=>!day||x[0]===day,a=sectorUsage.filter(filter),c=companyUsage.filter(filter);
  const rows=c.map(x=>['运营台',...x.slice(1)]);
  if(a.length)rows.push(['板块联动','zai-org/GLM-5.3-Flash',sum(a,x=>x[2]),sum(a,x=>x[4]??0),sum(a,x=>x[5]??0)]);
  const grouped=[];
  for(const [src,m,n,p,q] of rows){
   let g=grouped.find(x=>x.src===src&&x.m===m);
   if(!g){g={src,m,n:0,p:0,q:0};grouped.push(g)}
   g.n+=n;g.p+=p;g.q+=q;
  }
  get('figures').innerHTML=[['模型调用',sum(grouped,x=>x.n)],['已记录 token',sum(grouped,x=>x.p+x.q)],['板块运行轮次',a.length],['工具调用 · 板块',sum(a,x=>x[3])]].map(([k,n])=>'<div>'+k+'<strong>'+num(n)+'</strong></div>').join('');
  const missing=a.filter(x=>x[4]==null||x[5]==null);
  get('daily').innerHTML=(missing.length?'<p>其中 '+missing.length+' 轮（'+sum(missing,x=>x[2])+' 次模型调用）缺少用量，费用估算不包含这些调用。</p>':'')+[...new Set(a.map(x=>x[0]))].sort().map(d=>{
   const total=sum(a.filter(x=>x[0]===d),tok);
   return '<div class="spread"><span>'+d+'　板块日预算</span><b>'+num(total)+' / 1,000,000 token　'+(total/10000).toFixed(1)+'%</b></div><progress max="1000000" value="'+total+'"></progress>'
  }).join('');
  let total=0,known=true;
  get('breakdown').innerHTML=grouped.map(({src,m,n,p,q})=>{
   const prices=[0,1].map(j=>get('price'+models.indexOf(m)+j).valueAsNumber);
   const cost=prices.every(v=>Number.isFinite(v)&&v>=0)?(prices[0]*p+prices[1]*q)/1e6:null;
   if(cost==null)known=false;else total+=cost;
   return '<tr><td>'+src+' / '+m+'</td><td>'+num(n)+'</td><td>'+num(p)+'</td><td>'+num(q)+'</td><td>'+(cost==null?'待填单价':cost.toFixed(4))+'</td></tr>'
  }).join('');
  get('estimate').textContent=known?total.toFixed(4):'请补全所选模型的非负单价';
  const vals=a.filter(x=>x[4]!=null).map(tok).sort((a,b)=>a-b);
  const quant=p=>num(vals[Math.min(vals.length-1,Math.floor(vals.length*p))]);
  get('dist').innerHTML=vals.length?'<p>有用量的 '+vals.length+' 轮 · 中位 '+quant(.5)+' · P90 '+quant(.9)+' · 最大 '+quant(1)+' · 单轮预算 150,000 token</p><p>累计耗时 '+(sum(a,x=>x[6])/3600).toFixed(2)+' 小时 · 重写 '+sum(a,x=>x[7])+' 次</p>'+[...new Set(a.map(x=>x[1]))].map(s=>s+' × '+a.filter(x=>x[1]===s).length).join('　'):'该日无板块运行记录';
 }
 box.oninput=render;box.onchange=render;render();
})();
