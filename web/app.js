'use strict';
const $ = s => document.querySelector(s);
const ranges = [...document.querySelectorAll('.ranges button')];
const grades = ['Good','Medium','Bad','No data'];
const colors = ['#72ffcc','#ffda7e','#ff628a','#9999be'];
const date = t => new Date(t*1000);
const pad = n => String(n).padStart(2,'0');
function time(t,seconds=false){
  const d=date(t);
  return pad(d.getHours())+':'+pad(d.getMinutes())+(seconds?':'+pad(d.getSeconds()):'');
}
const panels = [['PM2.5','µg/m³',5,15,0],['CO₂','ppm',800,1500,400],['HCHO','mg/m³',.05,.10,0]]
.map(([name,unit,low,high,base],i)=>{
  const el=$('#row').content.firstElementChild.cloneNode(true);
  el.querySelector('h2').textContent=name;
  el.querySelector('.unit').textContent=unit;
  $('#panels').append(el);
  const c=el.querySelector('canvas');
  c.setAttribute('aria-label',name+' history. Use arrow keys to inspect readings and Escape for live.');
  return {el,c,low,high,base,idx:i+1,fmt:v=>v==null?'–':v.toFixed(i===2?2:0),
    grade:v=>v==null?3:v<=low?0:(i===1?v<high:v<=high)?1:2};
});
let now=Date.now()/1000|0, online=false, rows=[], span=300, end=null, cursor=null, drag=null;
let shown=[], start, stop, revision=null, serverDown=false, synced=false;
const clamp=(v,l,h)=>Math.max(l,Math.min(v,h));
// Use local wall time at each boundary, including both sides of a DST change.
function* ticks(from,to,step){
  for(let t=Math.ceil(from/60)*60;t<=to;t+=60){
    if((t-date(t).getTimezoneOffset()*60)%step===0)yield t;
  }
}
function plot(p,selected){
  const {el,c,low,high,base,idx,fmt,grade}=p;
  const val=selected?.[idx], level=grade(val);
  el.style.setProperty('--grade',colors[level]);
  el.querySelector('output').textContent=fmt(val);
  el.querySelector('strong').textContent=grades[level];
  const values=shown.map(r=>r[idx]).filter(v=>v!=null);
  const ext=idx===1?[['PM1',selected?.[4]],['PM10',selected?.[5]]]:
    [['Low',values.length?Math.min(...values):null],['High',values.length?Math.max(...values):null]];
  el.querySelector('.extra').replaceChildren(...ext.map(([k,v])=>{
    const item=document.createElement('span'), b=document.createElement('b');
    b.textContent=fmt(v);item.append(k+' ',b);return item;
  }));
  const w=c.clientWidth,h=c.clientHeight,dpr=Math.min(devicePixelRatio,3);
  const l=52, r=w-20, b=h-30, top=17, ctx=c.getContext('2d');
  p.px=l;p.width=r-l;
  c.width=w*dpr;c.height=h*dpr;ctx.scale(dpr,dpr);
  ctx.font='12px monospace';ctx.textBaseline='middle';
  const max=Math.max(base,...values);
  let peak=max;
  if(idx===1&&values.length>=30){
    const skip=Math.max(1,Math.floor(values.length/100));
    peak=values.sort((a,b)=>a-b)[values.length-1-skip];
  }
  const cap=idx===1?Math.max(6,Math.ceil(peak*7/6)):idx===2?Math.max(1000,Math.ceil(max*1.1/100)*100):Math.max(.12,Math.ceil(max*115)/100);
  const x=t=>l+(r-l)*(t-start)/span, y=v=>b-(b-top)*(Math.min(v,cap)-base)/(cap-base);
  function line(a,b,c,d,col,weight=1){
    ctx.strokeStyle=col;ctx.lineWidth=weight;
    ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(c,d);ctx.stroke();
  }
  let step=({300:60,3600:600,21600:3600,86400:14400})[span];
  if(w<470)step*=2;
  let last=-100;
  for(const t of ticks(start,stop,step)){
    const midnight=time(t)==='00:00',xx=x(t);
    ctx.setLineDash(midnight?[3,4]:[]);
    line(xx,top,xx,b,midnight?'#9697c6':'#313156');
    const label=clamp(xx,l,w-25);
    if(label-last>=46){
      ctx.fillStyle=midnight?'#ffffff':'#b4b4d7';ctx.textAlign='center';
      ctx.fillText(time(t),label,b+16);last=label;
    }
  }
  ctx.textAlign='right';ctx.setLineDash([]);
  line(l,b,r,b,'#53547b');
  ctx.fillStyle='#b4b4d7';ctx.fillText(fmt(base),l-8,b);
  let previousLabel=b;
  for(const [mark,color] of [[low,colors[1]],[high,colors[2]]]){
    if(mark>cap)continue;
    ctx.setLineDash([4,6]);line(l,y(mark),r,y(mark),color+'70');
    if(previousLabel-y(mark)>=15 && y(mark)-top>=15){
      ctx.fillStyle=color;ctx.fillText(fmt(mark),l-8,y(mark));
      previousLabel=y(mark);
    }
  }
  ctx.fillStyle='#b4b4d7';ctx.fillText(fmt(cap),l-8,top);
  ctx.setLineDash([]);ctx.lineCap='round';
  let prev=null;
  for(const row of shown){
    const v=row[idx], t=row[0];
    if(v==null){prev=null;continue}
    const xx=x(t), yy=y(v);
    if(v>cap){
      ctx.fillStyle=colors[grade(v)];ctx.beginPath();
      ctx.moveTo(xx,top-9);ctx.lineTo(xx-4,top-3);ctx.lineTo(xx+4,top-3);ctx.fill();
    }
    // Polls are five seconds apart. A failed poll backs off to ten seconds.
    if(prev&&t-prev[0]<10){
      const a=prev[idx],sx=x(prev[0]);
      const cuts=[0,1,...[low,high,cap].map(m=>(m-a)/(v-a)).filter(f=>f>0&&f<1)].sort((a,b)=>a-b);
      for(let j=1;j<cuts.length;j++){
        const f=cuts[j-1],g=cuts[j];
        line(sx+(xx-sx)*f,y(a+(v-a)*f),sx+(xx-sx)*g,y(a+(v-a)*g),colors[grade(a+(v-a)*(f+g)/2)],2.3);
      }
    }else{
      ctx.fillStyle=colors[grade(v)];ctx.fillRect(xx-1.6,yy-1.6,3.2,3.2);
    }
    prev=row;
  }
  if(selected&&val!=null){
    const xx=x(selected[0]),yy=y(val);
    if(cursor!=null)line(xx,top,xx,b,'#c7c7ec');
    ctx.fillStyle=colors[level]+'44';ctx.fillRect(xx-6,yy-6,12,12);
    ctx.fillStyle=colors[level];ctx.fillRect(xx-3,yy-3,6,6);
  }
}
function nearestIndex(t){
  return shown.reduce((best,row,i)=>Math.abs(row[0]-t)<Math.abs(shown[best][0]-t)?i:best,0);
}
function draw(){
  stop=end??now;start=stop-span;
  shown=rows.filter(r=>r[0]>=start&&r[0]<=stop);
  // Keep the inspection near its original time as the retention window rolls.
  if(cursor!=null)cursor=shown.length?shown[nearestIndex(cursor)][0]:null;
  const selected=cursor==null?((online||end!=null)?shown.at(-1):null):
    shown[nearestIndex(cursor)];
  for(const p of panels)plot(p,selected);
  $('#clock').textContent=serverDown&&!synced?'--:--:--':time(now,true);
  $('#status').textContent=serverDown?(synced?'Last sync':'Server offline'):online?'Connected':'Meter offline';
  $('#status').classList.toggle('ok',online);
  const day=date(selected?.[0]??stop).toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'});
  $('#date').textContent=day+((end!=null||cursor!=null)&&selected?' · '+time(selected[0],true):'');
  $('#live').hidden=end==null;
  $('#prev').disabled=!rows.length||start<=rows[0][0];
  $('#next').disabled=end==null||end>=now;
  $('#export').disabled=!shown.length;
  ranges.forEach(btn=>btn.setAttribute('aria-pressed',+btn.value===span));
  $('#caption').textContent=cursor!=null?'Inspecting the nearest reading · Esc to resume':
    end!=null?(selected?'Historical reading · Esc to resume':'No readings in this window.'):
    serverDown?'Server offline. Retrying automatically.':
    !online?'No live data. Retrying automatically.':
    !shown.length?'No readings in this window.':
    'Recorded since '+time(rows[0][0],true)+' · Select a point to inspect all charts';
}
function live(){end=cursor=null;draw()}
function move(t){
  cursor=null;
  if(!rows.length){live();return}
  end=t>=now?null:Math.max(t,Math.min(now,rows[0][0]+span));
  if(end>=now)end=null;
  draw();
}
$('#prev').onclick=()=>move(stop-span);
$('#next').onclick=()=>move(stop+span);
$('#live').onclick=live;
ranges.forEach(btn=>btn.onclick=()=>{span=+btn.value;cursor=null;move(stop)});
for(const p of panels){
  const {c}=p;
  c.onpointerdown=e=>{
    if(!rows.length)return;
    c.setPointerCapture(e.pointerId);drag={x:e.clientX,stop};
  };
  c.onpointermove=e=>{
    if(drag&&(drag.moved||Math.abs(e.clientX-drag.x)>6)){
      drag.moved=true;
      const target=Math.round(drag.stop-(e.clientX-drag.x)*span/p.width);
      // A pinned 24-hour view may already contain every retained sample.
      if(target<=stop && rows.length && start<=rows[0][0])return;
      move(target);
    }
  };
  c.onpointercancel=()=>{drag=null};
  c.onpointerup=e=>{
    c.onpointermove(e);
    if(drag&&!drag.moved&&shown.length){
      end=stop;cursor=start+span*clamp((e.clientX-c.getBoundingClientRect().left-p.px)/p.width,0,1);
      cursor=shown[nearestIndex(cursor)][0];draw();
    }
    drag=null;
  };
  c.onkeydown=e=>{
    if(!shown.length||!['ArrowLeft','ArrowRight'].includes(e.key))return;
    e.preventDefault();end=stop;
    const i=cursor==null?shown.length-1:nearestIndex(cursor);
    cursor=shown[clamp(i+(e.key==='ArrowRight'?1:-1),0,shown.length-1)][0];draw();
  };
}
document.addEventListener('keydown',e=>{if(e.key==='Escape')live()});
$('#export').onclick=()=>{
  const text=['utc,pm25_ug_m3,co2_ppm,hcho_mg_m3,pm1_ug_m3,pm10_ug_m3',
    ...shown.map(([t,...v])=>[date(t).toISOString(),...v].join(','))].join('\n');
  const a=document.createElement('a');a.download='air-meter-'+stop+'.csv';
  a.href=URL.createObjectURL(new Blob([text],{type:'text/csv'}));a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);
};
async function readings(since,version){
  const res=await fetch('/api/readings?since='+since+version,{signal:AbortSignal.timeout(6000)});
  if(!res.ok)throw Error();
  return res.json();
}
async function refresh(){
  try{
    const since=rows.at(-1)?.[0]??0;
    const version=revision?'&revision='+encodeURIComponent(revision):'';
    let data=await readings(since,version);
    const rollback=data.now<since||data.now<now;
    if(rollback&&data.revision===revision)data=await readings(0,'');
    if(rollback||data.revision!==revision)rows=[];
    revision=data.revision;
    now=data.now;online=data.online;
    rows=rows.concat(data.rows).filter(r=>r[0]>now-86400&&r[0]<=now);
    if(data.current){
      const latest=data.fields.map(key=>data.current[key]);
      while(rows.length&&rows.at(-1)[0]>=latest[0])rows.pop();
      rows.push(latest);
    }
    // A replacement snapshot can still contain the point being inspected.
    if(end!=null){
      if(!rows.length||end<rows[0][0])cursor=end=drag=null;
      else{
        end=Math.min(end,now);
      }
    }
    synced=true;serverDown=false;
  }catch{online=false;serverDown=true}
  draw();setTimeout(refresh,5000);
}
window.addEventListener('resize',draw);
refresh();
