// Animasi penjelas v4 (Canvas 2D). Tiap fungsi: ANIMS.nama = (g, tl, dur) menggambar di kanvas 960x660 (g). Tambahkan animasi baru di sini.
const YEL=[255,214,0],WHT=[255,255,255],GRY=[140,148,165],STEEL=[190,198,210],TAN=[214,178,120],GRN=[96,200,108],DGRN=[30,110,50],NAVY=[10,16,34];
const _s=x=>{x=Math.min(1,Math.max(0,x));return x*x*(3-2*x)};
const _c=(c,a=1)=>`rgba(${c[0]|0},${c[1]|0},${c[2]|0},${a})`;
function mixc(a,b,u){return[a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u,a[2]+(b[2]-a[2])*u]}
function lab(g,txt,x,y,size,col,a=1){if(a<=.01)return;g.save();g.globalAlpha*=a;g.font=`700 ${size}px Pop, sans-serif`;g.textAlign='center';g.textBaseline='middle';g.lineJoin='round';g.lineWidth=8;g.strokeStyle='rgba(6,8,16,.92)';g.strokeText(txt,x,y);g.fillStyle=_c(col);g.fillText(txt,x,y);g.restore()}
function line(g,p,q,col,w,cap='round'){g.beginPath();g.moveTo(p[0],p[1]);g.lineTo(q[0],q[1]);g.strokeStyle=_c(col);g.lineWidth=w;g.lineCap=cap;g.stroke()}
function disc(g,x,y,r,col){g.beginPath();g.arc(x,y,r,0,6.283);g.fillStyle=_c(col);g.fill()}
function steelGrad(g,x0,x1){const gr=g.createLinearGradient(x0,0,x1,0);gr.addColorStop(0,'#8f9aad');gr.addColorStop(.45,'#f1f4fa');gr.addColorStop(1,'#7c879b');return gr}
function seed(g,x,y,h,col=[118,224,138],w=4.2){g.lineCap='round';g.strokeStyle=_c(col);g.lineWidth=w;for(const q of[-9,0,9]){g.beginPath();g.moveTo(x+q*.3,y);g.quadraticCurveTo(x+q*.9,y-h*.55,x+q*1.7,y-h+Math.abs(q));g.stroke()}}
let _MUD=null;
function mudTex(){if(_MUD)return _MUD;const c=document.createElement('canvas');c.width=960;c.height=200;const g=c.getContext('2d');
  const gr=g.createLinearGradient(0,0,0,200);gr.addColorStop(0,'#7d5a38');gr.addColorStop(1,'#33230f');g.fillStyle=gr;g.fillRect(0,0,960,200);
  let a=12345;const r=()=>{a=(a*1664525+1013904223)>>>0;return a/4294967296};
  for(let n=0;n<420;n++){const x=r()*960,y=r()*200,w=6+r()*34;g.fillStyle=`rgba(${r()<.5?'170,130,86':'30,20,10'},${.08+r()*.16})`;g.beginPath();g.ellipse(x,y,w,1.5+r()*3,0,0,6.283);g.fill()}
  g.fillStyle='rgba(190,150,100,.45)';g.fillRect(0,0,960,6);_MUD=c;return c}
function mud(g,y=480){g.drawImage(mudTex(),0,0,960,200,0,y,960,660-y>200?200:660-y)}
function shadowOn(g,b=10,dy=6){g.shadowColor='rgba(0,0,0,.55)';g.shadowBlur=b;g.shadowOffsetY=dy}
function shadowOff(g){g.shadowColor='transparent';g.shadowBlur=0;g.shadowOffsetY=0}
const ANIMS={};

// ---- baki bergeser ke samping, cakar mengambil di titik berbeda
ANIMS.baki=(g,tl)=>{
  const ox=t=>150*Math.sin(2*Math.PI*t/4.5),c=480+ox(tl),y0=120,y1=240;
  mud(g,480);
  // baki
  g.save();shadowOn(g,16,8);const mg=g.createLinearGradient(0,y0,0,y1);mg.addColorStop(0,'#7be08a');mg.addColorStop(1,'#2f9a4a');g.fillStyle=mg;g.beginPath();g.roundRect(c-310,y0,620,y1-y0,6);g.fill();shadowOff(g);
  for(let k=0;k<62;k++){const x=c-305+k*10,h=26+((k*7)%13),cc=((k*5)%7)-3;g.beginPath();g.moveTo(x,y0+2);g.quadraticCurveTo(x+cc,y0-h*.6,x+cc*2.2,y0-h);g.strokeStyle=k%3?'#8cf09b':'#4fc766';g.lineWidth=3.2;g.lineCap='round';g.stroke()}
  const rg=g.createLinearGradient(0,y1-2,0,y1+16);rg.addColorStop(0,'#d5dbe6');rg.addColorStop(1,'#7b8497');g.fillStyle=rg;g.beginPath();g.roundRect(c-314,y1-2,628,16,4);g.fill();
  for(let k=0;.2+.8*k<=tl;k++){const tp=.2+.8*k,xn=c+(480-(480+ox(tp)));if(Math.abs(xn-c)<298){g.fillStyle='#1d5e31';g.beginPath();g.roundRect(xn-16,y1-24,32,22,4);g.fill()}}
  g.restore();
  // panah arah gerak
  const d=Math.cos(2*Math.PI*tl/4.5),sg=d>=0?1:-1,al=_s(tl/.6)*Math.min(1,Math.abs(d)*2.5);
  if(al>.05)for(const xa of[140,820]){g.save();g.globalAlpha=al;g.shadowColor='rgba(255,214,0,.8)';g.shadowBlur=14;g.fillStyle=_c(YEL);g.strokeStyle=_c(YEL);g.lineWidth=8;g.lineCap='round';
    g.beginPath();g.moveTo(xa-50*sg,66);g.lineTo(xa+30*sg,66);g.stroke();g.beginPath();g.moveTo(xa+66*sg,66);g.lineTo(xa+30*sg,44);g.lineTo(xa+30*sg,88);g.closePath();g.fill();g.restore()}
  // cakar
  const u=tl>=.2?((tl-.2)/.8)%1:0;let yy;if(u<.5)yy=y1+12+238*_s(u/.5);else if(u>.6)yy=y1+12+238*(1-_s((u-.5)/.5));else yy=y1+250;
  if(u>=.5&&u<=.6)yy=y1+250;
  // bibit tertanam
  for(let k=0;.2+.8*k+.4<=tl;k++){const tp=.2+.8*k+.4,x=480-95*(tl-tp)-6;if(x>30){g.fillStyle='rgba(30,18,8,.5)';g.beginPath();g.ellipse(x,486,16,4,0,0,6.283);g.fill();seed(g,x,484,46)}}
  g.save();shadowOn(g,10,6);g.fillStyle=steelGrad(g,474,486);g.beginPath();g.roundRect(474,yy-160,12,160,6);g.fill();
  disc(g,480,yy-160,16,mixc(STEEL,WHT,.3));disc(g,480,yy-160,5,[89,100,122]);
  for(const o of[-11,11]){line(g,[480+o,yy-26],[480+o*.9,yy+26],[200,208,222],7)}shadowOff(g);g.restore();
  if(u>.05&&u<.52&&tl>=.2)seed(g,480,yy+18,46);
  lab(g,'BAKI BERGESER KE SAMPING',480,52,32,YEL,_s(tl/.4));
  const a2=_s((tl-.4)/.6);lab(g,'CAKAR',590,330,28,WHT,a2);if(a2>.02){g.save();g.globalAlpha=a2;line(g,[536,338],[490,yy>300?yy-60:330],WHT,2);g.restore()}
  lab(g,'ambil di titik berbeda',480,598,28,mixc(YEL,WHT,.3),_s((tl-1.4)/.7))};

// ---- bibit tumbuh di baki (hari 0-14), akar saling mengait
ANIMS.bibit=(g,tl)=>{
  const gg=_s(tl/3.2),day=Math.round(14*gg);
  lab(g,'BIBIT DI BAKI SEMAI',480,48,32,YEL,_s(tl/.4));lab(g,'HARI '+day,150,112,40,mixc(WHT,YEL,gg));
  g.save();const tg=g.createLinearGradient(0,470,0,570);tg.addColorStop(0,'#6b4a2c');tg.addColorStop(1,'#33230f');g.fillStyle=tg;g.beginPath();g.roundRect(60,470,840,100,10);g.fill();g.lineWidth=5;g.strokeStyle='#8a94a8';g.stroke();g.restore();
  const n=22;
  for(let k=0;k<n;k++){const x=90+k*(780/(n-1)),hgt=18+215*gg*(.82+.18*Math.sin(k*1.7));
    for(const q of[-9,0,9]){g.beginPath();g.moveTo(x+q*.3,470);g.quadraticCurveTo(x+q*(.6+1.6*gg)+3*Math.sin(k+q),470-hgt*.55,x+q*(.6+1.6*gg)+5*Math.sin(k+q),470-hgt+Math.abs(q)*1.5);g.strokeStyle=k%2?'#8cf09b':'#5bd274';g.lineWidth=4;g.lineCap='round';g.stroke()}
    const rl=25+85*gg;for(const q of[-6,0,6]){g.beginPath();g.moveTo(x+q*.4,470);g.quadraticCurveTo(x+q*2.2*gg+7*Math.sin(k*2.1+q),470+rl*.5,x+q*2.2*gg+7*Math.sin(k*2.1+q),470+rl);g.strokeStyle=_c(TAN);g.lineWidth=2;g.stroke()}}
  const wv=_s((tl-2.4)/1.4);if(wv>.02)for(let r=0;r<3;r++){g.beginPath();for(let x=90;x<=870*wv+90*(1-wv);x+=5){const y=515+r*17+6*Math.sin(x/17+r*1.9);x===90?g.moveTo(x,y):g.lineTo(x,y)}g.strokeStyle=_c(mixc([92,66,44],TAN,.9));g.lineWidth=3;g.stroke()}
  lab(g,'DAUN',810,250,26,WHT,_s((tl-1)/.5));lab(g,'AKAR',810,600,26,TAN,_s((tl-1)/.5));lab(g,'akar saling mengait seperti tikar',480,622,28,mixc(YEL,WHT,.3),_s((tl-3)/.6))};

// ---- cakar tanam: 1 JEPIT, 2 TANCAP, 3 LEPAS, lalu berulang
ANIMS.cakar=(g,tl)=>{
  const T1=4.4,C=1.1,u=tl<T1?tl/T1:((tl-T1)/C)%1,ph=tl<T1?'a':'b',P0=[260,235],P1=[560,482];
  g.save();shadowOn(g,14,6);const mg=g.createLinearGradient(0,120,0,205);mg.addColorStop(0,'#7be08a');mg.addColorStop(1,'#2f9a4a');g.fillStyle=mg;g.beginPath();g.roundRect(60,120,410,85,6);g.fill();shadowOff(g);
  const rg=g.createLinearGradient(0,205,0,222);rg.addColorStop(0,'#d5dbe6');rg.addColorStop(1,'#7b8497');g.fillStyle=rg;g.fillRect(60,205,410,17);
  for(let k=0;k<410;k+=13){line(g,[66+k,122],[69+k,98-(k*5)%9],[140,235,155],3)}g.restore();
  mud(g,480);
  let tip,gap;if(u<.25){tip=P0;gap=30-18*_s(u/.2)}else if(u<.62){const v=_s((u-.25)/.37);tip=[P0[0]+(P1[0]-P0[0])*v,P0[1]+(P1[1]-P0[1])*v];gap=12}else if(u<.78){tip=P1;gap=12+20*_s((u-.62)/.16)}else{const v=_s((u-.78)/.22);tip=[P1[0]+(P0[0]-P1[0])*v,P1[1]+(P0[1]-P1[1])*v];gap=32}
  const ang=90-20*(tip[0]-P0[0])/(P1[0]-P0[0]),a=ang*Math.PI/180,dx=Math.cos(a),dy=-Math.sin(a),nx=-dy,ny=dx;
  const tps=[T1*.7];for(let j=0;j<40;j++)tps.push(T1+(j+.7)*C);
  for(const tp of tps){if(tl>=tp){const x=P1[0]-64*(tl-tp)/C;if(x>25){g.fillStyle='rgba(30,18,8,.5)';g.beginPath();g.ellipse(x,486,16,4,0,0,6.283);g.fill();seed(g,x,486,44)}}}
  if(u>.08&&u<.64)seed(g,tip[0],tip[1]+16,44);
  g.save();shadowOn(g,10,6);const top=[tip[0]+dx*120,tip[1]+dy*120];line(g,tip,top,STEEL,12);disc(g,top[0],top[1],14,mixc(STEEL,WHT,.3));disc(g,top[0],top[1],5,[89,100,122]);
  for(const sg of[-1,1])line(g,[tip[0]+nx*gap*sg+dx*26,tip[1]+ny*gap*sg+dy*26],[tip[0]+nx*gap*sg*.55,tip[1]+ny*gap*sg*.55],[225,230,240],8);shadowOff(g);g.restore();
  if(u>.62&&u<.78)line(g,[tip[0]+dx*45,tip[1]+dy*45],[tip[0]+dx*8,tip[1]+dy*8],YEL,6);
  const names=['1 JEPIT','2 TANCAP','3 LEPAS'],cur=u<.25?0:(u<.62?1:2);
  names.forEach((nm,k)=>{const x=190+k*290,on=k===cur;g.save();g.beginPath();g.roundRect(x-110,20,220,54,14);if(on){g.shadowColor='rgba(255,214,0,.7)';g.shadowBlur=18}g.fillStyle=on?_c(YEL):'rgb(40,50,80)';g.fill();g.restore();
    g.save();g.font='700 28px Pop, sans-serif';g.textAlign='center';g.textBaseline='middle';g.fillStyle=on?_c(NAVY):_c(GRY);g.fillText(nm,x,48);g.restore()});
  if(ph==='b')lab(g,'BERULANG PULUHAN KALI / MENIT',480,600,28,mixc([255,140,40],WHT,.3),_s((tl-T1)/.5));else lab(g,'cakar besi kecil + batang pendorong',480,600,26,mixc(YEL,WHT,.3),_s((tl-.6)/.6))};

