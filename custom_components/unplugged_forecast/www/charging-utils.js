export function numeric(value) {
  if(value===null || value===undefined || String(value).trim()==="")return undefined;
  const n=Number(value);return Number.isFinite(n) ? n : undefined;
}
export function wallTime(instant,zone) {
  const at=new Date(instant);if(!Number.isFinite(+at))return "";
  const parts=Object.fromEntries(new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).formatToParts(at).map(p=>[p.type,p.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}
export function utcTime(value,zone,preferred) {
  if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value))throw new Error("Choose a finish date and time");
  if(preferred && wallTime(preferred,zone)===value)return new Date(preferred).toISOString();
  const naive=Date.parse(value+":00Z");
  if(!Number.isFinite(naive))throw new Error("Choose a valid date and time");
  const candidates=new Set();
  for(let delta=-36;delta<=36;delta+=6) {
    const sample=naive+delta*3600000;
    const local=Date.parse(wallTime(sample,zone)+":00Z");
    const candidate=naive-(local-sample);
    if(wallTime(candidate,zone)===value)candidates.add(candidate);
  }
  if(!candidates.size)throw new Error("That local time does not exist because the clocks change; choose another time");
  return new Date(Math.min(...candidates)).toISOString();
}
export function tomorrow(hour,zone,now=Date.now()) {
  const day=wallTime(now,zone).slice(0,10),next=new Date(Date.parse(day+"T12:00:00Z")+86400000).toISOString().slice(0,10);
  return next+"T"+String(hour).padStart(2,"0")+":00";
}
export function profiles(hass) {
  return Object.entries(hass?.states || {}).filter(([id,s])=>id.startsWith("select.") && s.attributes?.charging_request===true && s.attributes?.request_api_version===1)
    .map(([id,s])=>({id,name:s.attributes.ev_name || s.attributes.friendly_name || id}));
}
