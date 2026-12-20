
const $=s=>document.querySelector(s),f=$('form'),input=$('input'),out=$('#result');let prior=''
function add(p,t,s){let e=document.createElement(t);p.append(e);e.textContent=s??'';return e}
function fmt(v,p=false){return v==null?'—':typeof v=='number'?v.toLocaleString('zh-CN',{maximumFractionDigits:2})+(p?'%':''):v}
function grid(p,head,rows,pct=false){let box=add(p,'div');box.className='scroll';let t=add(box,'table'),h=add(t,'tr');head.forEach(a=>add(h,'th',a));rows.forEach(a=>{let tr=add(t,'tr');a.forEach((v,i)=>{let cell=add(tr,'td',fmt(v,pct&&i>1));if(pct&&i>1&&v!=null)cell.className=v>0?'up':v<0?'down':''})})}
function plot(p,rows){
 if(rows.length<2)return
 let values=rows.map(r=>r[1]).filter(v=>v!=null),lo=Math.min(...values,0),hi=Math.max(...values,0),span=hi-lo||1
 let svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 880 212');p.append(svg)
 let draw=(tag,attrs,txt)=>{let el=document.createElementNS(svg.namespaceURI,tag);for(let k in attrs)el.setAttribute(k,attrs[k]);if(txt!=null)el.textContent=txt;svg.append(el);return el}
 let y=v=>169-145*(v-lo)/span,x=i=>85+757*i/(rows.length-1)
 for(let v of [lo,(hi+lo)/2,hi]){draw('line',{x1:80,x2:850,y1:y(v),y2:y(v),stroke:'#d8e2ec'});draw('text',{x:73,y:y(v)+4,'text-anchor':'end','font-size':12,fill:'#657889'},fmt(Math.round(v)))}
 rows.forEach(([m,v],i)=>{if(i%Math.ceil(rows.length/9)==0||i==rows.length-1)draw('text',{x:x(i),y:197,'text-anchor':'middle','font-size':13,fill:'#536679'},m)
 if(v==null)return;if(i&&rows[i-1][1]!=null)draw('line',{x1:x(i-1),x2:x(i),y1:y(rows[i-1][1]),y2:y(v),stroke:'#2161ac','stroke-width':3})
 let dot=draw('circle',{cx:x(i),cy:y(v),r:4,fill:'#2161ac'}),title=document.createElementNS(svg.namespaceURI,'title');title.textContent=m+' '+fmt(v);dot.append(title)})
}
for(let t of ['2011年1月至11月英国销售额趋势','2011年6月全球销售额同比，按国家拆解贡献','2011年10月法国销售额环比，按商品拆解贡献','2011年一季度德国净销售额趋势'])add($('#examples'),'button',t).onclick=()=>{input.value=t;f.requestSubmit()}
$('#reset').onclick=()=>{prior='';out.replaceChildren();$('#msg').textContent='已清空'}
f.onsubmit=async e=>{e.preventDefault();let text=input.value.trim();if(!text)return;let start=Date.now();let set=v=>document.querySelectorAll('button,input,select').forEach(b=>b.disabled=v);set(true)
let timer=setInterval(()=>$('#msg').textContent='正在分析 · '+Math.floor((Date.now()-start)/1000)+' 秒',300)
try{let res=await fetch('/trends',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,previous:prior,mode:$('select').value})})
if(!res.ok)throw Error('请求失败，请检查输入和服务。');let d=await res.json();if(d.error)throw Error(d.error)
prior=d.a+'至'+d.b+' '+d.market+' '+d.metric
$('#msg').textContent='本次用时 '+d.ms+' ms　·　可继续追问';input.value=''
let block=document.createElement('div');out.prepend(block);let p=add(block,'section');add(p,'small',text);let unit=['订单数','销量'].includes(d.metric)?'':'（GBP）'
add(p,'h2',d.market+'　'+d.metric+unit+'　'+d.a+' — '+d.b)
let r=d.series.at(-1),cards=add(p,'div');cards.className='row';[r[0],'同比','环比'].forEach((k,i)=>{let b=add(cards,'div');add(b,'small',k);add(b,'strong',fmt(r[i+1],i>0))})
plot(p,d.series);grid(p,['月份',d.metric+unit,'同比','环比'],d.series,true)
if(d.breakdown.length){add(p,'h3','变化贡献');grid(p,[d.tool==='商品'?'商品编码':'市场','变化额'+unit],d.breakdown)}
add(p,'p',d.note);let details=add(p,'details');add(details,'summary','查看规划记录与 SQL');add(details,'pre',d.trace.join('\n')+'\n\n'+d.sql.map(([s,a])=>s+'\n参数 '+JSON.stringify(a)).join('\n\n'))
}catch(e){$('#msg').textContent=e.message}finally{clearInterval(timer);set(false)}}