// ---- pelampung meratakan lumpur, bibit tertanam sama dalam
ANIMS.pelampung=(g,tl)=>{
  const sp=95,fx0=360,yb=470;
  const prof=x=>{const w=17*Math.sin((x+sp*tl)/38)+9*Math.sin((x+sp*tl)/15);if(x>=fx0+110)return yb+w;if(x<=fx0-20)return yb;return yb+((x-(fx0-20))/130)*w*.2};
  g.save();g.beginPath();g.moveTo(0,660);for(let x=0;x<=960;x+=6)g.lineTo(x,prof(x));g.lineTo(960,660);g.closePath();g.clip();g.drawImage(mudTex(),0,0,960,200,0,440,960,220);g.restore();
  g.beginPath();for(let x=0;x<=960;x+=6)x===0?g.moveTo(x,prof(x)):g.lineTo(x,prof(x));g.strokeStyle='rgba(200,160,110,.6)';g.lineWidth=3;g.stroke();
  g.save();shadowOn(g,16,8);const bg=g.createLinearGradient(0,270,0,400);bg.addColorStop(0,'#4d6a4d');bg.addColorStop(1,'#34503a');g.fillStyle=bg;g.beginPath();g.roundRect(fx0-20,270,380,130,12);g.fill();g.lineWidth=3;g.strokeStyle=_c(GRY);g.stroke();
  line(g,[fx0+20,400],[fx0+20,yb-36],GRY,8);
  const fg=g.createLinearGradient(0,yb-36,0,yb-4);fg.addColorStop(0,'#dde65a');fg.addColorStop(1,'#a4ae2e');g.fillStyle=fg;g.beginPath();g.moveTo(fx0-80,yb-36);g.lineTo(fx0+140,yb-36);g.lineTo(fx0+196,yb-4);g.lineTo(fx0-80,yb-4);g.closePath();g.fill();shadowOff(g);g.restore();
  lab(g,'PELAMPUNG',fx0-80,190,30,YEL,_s((tl-.3)/.5));if(tl>.3)line(g,[fx0-40,212],[fx0-24,yb-40],YEL,2);
  lab(g,'lumpur bergelombang',790,395,26,WHT,_s(tl/.5));lab(g,'lumpur rata',150,395,26,WHT,_s((tl-1)/.5));
  for(let k=0;k<12;k++){const tp=2.6+.8*k;if(tl>=tp){const x=300-sp*(tl-tp);if(x>25){g.fillStyle='rgba(30,18,8,.5)';g.beginPath();g.ellipse(x,yb+6,16,4,0,0,6.283);g.fill();seed(g,x,yb+5,44)}}}
  const dl=_s((tl-3.2)/.6);if(dl>.02){g.save();g.globalAlpha=dl;g.setLineDash([14,10]);line(g,[20,yb+5],[940,yb+5],YEL,3,'butt');g.restore();lab(g,'KEDALAMAN SAMA',150,548,30,YEL,dl)}};

function person(g,x,y,s=1,col=[235,235,245]){disc(g,x,y-22*s,8*s,col);line(g,[x,y-12*s],[x,y+14*s],col,4);line(g,[x,y-4*s],[x-10*s,y+8*s],col,3);line(g,[x,y-4*s],[x+10*s,y+8*s],col,3);line(g,[x,y+14*s],[x-8*s,y+32*s],col,3);line(g,[x,y+14*s],[x+8*s,y+32*s],col,3)}
let _BQ=null;
// ---- baris: tampak atas beberapa baris sekaligus; lalu manual vs mesin (perkiraan)
ANIMS.baris=(g,tl)=>{
  const TA=3.9;
  const A=(q,tl)=>{const gg=q.createLinearGradient(0,20,0,640);gg.addColorStop(0,'#3f6a4a');gg.addColorStop(1,'#2b4a36');q.fillStyle=gg;q.beginPath();q.roundRect(40,20,880,620,20);q.fill();
    lab(q,'TAMPAK ATAS',480,50,30,YEL,_s(tl/.4));const rows=[255,405,555,705],my=220,spc=52,off=(tl*70)%spc;
    q.strokeStyle='rgba(30,50,36,.5)';q.lineWidth=3;for(const rx of rows){q.setLineDash([2,10]);line(q,[rx,my+60],[rx,640],[30,50,36],3);q.setLineDash([])}
    for(const rx of rows)for(let j=0;j<12;j++){const y=my+90+j*spc+off;if(y<620){q.fillStyle='rgba(0,0,0,.25)';q.beginPath();q.ellipse(rx,y+4,9,4,0,0,6.283);q.fill();seed(q,rx,y+4,16,[130,235,150],3)}}
    q.save();shadowOn(q,16,8);const mg=q.createLinearGradient(0,my-60,0,my+40);mg.addColorStop(0,'#5fb06c');mg.addColorStop(1,'#3f8a52');q.fillStyle=mg;q.beginPath();q.roundRect(180,my-60,600,100,12);q.fill();q.lineWidth=3;q.strokeStyle=_c(GRY);q.stroke();shadowOff(q);q.restore();
    for(const rx of rows)disc(q,rx,my+52,11,STEEL);
    lab(q,'BEBERAPA BARIS SEKALIGUS',480,105,30,WHT,_s((tl-.2)/.5));
    const j=_s((tl-2)/.5);if(j>.02){q.save();q.globalAlpha=j;line(q,[rows[1],480],[rows[2],480],YEL,4);q.fillStyle=_c(YEL);for(const[sx,sg]of[[rows[1],1],[rows[2],-1]]){q.beginPath();q.moveTo(sx,480);q.lineTo(sx+18*sg,470);q.lineTo(sx+18*sg,490);q.closePath();q.fill()}q.restore();lab(q,'JARAK RAPI',480,520,30,YEL,j)}};
  const B=(q,tl)=>{const gg=q.createLinearGradient(0,0,0,660);gg.addColorStop(0,'rgb(14,20,40)');gg.addColorStop(1,'rgb(26,34,64)');q.fillStyle=gg;q.fillRect(0,0,960,660);
    lab(q,'PERKIRAAN PER HEKTARE',480,50,30,GRY,_s(tl/.4));lab(q,'MANUAL',150,180,34,WHT,_s(tl/.4));
    const g1=_s((tl-.2)/1.6);q.save();q.shadowColor='rgba(255,59,48,.6)';q.shadowBlur=16;q.fillStyle='rgb(255,80,70)';q.beginPath();q.roundRect(60,230,840*g1,55,10);q.fill();q.restore();
    for(let k=0;k<14;k++)if(k/14<g1)person(q,90+k*58,340,.8);
    lab(q,'belasan orang, seharian',450,420,28,mixc([255,80,70],WHT,.4),_s((tl-1.2)/.5));
    lab(q,'MESIN',130,470,34,WHT,_s((tl-1.6)/.4));const g2=_s((tl-1.9)/1);q.save();q.shadowColor='rgba(60,200,110,.6)';q.shadowBlur=16;q.fillStyle='rgb(60,200,110)';q.beginPath();q.roundRect(60,515,270*g2,55,10);q.fill();q.restore();
    lab(q,'beberapa jam',440,543,28,mixc([60,200,110],WHT,.4),_s((tl-2.6)/.5))};
  A(g,tl);const w=_s((tl-TA)/.4);if(w>.01){if(!_BQ){_BQ=document.createElement('canvas');_BQ.width=960;_BQ.height=660}const q=_BQ.getContext('2d');q.clearRect(0,0,960,660);B(q,Math.max(0,tl-TA));g.save();g.globalAlpha=w;g.drawImage(_BQ,0,0);g.restore()}};

// ================= TURBOCHARGER: turbin, poros, kompresor, dingin, katup =================
const T_ORG=[255,140,40],T_RED=[255,70,60],T_BLU=[90,190,255],T_LBL=[170,225,255];
const tR=k=>{const x=Math.sin(k*12.9898+78.233)*43758.5453;return x-Math.floor(x)};
function tSpin(tl,w0,w1,T){const u=tl/T,I=u<1?T*(u*u*u-u*u*u*u/2):T*.5+(tl-T);return w0*tl+(w1-w0)*I}
function tWheel(g,cx,cy,R,ang,n,col){g.save();
  const gr=g.createRadialGradient(cx,cy,R*.1,cx,cy,R*1.2);gr.addColorStop(0,_c(col,.28));gr.addColorStop(1,_c(col,0));g.fillStyle=gr;g.beginPath();g.arc(cx,cy,R*1.2,0,6.283);g.fill();
  g.beginPath();g.arc(cx,cy,R,0,6.283);g.strokeStyle=_c(mixc(col,WHT,.35),.9);g.lineWidth=6;g.stroke();g.lineCap='round';
  for(let k=0;k<n;k++){const a=ang+k*6.283/n;g.beginPath();g.moveTo(cx+Math.cos(a)*R*.2,cy+Math.sin(a)*R*.2);
    g.quadraticCurveTo(cx+Math.cos(a+.55)*R*.62,cy+Math.sin(a+.55)*R*.62,cx+Math.cos(a+.95)*R*.93,cy+Math.sin(a+.95)*R*.93);
    g.strokeStyle=_c(mixc(col,WHT,.12+.25*(k%2)));g.lineWidth=R*.11;g.stroke()}
  disc(g,cx,cy,R*.2,mixc(STEEL,WHT,.3));disc(g,cx,cy,R*.08,[70,80,100]);g.restore()}
function tFlow(g,x0,x1,y,tl,n,sp,col,spread,r,t0=0,al=1){if(tl<t0||al<=.01)return;const L=x1-x0;
  for(let k=0;k<n;k++){const u=((tl-t0)*sp+k*L/n)%L,a=Math.min(1,u/40,(L-u)/40)*al;g.save();g.globalAlpha=Math.max(0,a)*.95;disc(g,x0+u,y+(tR(k+3)-.5)*spread,r,col);g.restore()}}
function tPipe(g,pts,w){g.save();g.lineCap='butt';g.lineJoin='round';for(const[ww,c]of[[w+10,[128,142,176]],[w,[46,58,94]]]){g.beginPath();pts.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.strokeStyle=_c(c);g.lineWidth=ww;g.stroke()}g.restore()}
function tArrow(g,cx,cy,r,a0,a1,col){g.save();g.beginPath();g.arc(cx,cy,r,a0,a1);g.strokeStyle=_c(col);g.lineWidth=7;g.lineCap='round';g.stroke();
  const px=cx+Math.cos(a1)*r,py=cy+Math.sin(a1)*r,tx=-Math.sin(a1),ty=Math.cos(a1),nx=Math.cos(a1),ny=Math.sin(a1);
  g.beginPath();g.moveTo(px+tx*22,py+ty*22);g.lineTo(px+nx*14,py+ny*14);g.lineTo(px-nx*14,py-ny*14);g.closePath();g.fillStyle=_c(col);g.fill();g.restore()}

// ---- turbin: gas buang panas menabrak sirip turbin, turbin berputar makin kencang
ANIMS.turbin=(g,tl)=>{
  const cx=650,cy=345,R=150;
  tPipe(g,[[30,345],[500,345]],74);
  g.save();g.fillStyle='rgba(255,120,30,.20)';g.fillRect(30,312,470,66);g.restore();
  tFlow(g,40,520,345,tl,16,230,T_ORG,52,7.5);tFlow(g,40,520,345,tl,8,230,[255,200,90],40,4.5,.2);
  tWheel(g,cx,cy,R,tSpin(tl,3,14,2.4),9,T_ORG);
  tFlow(g,800,930,345,tl,5,120,[150,158,175],90,5,1.2,_s((tl-1.2)/.6));
  lab(g,'GAS BUANG PANAS',250,255,30,T_ORG,_s(tl/.4));
  lab(g,'TURBIN',cx,130,34,WHT,_s((tl-.5)/.5));
  lab(g,'berputar makin kencang',cx,560,28,mixc(YEL,WHT,.3),_s((tl-2.6)/.6))};

// ---- poros: turbin dan kompresor satu poros, berputar bersama
ANIMS.poros=(g,tl)=>{
  const yy=335,R=118,xl=205,xr=755,t3=Math.max(0,tl-3.2),ang=tSpin(t3,0,12,1.2);
  g.save();shadowOn(g,12,6);g.fillStyle=steelGrad(g,xl,xr);g.beginPath();g.roundRect(xl,yy-15,xr-xl,30,8);g.fill();shadowOff(g);
  const bg=g.createLinearGradient(0,yy-60,0,yy+60);bg.addColorStop(0,'#3b4668');bg.addColorStop(1,'#1d2644');g.fillStyle=bg;g.beginPath();g.roundRect(410,yy-62,140,124,14);g.fill();g.lineWidth=5;g.strokeStyle=_c(GRY);g.stroke();g.restore();
  tWheel(g,xl,yy,R,ang,9,T_ORG);tWheel(g,xr,yy,R,ang,9,T_BLU);
  lab(g,'TURBIN',xl,150,34,T_ORG,_s((tl-.3)/.4));
  lab(g,'KOMPRESOR',xr,150,34,T_BLU,_s((tl-1.9)/.4));
  const pa=_s((tl-.3)/.4);lab(g,'SATU POROS',480,500,32,YEL,pa);if(pa>.02){g.save();g.globalAlpha=pa;line(g,[480,474],[480,yy+66],YEL,3);g.restore()}
  const sa=_s((tl-3.4)/.5);if(sa>.02){g.save();g.globalAlpha=sa;tArrow(g,xl,yy,R+34,-2.4,-.9,YEL);tArrow(g,xr,yy,R+34,-2.4,-.9,YEL);g.restore();lab(g,'berputar bersama',480,585,30,mixc(YEL,WHT,.3),sa)}};

