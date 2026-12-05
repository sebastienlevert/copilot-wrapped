"use strict";
const WrappedShare=(()=>{
  const toolNames=new Set(["Read files","Search code","Find files","Edit files","Run commands","Delegate","Coordinate agents","Load skills","Research","Query data","MCP tools","Other tools"]);
  const personas={
    "The Conductor":["You bring the agents. They bring the ensemble.","At least five recorded subagent starts."],
    "The Alchemist":["A little context. The right skill. Something new.","At least ten recorded skill invocations."],
    "The Maker":["Less blank canvas. More things that exist.","Editing is at least 20% of recorded tool calls, with five or more edits."],
    "The Constant":["Not a sprint. A very good habit.","Prompts on at least seven consecutive calendar days."],
    "The Night Shift":["Quiet hours. Loud ideas.","More than half your recorded prompts arrived between 22:00 and 06:00."],
    "The Pathfinder":["Every good build starts with a little curiosity.","Your starting archetype; no specialist threshold was met."]
  };
  const modelPattern=/^(?:gpt-\d+(?:\.\d+)?(?:-(?:codex|mini|nano|sol|terra|astra|luna|fast))*|claude-(?:opus|sonnet|haiku)(?:-\d+(?:[.-]\d+)*)?|gemini-\d+(?:\.\d+)?(?:-(?:pro|flash|neon|preview))*|o[134](?:-mini)?|auto|hydrafusion(?:-max)?|grok-\d+(?:\.\d+)?)$/;
  const fields=["v","year","handle","demo","prompts","sessions","activeDays","streak","toolCalls","skills","agents","hours","tools","models","persona","timezone"];
  const invalid=()=>new Error("This share link is invalid, too large, or from an unsupported version.");
  const count=n=>Number.isSafeInteger(n)&&n>=0&&n<=1e15;
  const day=86400000;
  function date(value){
    if(typeof value!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(value))throw invalid();
    const time=Date.parse(value+"T00:00:00Z");
    if(!Number.isFinite(time)||new Date(time).toISOString().slice(0,10)!==value)throw invalid();
    return time;
  }
  function calendar(value,year,activeDays){
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).length!==2||!Object.hasOwn(value,"start")||!Object.hasOwn(value,"levels"))throw invalid();
    const start=date(value.start);
    if(typeof value.levels!=="string"||!/^[0-4]{365,366}$/.test(value.levels))throw invalid();
    const active=[...value.levels].filter(level=>level!=="0").length;
    if(year==="All time"){
      if(value.levels.length!==366||active>activeDays)throw invalid();
    }else if(value.start!==year+"-01-01"||value.levels.length!==(Date.UTC(Number(year)+1,0,1)-start)/day||active!==activeDays)throw invalid();
    date(new Date(start+(value.levels.length-1)*day).toISOString().slice(0,10));
    return {start:value.start,levels:value.levels};
  }
  function calendarFromStats(data){
    if(data.shared_summary){
      if(!data.calendar)throw new Error("Daily activity was not included in this shared report.");
      return data.calendar;
    }
    if(data.period==="All time"&&!data.coverage.last_prompt)throw new Error("No recorded prompt dates are available to share.");
    const end=data.period==="All time"?date(data.coverage.last_prompt):Date.UTC(Number(data.period)+1,0,1)-day;
    const start=data.period==="All time"?end-365*day:date(data.period+"-01-01"),counts=[];
    for(let time=start;time<=end;time+=day)counts.push(data.days[new Date(time).toISOString().slice(0,10)]||0);
    const max=Math.max(...counts,1);
    return {start:new Date(start).toISOString().slice(0,10),levels:counts.map(n=>n?Math.ceil(4*Math.sqrt(n/max)):0).join("")};
  }
  function handle(value){
    if(typeof value!=="string")throw new Error("Enter your GitHub handle.");
    const name=value.trim().replace(/^@/,"");
    if(!/^[A-Za-z0-9](?:[A-Za-z0-9_-]{0,37}[A-Za-z0-9])?$/.test(name))throw new Error("Use a GitHub handle of 1-39 letters, numbers, hyphens or underscores.");
    return name;
  }
  function rows(value,limit,allowed){
    if(!Array.isArray(value)||value.length>limit)throw invalid();
    const seen=new Set();
    return value.map(row=>{
      if(!Array.isArray(row)||row.length!==2||typeof row[0]!=="string"||row[0].length>64||!allowed(row[0])||!count(row[1])||seen.has(row[0]))throw invalid();
      seen.add(row[0]);return [row[0],row[1]];
    }).sort((a,b)=>b[1]-a[1]);
  }
  function validate(value){
    if(!value||typeof value!=="object"||Array.isArray(value))throw invalid();
    const keys=Object.keys(value);
    if(fields.some(key=>!Object.hasOwn(value,key))||keys.some(key=>!fields.includes(key)&&key!=="tokens"&&key!=="calendar")||value.v!==1)throw invalid();
    if(typeof value.year!=="string"||(value.year!=="All time"&&(!/^\d{4}$/.test(value.year)||Number(value.year)<1970)))throw invalid();
    if(typeof value.demo!=="boolean"||!["UTC","Local"].includes(value.timezone)||!Object.hasOwn(personas,value.persona))throw invalid();
    for(const key of ["prompts","sessions","activeDays","streak","toolCalls","skills","agents"])if(!count(value[key]))throw invalid();
    if(value.activeDays>value.prompts||value.streak>value.activeDays||(value.year!=="All time"&&value.activeDays>366))throw invalid();
    if(!Array.isArray(value.hours)||value.hours.length!==24||!value.hours.every(count)||value.hours.reduce((a,b)=>a+b,0)!==value.prompts)throw invalid();
    const result={v:1,year:value.year,handle:handle(value.handle),demo:value.demo,
      prompts:value.prompts,sessions:value.sessions,activeDays:value.activeDays,streak:value.streak,
      toolCalls:value.toolCalls,skills:value.skills,agents:value.agents,hours:[...value.hours],
      tools:rows(value.tools,6,name=>toolNames.has(name)),
      models:rows(value.models,4,name=>name==="Other model"||modelPattern.test(name)),
      persona:value.persona,timezone:value.timezone};
    if(result.tools.reduce((sum,row)=>sum+row[1],0)>result.toolCalls)throw invalid();
    if(Object.hasOwn(value,"calendar"))result.calendar=calendar(value.calendar,value.year,value.activeDays);
    if(Object.hasOwn(value,"tokens")){
      const t=value.tokens;
      if(t!==null&&(!t||typeof t!=="object"||Array.isArray(t)||Object.keys(t).length!==2||!count(t.input)||!count(t.output)))throw invalid();
      result.tokens=t===null?null:{input:t.input,output:t.output};
    }
    return result;
  }
  function fromStats(data,name,includeTokens=false,includeCalendar=false){
    if(data.local_only===true)throw new Error("This report is local-only. Regenerate with --shareable to create links.");
    const result={v:1,year:data.period,handle:handle(name),demo:data.demo===true,
      prompts:data.prompts,sessions:data.sessions,activeDays:data.active_days,streak:data.streak,
      toolCalls:data.tool_calls,skills:data.skills,agents:data.agents,hours:data.hours,
      tools:data.tools.slice(0,6).map(row=>row.slice(0,2)),
      models:data.models.slice(0,4).map(row=>row.slice(0,2)),persona:data.persona.name,
      timezone:data.timezone==="UTC"?"UTC":"Local"};
    if(includeCalendar)result.calendar=calendarFromStats(data);
    if(includeTokens){
      if(data.include_tokens!==true)throw new Error("Token figures are not available in this report.");
      result.tokens=data.tokens&&data.coverage.usage_calls>0?{input:data.tokens.input,output:data.tokens.output}:null;
    }
    return validate(result);
  }
  function toStats(value){
    const s=validate(value),p=personas[s.persona];
    const data={version:1,demo:s.demo,period:s.year,handle:s.handle,shared_summary:true,local_only:false,
      prompts:s.prompts,sessions:s.sessions,active_days:s.activeDays,streak:s.streak,
      days:{},hours:s.hours,tools:s.tools,models:s.models,tool_calls:s.toolCalls,
      skills:s.skills,agents:s.agents,persona:{name:s.persona,line:p[0],reason:p[1]},
      timezone:s.timezone==="UTC"?"UTC":"Recorded local time",
      include_tokens:Object.hasOwn(s,"tokens"),coverage:{usage_calls:s.tokens?1:0,first_prompt:null,last_prompt:null,warnings:{}}};
    if(data.include_tokens)data.tokens=s.tokens;
    if(s.calendar)data.calendar=s.calendar;
    return data;
  }
  async function encode(value){
    const data=new TextEncoder().encode(JSON.stringify(validate(value)));
    if(data.length>16384)throw invalid();
    if(typeof CompressionStream!=="function")throw new Error("This browser cannot create share links. You can still save the PNG.");
    const compressed=new Uint8Array(await new Response(new Blob([data]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
    const encoded=btoa(String.fromCharCode(...compressed)).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
    if(encoded.length>2048)throw invalid();
    return "v=1&data="+encoded;
  }
  async function decode(fragment){
    if(fragment.length>2100)throw invalid();
    const params=new URLSearchParams(fragment.replace(/^#/,""));
    if([...params].length!==2||params.getAll("v").length!==1||params.getAll("data").length!==1||params.get("v")!=="1")throw invalid();
    const encoded=params.get("data");
    if(!encoded||!/^[A-Za-z0-9_-]{1,2048}$/.test(encoded)||typeof DecompressionStream!=="function")throw invalid();
    let bytes;
    try{bytes=Uint8Array.from(atob(encoded.replaceAll("-","+").replaceAll("_","/")+"=".repeat((4-encoded.length%4)%4)),c=>c.charCodeAt(0));}
    catch{throw invalid();}
    const reader=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate")).getReader();
    const chunks=[];let length=0;
    try{
      while(true){
        const {value,done}=await reader.read();if(done)break;
        length+=value.length;
        if(length>16384){await reader.cancel();throw invalid();}
        chunks.push(value);
      }
      const output=new Uint8Array(length);let offset=0;
      for(const chunk of chunks){output.set(chunk,offset);offset+=chunk.length;}
      return validate(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(output)));
    }catch{throw invalid();}
    finally{reader.releaseLock();}
  }
  return Object.freeze({handle,fromStats,toStats,encode,decode});
})();
