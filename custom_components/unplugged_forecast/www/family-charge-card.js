import {numeric,wallTime,utcTime,tomorrow,profiles} from "./charging-utils.js";

class FamilyChargeCard extends HTMLElement {
  constructor(){super();this.attachShadow({mode:"open"});this._config={};this._dirty=false;this._busy=false;}
  setConfig(config){this._config={...config};this._selected=config.schedule_entity;this._render();}
  static getConfigElement(){return document.createElement("unplugged-charge-card-editor");}
  static getStubConfig(hass){return {schedule_entity:profiles(hass)[0]?.id};}
  getCardSize(){return 12;}
  getGridOptions(){return {columns:12,min_columns:6,rows:"auto"};}
  set hass(hass){this._hass=hass;if(!this.shadowRoot.querySelector("ha-card"))this._render();this._update();}
  _zone(){return this._hass?.config?.time_zone || Intl.DateTimeFormat().resolvedOptions().timeZone;}
  _state(id){return id ? this._hass?.states?.[id] : undefined;}
  _request(){return this._state(this._selected);}
  _controller(){return this._state(this._config.controller_entity) || Object.entries(this._hass?.states || {}).find(([id,s])=>id.startsWith("switch.") && s.attributes.ev_controller===true && s.attributes.request_entity===this._selected)?.[1];}
  _controllerId(){if(this._config.controller_entity)return this._config.controller_entity;return Object.entries(this._hass?.states || {}).find(([id,s])=>id.startsWith("switch.") && s.attributes.ev_controller===true && s.attributes.request_entity===this._selected)?.[0];}
  _controllerStatus(){return Object.entries(this._hass?.states || {}).find(([id,s])=>id.startsWith("sensor.") && s.attributes.ev_controller===true && s.attributes.request_entity===this._selected)?.[1];}
  _text(key,text){const node=this.shadowRoot.querySelector(`[data-view="${key}"]`);if(node)node.textContent=text;}
  _message(text){this._text("message",text);}
  _render(){
    this.shadowRoot.innerHTML=`<style>
      :host{display:block;color:var(--primary-text-color,#172b32);font-family:var(--paper-font-body1_-_font-family,inherit)}
      ha-card{display:block;box-sizing:border-box;padding:22px;background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,16px);min-height:100%;height:auto;overflow:hidden}
      *{box-sizing:border-box}.header{display:flex;justify-content:space-between;align-items:center;gap:12px}.header h2{margin:0;font-size:24px;font-weight:650}.car{max-width:55%;font-size:15px}
      .state{margin:20px 0 6px;font-size:20px;font-weight:600}.detail,.help,.info{color:var(--secondary-text-color,#52636c);font-size:14px;line-height:1.5}.meter{height:12px;background:var(--divider-color,#dde6e6);border-radius:8px;overflow:hidden;margin:12px 0 8px}.meter span{display:block;height:100%;background:var(--primary-color,#159e85);width:0%;transition:width .25s}.soc{display:flex;justify-content:space-between;gap:12px;font-size:14px}.soc strong{font-size:20px}
      form{margin-top:24px}label{display:block;font-size:16px;font-weight:600;margin-bottom:16px}label small{display:block;font-weight:400;color:var(--secondary-text-color,#52636c);font-size:13px;margin-top:5px}
      input,select,button{font:inherit;color:inherit;border-radius:10px;border:1px solid var(--divider-color,#c9d4d8);background:var(--card-background-color,#fff);min-height:46px;max-width:100%}input,select{padding:9px 12px;width:100%;margin-top:7px}input[type=number]{width:100px;font-size:22px}button{padding:10px 14px;cursor:pointer;font-weight:550}button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid var(--primary-color,#159e85);outline-offset:2px}button:disabled{opacity:.5;cursor:default}.actions button[aria-pressed="true"]{border:2px solid var(--primary-color,#159e85)}.presets,.actions{display:flex;gap:8px;flex-wrap:wrap}.presets{margin-top:8px}.presets button{min-height:40px;padding:6px 10px;font-size:13px}.primary{background:var(--primary-color,#159e85);color:var(--text-primary-color,#fff);border-color:transparent;width:100%;margin:8px 0 14px}.actions button{flex:1;min-width:95px}.control{margin-top:22px;border-top:1px solid var(--divider-color,#dde6e6);padding-top:18px}.control h3{font-size:16px;margin:0 0 10px}.info{margin:8px 0 14px}details{margin-top:18px}summary{min-height:36px;cursor:pointer;color:var(--secondary-text-color,#52636c)}details label{margin-top:12px;font-size:14px}.message{margin-top:14px;line-height:1.45;white-space:pre-wrap;overflow-wrap:anywhere;min-height:22px}.warning{color:var(--warning-color,#9c6500)}.foot{font-size:12px;margin-top:18px;color:var(--secondary-text-color,#52636c)}[hidden]{display:none!important}
      @media(max-width:360px){ha-card{padding:16px}.header h2{font-size:21px}.car{max-width:65%}.actions button{min-width:80px}}
    </style><ha-card>
      <div class="header"><h2 data-view="title">Car charging</h2><select class="car" aria-label="Car"></select></div>
      <div class="state" data-view="status" role="status">Choose your car</div><div class="detail" data-view="detail"></div>
      <div class="meter" role="progressbar" aria-label="Current charge" aria-valuemin="0" aria-valuemax="100"><span></span></div>
      <div class="soc"><span><strong data-view="soc">—</strong> now</span><span data-view="ceiling"></span></div>
      <form><label>Finish charging by<input name="finish" type="datetime-local" required aria-label="Finish charging by"><small data-view="zone"></small><div class="presets"><button type="button" data-action="seven">Tomorrow 7 am</button><button type="button" data-action="ten">Tomorrow 10 am</button></div></label>
      <label>At least <input name="minimum" type="number" min="0" max="100" step="1" required aria-label="Minimum charge"> %<small>It may charge higher when useful, up to the car’s limit.</small></label>
      <details><summary>When to prepare for charging</summary><label>Rough charging day<select name="schedule" aria-label="Rough charging schedule"></select></label><label data-view="custom-row">Custom start<input name="custom" type="datetime-local" aria-label="Custom charging start"></label><div class="help">Keep this rough plan up to date so the home can prepare energy. Plug in when you get home.</div></details>
      <button type="submit" class="primary">Save charging plan</button><button type="button" data-action="reload" hidden>Reload latest plan</button></form>
      <div class="control"><h3>Charging controls</h3><div class="info" data-view="control-detail">Controls can be connected later. Saving a plan does not start the car.</div><button type="button" data-action="enable" hidden>Enable automatic charging</button><div class="actions"><button type="button" data-action="automatic">Automatic</button><button type="button" data-action="now">Charge now</button><button type="button" data-action="pause">Pause</button></div></div>
      <div class="message" data-view="message" role="alert"></div><div class="foot">Ready-by is a best-effort requirement, not a guarantee. Check that the car is plugged in.</div>
    </ha-card>`;
    const root=this.shadowRoot;
    root.querySelector("form").addEventListener("submit",event=>{event.preventDefault();this._save();});
    for(const field of root.querySelectorAll("form input,form select"))field.addEventListener("input",()=>{this._dirty=true;this._showCustom();this._message("Not saved yet");});
    root.querySelector(".car").addEventListener("change",event=>{this._selected=event.target.value;this._dirty=false;this._pending=undefined;this._stamp=undefined;this._update();});
    root.addEventListener("click",event=>{const action=event.target.closest("button[data-action]")?.dataset.action;if(!action)return;
      if(action==="seven" || action==="ten"){root.querySelector('[name="finish"]').value=tomorrow(action==="seven"?7:10,this._zone());this._dirty=true;this._message("Not saved yet");}
      if(action==="reload"){this._dirty=false;this._pending=undefined;this._stamp=undefined;this._message("");this._update();}
      if(action==="enable")this._enable();
      if(["automatic","now","pause"].includes(action))this._preference({automatic:"Automatic",now:"Charge now",pause:"Paused"}[action]);
    });
    this._update();
  }
  _showCustom(){const custom=this.shadowRoot.querySelector('[data-view="custom-row"]');if(custom)custom.hidden=this.shadowRoot.querySelector('[name="schedule"]').value!=="Custom date/time";}
  _fill(data){
    const root=this.shadowRoot,zone=this._zone();
    root.querySelector('[name="minimum"]').value=String(data.minimum_soc ?? 80);
    root.querySelector('[name="finish"]').value=data.finish_by ? wallTime(data.finish_by,zone) : tomorrow(7,zone);
    const mode=this._request()?.state || data.mode;
    root.querySelector('[name="schedule"]').value=["Off","Skip"].includes(mode) || !mode ? "Tonight" : mode;
    root.querySelector('[name="custom"]').value=data.custom_start ? wallTime(data.custom_start,zone) : data.start ? wallTime(data.start,zone) : "";
    this._baseRevision=data.request_updated_at || "";this._showCustom();
  }
  _update(){
    if(!this.shadowRoot.querySelector("ha-card") || !this._hass)return;
    const list=profiles(this._hass),selector=this.shadowRoot.querySelector(".car"),signature=JSON.stringify(list);
    if(this._profileList!==signature){selector.replaceChildren(...list.map(car=>{const option=document.createElement("option");option.value=car.id;option.textContent=car.name;return option;}));this._profileList=signature;}
    if(!this._selected && list.length)this._selected=list[0].id;
    selector.value=this._selected || "";selector.hidden=list.length<2;
    const request=this._request(),data=request?.attributes || {},valid=data.charging_request===true && data.request_api_version===1;
    this._text("title",this._config.title || (data.ev_name ? `${data.ev_name} charging` : "Car charging"));
    this._text("zone",this._zone().replaceAll("_"," "));
    const schedule=this.shadowRoot.querySelector('[name="schedule"]');
    const choices=(request?.attributes?.options || ["Tonight","Tomorrow night","Custom date/time","Auto","Skip"]).filter(x=>x!=="Off");
    const optionSignature=JSON.stringify(choices);if(this._options!==optionSignature){schedule.replaceChildren(...choices.map(choice=>{const option=document.createElement("option");option.value=choice;option.textContent=({Auto:"Automatically choose a day",Skip:"No planned charge"})[choice] || choice;return option;}));this._options=optionSignature;}
    if(this._pending && valid){const matches=Object.entries(this._pending).every(([key,value])=>key==="expected_revision" || (["finish_by","custom_start"].includes(key) ? Date.parse(data[key])===Date.parse(value) : data[key]===value));if(matches){this._pending=undefined;if(this._savedForm)this._dirty=false;this._message(this._savedForm ? "Charging plan saved" : "Charging preference updated");this._savedForm=false;}}
    const stamp=JSON.stringify([this._selected,data.request_updated_at,data.finish_by,data.minimum_soc,data.mode,data.custom_start,request?.state]);
    if(valid && !this._dirty && !this._pending && this._stamp!==stamp){this._fill(data);this._stamp=stamp;}
    const controller=this._controller(),control=this._controllerStatus(),enabled=controller?.state==="on";
    const soc=numeric(this._state(this._config.soc_entity || data.soc_entity)?.state),ceiling=numeric(this._state(this._config.charge_limit_entity || data.charge_limit_entity)?.state);
    const plugged=this._state(this._config.plugged_entity || control?.attributes.plugged_entity)?.state;
    const powerState=this._state(this._config.power_entity || control?.attributes.power_entity),power=numeric(powerState?.state),watts=power===undefined ? undefined : power*(powerState.attributes.unit_of_measurement==="kW"?1000:1);
    this._text("soc",soc===undefined ? "—" : `${Math.round(soc)}%`);this._text("ceiling",ceiling===undefined ? "Car limit not linked" : `Car limit ${Math.round(ceiling)}%`);
    const meter=this.shadowRoot.querySelector(".meter");meter.querySelector("span").style.width=`${Math.max(0,Math.min(100,soc ?? 0))}%`;meter.setAttribute("aria-valuenow",String(soc ?? 0));
    let status=!valid ? "Charging setup needed" : data.control_mode==="Paused" ? "Charging paused" : watts>200 ? "Charging" : plugged==="off" ? "Not plugged in" : soc!==undefined && soc>=data.minimum_soc ? "Required charge reached" : data.start ? "Charging plan ready" : "Choose when you need the car";
    if(enabled && control?.state==="Needs attention")status="Charging needs attention";
    this._text("status",status);
    const deadline=data.finish_by ? new Intl.DateTimeFormat(this._hass.locale?.language || "en",{timeZone:this._zone(),weekday:"short",hour:"numeric",minute:"2-digit"}).format(new Date(data.finish_by)) : undefined;
    this._text("detail",!valid ? "Update unPlugged Forecast and choose a Charge schedule entity in the card editor." : ceiling!==undefined && ceiling<data.minimum_soc ? `The car’s ${ceiling}% limit is below the ${data.minimum_soc}% requested. Adjust the car limit to meet this plan.` : deadline ? `At least ${data.minimum_soc}% by ${deadline}${plugged==="off" ? " · plug in when you get home" : ""}` : "Set a finish time and required charge, then save.");
    const missing=controller?.attributes.missing_bindings || [];
    this._text("control-detail",!controller ? "Charger control is not connected yet. Plans can still be saved." : missing.length ? "Setup is incomplete. Add the remaining charger bindings in HAEO Dispatch → Configure." : !enabled ? "Automatic control is off. Enable it only after the charger and HAEO bindings have been checked." : control?.attributes.reason || "Automatic charger control is enabled.");
    const enable=this.shadowRoot.querySelector('[data-action="enable"]');enable.hidden=!controller || enabled || !!missing.length;
    for(const button of this.shadowRoot.querySelectorAll(".actions button")){
      button.disabled=this._busy || !valid || !enabled || (!!this._dirty && button.dataset.action!=="pause");
      button.setAttribute("aria-pressed",String(({automatic:"Automatic",now:"Charge now",pause:"Paused"})[button.dataset.action]===(data.control_mode || "Automatic")));
    }
    for(const input of this.shadowRoot.querySelectorAll("form input,form select,button.primary,.presets button"))input.disabled=this._busy || !valid;
    this.shadowRoot.querySelector('[data-action="reload"]').hidden=!this._dirty || this._baseRevision===(data.request_updated_at || "");
  }
  async _save(){
    const data=this._request()?.attributes || {},root=this.shadowRoot;
    if(this._baseRevision!==(data.request_updated_at || "")){this._message("The plan changed elsewhere. Reload the latest plan before saving.");this._update();return;}
    try{
      const minimum=numeric(root.querySelector('[name="minimum"]').value);if(minimum===undefined || minimum<0 || minimum>100)throw new Error("Choose a required charge from 0 to 100 percent");
      const finish=utcTime(root.querySelector('[name="finish"]').value,this._zone(),data.finish_by);if(Date.parse(finish)<=Date.now())throw new Error("Choose a finish time in the future");
      const mode=root.querySelector('[name="schedule"]').value;
      const changes={minimum_soc:minimum,finish_by:finish,mode,expected_revision:this._baseRevision};
      if(mode==="Custom date/time")changes.custom_start=utcTime(root.querySelector('[name="custom"]').value,this._zone(),data.custom_start);
      await this._send(changes,true);
    }catch(error){this._message(error.message || String(error));}
  }
  async _send(changes,form=false){
    if(this._busy || !this._selected)return;
    this._busy=true;this._update();
    try{
      await this._hass.callService("unplugged_forecast","set_charge_request",{entity_id:this._selected,...changes});
      this._pending={...changes};delete this._pending.expected_revision;this._savedForm=form;this._message("Request sent; waiting for Home Assistant confirmation.");
    }catch(error){this._message(error.message || String(error));}
    finally{this._busy=false;this._update();}
  }
  async _preference(mode){
    if(this._controller()?.state!=="on"){this._message("Connect and enable charger control first. Your saved plan is unchanged.");return;}
    await this._send({control_mode:mode,expected_revision:this._request()?.attributes.request_updated_at || ""});
  }
  async _enable(){
    const id=this._controllerId();if(!id || this._busy)return;
    this._busy=true;this._message("Enabling the configured charger controller…");this._update();
    try{await this._hass.callService("switch","turn_on",{entity_id:id});this._message("Enable requested; check charging status for confirmation.");}
    catch(error){this._message(error.message || String(error));}
    finally{this._busy=false;this._update();}
  }
}