// ---- kompresor: menyedot udara segar, memampatkan, masuk ke mesin
ANIMS.kompresor=(g,tl)=>{
  const cx=270,cy=340,R=112;
  tPipe(g,[[20,340],[165,340]],64);tPipe(g,[[375,340],[650,340]],64);
  tFlow(g,25,170,340,tl,4,150,T_LBL,44,6);
  const dn=_s((tl-1.4)/.6);tFlow(g,380,650,340,tl,6,230,T_LBL,44,6,0,1-.5*dn);tFlow(g,380,650,340,tl,24,230,T_BLU,50,6.5,1.4,dn);
  tWheel(g,cx,cy,R,tSpin(tl,3,13,1.5),10,T_BLU);
  g.save();shadowOn(g,12,6);const eg=g.createLinearGradient(0,230,0,450);eg.addColorStop(0,'#3d4870');eg.addColorStop(1,'#1e2745');g.fillStyle=eg;g.beginPath();g.roundRect(650,225,285,230,18);g.fill();shadowOff(g);g.lineWidth=5;g.strokeStyle=_c(GRY);g.stroke();g.restore();
  lab(g,'MESIN',792,262,28,WHT,_s(tl/.5));
  const ox=_s((tl-1.9)/.6);for(let k=0;k<18;k++){const x=690+(k%6)*44+4*Math.sin(tl*3+k),y=315+((k/6)|0)*44+4*Math.cos(tl*2.6+k*1.7);g.save();g.globalAlpha=ox*.9;disc(g,x,y,8,k%2?T_BLU:T_LBL);g.restore()}
  lab(g,'UDARA SEGAR',130,235,26,T_LBL,_s((tl-.2)/.5));
  lab(g,'MEMAMPATKAN',cx,170,30,YEL,_s((tl-.8)/.5));
  lab(g,'KOMPRESOR',cx,500,28,T_BLU,_s((tl-.4)/.5));
  lab(g,'UDARA PADAT',515,265,26,T_BLU,_s((tl-2.9)/.5));
  lab(g,'LEBIH BANYAK OKSIGEN',770,500,24,mixc(YEL,WHT,.3),_s((tl-5.2)/.5))};

// ---- dingin: intercooler mendinginkan udara yang dimampatkan sehingga lebih padat
ANIMS.dingin=(g,tl)=>{
  const bx=330,bw=300,by=190,bh=280,yy=330,c=_s((tl-2.0)/.8);
  tPipe(g,[[20,yy],[bx,yy]],62);tPipe(g,[[bx+bw,yy],[940,yy]],62);
  tFlow(g,30,bx,yy,tl,7,170,T_ORG,50,7);
  const cc=mixc(T_ORG,T_BLU,c);tFlow(g,bx+bw,935,yy,tl,8,170,cc,50,7);tFlow(g,bx+bw,935,yy,tl,10,170,T_BLU,54,6,.4,c);
  g.save();shadowOn(g,14,6);const fg=g.createLinearGradient(bx,0,bx+bw,0);fg.addColorStop(0,'#59658a');fg.addColorStop(.5,'#a7b2cb');fg.addColorStop(1,'#59658a');g.fillStyle=fg;g.beginPath();g.roundRect(bx,by,bw,bh,10);g.fill();shadowOff(g);g.restore();
  g.save();g.strokeStyle='rgba(20,28,52,.75)';g.lineWidth=5;for(let y=by+16;y<by+bh;y+=20){g.beginPath();g.moveTo(bx+8,y);g.lineTo(bx+bw-8,y);g.stroke()}g.restore();
  for(let k=0;k<10;k++){const u=((tl*170+k*29)%(bw-30)),x=bx+15+u;g.save();g.globalAlpha=.95;disc(g,x,yy+(tR(k+9)-.5)*60,7,mixc(T_ORG,T_BLU,c*Math.min(1,u/(bw-30)*1.3)));g.restore()}
  for(let k=0;k<4;k++){const ph=((tl*1.2+k*.25)%1),x=bx+55+k*65,y=by+bh+70-ph*45,a=Math.sin(ph*3.1416);g.save();g.globalAlpha=a*.9;g.strokeStyle=_c(WHT);g.fillStyle=_c(WHT);g.lineWidth=5;g.lineCap='round';g.beginPath();g.moveTo(x,y+26);g.lineTo(x,y-6);g.stroke();g.beginPath();g.moveTo(x,y-18);g.lineTo(x-10,y-2);g.lineTo(x+10,y-2);g.closePath();g.fill();g.restore()}
  lab(g,'UDARA PANAS',170,255,28,T_ORG,_s((tl-.3)/.5));
  lab(g,'INTERCOOLER',480,140,34,YEL,_s((tl-1.8)/.5));
  lab(g,'UDARA LUAR',480,585,26,WHT,_s((tl-2.2)/.5));
  lab(g,'DINGIN + PADAT',790,255,28,T_BLU,_s((tl-3.6)/.5))};

// ---- katup: wastegate mengalihkan sebagian gas buang, tekanan kembali aman
const T_PTH=[[470,360],[470,230],[900,230],[900,360]];
function tPath(u){const ls=[];let L=0;for(let i=0;i<3;i++){const d=Math.hypot(T_PTH[i+1][0]-T_PTH[i][0],T_PTH[i+1][1]-T_PTH[i][1]);ls.push(d);L+=d}let s=u*L;
  for(let i=0;i<3;i++){if(s<=ls[i]){const f=s/ls[i];return[T_PTH[i][0]+(T_PTH[i+1][0]-T_PTH[i][0])*f,T_PTH[i][1]+(T_PTH[i+1][1]-T_PTH[i][1])*f]}s-=ls[i]}return T_PTH[3]}
ANIMS.katup=(g,tl)=>{
  const op=_s((tl-2.6)/.7),gx=230,gy=345,GR=140,tx=780,ty=360,TR=72;
  let val=tl<1.5?.4+.55*_s(tl/1.5):.95-.45*_s((tl-3.0)/1.2);if(val>.9)val+=.015*Math.sin(tl*38);
  g.save();g.lineCap='butt';for(const[a,b,c]of[[0,.5,GRN],[.5,.75,YEL],[.75,1,T_RED]]){g.beginPath();g.arc(gx,gy,GR,Math.PI+a*Math.PI,Math.PI+b*Math.PI);g.strokeStyle=_c(c);g.lineWidth=26;g.stroke()}g.restore();
  const an=Math.PI+val*Math.PI;line(g,[gx,gy],[gx+Math.cos(an)*GR*.9,gy+Math.sin(an)*GR*.9],WHT,8);disc(g,gx,gy,14,WHT);disc(g,gx,gy,5,[70,80,100]);
  lab(g,'TEKANAN',gx,130,32,WHT,_s(tl/.4));
  const pulse=.6+.4*Math.sin(tl*9),dg=_s((tl-1.3)/.3)*(1-_s((tl-3.4)/.4));lab(g,'BAHAYA!',gx,430,34,T_RED,dg*pulse);
  lab(g,'AMAN',gx,430,34,GRN,_s((tl-4.4)/.5));
  tPipe(g,[[430,360],[700,360]],40);tPipe(g,T_PTH,40);tPipe(g,[[850,360],[940,360]],40);
  tFlow(g,435,700,360,tl,9,200,T_ORG,18,6);
  if(op>.02)for(let k=0;k<9;k++){const u=((tl*.55+k/9)%1),p=tPath(u);g.save();g.globalAlpha=op*.95;disc(g,p[0],p[1]+(tR(k+5)-.5)*12,6,[255,214,0]);g.restore()}
  const w=tl<3?tSpin(tl,3,14,1.6):tSpin(3,3,14,1.6)+9*(tl-3);tWheel(g,tx,ty,TR,w,8,T_ORG);
  const fa=-op*1.25;g.save();g.translate(452,300);g.rotate(fa);g.lineCap='round';line(g,[0,0],[48,0],YEL,10);disc(g,0,0,8,WHT);g.restore();
  lab(g,'WASTEGATE',600,170,28,YEL,_s((tl-2.2)/.5));
  lab(g,'GAS BUANG DIALIHKAN',640,530,26,YEL,_s((tl-3.2)/.5));
  lab(g,'putaran turbin terjaga',640,585,26,mixc(YEL,WHT,.4),_s((tl-5.0)/.5))};


// ================= BAN: tapak, salur, apung, aus =================
const B_WTR=[70,160,255];
function banSide(g,cx,roadY,R,f,ang,lift,nB){
  const cy=roadY-Math.sqrt(R*R-f*f)-lift;
  g.save();g.beginPath();g.rect(0,0,960,roadY-lift);g.clip();
  disc(g,cx,cy,R,[26,30,44]);
  g.lineWidth=10;g.strokeStyle='rgba(120,130,160,.9)';g.beginPath();g.arc(cx,cy,R-5,0,6.283);g.stroke();
  for(let k=0;k<nB;k++){const a=ang+k*6.283/nB;g.save();g.translate(cx,cy);g.rotate(a);g.fillStyle='rgb(8,10,18)';g.fillRect(R-40,-5,44,10);g.restore()}
  disc(g,cx,cy,R-70,[84,94,120]);disc(g,cx,cy,R-100,[46,54,80]);
  for(let k=0;k<5;k++){const a=ang+k*6.283/5;line(g,[cx,cy],[cx+Math.cos(a)*(R-85),cy+Math.sin(a)*(R-85)],[150,160,185],16)}
  disc(g,cx,cy,22,[210,215,225]);g.restore()}
function roadB(g,y,lvl,tl){
  const gr=g.createLinearGradient(0,y,0,660);gr.addColorStop(0,'#3a4256');gr.addColorStop(1,'#1c2130');g.fillStyle=gr;g.fillRect(0,y,960,660-y);
  g.fillStyle='rgba(255,255,255,.35)';g.fillRect(0,y,960,3);
  if(lvl>.5){g.beginPath();g.moveTo(0,y);for(let x=0;x<=960;x+=8)g.lineTo(x,y-lvl-3*Math.sin(x/23+tl*3));g.lineTo(960,y);g.closePath();g.fillStyle='rgba(70,160,255,.5)';g.fill()}}

// ---- tapak: area kontak seukuran telapak tangan, alur menyingkirkan air dari situ
ANIMS.tapak=(g,tl)=>{
  const rY=500,cx=480,R=300,f=70;
  roadB(g,rY,13,tl);banSide(g,cx,rY,R,f,tl*1.5,0,26);
  lab(g,'AREA KONTAK BAN',480,48,34,YEL,_s(tl/.4));
  const b=_s((tl-.5)/.5);
  if(b>.02){g.save();g.globalAlpha=b;line(g,[cx-f,530],[cx+f,530],YEL,6);line(g,[cx-f,517],[cx-f,543],YEL,6);line(g,[cx+f,517],[cx+f,543],YEL,6);g.restore()}
  const hand=_s((tl-.9)/.5)*(1-_s((tl-2.5)/.4));lab(g,'SEUKURAN TELAPAK TANGAN',480,590,30,YEL,hand);
  const sw=_s((tl-2.6)/.5);
  if(sw>.02){lab(g,'ALUR MENYINGKIRKAN AIR',480,590,30,mixc(T_LBL,WHT,.2),sw);
    for(let k=0;k<18;k++){const ph=((tl-2.6)*.9+k/18)%1,sd=k%2?1:-1,x=cx+sd*(f+8+ph*190),y=rY-10-Math.sin(ph*3.1416)*80,a=Math.sin(ph*3.1416)*sw;g.save();g.globalAlpha=a;disc(g,x,y,5.5,mixc(B_WTR,WHT,.35));g.restore()}
    g.save();g.globalAlpha=sw;for(const sd of[-1,1]){const x0=cx+sd*(f+70),x1=cx+sd*(f+170);line(g,[x0,455],[x1,455],YEL,7);g.fillStyle=_c(YEL);g.beginPath();g.moveTo(x1+sd*28,455);g.lineTo(x1,439);g.lineTo(x1,471);g.closePath();g.fill()}g.restore()}};

// ---- salur: tapak dari bawah, air mengalir lewat alur, penghitung liter per detik
ANIMS.salur=(g,tl)=>{
  lab(g,'ALUR = SALURAN AIR',480,44,34,YEL,_s(tl/.4));
  const x0=170,x1=790,y0=92,y1=470;
  g.save();g.beginPath();g.roundRect(x0,y0,x1-x0,y1-y0,26);g.clip();
  const bg=g.createLinearGradient(0,y0,0,y1);bg.addColorStop(0,'#4a5272');bg.addColorStop(1,'#343a56');g.fillStyle=bg;g.fillRect(x0,y0,x1-x0,y1-y0);
  const lanes=[];for(const sd of[-1,1])for(let j=0;j<4;j++){const yb=455-j*92;lanes.push([[480,yb],[480+sd*330,yb-120]])}
  lanes.push([[480,y1+10],[480,y0-10]]);
  g.lineCap='butt';g.strokeStyle='rgb(10,14,30)';g.lineWidth=30;for(const L of lanes){g.beginPath();g.moveTo(L[0][0],L[0][1]);g.lineTo(L[1][0],L[1][1]);g.stroke()}
  const fl=_s(tl/.6);
  lanes.forEach((L,li)=>{for(let k=0;k<6;k++){const u=((tl*.55+k/6+li*.13)%1),x=L[0][0]+(L[1][0]-L[0][0])*u,y=L[0][1]+(L[1][1]-L[0][1])*u;g.save();g.globalAlpha=fl*.95;disc(g,x,y,7,mixc(B_WTR,WHT,.25));g.restore()}});
  g.restore();
  g.save();g.lineWidth=5;g.strokeStyle=_c(GRY);g.beginPath();g.roundRect(x0,y0,x1-x0,y1-y0,26);g.stroke();g.restore();
  const n=Math.round(30*_s((tl-1.1)/.9));
  if(tl>1.0)lab(g,n+' LITER / DETIK',480,545,56,mixc(WHT,YEL,_s((tl-1.9)/.3)),_s((tl-1.0)/.3));
  lab(g,'ban baru, melaju 80 km/jam',480,603,28,mixc(YEL,WHT,.3),_s((tl-2.7)/.5))};

