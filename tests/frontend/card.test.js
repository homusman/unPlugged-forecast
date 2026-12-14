import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const {chromium}=process.env.PLAYWRIGHT_MODULE ? require(process.env.PLAYWRIGHT_MODULE) : require('@playwright/test');

test('family card saves atomically, retains edits, confirms updates and fits mobile',async()=>{
  const base=resolve('custom_components/unplugged_forecast/www');
  const server=createServer(async(req,res)=>{
    if(req.url==='/'){res.setHeader('Content-Type','text/html');res.end('<html><body style="margin:0"><script type="module" src="/family-charge-card.js"></script></body></html>');return;}
    if(!['/family-charge-card.js','/charging-utils.js'].includes(req.url)){res.writeHead(404);res.end();return;}
    res.setHeader('Content-Type','text/javascript');res.end(await readFile(resolve(base,req.url.slice(1))));
  });
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  let browser;
  try{
    browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
    const page=await browser.newPage({viewport:{width:360,height:1000},timezoneId:'America/Los_Angeles',colorScheme:'dark'});
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await page.evaluate(async()=>{
      await customElements.whenDefined('unplugged-charge-card');
      window.calls=[];window.card=document.createElement('unplugged-charge-card');
      const deadline=new Date(Date.now()+36*3600000).toISOString();
      window.ha={config:{time_zone:'Australia/Sydney'},locale:{language:'en'},states:{'select.car':{state:'Tonight',attributes:{friendly_name:'Car',ev_name:'Tesla',charging_request:true,request_api_version:1,mode:'Tonight',minimum_soc:60,finish_by:deadline,request_updated_at:'revision1',control_mode:'Automatic',options:['Off','Auto','Tonight','Tomorrow night','Custom date/time','Skip'],soc_entity:'sensor.soc'}},'sensor.soc':{state:'40',attributes:{}}},callService:async(...args)=>{window.calls.push(args);}};
      card.setConfig({type:'custom:unplugged-charge-card'});card.hass=ha;document.body.append(card);
    });
    const card=page.locator('unplugged-charge-card');
    await card.getByLabel('Minimum charge').fill('70');
    await page.evaluate(()=>{ha.states['sensor.soc'].state='41';card.hass={...ha};});
    assert.equal(await card.getByLabel('Minimum charge').inputValue(),'70');
    await card.getByRole('button',{name:'Save charging plan'}).click();
    assert.equal(await page.evaluate(()=>calls.length),1);
    const sent=await page.evaluate(()=>calls[0]);assert.equal(sent[0],'unplugged_forecast');assert.equal(sent[1],'set_charge_request');assert.equal(sent[2].minimum_soc,70);assert.equal(sent[2].expected_revision,'revision1');
    assert.match(await card.locator('[data-view="message"]').innerText(),/waiting/);
    await page.evaluate(()=>{Object.assign(ha.states['select.car'].attributes,calls[0][2],{request_updated_at:'revision2'});card.hass={...ha};});
    assert.match(await card.locator('[data-view="message"]').innerText(),/saved/);
    assert.equal(await card.getByRole('button',{name:'Charge now',exact:true}).isDisabled(),true);
    await card.getByLabel('Minimum charge').fill('75');
    await page.evaluate(()=>{ha.states['select.car'].attributes.request_updated_at='revision3';card.hass={...ha};});
    await card.getByRole('button',{name:'Save charging plan'}).click();
    assert.equal(await page.evaluate(()=>calls.length),1);
    assert.match(await card.locator('[data-view="message"]').innerText(),/changed elsewhere/);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    await page.screenshot({path:process.env.FAMILY_SCREENSHOT || 'family-card-test.png',fullPage:true});
    assert.deepEqual(errors,[]);
  }finally{await browser?.close();await new Promise(r=>server.close(r));}
});
