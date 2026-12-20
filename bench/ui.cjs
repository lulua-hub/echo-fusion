const {chromium}=require('playwright'),assert=require('assert');
(async()=>{
const b=await chromium.launch({executablePath:process.env.BROWSER_BIN||undefined,headless:true,args:['--no-proxy-server','--disable-gpu']})
try{
const p=await b.newPage({viewport:{width:1320,height:960}});p.setDefaultTimeout(5000)
const errors=[];p.on('pageerror',e=>{console.error(e);errors.push(e)})
await p.goto('http://127.0.0.1:8778')
async function wait(){await p.waitForSelector('#busy',{state:'hidden'});assert.equal(await p.textContent('#error'),'')}
async function click(s){await p.click(s);await wait()}
const has=async(s,t)=>assert((await p.textContent(s)).includes(t),await p.textContent(s))
await wait();await p.waitForSelector('#metrics button');await has('#metrics','7,890')
if(process.env.SCREENSHOT)await p.screenshot({path:process.env.SCREENSHOT,fullPage:true})
await click('#refunds');if(process.env.SCREENSHOT)await p.screenshot({path:'docs/images/refunds.png'});await has('#heading','10 笔');assert.equal(await p.locator('#content td:first-child').count(),10);await click('#closePanel')
await click('[data-tab=products]');await p.fill('#search','短袖');await p.waitForFunction(()=>document.querySelector('#count').textContent.includes('2 组'));await click('#table button');await has('#heading','61 笔');await click('#closePanel')
await click('[data-tab=home]');await click('[data-dim="1"]');await has('#count','2 组')
await click('#askOpen');await p.check('#fast')
async function ask(q){await p.fill('#q',q);await click('#ask button');assert.equal(await p.textContent('#status'),'')}
await ask('抖音棉质短袖贡献余额');await has('#chat','630');await ask('换成淘宝呢');await has('#chat','1,620');if(process.env.SCREENSHOT)await p.screenshot({path:'docs/images/analysis.png'});await click('#closeAI')
await click('[data-tab=records]');await click('[data-proof="1"]');await has('#content','JOIN expenses');if(process.env.SCREENSHOT)await p.screenshot({path:'docs/images/sql.png'});await click('#closePanel')
const download=p.waitForEvent('download');await click('[data-save="1"]');console.log((await download).suggestedFilename())
await click('#upload');await p.setInputFiles('#files',[process.env.ECHO_XLSX||'samples/淘宝订单.csv','samples/抖音订单.csv','samples/抖音退款.csv','samples/抖音成本.csv','samples/淘宝成本.csv']);await wait()
for(let el of await p.locator('.store').all())await el.fill('测试')
await p.check('#ok');await click('#submit');await has('#mode','本机账本')
await p.selectOption('#platform','淘宝');await wait();await has('#metrics','4,440');await has('#signal','无成功退款')
await p.selectOption('#period',{label:'同比'});await wait();await has('#legend','去年同期')
await click('[data-tab=records]');await has('#records','暂无记录');await click('[data-tab=home]')
await p.setViewportSize({width:390,height:844});assert(await p.evaluate(()=>document.body.scrollWidth<=390))
assert.equal(errors.length,0);console.log('UI passed')
}finally{await b.close()}
})()