// ---- apung: air menumpuk, ban terangkat, aquaplaning, setir dan rem tak terasa
ANIMS.apung=(g,tl)=>{
  const rY=520,cx=480,R=300,f=70;
  const lvl=12+42*_s((tl-.1)/2.1),lift=54*_s((tl-2.4)/.8)+3*Math.sin(tl*4)*_s((tl-3.2)/.4);
  roadB(g,rY,0,tl);banSide(g,cx,rY,R,f,2.2*tl+2.2*Math.max(0,tl-2.4),lift,26);
  g.save();g.beginPath();g.moveTo(0,rY);for(let x=0;x<=960;x+=8)g.lineTo(x,rY-lvl-4*Math.sin(x/21+tl*4));g.lineTo(960,rY);g.closePath();g.fillStyle='rgba(70,160,255,.58)';g.fill();
  g.beginPath();for(let x=0;x<=960;x+=8){const y=rY-lvl-4*Math.sin(x/21+tl*4);x?g.lineTo(x,y):g.moveTo(x,y)}g.strokeStyle='rgba(200,230,255,.9)';g.lineWidth=3;g.stroke();g.restore();
  const a1=_s((tl-.1)/.4)*(1-_s((tl-2.1)/.3)),a2=_s((tl-2.4)/.4)*(1-_s((tl-3.7)/.3)),a3=_s((tl-3.9)/.3);
  lab(g,'AIR MENUMPUK',480,48,36,T_LBL,a1);lab(g,'BAN MENGAMBANG',480,48,36,YEL,a2);
  lab(g,'AQUAPLANING',480,52,46,T_RED,a3*(.75+.25*Math.sin(tl*9)));
  const gp=_s((tl-3.1)/.4)*(1-_s((tl-5.3)/.3));
  if(gp>.02){g.save();g.globalAlpha=gp;line(g,[800,rY],[800,rY-lift],YEL,5);for(const[yy,dd]of[[rY,-1],[rY-lift,1]]){g.fillStyle=_c(YEL);g.beginPath();g.moveTo(800,yy);g.lineTo(790,yy+dd*14);g.lineTo(810,yy+dd*14);g.closePath();g.fill()}g.restore();lab(g,'TIDAK MENYENTUH JALAN',480,592,30,YEL,gp)}
  const sr=_s((tl-5.7)/.4);
  if(sr>.02)for(const[nm,x]of[['SETIR',250],['REM',710]]){g.save();g.globalAlpha=sr;g.beginPath();g.roundRect(x-120,562,240,56,16);g.fillStyle='rgb(40,18,24)';g.fill();g.lineWidth=4;g.strokeStyle=_c(T_RED);g.stroke();g.restore();
    lab(g,nm,x-24,590,28,WHT,sr);g.save();g.globalAlpha=sr;line(g,[x+54,576],[x+84,604],T_RED,7);line(g,[x+84,576],[x+54,604],T_RED,7);g.restore()}};

// ---- aus: alur makin dangkal, air yang termuat makin sedikit, penanda aus rata -> ganti ban
ANIMS.aus=(g,tl)=>{
  const u=tl<2.8?.6*_s(tl/2.8):.6+.4*_s((tl-3.6)/2.6),H=300-260*u,yb=470,bw=190,gw=50,bx=[145,385,625];
  g.save();g.fillStyle='#2a3048';g.beginPath();g.roundRect(110,yb,740,70,8);g.fill();g.restore();
  for(const gx of[335,575]){const wl=H*.94;g.fillStyle='rgba(70,160,255,.6)';g.fillRect(gx,yb-wl,gw,wl);g.fillStyle='rgba(200,230,255,.8)';g.fillRect(gx,yb-wl,gw,3)}
  for(const x of bx){const bg=g.createLinearGradient(0,yb-H,0,yb);bg.addColorStop(0,'#5a6486');bg.addColorStop(1,'#323850');g.fillStyle=bg;g.beginPath();g.roundRect(x,yb-H,bw,H,[10,10,0,0]);g.fill();g.fillStyle='rgba(255,255,255,.18)';g.fillRect(x+6,yb-H+2,bw-12,3)}
  for(const gx of[335,575]){g.fillStyle=_c(YEL);g.fillRect(gx+12,yb-40,gw-24,40)}
  lab(g,'ALUR MAKIN DANGKAL',480,44,34,YEL,_s(tl/.4));
  lab(g,'DAYA BUANG AIR',170,100,22,T_LBL,_s((tl-.2)/.4));
  g.save();g.globalAlpha=_s((tl-.2)/.4);g.beginPath();g.roundRect(330,86,500,28,8);g.fillStyle='rgb(30,38,66)';g.fill();g.beginPath();g.roundRect(330,86,Math.max(10,500*H/300),28,8);g.fillStyle=_c(mixc(T_BLU,T_RED,u));g.fill();g.restore();
  const pa=_s((tl-3.5)/.5);if(pa>.02){lab(g,'PENANDA AUS',230,290,28,YEL,pa);g.save();g.globalAlpha=pa;line(g,[262,312],[352,430],YEL,3);g.restore()}
  const ra=_s((tl-6.2)/.3)*(1-_s((tl-7.5)/.2));lab(g,'SUDAH RATA?',480,172,48,T_RED,ra*(.8+.2*Math.sin(tl*10)));
  const ga=_s((tl-7.6)/.3);if(ga>.02){g.save();g.globalAlpha=ga;g.beginPath();g.roundRect(215,130,530,90,22);g.fillStyle=_c(YEL);g.fill();g.restore();lab(g,'GANTI BAN!',480,175,52,NAVY,ga)}};

// ======== v4.5: deteksi kamera tersembunyi (sinyal, senyap, pantul, kilau, gabung)
const D_CYAN=[90,190,255],D_RED=[255,80,70],D_GRN=[96,220,120],D_AMB=[255,176,40];
function dCam(g,x,y,s,rec,tl){g.save();g.translate(x,y);g.scale(s,s);shadowOn(g,14,6);
  const bg=g.createLinearGradient(0,-44,0,44);bg.addColorStop(0,'#3a4258');bg.addColorStop(1,'#1c2236');g.fillStyle=bg;g.beginPath();g.roundRect(-70,-44,140,88,14);g.fill();shadowOff(g);
  g.lineWidth=3;g.strokeStyle='rgba(160,172,198,.7)';g.stroke();
  disc(g,10,0,31,[200,208,225]);disc(g,10,0,26,[12,16,28]);disc(g,10,0,19,[30,46,90]);disc(g,3,-8,6,[170,200,255]);
  if(rec){const on=Math.sin(tl*7)>0;disc(g,-50,-27,6,on?D_RED:[90,30,30])}
  g.restore()}
function dDet(g,x,y,s,lvl){g.save();g.translate(x,y);g.scale(s,s);
  line(g,[30,-110],[30,-185],STEEL,8);disc(g,30,-187,7,D_RED);
  shadowOn(g,14,6);g.fillStyle='#252c44';g.beginPath();g.roundRect(-55,-110,110,220,16);g.fill();shadowOff(g);
  g.lineWidth=3;g.strokeStyle='rgba(160,172,198,.7)';g.stroke();
  g.fillStyle='#0a1a14';g.beginPath();g.roundRect(-40,-90,80,90,8);g.fill();
  if(lvl<0){line(g,[-34,-45],[34,-45],D_RED,4)}
  else for(let k=0;k<5;k++){const on=lvl>(k+.5)/5,h=14+k*12;g.fillStyle=on?_c(mixc(D_GRN,D_RED,k/4)):'rgb(30,52,44)';g.fillRect(-32+k*15,-8-h,10,h)}
  disc(g,0,60,18,[50,58,86]);disc(g,0,60,8,lvl>.1?D_GRN:[70,80,110]);
  g.restore()}
function dGlint(g,x,y,a,r=36){if(a<=.02)return;const gr=g.createRadialGradient(x,y,0,x,y,r);gr.addColorStop(0,`rgba(255,255,255,${a})`);gr.addColorStop(.35,`rgba(255,120,110,${a*.55})`);gr.addColorStop(1,'rgba(255,80,70,0)');g.fillStyle=gr;g.beginPath();g.arc(x,y,r,0,6.283);g.fill();
  g.save();g.globalAlpha=a;line(g,[x-r*1.2,y],[x+r*1.2,y],WHT,2.5);line(g,[x,y-r*1.2],[x,y+r*1.2],WHT,2.5);g.restore()}

// ---- sinyal: kamera Wi-Fi = stasiun radio kecil, detektor RF menangkap siarannya
ANIMS.sinyal=(g,tl)=>{
  lab(g,'SINYAL RADIO (RF)',480,46,34,YEL,_s(tl/.4));
  const cx=170,cy=340,dx=790,ap=_s((tl-.3)/.5);
  if(ap>.02)for(let k=0;k<5;k++){const r=((tl-.3)*230+k*130)%650;if(r<24)continue;
    g.beginPath();g.arc(cx+14,cy,r,-.4,.4);g.strokeStyle=_c(D_CYAN,ap*(1-r/760));g.lineWidth=7;g.lineCap='round';g.stroke()}
  dCam(g,cx,cy,1.15,true,tl);
  dDet(g,dx,cy,1,_s((tl-1.9)/.7)*(.75+.25*Math.sin(tl*9)));
  lab(g,'KAMERA WI-FI',cx,cy+92,28,WHT,_s((tl-.4)/.4));
  lab(g,'= stasiun radio kecil',cx,cy+132,24,mixc(YEL,WHT,.3),_s((tl-.8)/.4));
  lab(g,'PENDETEKSI RF',dx-10,cy+150,26,D_CYAN,_s((tl-1.4)/.4));
  lab(g,'TERTANGKAP!',480,560,46,D_GRN,_s((tl-2.8)/.35));
  lab(g,'menangkap siarannya',480,606,28,mixc(YEL,WHT,.3),_s((tl-3.2)/.4))};

// ---- senyap: kamera kartu memori tidak siaran, detektor RF diam
ANIMS.senyap=(g,tl)=>{
  lab(g,'KAMERA KARTU MEMORI',480,46,34,YEL,_s(tl/.4));
  const cx=200,cy=330,m=_s((tl-.5)/.7),ky=cy+175-150*m;
  g.save();g.translate(cx-25,ky);g.fillStyle='#d9a441';g.beginPath();g.moveTo(0,0);g.lineTo(38,0);g.lineTo(50,12);g.lineTo(50,64);g.lineTo(0,64);g.closePath();g.fill();
  g.fillStyle='#2a2f45';for(let k=0;k<5;k++)g.fillRect(5+k*8,44,5,16);g.restore();
  dCam(g,cx,cy,1.25,true,tl);
  if(tl>1.2)for(let k=0;k<4;k++){const u=(tl*.9+k/4)%1,x=cx+12+(-22-12)*u,y=cy+(70)*u+8,a=Math.sin(u*3.1416);g.save();g.globalAlpha=a;g.fillStyle=_c(YEL);g.fillRect(x-8,y-5,16,10);g.restore()}
  lab(g,'KARTU MEMORI',cx,cy+150,28,D_AMB,_s((tl-.9)/.4));
  const da=_s((tl-1.9)/.5);
  if(da>.02){g.save();g.globalAlpha=da;dDet(g,770,cy,1,-1);g.restore();lab(g,'PENDETEKSI RF',760,cy+150,26,D_CYAN,da)}
  const xa=_s((tl-2.4)/.4);
  if(xa>.02){g.save();g.setLineDash([14,14]);line(g,[318,cy],[690,cy],GRY,5);g.setLineDash([]);g.globalAlpha=xa;line(g,[470,cy-32],[530,cy+32],D_RED,12);line(g,[530,cy-32],[470,cy+32],D_RED,12);g.restore()}
  lab(g,'TIDAK ADA SINYAL',480,548,44,D_RED,_s((tl-2.5)/.35));
  lab(g,'kamera ini lolos',480,606,30,D_AMB,_s((tl-4.5)/.4))};

