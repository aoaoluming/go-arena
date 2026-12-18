$('heat').onchange=draw
$('curve').onclick=e=>{stop();seek(Math.round(e.offsetX/$('curve').clientWidth*g.moves.length))}
function analysis(){
 const a=g.analysis
 if(!a?.length)return
 $('panel').hidden=false;document.querySelector('main').classList.add('enhanced')
 const r=a[i],prev=a[i-1],m=g.moves[i-1],total=g.moves.length
 const text=(id,v)=>$(id).textContent=v
 text('vis',r?r.visits+' 次搜索':'正在分析')
 text('black',r?'● '+r.black.toFixed(1)+'%':'● —')
 text('white',r?(100-r.black).toFixed(1)+'% ○':'— ○')
 $('fill').style.width=(r?.black||0)+'%'
 $('odds').hidden=!r
 text('lead',!r?'等待分析':Math.abs(r.lead)<.05?'双方持平':(r.lead>0?'黑':'白')+'领先 '+Math.abs(r.lead).toFixed(1)+' 目')
 text('at','第 '+i+' 手')
 text('end','已分析 '+(a.length-1)+' / '+total+' 手')
 const c=$('curve').getContext('2d'),x=k=>800*k/Math.max(total,1),y=k=>16+2.88*(100-a[k].black)
 c.clearRect(0,0,800,320);c.font='23px system-ui'
 for(let v of [100,50,0]){
 let h=16+(100-v)*2.88;c.fillStyle='#bccfc5';c.fillRect(0,h,800,2);c.fillStyle='#577368';c.fillText(v+'%',8,h+(v===100?25:-6))}
 c.beginPath();a.forEach((_,k)=>c.lineTo(x(k),y(k)));c.strokeStyle='#126553';c.lineWidth=5;c.stroke()
 c.fillStyle='#c44c2b';c.fillRect(x(i)-2,0,4,320)
 if(r){c.beginPath();c.arc(x(i),y(i),9,0,7);c.fill()}
 let lines=[],loss={B:[],W:[]}
 for(let k=1;k<=i&&k<a.length;k++){
 let move=g.moves[k-1],side=move.color,sign=side==='B'?1:-1
 if(move.point==='RESIGN')continue
 let drop=Math.max(0,(a[k-1].lead-a[k].lead)*sign)
 loss[side].push(drop)
 if(k===i){
 let delta=(r.black-prev.black)*sign
 lines.push((side==='B'?'黑':'白')+' '+m.point+' · 胜率变化 '+(delta>0?'+':'')+delta.toFixed(1)+' 个百分点',
 '本手目损 '+drop.toFixed(1)+' 目 · 落子前推荐 '+(prev.best||'—'))
 }}
 for(let side of ['B','W']){
 let l=loss[side];if(l.length)lines.push((side==='B'?'● 黑':'○ 白')+' 平均目损 '+(l.reduce((s,t)=>s+t,0)/l.length).toFixed(2)+' 目 · ≥ 5 目失误 '+l.filter(t=>t>=5).length+' 手')
 }
 $('metrics').innerText=lines.join('\n')
}