class FamilyChargeEditor extends HTMLElement {
  constructor(){super();this.attachShadow({mode:"open"});this._config={};}
  setConfig(config){this._config={...config};this._render();}
  set hass(hass){this._hass=hass;this._render();}
  _render(){
    this.shadowRoot.innerHTML='<style>:host{display:block}label{display:block;margin:14px 0}input,select{display:block;width:100%;font:inherit;padding:10px;margin-top:6px;box-sizing:border-box}</style><p>Choose the car’s unPlugged Charge schedule. Other inputs are optional and can be connected later. Charger control is configured separately in HAEO Dispatch.</p>';
    for(const [key,label,domain] of [["schedule_entity","Car / Charge schedule","select"],["title","Card title"],["controller_entity","EV charging enabled switch (optional)","switch"],["soc_entity","Car SoC (optional override)","sensor"],["plugged_entity","Plugged-in sensor (optional)","binary_sensor"],["power_entity","Charging power (optional)","sensor"],["charge_limit_entity","Car charge limit (optional override)","number,sensor"]]){
      const row=document.createElement("label");row.append(document.createTextNode(label));let field;
      if(domain){field=document.createElement("select");const empty=document.createElement("option");empty.value="";empty.textContent="Automatic / not connected";field.append(empty);
        for(const [id,state] of Object.entries(this._hass?.states || {}).filter(([id,s])=>domain.split(",").includes(id.split(".")[0]) && (key!=="schedule_entity" || s.attributes.charging_request===true)).sort(([a],[b])=>a.localeCompare(b))){const option=document.createElement("option");option.value=id;option.textContent=state.attributes.friendly_name || id;field.append(option);}
        if(this._config[key] && ![...field.options].some(o=>o.value===this._config[key])){const option=document.createElement("option");option.value=this._config[key];option.textContent=this._config[key]+" (not available)";field.append(option);}
      }else field=document.createElement("input");
      field.value=this._config[key] || "";field.setAttribute("aria-label",label);
      field.addEventListener("change",()=>{const config={...this._config};if(field.value)config[key]=field.value;else delete config[key];this._config=config;this.dispatchEvent(new CustomEvent("config-changed",{detail:{config},bubbles:true,composed:true}));});row.append(field);this.shadowRoot.append(row);
    }
  }
}
if(!customElements.get("unplugged-charge-card"))customElements.define("unplugged-charge-card",FamilyChargeCard);
if(!customElements.get("unplugged-charge-card-editor"))customElements.define("unplugged-charge-card-editor",FamilyChargeEditor);
window.customCards=window.customCards || [];
if(!window.customCards.some(card=>card.type==="unplugged-charge-card"))window.customCards.push({type:"unplugged-charge-card",name:"Family EV Charging",description:"Required charge and finish time, with optional HAEO charger control",preview:true});