// ---- pantul: senter khusus, lensa memantulkan cahaya, seperti mata kucing
ANIMS.pantul=(g,tl)=>{
  const fy=400,lx=770,sw=1-_s((tl-3.3)/.3);
  lab(g,'SENTER KHUSUS',480,46,34,YEL,_s(tl/.4)*sw);
  const b=_s((tl-.2)/.8),ex=215+(lx-40-215)*b;
  if(b>.02){const gr=g.createLinearGradient(215,0,lx,0);gr.addColorStop(0,'rgba(255,90,80,.55)');gr.addColorStop(1,'rgba(255,90,80,.15)');g.fillStyle=gr;g.beginPath();g.moveTo(215,fy-10);g.lineTo(ex,fy-10-30*b);g.lineTo(ex,fy+10+30*b);g.lineTo(215,fy+10);g.closePath();g.fill()}
  g.save();shadowOn(g,12,6);g.fillStyle='#262c44';g.beginPath();g.roundRect(600+0,fy-110,330,220,18);g.fill();shadowOff(g);g.restore();
  disc(g,lx,fy,30,[190,198,212]);disc(g,lx,fy,24,[10,14,26]);disc(g,lx,fy,16,[30,46,90]);
  g.save();shadowOn(g,12,6);g.fillStyle=steelGrad(g,70,190);g.beginPath();g.roundRect(60,fy-26,140,52,12);g.fill();shadowOff(g);
  g.fillStyle='#3a4258';g.beginPath();g.roundRect(190,fy-44,30,88,10);g.fill();g.restore();
  for(let k=0;k<8;k++){const a=k/8*6.283;disc(g,206+Math.cos(a)*0,fy,0,YEL)}
  for(let k=0;k<6;k++){const a=k/6*6.283;disc(g,222,fy+Math.sin(a)*28,5,D_RED)}
  const r=_s((tl-1.5)/.4);
  if(r>.02){const pu=.7+.3*Math.sin(tl*10);dGlint(g,lx,fy,r*pu,46);
    for(let k=0;k<5;k++){const u=((tl*.9+k/5)%1),x=lx-30-(lx-30-235)*u;g.save();g.globalAlpha=r*Math.sin(u*3.1416);disc(g,x,fy+8,6,WHT);g.restore()}
    lab(g,'PANTULAN',480,fy-80,30,WHT,_s((tl-1.7)/.3)*sw);lab(g,'LENSA',lx-10,fy+140,28,D_AMB,_s((tl-1.5)/.3))}
  const ce=_s((tl-3.35)/.4);
  if(ce>.02){for(const ex2 of[400,560]){g.save();g.globalAlpha=ce;const gr=g.createRadialGradient(ex2,175,5,ex2,175,64);gr.addColorStop(0,'rgba(255,240,120,.95)');gr.addColorStop(.6,'rgba(120,230,120,.6)');gr.addColorStop(1,'rgba(120,230,120,0)');g.fillStyle=gr;g.beginPath();g.ellipse(ex2,175,64,40,0,0,6.283);g.fill();
      g.fillStyle='#0a0a12';g.beginPath();g.ellipse(ex2,175,7,32,0,0,6.283);g.fill();g.restore()}
    lab(g,'MATA KUCING KENA SENTER',480,606,32,D_AMB,ce)}};

// ---- kilau: pantulan palsu dari kaca dan logam, periksa dari dekat
ANIMS.kilau=(g,tl)=>{
  lab(g,'PANTULAN PALSU',480,46,34,YEL,_s(tl/.4));
  const y=330,xs=[200,480,760];
  const gl=(x,y0,r,col)=>{const gr=g.createRadialGradient(x-r*.3,y0-r*.3,2,x,y0,r);gr.addColorStop(0,col[0]);gr.addColorStop(1,col[1]);g.fillStyle=gr;g.beginPath();g.arc(x,y0,r,0,6.283);g.fill()};
  gl(xs[0],y,38,['rgba(235,245,255,.95)','rgba(110,150,200,.55)']);
  gl(xs[1],y,38,['#f1f4fa','#6b7488']);line(g,[xs[1]-20,y],[xs[1]+20,y],[60,66,86],6);line(g,[xs[1],y-20],[xs[1],y+20],[60,66,86],6);
  disc(g,xs[2],y,40,[190,198,212]);disc(g,xs[2],y,33,[10,14,26]);disc(g,xs[2],y,22,[30,46,90]);
  const gt=[.25,.55,.85];
  xs.forEach((x,k)=>{const q=tl-gt[k];if(q>0){const a=.55+.45*Math.sin(q*8);dGlint(g,x-14,y-14,Math.min(1,q*4)*a,50)}});
  const mg=_s((tl-2.6)/.3);
  if(mg>.02){const mx=200+280*_s((tl-2.9)/.45)+280*_s((tl-3.5)/.45),my=y;g.save();g.globalAlpha=mg;g.lineWidth=10;g.strokeStyle=_c(YEL);g.beginPath();g.arc(mx,my,66,0,6.283);g.stroke();line(g,[mx+47,my+47],[mx+100,my+100],YEL,14);g.restore()}
  lab(g,'KACA',xs[0],y+105,32,WHT,_s((tl-2.7)/.3));lab(g,'SEKRUP',xs[1],y+105,32,WHT,_s((tl-3.3)/.3));
  const ok=_s((tl-3.95)/.3);if(ok>.02){g.save();g.globalAlpha=ok;g.lineWidth=8;g.strokeStyle=_c(D_GRN);g.beginPath();g.arc(xs[2],y,64,0,6.283);g.stroke();g.restore();lab(g,'ADA LENSA!',xs[2],y+105,32,D_GRN,ok)}
  lab(g,'periksa dari dekat',480,606,30,mixc(YEL,WHT,.3),_s((tl-2.7)/.4))};

// ---- gabung: RF + pencari lensa saling menutup kelemahan
ANIMS.gabung=(g,tl)=>{
  lab(g,'DUA ALAT, DUA CARA',480,46,34,YEL,_s(tl/.4));
  const m=_s((tl-3.7)/.8),cxL=250+150*m,cxR=710-150*m,cy=320,R=150;
  const aL=_s((tl-.1)/.5),aR=_s((tl-1.1)/.5);
  g.save();g.globalAlpha=aL;g.beginPath();g.arc(cxL,cy,R,0,6.283);g.fillStyle=_c(D_CYAN,.2);g.fill();g.lineWidth=7;g.strokeStyle=_c(D_CYAN);g.stroke();g.restore();
  g.save();g.globalAlpha=aR;g.beginPath();g.arc(cxR,cy,R,0,6.283);g.fillStyle=_c(YEL,.2);g.fill();g.lineWidth=7;g.strokeStyle=_c(YEL);g.stroke();g.restore();
  if(m>.6){g.save();g.beginPath();g.arc(cxL,cy,R,0,6.283);g.clip();g.beginPath();g.arc(cxR,cy,R,0,6.283);g.fillStyle=_c(D_GRN,.38*_s((m-.6)/.4));g.fill();g.restore()}
  lab(g,'RF',cxL-62,280,60,D_CYAN,aL);lab(g,'cari',cxL-62,338,26,WHT,aL);lab(g,'SIARAN',cxL-62,372,26,D_CYAN,aL);
  lab(g,'LENSA',cxR+66,280,44,YEL,aR);lab(g,'cari',cxR+66,338,26,WHT,aR);lab(g,'PANTULAN',cxR+66,372,26,YEL,aR);
  const sh=_s((tl-4.7)/.5);
  if(sh>.02){g.save();g.globalAlpha=sh;g.translate(480,0);g.scale(.6+.4*sh,.6+.4*sh);g.translate(-480,0);
    g.beginPath();g.moveTo(480,232);g.lineTo(530,252);g.lineTo(530,302);g.quadraticCurveTo(530,348,480,372);g.quadraticCurveTo(430,348,430,302);g.lineTo(430,252);g.closePath();g.fillStyle=_c(D_GRN);g.fill();
    g.beginPath();g.moveTo(456,304);g.lineTo(474,324);g.lineTo(506,282);g.strokeStyle='#fff';g.lineWidth=12;g.lineCap='round';g.lineJoin='round';g.stroke();g.restore()}
  lab(g,'LEBIH AMAN',480,520,46,D_GRN,_s((tl-5.7)/.35));
  lab(g,'saling menutup kelemahan',480,606,28,mixc(YEL,WHT,.3),_s((tl-5.2)/.4))};

