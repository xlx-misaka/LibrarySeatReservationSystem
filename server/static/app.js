const el=id=>document.getElementById(id), show=(id,x)=>el(id).textContent=x;
const states={FREE:"可登记",RESERVED:"等待预约人签到",ACTIVE:"已登记",AWAY:"暂离保留",VERIFY:"待核实"};
const lights={green:"绿灯",red:"红灯",yellow_blink:"黄灯闪烁",purple_verify:"紫灯"};
const time=t=>new Date(t*1000).toLocaleString("zh-CN",{hour12:false});
let first=true, notification;
async function post(path,body){
  const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const data=await r.json(), out=document.querySelector("output");
  out.textContent=data.error||"已保存"; out.hidden=false;
  clearTimeout(notification); notification=setTimeout(()=>out.hidden=true,3000);
  if(r.ok) refresh();
}
el("cards").onsubmit=e=>{e.preventDefault();post("cards",{a:el("a").value,b:el("b").value})};
el("reserve").onsubmit=e=>{
  e.preventDefault();
  const start=el("start").value?new Date(el("start").value).getTime()/1000:Date.now()/1000;
  post("reservations",{card_uid:el("owner").value,start,end:start+Number(el("duration").value)});
};
async function refresh(){
  try{
    const s=await (await fetch("/api/status")).json();
    show("clock",time(s.now));show("state",states[s.state]);show("limit",s.checkin);
    show("net",!s.online?"B 板离线 · 暂停释放":s.fresh?"B 板在线":"采样中断 · 暂停释放");
    show("sensor",(s.reading?.valid?s.reading.distance_cm+" cm":"无有效距离")+" / "+(s.physical==null?"判定中":s.physical?"占用":"空置"));
    el("lamp").style.background=s.fresh?({green:"#56ee99",red:"#ff7166",yellow_blink:"#ffda68",purple_verify:"#cf98ff"}[s.actual]||"gray"):"gray";
    show("light","目标 "+lights[s.desired]+" · 回读 "+(s.fresh&&lights[s.actual]||"未知"));
    show("session",s.session?"登记卡 "+s.session.card_uid+"　使用截止 "+time(s.session.deadline):"暂无有效登记");
    const r=s.reservations[0], expiry=s.expires??(r&&Math.min(r.start+s.checkin,r.end));
    show("timer",expiry&&(s.session||r.start<=s.now)?(s.state==="AWAY"?"暂离":s.session?"使用":"签到")+"剩余 "+Math.max(0,Math.ceil(expiry-s.now))+" 秒":"");
    if(first){el("a").value=s.a;el("b").value=s.b;first=false}
    if(el("owner").options[0]?.value!==s.a||el("owner").options[1]?.value!==s.b)
      el("owner").replaceChildren(new Option("A · "+s.a,s.a),new Option("B · "+s.b,s.b));
    el("upcoming").replaceChildren(...s.reservations.map(x=>{
      const p=document.createElement("p");p.textContent=x.card_uid+"　"+time(x.start)+" 至 "+time(x.end);return p;
    }));
    const logs=await (await fetch("/api/events?q="+encodeURIComponent(el("query").value))).json();
    el("rows").replaceChildren(...logs.map(x=>{
      const tr=document.createElement("tr");
      for(const value of [time(x.ts),x.card_uid,x.reason,states[x.old_state]+" → "+states[x.new_state],x.event_id]){
        const cell=tr.insertCell();cell.textContent=value||"—";cell.title=value||"";
      } return tr;
    }));
  }catch{show("net","无法连接服务")}
}
refresh();setInterval(refresh,1000);