// ================= TIMBANGAN DIGITAL (26 Nov 2026) =================
// ---- lentur: load cell = papan loncat, makin berat makin melengkung
ANIMS.lentur=(g,tl)=>{
  lab(g,'LOAD CELL = PAPAN LONCAT',480,46,32,YEL,_s(tl/.4));
  const x0=150,L=620,y0=290,th=34,ws=[_s((tl-2.1)/.5),_s((tl-2.75)/.5),_s((tl-3.35)/.5)],load=ws[0]+ws[1]+ws[2],d=26*load;
  // garis lurus awal
  g.save();g.setLineDash([12,12]);line(g,[x0,y0],[x0+L,y0],[120,130,150],3);g.setLineDash([]);g.restore();
  // blok penjepit
  g.save();shadowOn(g,12,6);g.fillStyle='#2a3150';g.beginPath();g.roundRect(60,y0-110,90,230,10);g.fill();shadowOff(g);g.restore();
  // balok melengkung
  const pts=[];for(let k=0;k<=36;k++){const u=k/36;pts.push([x0+L*u,y0+d*(3*u*u-u*u*u)/2])}
  g.save();shadowOn(g,12,6);g.beginPath();pts.forEach((p,k)=>k?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.strokeStyle='#bcc5d6';g.lineWidth=th;g.lineCap='butt';g.lineJoin='round';g.stroke();shadowOff(g);
  g.beginPath();pts.forEach((p,k)=>k?g.lineTo(p[0],p[1]-th/2+4):g.moveTo(p[0],p[1]-th/2+4));g.strokeStyle='rgba(255,255,255,.65)';g.lineWidth=4;g.stroke();g.restore();
  // beban emas bertumpuk di ujung
  const tx=x0+L-46,ty=y0+d-th/2;
  ws.forEach((w,i)=>{if(w<=.01)return;const yy=ty-30*(i+1)-(1-w)*120;g.save();g.globalAlpha=Math.min(1,w*2);shadowOn(g,10,5);const gr=g.createLinearGradient(0,yy,0,yy+30);gr.addColorStop(0,'#ffe27a');gr.addColorStop(1,'#c9962a');g.fillStyle=gr;g.beginPath();g.roundRect(tx-44,yy,88,28,6);g.fill();shadowOff(g);g.restore()});
  // panah selisih
  if(d>14){g.save();g.globalAlpha=_s((d-14)/20);line(g,[x0+L+55,y0],[x0+L+55,y0+d],D_RED,6);g.beginPath();g.moveTo(x0+L+55,y0+d+14);g.lineTo(x0+L+43,y0+d-6);g.lineTo(x0+L+67,y0+d-6);g.closePath();g.fillStyle=_c(D_RED);g.fill();g.restore()}
  lab(g,'MAKIN BERAT',480,500,34,WHT,_s((tl-2.1)/.3));
  lab(g,'MAKIN MELENGKUNG',480,548,34,D_AMB,_s((tl-3.3)/.3));
  lab(g,'hanya sepersekian milimeter',480,600,28,mixc(YEL,WHT,.3),_s((tl-3.75)/.3))};

// ---- regang: kawat ditarik jadi lebih panjang dan kurus, listrik makin susah lewat
ANIMS.regang=(g,tl)=>{
  lab(g,'KAWAT STRAIN GAUGE',480,46,34,YEL,_s(tl/.4));
  const st=_s((tl-2.5)/1.0),r=_s((tl-3.9)/1.1),cy=300,a=60-24*st,wd=17-8*st,x1=110+560+170*st,N=14;
  const P=[[20,cy],[110,cy]];for(let i=0;i<=N;i++){const x=110+(x1-110)*i/N;P.push([x,i===0||i===N?cy:cy+(i%2?a:-a)])}P.push([x1+80,cy]);
  const cum=[0];for(let i=1;i<P.length;i++)cum.push(cum[i-1]+Math.hypot(P[i][0]-P[i-1][0],P[i][1]-P[i-1][1]));const tot=cum[cum.length-1];
  const at=s=>{s=((s%tot)+tot)%tot;let i=1;while(i<cum.length-1&&cum[i]<s)i++;const u=(s-cum[i-1])/(cum[i]-cum[i-1]||1);return[P[i-1][0]+(P[i][0]-P[i-1][0])*u,P[i-1][1]+(P[i][1]-P[i-1][1])*u]};
  // kawat
  g.save();shadowOn(g,12,5);g.beginPath();P.forEach((p,k)=>k?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.strokeStyle=_c(mixc([230,190,70],[255,226,120],st));g.lineWidth=wd;g.lineJoin='round';g.lineCap='round';g.stroke();shadowOff(g);g.restore();
  // panah tarikan
  if(st>.02){g.save();g.globalAlpha=Math.min(1,st*2);for(const sg of[-1,1]){const xe=sg<0?60:x1+40,xs=xe+sg*52;line(g,[xe,cy-110],[xs,cy-110],YEL,8);g.beginPath();g.moveTo(xs+sg*24,cy-110);g.lineTo(xs-sg*4,cy-128);g.lineTo(xs-sg*4,cy-92);g.closePath();g.fillStyle=_c(YEL);g.fill()}g.restore()}
  // elektron (kecepatan melambat setelah diregang)
  let ph=0;const stp=Math.max(1,Math.floor(tl*30));for(let k=0;k<stp;k++){const t=k/30;ph+=(1-.78*_s((t-3.6)/.8))*(1/30)}
  for(let k=0;k*84<tot;k++){const p=at(ph*170+k*84);disc(g,p[0],p[1],6.5,[255,255,255]);disc(g,p[0],p[1],4.5,mixc(D_CYAN,WHT,.2))}
  lab(g,'LEBIH PANJANG, LEBIH KURUS',480,190,30,WHT,_s((tl-3.2)/.4));
  // meter hambatan
  lab(g,'HAMBATAN',140,480,26,WHT,_s((tl-3.7)/.3));
  const ma=_s((tl-3.7)/.3);if(ma>.02){g.save();g.globalAlpha=ma;g.fillStyle='rgba(255,255,255,.14)';g.beginPath();g.roundRect(240,462,500,36,18);g.fill();
    const fw=500*(.18+.74*r);g.fillStyle=_c(mixc(D_GRN,D_RED,r));g.beginPath();g.roundRect(240,462,fw,36,18);g.fill();g.restore()}
  lab(g,'NAIK',830,480,36,D_RED,_s((tl-4.6)/.3));
  lab(g,'listrik makin susah lewat',480,590,30,mixc(YEL,WHT,.3),_s((tl-4.1)/.4))};

// ---- harian: berat badan naik-turun sepanjang hari karena makan, minum, keringat
ANIMS.harian=(g,tl)=>{
  lab(g,'BERAT TUBUH SEPANJANG HARI',480,46,30,YEL,_s(tl/.4));
  const K=[[0,120,400],[.5,300,400],[.9,360,350],[1.1,440,350],[1.4,500,320],[1.7,620,320],[2.1,680,350],[3.0,860,350]];
  const ip=t=>{for(let i=1;i<K.length;i++){if(t<=K[i][0]){const u=(t-K[i-1][0])/(K[i][0]-K[i-1][0]);return[K[i-1][1]+(K[i][1]-K[i-1][1])*u,K[i-1][2]+(K[i][2]-K[i-1][2])*u]}}return[K[K.length-1][1],K[K.length-1][2]]};
  g.save();g.setLineDash([10,12]);line(g,[120,400],[880,400],[120,130,150],3);g.setLineDash([]);g.restore();
  line(g,[100,450],[900,450],[110,120,145],4);
  lab(g,'PAGI',120,484,24,GRY,1);lab(g,'SIANG',480,484,24,GRY,1);lab(g,'MALAM',840,484,24,GRY,1);
  const tt=Math.min(3.0,Math.max(0,tl*1.0)),pe=ip(tt);
  g.save();g.beginPath();g.moveTo(120,400);const n=60;for(let k=1;k<=n;k++){const p=ip(tt*k/n);g.lineTo(p[0],p[1])}g.strokeStyle=_c(YEL);g.lineWidth=9;g.lineJoin='round';g.lineCap='round';g.shadowColor='rgba(255,214,0,.6)';g.shadowBlur=14;g.stroke();g.restore();
  disc(g,pe[0],pe[1],12,WHT);
  const pop=(t0)=>_s((tl-t0)/.3);
  let a=pop(.65);if(a>.02){const x=360,y=268;g.save();g.globalAlpha=a;g.translate(x,y);g.scale(.6+.4*a,.6+.4*a);disc(g,0,0,30,[232,234,242]);disc(g,0,0,20,[188,196,212]);disc(g,-6,-4,7,[250,250,250]);g.restore();lab(g,'MAKAN',x,y-52,26,WHT,a)}
  a=pop(1.09);if(a>.02){const x=500,y=240;g.save();g.globalAlpha=a;g.translate(x,y);g.scale(.6+.4*a,.6+.4*a);g.beginPath();g.moveTo(-20,-30);g.lineTo(20,-30);g.lineTo(14,30);g.lineTo(-14,30);g.closePath();g.fillStyle='rgba(150,205,255,.55)';g.fill();g.lineWidth=4;g.strokeStyle=_c(D_CYAN);g.stroke();g.fillStyle=_c(D_CYAN,.8);g.fillRect(-16,-6,32,6);g.restore();lab(g,'MINUM',x,y-56,26,WHT,a)}
  a=pop(1.76);if(a>.02){const x=680,y=290;g.save();g.globalAlpha=a;g.translate(x,y);g.scale(.6+.4*a,.6+.4*a);g.beginPath();g.moveTo(0,-32);g.quadraticCurveTo(30,6,0,30);g.quadraticCurveTo(-30,6,0,-32);g.fillStyle=_c(D_CYAN);g.fill();g.restore();lab(g,'KERINGAT',x,y-56,26,WHT,a)}
  const fa=_s((tl-3.2)/.4);if(fa>.02){g.save();g.globalAlpha=fa;line(g,[900,350],[900,400],D_AMB,6);line(g,[888,350],[900,350],D_AMB,6);line(g,[888,400],[900,400],D_AMB,6);g.restore()}
  lab(g,'SELISIH SEKITAR 1-2 KG',480,550,34,D_AMB,fa);lab(g,'PERKIRAAN',480,598,26,mixc(YEL,WHT,.3),_s((tl-3.5)/.4))};

// ---- karpet: lantai keras vs karpet, kaki amblas, beban tidak merata
ANIMS.karpet=(g,tl)=>{
  lab(g,'LANTAI KERAS vs KARPET',480,46,32,YEL,_s(tl/.4));
  const al=_s((tl-.1)/.4),sk=_s((tl-1.0)/.7),u=_s((tl-1.9)/1.0);
  const side=(cx,carpet)=>{
    const sL=carpet?10*sk:0,sR=carpet?36*sk:0,yL=330+sL,yR=330+sR;
    // kaki
    for(const [fx,s2,yy] of[[cx-130,sL,yL],[cx+130,sR,yR]]){g.fillStyle='#8f9aad';g.beginPath();g.roundRect(fx-16,yy+28,32,36,4);g.fill()}
    // platform
    g.save();shadowOn(g,10,5);g.beginPath();g.moveTo(cx-170,yL);g.lineTo(cx+170,yR);g.lineTo(cx+170,yR+30);g.lineTo(cx-170,yL+30);g.closePath();g.fillStyle='#bcc5d6';g.fill();shadowOff(g);g.restore();
    g.beginPath();g.moveTo(cx-170,yL+4);g.lineTo(cx+170,yR+4);g.strokeStyle='rgba(255,255,255,.7)';g.lineWidth=4;g.stroke();
    // lantai
    if(!carpet){g.fillStyle='#4a5472';g.fillRect(cx-210,394,420,26);g.fillStyle='rgba(255,255,255,.18)';g.fillRect(cx-210,394,420,4)}
    else{g.fillStyle='rgba(120,92,64,.95)';g.fillRect(cx-210,386,420,52);for(let k=0;k<44;k++){const x=cx-206+k*9.4,h=8+((k*7)%9);g.beginPath();g.moveTo(x,388);g.lineTo(x+((k%3)-1)*3,386-h*.5);g.strokeStyle=k%2?'rgba(196,160,118,.9)':'rgba(150,114,78,.9)';g.lineWidth=3;g.stroke()}}
  };
  g.save();g.globalAlpha=al;side(250,false);side(710,true);g.restore();
  lab(g,'LANTAI KERAS',250,260,28,D_GRN,al);lab(g,'KARPET',710,260,28,D_AMB,al);
  // batang beban di tiap kaki (sensor)
  const bars=(cx,hl,hr,col)=>{for(const [bx,h] of[[cx-70,hl],[cx+70,hr]]){g.fillStyle='rgba(255,255,255,.12)';g.fillRect(bx-24,470,48,100);g.fillStyle=_c(col);g.fillRect(bx-24,570-h,48,h)}};
  const bl=_s((tl-.5)/.4);g.save();g.globalAlpha=bl;bars(250,62,62,D_GRN);bars(710,62-26*u,62+34*u,mixc(D_GRN,D_RED,u));g.restore();
  lab(g,'beban tiap kaki',480,600,26,GRY,bl);
  lab(g,'MERATA',250,452,26,D_GRN,_s((tl-.5)/.3));lab(g,'TIDAK MERATA',710,452,26,mixc(WHT,D_RED,u),_s((tl-2.3)/.3))};

// ---- digit: sinyal kecil -> penguat -> ADC -> angka di layar, lalu tips
ANIMS.digit=(g,tl)=>{
  const fl=1-_s((tl-4.3)/.3),tp=_s((tl-4.6)/.4);
  if(fl>.02){g.save();g.globalAlpha=fl;
    lab(g,'DARI SINYAL KE ANGKA',480,46,32,YEL,_s(tl/.4));
    const cy=290,w=(x0,x1,A,a)=>{g.beginPath();for(let x=x0;x<=x1;x+=3){const y=cy+A*Math.sin((x-tl*140)/11);x===x0?g.moveTo(x,y):g.lineTo(x,y)}g.strokeStyle=_c(D_CYAN,a);g.lineWidth=6;g.lineCap='round';g.stroke()};
    const a1=_s(tl/.3),a2=_s((tl-.66)/.3),a3=_s((tl-.9)/.4),a4=_s((tl-1.38)/.3),a5=_s((tl-1.6)/.3),a6=_s((tl-2.64)/.3);
    w(30,170,6,a1);lab(g,'SINYAL KECIL',100,372,22,WHT,a1);
    if(a2>.02){g.save();g.globalAlpha=a2;g.beginPath();g.moveTo(190,236);g.lineTo(190,344);g.lineTo(292,290);g.closePath();g.fillStyle=_c(D_CYAN,.35);g.fill();g.lineWidth=5;g.strokeStyle=_c(D_CYAN);g.stroke();g.restore();lab(g,'PENGUAT',240,372,22,WHT,a2)}
    w(300,420,6+36*a3,a3);
    if(a4>.02){g.save();g.globalAlpha=a4;g.beginPath();g.roundRect(440,236,120,108,14);g.fillStyle=_c(YEL,.2);g.fill();g.lineWidth=6;g.strokeStyle=_c(YEL);g.stroke();g.restore();lab(g,'ADC',500,290,40,YEL,a4);lab(g,'PENERJEMAH',500,372,22,WHT,a4)}
    if(a5>.02){for(let k=0;k<5;k++){const bx=578+((k*26+tl*70)%110),on=((k*7+Math.floor(tl*3))%5)>1;g.save();g.globalAlpha=a5*Math.sin(Math.min(1,(bx-578)/110)*3.1416+.15);g.fillStyle=on?_c(YEL):'rgba(255,214,0,.25)';g.fillRect(bx,280,14,22);g.restore()}}
    if(a6>.02){g.save();g.globalAlpha=a6;g.beginPath();g.roundRect(700,236,230,108,14);g.fillStyle='rgba(8,24,20,.95)';g.fill();g.lineWidth=6;g.strokeStyle=_c(D_GRN);g.stroke();g.restore();
      const v=(58.4*_s((tl-2.64)/.6)).toFixed(1);lab(g,v,800,290,56,D_GRN,a6);lab(g,'KG',900,318,22,D_GRN,a6);lab(g,'LAYAR (CONTOH)',815,372,22,WHT,a6)}
    g.restore()}
  if(tp>.02){g.save();g.globalAlpha=tp;
    lab(g,'TIPS TIMBANG',480,46,32,YEL,1);
    // lantai keras
    g.fillStyle='#4a5472';g.beginPath();g.roundRect(150,250,250,130,12);g.fill();g.strokeStyle='rgba(255,255,255,.22)';g.lineWidth=3;for(let k=1;k<4;k++){line(g,[150+k*62.5,250],[150+k*62.5,380],[255,255,255,.2],3)}line(g,[150,315],[400,315],[255,255,255,.2],3);
    lab(g,'LANTAI KERAS',275,430,30,D_GRN,1);
    // jam
    disc(g,690,315,72,[236,238,246]);disc(g,690,315,62,[20,28,52]);for(let k=0;k<12;k++){const an=k/12*6.283;line(g,[690+Math.sin(an)*50,315-Math.cos(an)*50],[690+Math.sin(an)*57,315-Math.cos(an)*57],WHT,4)}
    const ha=tl*1.2;line(g,[690,315],[690+Math.sin(ha)*38,315-Math.cos(ha)*38],YEL,7);line(g,[690,315],[690+Math.sin(ha*.083)*26,315-Math.cos(ha*.083)*26],WHT,8);
    lab(g,'JAM YANG SAMA',690,430,30,D_AMB,1);
    g.restore()}
};

// ================= pemanas air gas (4 Des 2026) =================
const BLU=[90,180,255],ORG=[255,140,40];
function gflame(g,x,y,w,h,t,a=1){if(a<=.02)return;g.save();g.globalAlpha*=a;
  const gl=g.createRadialGradient(x,y-h*.4,2,x,y-h*.4,h*.9);gl.addColorStop(0,'rgba(90,150,255,.35)');gl.addColorStop(1,'rgba(90,150,255,0)');g.fillStyle=gl;g.fillRect(x-h,y-h*1.5,h*2,h*1.7);
  for(let k=0;k<3;k++){const ww=w*(1-k*.3),hh=h*(1-k*.26)*(1+.09*Math.sin(t*14+k*2+x));const col=k==0?[70,120,255]:k==1?[120,190,255]:[225,242,255];
    g.fillStyle=_c(col,.88);g.beginPath();g.moveTo(x-ww/2,y);g.quadraticCurveTo(x-ww/2,y-hh*.55,x+Math.sin(t*9+x)*ww*.14,y-hh);g.quadraticCurveTo(x+ww/2,y-hh*.55,x+ww/2,y);g.closePath();g.fill()}
  g.restore()}
function turbine(g,x,y,r,ang){g.save();g.translate(x,y);
  const hg=g.createRadialGradient(0,0,r*.2,0,0,r);hg.addColorStop(0,'#3a4466');hg.addColorStop(1,'#1c2340');g.fillStyle=hg;g.beginPath();g.arc(0,0,r,0,6.283);g.fill();g.lineWidth=6;g.strokeStyle=_c(STEEL);g.stroke();
  g.rotate(ang);for(let k=0;k<4;k++){g.rotate(1.5708);g.fillStyle=_c(mixc(STEEL,WHT,.35));g.beginPath();g.moveTo(0,0);g.quadraticCurveTo(r*.25,-r*.2,r*.78,-r*.1);g.quadraticCurveTo(r*.55,r*.28,0,r*.14);g.closePath();g.fill()}
  g.restore();disc(g,x,y,8,[89,100,122])}
function pipeBody(g,x0,x1,y,h,fill='#27304d'){g.save();g.fillStyle=fill;g.beginPath();g.roundRect(x0,y-h/2,x1-x0,h,14);g.fill();g.lineWidth=5;g.strokeStyle=_c(STEEL);g.stroke();g.restore()}
function lamp(g,x,y,r,on,tl){g.save();if(on>.02){const gr=g.createRadialGradient(x,y,r*.3,x,y,r*3.2);gr.addColorStop(0,_c(YEL,.55*on));gr.addColorStop(1,_c(YEL,0));g.fillStyle=gr;g.fillRect(x-r*3.4,y-r*3.4,r*6.8,r*6.8);
    for(let k=0;k<2;k++){const u=((tl*.9+k*.5)%1);g.strokeStyle=_c(YEL,(1-u)*.7*on);g.lineWidth=4;g.beginPath();g.arc(x,y,r+u*r*1.6,0,6.283);g.stroke()}}
  disc(g,x,y,r,mixc([62,68,90],YEL,on));g.lineWidth=5;g.strokeStyle=_c(STEEL);g.beginPath();g.arc(x,y,r,0,6.283);g.stroke();g.restore()}

// ---- sensor: turbin kecil diam, air lewat -> berputar -> lampu tanda menyala
ANIMS.sensor=(g,tl)=>{
  const py=360,x0=70,x1=890,fs=3.4,fl=_s((tl-fs)/.5),ang=Math.max(0,tl-fs)*(10*fl);
  lab(g,'SENSOR ALIRAN AIR',480,46,34,YEL,_s(tl/.4));
  pipeBody(g,x0,x1,py,110);
  if(fl>.02)for(let k=0;k<16;k++){const x=x0+30+((tl*210+k*51)%(x1-x0-60)),y=py+Math.sin(k*2.3)*30;g.save();g.globalAlpha=fl;disc(g,x,y,8,BLU);g.restore()}
  turbine(g,480,py,66,ang);
  const on=_s((tl-4.6)/.3);
  line(g,[480,py-66],[480,215],mixc(GRY,YEL,on),7);lamp(g,480,170,34,on,tl);
  lab(g,'SEKARANG: TIDAK ADA AIR, DIAM',480,495,30,GRY,_s((tl-.5)/.4)*(1-_s((tl-3.3)/.3)));
  lab(g,'ADA AIR LEWAT: BERPUTAR',480,495,30,BLU,fl);
  lab(g,'TANDA!',690,170,44,YEL,on);
  lab(g,'lalu diteruskan ke katup gas',480,596,28,mixc(YEL,WHT,.3),_s((tl-5.2)/.5))};

// ---- percik: katup gas membuka, gas mengalir, pemantik memercik, api menyala
ANIMS.percik=(g,tl)=>{
  const Y=400,vo=_s((tl-.3)/.6);
  lab(g,'GAS MENGALIR, API MENYALA',480,46,32,YEL,_s(tl/.4));
  pipeBody(g,50,520,Y,56);
  // katup
  g.save();g.fillStyle='#39425f';g.beginPath();g.roundRect(240,Y-110,120,200,12);g.fill();g.lineWidth=5;g.strokeStyle=_c(STEEL);g.stroke();
  g.fillStyle=_c(YEL);g.beginPath();g.roundRect(285,Y-30-56*vo-34+34,30,60,5);g.fill();g.restore();
  lab(g,'KATUP GAS',300,Y-150,30,WHT,_s((tl-.1)/.4));
  if(vo>.02)for(let k=0;k<12;k++){const x=70+((tl*170+k*40)%440);if(x<260&&vo<.9)continue;g.save();g.globalAlpha=vo;disc(g,x,Y,6,[225,232,245]);g.restore()}
  // burner
  g.save();g.fillStyle='#3c4466';g.beginPath();g.roundRect(520,Y-16,380,34,8);g.fill();g.lineWidth=4;g.strokeStyle=_c(STEEL);g.stroke();g.restore();
  for(let k=0;k<5;k++)disc(g,590+k*72,Y-16,6,[20,24,40]);
  // pemantik
  const ps=_s((tl-.85)/.3);
  if(ps>.02){g.save();g.globalAlpha=ps;g.fillStyle='#f1f4fa';g.beginPath();g.roundRect(538,Y-92,16,76,6);g.fill();g.restore();
    lab(g,'PEMANTIK',440,Y-150,30,WHT,ps);}
  if(tl>1.0&&tl<2.0&&Math.floor(tl*28)%2==0){const sx=546,sy=Y-96;g.save();g.shadowColor='rgba(255,230,120,.9)';g.shadowBlur=22;g.strokeStyle=_c([255,248,200]);g.lineWidth=5;g.lineJoin='round';g.beginPath();g.moveTo(sx,sy);let px=sx,py=sy;for(let k=1;k<=4;k++){px=sx+k*9+(k%2?9:-6);py=sy+k*20-(k%2?4:-6);g.lineTo(px,py)}g.stroke();g.restore()}
  const fg=_s((tl-1.9)/.5);
  if(fg>.02)for(let k=0;k<5;k++)gflame(g,590+k*72,Y-18,44,170*fg,tl+k,fg);
  lab(g,'API MENYALA',700,560,36,YEL,_s((tl-2.2)/.4));
  lab(g,'seperti korek otomatis',300,560,28,mixc(YEL,WHT,.3),_s((tl-2.6)/.5))};

// ---- tembaga: air mengalir di pipa tembaga bersirip di atas api, biru -> oranye
ANIMS.tembaga=(g,tl)=>{
  const ys=[150,245,340,435],xa=190,xb=770,R=47.5,P=[];
  for(let r=0;r<4;r++){const dir=r%2?-1:1;for(let k=0;k<=24;k++){const u=k/24;P.push([dir>0?xa+(xb-xa)*u:xb-(xb-xa)*u,ys[r]])}
    if(r<3){const cx=dir>0?xb:xa,cy=(ys[r]+ys[r+1])/2;for(let k=1;k<12;k++){const a=-1.5708+3.1416*k/12;P.push([cx+dir*R*Math.cos(a),cy+R*Math.sin(a)])}}}
  const L=[0];for(let i=1;i<P.length;i++)L.push(L[i-1]+Math.hypot(P[i][0]-P[i-1][0],P[i][1]-P[i-1][1]));const tot=L[L.length-1];
  const at=u=>{const d=u*tot;let i=1;while(i<L.length-1&&L[i]<d)i++;const f=(d-L[i-1])/(L[i]-L[i-1]||1);return[P[i-1][0]+(P[i][0]-P[i-1][0])*f,P[i-1][1]+(P[i][1]-P[i-1][1])*f]};
  lab(g,'AIR MENGALIR DI ATAS API',480,46,32,YEL,_s(tl/.4));
  g.save();g.strokeStyle='rgba(190,198,210,.35)';g.lineWidth=3;for(let x=215;x<=750;x+=14){g.beginPath();g.moveTo(x,118);g.lineTo(x,470);g.stroke()}g.restore();
  const ht=_s((tl-.6)/2.4);
  g.save();g.lineCap='round';g.lineJoin='round';g.beginPath();P.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.strokeStyle='#b8733a';g.lineWidth=26;g.stroke();
  g.strokeStyle='#2a2f4a';g.lineWidth=16;g.stroke();g.restore();
  for(let i=0;i<14;i++){const u0=i/14,u1=(i+1)/14;g.save();g.lineCap='butt';g.beginPath();for(let k=0;k<=8;k++){const p=at(u0+(u1-u0)*k/8);k?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])}g.strokeStyle=_c(mixc(BLU,ORG,Math.min(1,(i/13)*ht*1.15)),.9);g.lineWidth=14;g.stroke();g.restore()}
  for(let k=0;k<30;k++){const u=(tl*.14+k/30)%1,p=at(u);disc(g,p[0],p[1],4.5,mixc(WHT,mixc(BLU,ORG,u*ht),.35))}
  for(let k=0;k<6;k++)gflame(g,260+k*88,560,40,95,tl+k,_s((tl-.2)/.5));
  lab(g,'AIR DINGIN MASUK',150,100,24,BLU,_s((tl-.3)/.4));lab(g,'AIR PANAS KELUAR',815,498,24,ORG,_s((tl-2.2)/.4));
  lab(g,'PENUKAR PANAS',480,598,34,YEL,_s((tl-2.5)/.4)*(1-_s((tl-4.3)/.3)));
  lab(g,'air terus berganti, tidak ditampung',480,598,28,mixc(YEL,WHT,.3),_s((tl-4.6)/.4))};

// ---- tunda: air dingin lama di pipa terdorong keluar oleh air hangat
ANIMS.tunda=(g,tl)=>{
  const py=300,x0=230,x1=790,ph=76,fr=x0+(x1-x0)*_s((tl-.5)/2.8),tap=_s((tl-.1)/.3);
  lab(g,'KENAPA KADANG TELAT?',480,46,32,YEL,_s(tl/.4));
  g.save();g.fillStyle='#39425f';g.beginPath();g.roundRect(40,py-95,200,190,14);g.fill();g.lineWidth=5;g.strokeStyle=_c(STEEL);g.stroke();g.restore();
  gflame(g,140,py+78,50,60,tl,1);lab(g,'PEMANAS',140,py-60,24,WHT);
  pipeBody(g,x0,x1,py,ph);
  g.save();g.beginPath();g.roundRect(x0+3,py-ph/2+3,x1-x0-6,ph-6,12);g.clip();
  g.fillStyle=_c(BLU,.85);g.fillRect(x0,py-ph/2,x1-x0,ph);g.fillStyle=_c(ORG,.9);g.fillRect(x0,py-ph/2,fr-x0,ph);
  const fl=_s((tl-.3)/.3);for(let k=0;k<10;k++){const x=x0+((tl*150+k*58)%(x1-x0));g.save();g.globalAlpha=.7*fl;disc(g,x,py+Math.sin(k*2)*18,5,x<fr?[255,214,160]:[200,230,255]);g.restore()}g.restore();
  // keran
  g.save();g.fillStyle=_c(STEEL);g.beginPath();g.roundRect(x1,py-18,64,36,8);g.fill();g.beginPath();g.roundRect(x1+34,py-18,30,88,8);g.fill();g.restore();
  line(g,[x1+20,py-18],[x1+20-Math.cos(tap*1.4)*0,py-60],YEL,7);
  const cold=_s((tl-.4)/.3)*(1-_s((tl-3.3)/.2));
  for(let k=0;k<5;k++){const u=((tl*1.6+k/5)%1);g.save();g.globalAlpha=Math.max(cold,0);disc(g,x1+49,py+70+u*130,6,BLU);g.restore()}
  const warm=_s((tl-3.3)/.3);for(let k=0;k<5;k++){const u=((tl*1.6+k/5)%1);g.save();g.globalAlpha=warm;disc(g,x1+49,py+70+u*130,6,ORG);g.restore()}
  lab(g,'AIR DINGIN LAMA DI PIPA',500,py+95,28,BLU,_s((tl-.3)/.4)*(1-_s((tl-2.4)/.3)));
  lab(g,'AIR HANGAT MENYUSUL',500,py+95,28,ORG,_s((tl-2.7)/.4));
  lab(g,'pipa makin panjang, makin lama',480,596,28,mixc(YEL,WHT,.3),_s((tl-3)/.5))};

// ---- padam: keran ditutup -> aliran berhenti -> lampu sensor mati -> katup gas menutup -> api padam
ANIMS.padam=(g,tl)=>{
  const py=190,x0=60,x1=780,stop=_s((tl-.7)/.4),fl=1-stop,ang=Math.max(0,tl)*10*fl*(1-_s((tl-.7)/.4)*.0)-0;
  lab(g,'KERAN TUTUP, API IKUT MATI',480,46,32,YEL,_s(tl/.4));
  pipeBody(g,x0,x1,py,90);
  if(fl>.02)for(let k=0;k<12;k++){const x=x0+30+((tl*200+k*60)%(x1-x0-60));g.save();g.globalAlpha=fl;disc(g,x,py+Math.sin(k*2.3)*24,7,BLU);g.restore()}
  turbine(g,330,py,52,tl*9*fl+(1-fl)*0);
  // keran
  g.save();g.fillStyle=_c(STEEL);g.beginPath();g.roundRect(x1,py-16,60,32,8);g.fill();g.restore();
  const hp=_s((tl-.1)/.5);g.save();g.translate(x1+30,py-16);g.rotate(-1.2*(1-hp)+0);line(g,[0,0],[0,-52],YEL,8);disc(g,0,-56,10,YEL);g.restore();
  // lampu + kabel ke katup
  const on=1-_s((tl-1.8)/.3);
  line(g,[330,py+52],[330,330],mixc(GRY,YEL,on),6);  lamp(g,330,330,28,on,tl);lab(g,'SENSOR',330,382,24,WHT);
  // katup gas + pipa gas + pembakar
  const vc=_s((tl-2.4)/.5);
  g.save();pipeBody(g,360,900,470,40);g.fillStyle='#39425f';g.beginPath();g.roundRect(440,415,80,110,10);g.fill();g.lineWidth=4;g.strokeStyle=_c(STEEL);g.stroke();
  g.fillStyle=_c(mixc(GRN,[230,70,60],vc));g.beginPath();g.roundRect(468,405+14*vc,24,70*(.4+.6*vc),4);g.fill();g.restore();
  lab(g,'KATUP GAS',480,555,26,WHT);
  g.save();g.fillStyle='#3c4466';g.beginPath();g.roundRect(600,478,290,24,6);g.fill();g.restore();
  line(g,[330,358],[330,430],mixc(GRY,YEL,on),6);line(g,[330,430],[455,430],mixc(GRY,YEL,on),6);
  const fa=1-_s((tl-3.2)/.6);
  for(let k=0;k<4;k++)gflame(g,640+k*70,476,40,Math.max(0,120*fa*(1-.15*k*(1-fa))),tl+k,fa>.02?1:0);
  lab(g,'API MATI SENDIRI',700,372,32,YEL,_s((tl-3.4)/.4));
  lab(g,'aman dan hemat gas',480,604,28,mixc(YEL,WHT,.3),_s((tl-4)/.4))};

// ================= versi full code: adegan yang tadinya foto =================
// ---- tanpatangki: tangki dicoret, pemanas kecil menyala, keran mengeluarkan air panas
ANIMS.tanpatangki=(g,tl)=>{
  const ta=_s((tl-.2)/.5)*(1-.72*_s((tl-1.4)/.4));
  g.save();g.globalAlpha=ta;g.fillStyle='#27304d';g.beginPath();g.roundRect(130,190,240,260,44);g.fill();
  g.save();g.beginPath();g.roundRect(130,190,240,260,44);g.clip();g.fillStyle=_c(ORG,.85);g.beginPath();g.moveTo(130,450);g.lineTo(130,250);for(let x=130;x<=370;x+=8)g.lineTo(x,250+5*Math.sin(x/18+tl*3));g.lineTo(370,450);g.fill();g.restore();
  g.lineWidth=6;g.strokeStyle=_c(STEEL);g.beginPath();g.roundRect(130,190,240,260,44);g.stroke();g.restore();
  lab(g,'TANGKI',250,495,26,WHT,ta);
  const xa=_s((tl-1.3)/.4);if(xa>.02){g.save();g.globalAlpha=xa;line(g,[150,210],[150+200*xa,210+220*xa],[240,70,60],14);line(g,[350,210],[350-200*xa,210+220*xa],[240,70,60],14);g.restore()}
  const ha=_s((tl-2.6)/.5);
  if(ha>.02){g.save();g.globalAlpha=ha;g.fillStyle='#39425f';g.beginPath();g.roundRect(560,190,240,180,22);g.fill();g.lineWidth=6;g.strokeStyle=_c(STEEL);g.stroke();g.restore();
    gflame(g,680,350,46,90*ha,tl,ha);lab(g,'PEMANAS GAS',680,160,26,WHT,ha);
    g.save();g.globalAlpha=ha;g.fillStyle=_c(STEEL);g.fillRect(672,370,16,60);g.beginPath();g.roundRect(660,425,60,22,8);g.fill();g.restore();
    for(let k=0;k<5;k++){const u=((tl*1.5+k/5)%1);g.save();g.globalAlpha=ha*(1-u*.5);disc(g,690,455+u*110,6,ORG);g.restore()}}
  lab(g,'?',480,300,130,YEL,_s((tl-3.0)/.3)*(.8+.2*Math.sin(tl*6)));
  lab(g,'tidak ada air panas yang disimpan',480,596,28,mixc(YEL,WHT,.3),_s((tl-1.6)/.4)*(1-_s((tl-3.1)/.3)));
  lab(g,'tapi air langsung panas',480,596,28,mixc(YEL,WHT,.3),_s((tl-3.4)/.4))};

// ---- pagi: keran dibuka, shower mengalir, suhu naik, uap muncul
ANIMS.pagi=(g,tl)=>{
  const T=_s((tl-1.2)/2.0),fw=_s((tl-.9)/.3),col=mixc(BLU,ORG,T);
  lab(g,'PAGI YANG DINGIN',480,46,32,YEL,_s(tl/.4));
  g.save();g.fillStyle=_c(STEEL);g.fillRect(470,80,20,50);g.beginPath();g.moveTo(400,172);g.lineTo(560,172);g.lineTo(522,128);g.lineTo(438,128);g.closePath();g.fill();g.restore();
  if(fw>.02)for(let k=0;k<26;k++){const x=412+k*5.7,y=178+((tl*430+k*41)%340);g.save();g.globalAlpha=fw*.9;line(g,[x,y],[x-3,y+22],col,4);g.restore()}
  if(T>.2)for(let k=0;k<10;k++){const y=480-((tl*55+k*38)%300),x=480+Math.sin(k*3+tl*2)*90;g.save();g.globalAlpha=.14*T;disc(g,x,y,20+k*1.5,WHT);g.restore()}
  g.save();disc(g,150,330,50,[58,66,92]);g.lineWidth=5;g.strokeStyle=_c(STEEL);g.beginPath();g.arc(150,330,50,0,6.283);g.stroke();g.translate(150,330);g.rotate(_s((tl-.3)/.6)*1.6);line(g,[-36,0],[36,0],YEL,11);line(g,[0,-36],[0,36],YEL,11);g.restore();
  lab(g,'KERAN',150,408,24,WHT,_s((tl-.1)/.3));
  const h=40+230*T;g.save();g.fillStyle='#202845';g.beginPath();g.roundRect(780,170,40,300,20);g.fill();g.fillStyle=_c(col);g.beginPath();g.roundRect(786,466-h,28,h,14);g.fill();disc(g,800,490,32,col);g.restore();
  lab(g,'SUHU',800,138,24,WHT);
  lab(g,'masih dingin',480,540,30,BLU,_s((tl-.1)/.3)*(1-_s((tl-1.6)/.3)));
  lab(g,'BEBERAPA DETIK...',480,540,32,ORG,_s((tl-1.9)/.3));
  lab(g,'airnya sudah hangat',480,598,28,mixc(YEL,WHT,.3),_s((tl-2.9)/.4))};

// ---- ventilasi: ruang berventilasi (gas buang keluar) vs ruang tertutup (gas buang menumpuk)
ANIMS.ventilasi=(g,tl)=>{
  const RED=[240,90,80];
  lab(g,'PASANG DI MANA?',480,46,32,YEL,_s(tl/.4));
  const ga=_s((tl-.2)/.4);g.save();g.globalAlpha=ga;g.fillStyle='#27304d';g.beginPath();g.roundRect(30,170,400,300,16);g.fill();g.lineWidth=6;g.strokeStyle=_c(GRN);g.stroke();
  g.fillStyle='#1c2340';g.fillRect(424,230,12,110);g.restore();
  g.save();g.globalAlpha=ga;g.fillStyle='#39425f';g.beginPath();g.roundRect(80,300,76,120,10);g.fill();g.restore();gflame(g,118,412,20,34,tl,ga);
  for(let k=0;k<14;k++){const u=((tl*.32+k/14)%1),x=160+(500-160)*u,y=310+(285-310)*Math.min(1,u*1.5)+Math.sin(k*2+tl*2)*14;g.save();g.globalAlpha=ga*(1-u*.6)*.85;disc(g,x,y,7,[175,182,196]);g.restore()}
  for(let k=0;k<3;k++){const x=230+((tl*90+k*60)%200);g.save();g.globalAlpha=ga*.8;line(g,[x-24,230+k*8],[x+14,230+k*8],GRN,5);g.restore()}
  lab(g,'BERVENTILASI',230,520,28,GRN,ga);
  const ba=_s((tl-2.0)/.4);g.save();g.globalAlpha=ba;g.fillStyle='#27304d';g.beginPath();g.roundRect(520,170,400,300,16);g.fill();g.lineWidth=6;g.strokeStyle=_c(RED);g.stroke();g.fillStyle='#39425f';g.beginPath();g.roundRect(570,300,76,120,10);g.fill();g.restore();gflame(g,608,412,20,34,tl,ba);
  const n=Math.floor(46*_s((tl-2.3)/2.0));for(let k=0;k<n;k++){const x=545+((k*97)%350)+Math.sin(tl*2+k)*5,y=195+((k*53)%250)+Math.cos(tl*2+k)*5;g.save();g.globalAlpha=ba*.6;disc(g,x,y,7,[200,130,100]);g.restore()}
  lab(g,'TERTUTUP',720,520,28,RED,ba);
  lab(g,'GAS BUANG BERBAHAYA',480,598,32,YEL,_s((tl-4.2)/.4))};

// ---- penutup: bohlam ide + gelembung komentar
ANIMS.penutup=(g,tl)=>{
  const on=_s((tl-.3)/.5);
  lab(g,'IDE TOPIK BERIKUTNYA?',480,46,32,YEL,_s(tl/.4));
  if(on>.02){const gr=g.createRadialGradient(480,260,20,480,260,230);gr.addColorStop(0,_c(YEL,.5*on));gr.addColorStop(1,_c(YEL,0));g.fillStyle=gr;g.fillRect(230,20,500,480);
    for(let k=0;k<12;k++){const a=k*.5236+tl*.4;g.save();g.globalAlpha=on*.8;line(g,[480+Math.cos(a)*110,260+Math.sin(a)*110],[480+Math.cos(a)*145,260+Math.sin(a)*145],YEL,6);g.restore()}}
  disc(g,480,260,72,mixc([70,74,96],YEL,on));g.save();g.fillStyle=_c(STEEL);g.beginPath();g.roundRect(448,324,64,22,6);g.fill();g.beginPath();g.roundRect(456,350,48,16,6);g.fill();g.restore();
  g.save();g.strokeStyle=_c(mixc(GRY,WHT,on));g.lineWidth=5;g.lineCap='round';g.beginPath();g.moveTo(455,300);g.lineTo(465,250);g.lineTo(480,285);g.lineTo(495,250);g.lineTo(505,300);g.stroke();g.restore();
  const b=_s((tl-2.3)/.4);
  if(b>.02){g.save();g.globalAlpha=b;g.fillStyle='#2a3350';g.beginPath();g.roundRect(290,430,380,110,28);g.fill();g.lineWidth=5;g.strokeStyle=_c(YEL);g.stroke();g.beginPath();g.moveTo(350,538);g.lineTo(330,590);g.lineTo(400,538);g.fillStyle='#2a3350';g.fill();g.restore();
    for(let k=0;k<3;k++){g.save();g.globalAlpha=b;disc(g,420+k*60,485-8*Math.max(0,Math.sin(tl*7-k*.9)),11,YEL);g.restore()}}};

// --- EXTRA MECHANICAL & ELECTRONIC PRIMITIVES (v4.1) ---
const RED=[240,85,75],CYAN=[75,220,245];
function drawBox(g,x,y,w,h,r=14,fill='#232c4b',stroke=STEEL,lw=4){
  g.save();g.fillStyle=fill;g.beginPath();g.roundRect(x,y,w,h,r);g.fill();
  if(stroke){g.lineWidth=lw;g.strokeStyle=_c(stroke);g.stroke()}g.restore()
}
function drawGear(g,cx,cy,r,teeth,ang,col=STEEL){
  g.save();g.translate(cx,cy);g.rotate(ang);g.fillStyle=_c(col);
  for(let k=0;k<teeth;k++){
    g.save();g.rotate((k*2*Math.PI)/teeth);
    g.fillRect(-r*0.14,-r*1.18,r*0.28,r*0.26);g.restore()
  }
  disc(g,0,0,r,col);disc(g,0,0,r*0.42,NAVY);g.restore()
}
function drawRoller(g,cx,cy,r,ang,col=[70,82,110]){
  g.save();shadowOn(g,10,4);disc(g,cx,cy,r,col);shadowOff(g);
  g.lineWidth=4;g.strokeStyle=_c(STEEL);g.beginPath();g.arc(cx,cy,r,0,6.283);g.stroke();
  g.translate(cx,cy);g.rotate(ang);
  line(g,[-r*0.72,0],[r*0.72,0],YEL,4);line(g,[0,-r*0.72],[0,r*0.72],YEL,4);
  disc(g,0,0,r*0.22,STEEL);g.restore()
}
function drawBanknote(g,cx,cy,w=120,h=58,ang=0,isDouble=false){
  g.save();g.translate(cx,cy);g.rotate(ang);
  if(isDouble){
    g.fillStyle='#c94a4a';g.beginPath();g.roundRect(-w/2+7,-h/2-7,w,h,8);g.fill();
    g.lineWidth=3;g.strokeStyle=_c(RED);g.stroke();
  }
  g.fillStyle=isDouble?'#e05a4f':'#38a862';
  g.beginPath();g.roundRect(-w/2,-h/2,w,h,8);g.fill();
  g.lineWidth=3;g.strokeStyle=_c(isDouble?YEL:[165,245,190]);g.stroke();
  disc(g,0,0,h*0.26,isDouble?[255,214,0]:[185,250,205]);
  g.restore()
}
function drawChip(g,cx,cy,w=130,h=96,title='CPU',col=CYAN){
  g.save();
  for(let k=-3;k<=3;k++){
    line(g,[cx+k*16,cy-h/2-14],[cx+k*16,cy+h/2+14],STEEL,4);
    line(g,[cx-w/2-14,cy+k*12],[cx+w/2+14,cy+k*12],STEEL,4);
  }
  drawBox(g,cx-w/2,cy-h/2,w,h,12,'#19213c',col,4);
  lab(g,title,cx,cy,24,col,1);g.restore()
}
function drawSensorBeam(g,x,y0,y1,col=CYAN,pulse=1){
  g.save();const gr=g.createLinearGradient(x-24,0,x+24,0);
  gr.addColorStop(0,_c(col,0));gr.addColorStop(0.5,_c(col,0.45*pulse));gr.addColorStop(1,_c(col,0));
  g.fillStyle=gr;g.fillRect(x-24,y0,48,y1-y0);
  line(g,[x,y0],[x,y1],col,4);g.restore()
}
function drawArrow(g,x0,y0,x1,y1,col=YEL,w=6){
  line(g,[x0,y0],[x1,y1],col,w);
  const a=Math.atan2(y1-y0,x1-x0),hl=16;
  g.save();g.fillStyle=_c(col);g.beginPath();g.moveTo(x1,y1);
  g.lineTo(x1-hl*Math.cos(a-0.45),y1-hl*Math.sin(a-0.45));
  g.lineTo(x1-hl*Math.cos(a+0.45),y1-hl*Math.sin(a+0.45));
  g.closePath();g.fill();g.restore()
}
function drawGauge(g,cx,cy,r,val01,col=GRN){
  g.save();g.lineWidth=14;g.lineCap='round';
  g.strokeStyle='rgba(255,255,255,0.14)';g.beginPath();g.arc(cx,cy,r,Math.PI*0.8,Math.PI*2.2);g.stroke();
  g.strokeStyle=_c(col);g.beginPath();g.arc(cx,cy,r,Math.PI*0.8,Math.PI*(0.8+1.4*Math.min(1,Math.max(0,val01))));g.stroke();
  g.restore()
}
function drawWave(g,x0,x1,cy,amp,freq,phase,col=CYAN,w=5){
  g.save();g.beginPath();
  for(let x=x0;x<=x1;x+=5){
    const y=cy+amp*Math.sin((x-x0)*freq+phase);
    x===x0?g.moveTo(x,y):g.lineTo(x,y);
  }
  g.strokeStyle=_c(col);g.lineWidth=w;g.stroke();g.restore()
}

