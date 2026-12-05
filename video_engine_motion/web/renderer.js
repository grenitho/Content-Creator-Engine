// Renderer browser v4 (gaya Sinema). Satu fungsi window.frame(t) menggambar seluruh frame secara deterministik.
const W=1080,H=1920,ACC=D.accent,GOLD=[255,200,61],GOLDL=[255,226,145];
const clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x));
const smooth=x=>{x=clamp(x);return x*x*(3-2*x)};
const outCubic=q=>{q=clamp(q);return 1-Math.pow(1-q,3)};
const outBack=q=>{q=clamp(q);const c1=1.70158,c3=c1+1;return 1+c3*Math.pow(q-1,3)+c1*Math.pow(q-1,2)};
const rgba=(c,a=1)=>`rgba(${c[0]|0},${c[1]|0},${c[2]|0},${a})`;
const lerp=(a,b,u)=>a+(b-a)*u;
function rng(seed){let a=seed>>>0;return()=>{a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}}
function hash(s){let h=2166136261;for(const c of s){h^=c.charCodeAt(0);h=Math.imul(h,16777619)}return h>>>0}
const cv=document.getElementById('c'),ctx=cv.getContext('2d');
function mk(w,h){const c=document.createElement('canvas');c.width=w;c.height=h;return c}
const SA=mk(W,H),SB=mk(W,H),PC=mk(960,660),IMGS=[];
function rr(g,x,y,w,h,r){g.beginPath();g.roundRect(x,y,w,h,r)}
// ---------------- teks
function setFont(g,w,size){g.font=`${w} ${size}px Pop, sans-serif`}
function textW(g,w,size,t){setFont(g,w,size);return g.measureText(t).width}
function strokeText(g,t,x,y,w,size,fill,stroke=8,shadow=true,align='center'){
  setFont(g,w,size);g.textAlign=align;g.textBaseline='middle';g.lineJoin='round';
  if(shadow&&stroke){g.lineWidth=(stroke+1)*2;g.strokeStyle='rgba(0,0,0,.59)';g.strokeText(t,x+4,y+6)}
  if(stroke){g.lineWidth=stroke*2;g.strokeStyle='rgb(10,10,10)';g.strokeText(t,x,y)}
  g.fillStyle=rgba(fill);g.fillText(t,x,y)}
// ---------------- kamera + gradasi
function easeK(k,p){p=clamp(p);if(k==='lin')return p;if(k==='pan')return smooth((p-.68)/.30);return .3*p+.7*smooth(p)}
function hookZoom(kind,tl){
  if(kind==='dorong')return 1+.24*outCubic(tl/1.5);
  if(kind==='tarik')return 1+.45*(1-outCubic(tl/1.3));
  if(kind==='denyut'){let z=0;for(const t0 of[.12,.55])if(tl>t0)z+=.075*Math.exp(-(tl-t0)*9);return 1+z}
  if(kind==='getar')return 1+.10*Math.exp(-tl*8)*.35;
  return 1+.12*Math.exp(-tl*7)}  // kilat (default)
function drawBase(g,i,t,zmul){
  const s=D.scenes[i],p=(t-s.start)/(s.end-s.start),tl=Math.max(0,t-s.start),e=easeK(s.ez,p);
  let zx=zmul,dx=0,dy=0;
  if(i===0&&D.hook){zx*=hookZoom(D.hook_fx,tl);if(D.hook_fx==='getar'){const a=(26*Math.exp(-tl*3.2)+3.5)*.35;dx=a*Math.sin(tl*61)*.8+a*.4*Math.sin(tl*37);dy=a*Math.cos(tl*53)*.8}}
  const cx=lerp(s.c0[0],s.c1[0],e),cy=lerp(s.c0[1],s.c1[1],e),z=Math.max(1,lerp(s.c0[2],s.c1[2],e)*zx);
  const ww=W/z,hh=ww*H/W;let left=clamp(cx*W-ww/2,0,W-ww)+dx,top=clamp(cy*H-hh/2,0,H-hh)+dy;left=clamp(left,0,W-ww);top=clamp(top,0,H-hh);
  g.imageSmoothingEnabled=true;g.imageSmoothingQuality='high';g.filter='contrast(1.13) brightness(.97) saturate(1.06)';
  g.drawImage(IMGS[i],left,top,ww,hh,0,0,W,H);g.filter='none';
  // vinyet elips + gelap bawah/atas
  g.save();g.translate(W/2,H/2);g.scale(1,H/W);
  const R=W/2*1.4142,gr=g.createRadialGradient(0,0,0,0,0,R);
  for(const q of[.45,.6,.8,1,1.2,1.4142]){const v=1-.38*Math.pow(clamp(q-.45),1.4);gr.addColorStop(q/1.4142,`rgba(0,0,0,${1-v})`)}
  g.fillStyle=gr;g.fillRect(-W,-W,2*W,2*W);g.restore();
  let lg=g.createLinearGradient(0,950,0,1470);lg.addColorStop(0,'rgba(0,0,0,0)');lg.addColorStop(1,'rgba(0,0,0,.62)');g.fillStyle=lg;g.fillRect(0,950,W,H-950);
  lg=g.createLinearGradient(0,0,0,260);lg.addColorStop(0,'rgba(0,0,0,.35)');lg.addColorStop(1,'rgba(0,0,0,0)');g.fillStyle=lg;g.fillRect(0,0,W,260);
  g.fillStyle='rgba(255,190,130,.035)';g.fillRect(0,0,W,H)}  // tint hangat sinematik
// ---------------- efek bersyarat
const FXC={api:[255,150,50],merah:[255,70,60],cyan:[70,220,240],biru:[90,160,255],hijau:[90,230,160],kuning:[255,215,90],putih:[255,255,255],magenta:[235,125,250]};
const fxcol=n=>(n==null||n==='aksen')?ACC:(FXC[n]||FXC.putih);
function blob(g,cx,cy,rx,ry,c,a){g.save();g.translate(cx,cy);g.scale(1,ry/rx);const gr=g.createRadialGradient(0,0,0,0,0,rx);gr.addColorStop(0,rgba(c,clamp(a)));gr.addColorStop(.5,rgba(c,clamp(a)*.25));gr.addColorStop(1,rgba(c,0));g.fillStyle=gr;g.fillRect(-rx,-rx,2*rx,2*rx);g.restore()}
function drawFx(g,i,t){
  const s=D.scenes[i];if(!s.fx||!s.fx.length)return;const tl=Math.max(0,t-s.start),dur=s.end-s.start;
  const k=smooth(tl/.5)*smooth((dur-tl)/.5);g.save();g.globalCompositeOperation='lighter';
  s.fx.forEach(sp=>{const kk=k*(sp.kuat==null?1:sp.kuat),r=rng(1000+i*17+hash(sp.jenis)%1000);
   if(sp.jenis==='debu'){for(let n=0;n<48;n++){const x0=r()*W,y0=r()*H,vy=12+r()*30,ph=r()*6.28,rad=3+r()*5;
     const x=((x0+28*Math.sin(t*.45+ph))%W+W)%W,y=(((y0-vy*t)%H)+H)%H,al=clamp((.30+.25*Math.sin(t+ph))*kk);blob(g,x,y,rad*1.6,rad*1.6,[215,232,255],al*.9)}}
   else if(sp.jenis==='percikan'){const ox=(sp.x==null?.5:sp.x)*W,oy=(sp.y==null?.8:sp.y)*H,lum=sp.warna==='lumpur',col=lum?[196,152,100]:[255,175,70];g.lineCap='round';
     for(let n=0;n<(lum?44:64);n++){const life=1+r(),off=r()*3,u1=r(),u2=r(),vx=150*Math.sqrt(-2*Math.log(u1+1e-9))*Math.cos(6.283*u2),vy=300+r()*500,th=3+Math.floor(r()*3);
      const ph=((t+off)/life)%1,s_=ph*life,p1=[ox+vx*s_,oy-vy*s_+420*s_*s_],s0=Math.max(0,s_-.10),p0=[ox+vx*s0,oy-vy*s0+420*s0*s0],a=clamp((1-ph)*1.5*kk);
      if(lum){g.fillStyle=rgba(col,a*.9);g.beginPath();g.arc(p1[0],p1[1],th*.9,0,6.283);g.fill()}else{g.strokeStyle=rgba(col,a);g.lineWidth=th;g.beginPath();g.moveTo(p0[0],p0[1]);g.lineTo(p1[0],p1[1]);g.stroke()}}}
   else if(sp.jenis==='sweep'){const q=(tl-(sp.mulai==null?.45:sp.mulai))/1.1;if(q>=0&&q<=1){const span=W+H*.35,pos=-.15+1.30*smooth(q),amp=.8*kk*Math.pow(Math.sin(Math.PI*q),.8);
     const c=fxcol(sp.warna||'putih'),gr=g.createLinearGradient(0,0,W,H*.35);const a=pos,wd=.085*1.0;
     gr.addColorStop(clamp(a-wd*2),rgba(c,0));gr.addColorStop(clamp(a-wd),rgba(c,amp*.35));gr.addColorStop(clamp(a),rgba(c,amp));gr.addColorStop(clamp(a+wd),rgba(c,amp*.35));gr.addColorStop(clamp(a+wd*2),rgba(c,0));
     g.fillStyle=gr;g.fillRect(0,0,W,H)}}
   else if(sp.jenis==='glow'){const c=fxcol(sp.warna||'api'),amp=kk*(.86+.14*Math.sin(t*5.3)),mode=sp.mode||(sp.x!=null?'titik':'bawah');
     if(mode==='titik'){const cx=(sp.x==null?.5:sp.x)*W,cy=(sp.y==null?.8:sp.y)*H,rad=(sp.r==null?.34:sp.r)*W,lj=sp.lonjong||1;blob(g,cx,cy,rad,rad*lj,c,.9*amp);blob(g,cx,cy,rad*.42,rad*.42*lj,c.map(v=>Math.min(255,v+70)),.55*amp)}
     else if(mode==='bawah')blob(g,W/2,H*.88,W,H*.30,c,.85*amp);else if(mode==='atas')blob(g,W/2,H*.10,W,H*.24,c,.65*amp);
     else{const pulse=.5+.5*Math.sin(t*4.2),a=amp*(.30+.50*pulse);const e1=g.createLinearGradient(0,0,0,300);e1.addColorStop(0,rgba(c,a));e1.addColorStop(1,rgba(c,0));g.fillStyle=e1;g.fillRect(0,0,W,300);const e2=g.createLinearGradient(0,H,0,H-300);e2.addColorStop(0,rgba(c,a));e2.addColorStop(1,rgba(c,0));g.fillStyle=e2;g.fillRect(0,H-300,W,300)}}
   else if(sp.jenis==='flare'){const c=fxcol(sp.warna||'biru'),cx=(sp.x==null?.8:sp.x)*W,cy=(sp.y==null?.14:sp.y)*H;blob(g,cx,cy,170,170,[255,245,225],.85*kk);blob(g,cx,cy,W*.8,14,c,.8*kk);blob(g,cx,cy,380,380,c,.3*kk)}
   else if(sp.jenis==='bintang'){for(let n=0;n<70;n++){const x=r()*W,y=r()*H*.72,rad=1.2+r()*2.2,f=.8+r()*1.8,ph=r()*6.28;g.fillStyle=rgba([255,238,220],clamp((.35+.65*(.5+.5*Math.sin(t*f+ph)))*kk));g.beginPath();g.arc(x,y,rad,0,6.283);g.fill()}}
  });g.restore()}
// ---------------- grain + letterbox
const GR=mk(512,512);(()=>{const g=GR.getContext('2d'),im=g.createImageData(512,512),r=rng(7);for(let k=0;k<im.data.length;k+=4){const v=r()*255;im.data[k]=im.data[k+1]=im.data[k+2]=v;im.data[k+3]=255}g.putImageData(im,0,0)})();
function post(g,t){const f=Math.floor(t*30),r=rng(f*977+13),ox=Math.floor(r()*512),oy=Math.floor(r()*512);
  g.save();g.globalCompositeOperation='overlay';g.globalAlpha=.10;for(let x=-ox;x<W;x+=512)for(let y=-oy;y<H;y+=512)g.drawImage(GR,x,y);g.restore();
  g.fillStyle='#000';g.fillRect(0,0,W,140);g.fillRect(0,H-200,W,200)}
// ---------------- panel animasi penjelas
function drawPanel(g,i,t){
  const s=D.scenes[i];
  if(s.tpl && typeof window.renderFullCanvasTemplate==='function'){
    window.renderFullCanvasTemplate(g,i,t,D);
    return;
  }
  if(!s.anim)return;const tl=t-s.start-s.anim_at,dur=s.end-s.start-s.anim_at;if(tl<0)return;
  const k=smooth(tl/.35)*smooth((dur-tl)/.3);if(k<=.01)return;
  const p=PC.getContext('2d');p.save();p.clearRect(0,0,960,660);p.filter='none';
  const bg=p.createLinearGradient(0,0,0,660);bg.addColorStop(0,'rgb(14,20,40)');bg.addColorStop(1,'rgb(26,34,64)');p.fillStyle=bg;p.fillRect(0,0,960,660);
  ANIMS[s.anim](p,Math.max(0,tl),dur);p.restore();
  const py=(i===0&&D.hook)?435:385;g.save();g.translate(60,py);g.globalAlpha=.97*k;g.save();rr(g,0,0,960,660,70);g.clip();g.drawImage(PC,0,0);g.restore();
  g.globalAlpha=k;rr(g,4,4,952,652,66);g.strokeStyle=rgba(ACC);g.lineWidth=8;g.stroke();g.restore()}
// ---------------- komposisi scene
function renderScene(g,i,t,zmul){
  g.save();g.clearRect(0,0,W,H);drawBase(g,i,t,zmul);drawFx(g,i,t);
  if(i===0&&D.hook&&D.hook_fx==='kilat'){const tl=t-D.scenes[0].start,w=.92*Math.exp(-tl*9);if(tl<1.6&&w>.02){g.fillStyle=`rgba(255,255,255,${w})`;g.fillRect(0,0,W,H)}}
  if(i===0&&D.hook&&D.hook_fx==='tenang'){const tl=t-D.scenes[0].start;if(tl<.45){g.fillStyle=`rgba(0,0,0,${1-smooth(tl/.45)})`;g.fillRect(0,0,W,H)}}
  post(g,t);drawPanel(g,i,t);g.restore()}
function sceneAt(t){for(let i=D.scenes.length-1;i>=0;i--)if(t>=D.scenes[i].start)return i;return 0}
// ---------------- overlay: hook, chip, pil, subtitle, tag
function hookText(g,t){
  const s=D.scenes[0],tl=t-s.start,u=outCubic(tl/.5),al=Math.min(1,tl/.18)*clamp((s.end-t)/.3),oy=(1-u)*150;let ox=0,sc=1;
  if(D.hook_text==='kiri'){ox=-(1-u)*W*.95}else if(D.hook_text==='zoomin'){sc=.55+.45*outBack(tl/.45)}else if(D.hook_text==='slam'){const q=Math.min(1,tl/.22);sc=q<1?1.6-.6*outBack(q):1}
  const dy=D.hook_text==='naik'?oy:0;const lines=[[D.hook.line1,124,[255,255,255]],[D.hook.line2,86,ACC]];
  const fit=lines.map(([tx,sz,c])=>{let k=sz;while(textW(g,700,k,tx)>1040-40&&k>30)k-=3;return[tx,k,c]});
  const hs=fit.map(f=>Math.floor(f[1]*1.2)),tot=hs.reduce((a,b)=>a+b,0)+30;
  g.save();g.globalAlpha=al;g.translate(W/2+ox,298+dy);g.scale(sc,sc);let y=-tot/2+14;
  fit.forEach(([tx,k,c],n)=>{const cy=y+hs[n]/2;setFont(g,700,k);g.textAlign='center';g.textBaseline='middle';g.lineJoin='round';
    g.lineWidth=20;g.strokeStyle='rgba(0,0,0,.63)';g.strokeText(tx,5,cy+6);g.lineWidth=18;g.strokeStyle='rgb(8,8,8)';g.strokeText(tx,0,cy);g.fillStyle=rgba(c);g.fillText(tx,0,cy);y+=hs[n]});g.restore()}
function drawChip(g,c,t){
  if(!(t>=c.t_in-.02&&t<c.t_out))return;const age=t-c.t_in,sc=Math.max(.05,outBack(age/.34)),al=clamp(age/.1)*clamp((c.t_out-t)/.22);
  if(c.cta){g.save();g.globalAlpha=al;g.translate(W/2,1360-470);g.scale(sc,sc);let ct=130;while(textW(g,700,ct,c.title)>860&&ct>50)ct-=4;let cs=76;while(c.sub&&textW(g,700,cs,c.sub)>860&&cs>34)cs-=3;strokeText(g,c.title,0,-40,700,ct,[255,255,255],9);strokeText(g,c.sub,0,60,700,cs,ACC,9);g.restore();return}
  let ft=72;while(textW(g,700,ft,c.title)>980-120&&ft>36)ft-=4;let fs=40;if(c.sub)while(textW(g,500,fs,c.sub)>980-120&&fs>24)fs-=2;
  const tw=Math.max(textW(g,700,ft,c.title),c.sub?textW(g,500,fs,c.sub):0),w=tw+120,h=ft*1.3+(c.sub?fs*1.55:0)+38;
  g.save();g.globalAlpha=al;g.translate(W/2,1130);g.scale(sc,sc);g.translate(-w/2,-h/2);
  g.shadowColor='rgba(0,0,0,.5)';g.shadowBlur=24;g.shadowOffsetY=8;rr(g,0,0,w,h,34);g.fillStyle='rgba(8,12,24,.84)';g.fill();g.shadowColor='transparent';
  g.lineWidth=5;g.strokeStyle=rgba(ACC);g.stroke();rr(g,24,28,8,h-56,4);g.fillStyle=rgba(ACC);g.fill();
  const ty=20+ft*.62;setFont(g,700,ft);g.textAlign='center';g.textBaseline='middle';g.fillStyle='#fff';g.fillText(c.title,w/2+14,ty);
  if(c.sub){setFont(g,500,fs);g.fillStyle='rgb(255,235,170)';g.fillText(c.sub,w/2+14,ty+ft*.62+fs*.78)}g.restore()}
function drawPill(g,p,t){
  if(!(t>=p.t_in-.02&&t<p.t_out))return;const age=t-p.t_in,sc=Math.max(.05,outBack(age/.30)),al=clamp(age/.1)*clamp((p.t_out-t)/.2);
  const lines=String(p.text).split('\n'),size=32,tw=Math.max(...lines.map(l=>textW(g,700,size,l))),lh=Math.floor(size*1.22),w=tw+58,h=lh*lines.length+26;
  g.save();g.globalAlpha=al;g.translate(p.x*W,p.y*H+5*Math.sin(t*2.2));g.scale(sc,sc);g.translate(-w/2,-h/2);
  g.shadowColor='rgba(0,0,0,.45)';g.shadowBlur=18;g.shadowOffsetY=6;rr(g,0,0,w,h,Math.min(h/2,40));g.fillStyle='rgba(8,12,24,.89)';g.fill();g.shadowColor='transparent';
  g.lineWidth=3;g.strokeStyle=rgba(GOLD);g.stroke();setFont(g,700,size);g.textAlign='center';g.textBaseline='middle';g.fillStyle='#fff';
  lines.forEach((l,k)=>g.fillText(l,w/2,13+lh*(k+.5)));g.restore()}
function drawSubs(g,i,t){
  const s=D.scenes[i],tl=t-s.start;
  for(const ch of s.chunks){const c0=ch[0][1]-.03,c1=ch[ch.length-1][2]+.12;if(!(c0<=tl&&tl<c1))continue;
    let act=0;ch.forEach((w,k)=>{if(tl>=w[1]-.02)act=k});const words=ch.map(w=>w[0]);
    let size=80;for(;;){setFont(g,700,size);const sp=g.measureText(' ').width,tw=words.reduce((a,w)=>a+g.measureText(w).width,0)+sp*(words.length-1);if(tw<=W-110||size<=44)break;size-=4}
    setFont(g,700,size);const sp=g.measureText(' ').width,tw=words.reduce((a,w)=>a+g.measureText(w).width,0)+sp*(words.length-1);let x=(W-tw)/2;
    g.save();g.globalAlpha=Math.min(1,(tl-c0)/.35);words.forEach((w,k)=>{strokeText(g,w,x,1360,700,size,k===act?ACC:[255,255,255],8,true,'left');x+=g.measureText(w).width+sp});g.restore();return}}
function drawTag(g,t){
  g.save();g.globalAlpha=.9;g.font='700 34px Pop, sans-serif';g.letterSpacing='6px';g.textAlign='center';g.textBaseline='middle';
  g.fillStyle='rgba(0,0,0,.63)';g.fillText(D.brand.tag,W/2+3,170);g.fillStyle=rgba(GOLD);g.fillText(D.brand.tag,W/2+3,168);g.restore();
  g.fillStyle=rgba(ACC);g.fillRect(0,0,W*Math.min(1,t/D.E0),9)}
// ---------------- end card
function endcard(g,tl){
  g.fillStyle='#000';g.fillRect(0,0,W,H);const r=rng(11);
  for(let n=0;n<34;n++){const x=r()*W,y0=r()*H,sp=14+r()*26,rad=4+r()*6,ph=r()*6.28;const y=(((y0-sp*tl)%H)+H)%H,a=(.10+.10*Math.sin(tl*1.6+ph))*Math.min(1,tl/.6);
    if(a>.02){g.fillStyle=rgba(GOLD,a*4*.5);g.beginPath();g.arc(x+8*Math.sin(tl*.7+ph),y,rad,0,6.283);g.fill()}}
  const CY=905,B=D.brand;g.textAlign='center';g.textBaseline='middle';
  const line=(w,y,h,a)=>{g.globalAlpha=a;g.fillStyle=rgba(GOLD);g.fillRect(W/2-w/2,y-h/2,w,h);g.globalAlpha=1};
  let u=outCubic(tl/.8);if(u*560>4)line(560*u,CY-150,4,Math.min(1,tl/.3));
  const tx=(txt,size,wt,col,sp,y,a)=>{g.globalAlpha=a;g.font=`${wt} ${size}px Pop, sans-serif`;g.letterSpacing=sp+'px';g.fillStyle=rgba(col);g.fillText(txt,W/2+sp/2,y);g.globalAlpha=1};
  u=(tl-.2)/1.0;if(u>0)tx(B.title,96,500,[255,255,255],lerp(46,22,outCubic(u)),CY-30+22*(1-outCubic(u)),outCubic(u*1.5));
  u=(tl-.7)/.6;if(u>0)tx(B.tagline,34,300,GOLDL,9,CY+52+12*(1-outCubic(u)),outCubic(u)*.95);
  u=(tl-.95)/.6;if(u>0)tx(B.handle,46,500,GOLD,8,CY+128+14*(1-outCubic(u)),outCubic(u));
  u=(tl-1.2)/.5;if(u>0)line(120*outCubic(u),CY+192,3,1);
  u=(tl-1.4)/.6;if(u>0)tx(B.follow,28,500,[150,150,150],5,CY+245,outCubic(u)*.95);
  if(tl>1.7){const p=outBack(Math.min(1,(tl-1.7)/.5)),pulse=1+.025*Math.sin(tl*4.2),ga=.6+.4*Math.sin(tl*4.2);
    g.save();g.globalAlpha=Math.min(1,(tl-1.7)/.2);g.translate(W/2,CY+365);g.scale(Math.min(p,1.04)*pulse,Math.min(p,1.04)*pulse);
    for(let k=0;k<3;k++){const rd=10+k*8;rr(g,-190-rd/2,-48-rd/2,380+rd,96+rd,(48+rd/2));g.lineWidth=4;g.strokeStyle=rgba(GOLD,[.10,.06,.03][k]*ga*1.6);g.stroke()}
    rr(g,-190,-48,380,96,48);g.fillStyle='rgb(10,10,12)';g.fill();g.lineWidth=4;g.strokeStyle=rgba(GOLD);g.stroke();
    g.font='500 36px Pop, sans-serif';g.letterSpacing='7px';g.fillStyle=rgba(GOLDL);g.fillText('FOLLOW',3.5,2);g.restore()}
  const oa=1-smooth((tl-(4-.4))/.4);if(oa<.999){g.fillStyle=`rgba(0,0,0,${1-oa})`;g.fillRect(0,0,W,H)}g.letterSpacing='0px'}
// ---------------- frame utama
window.frame=function(t){
  if(t>=D.E0){ctx.globalAlpha=1;endcard(ctx,t-D.E0);return}
  const i=sceneAt(t),s=D.scenes[i],B=s.end,last=i===D.scenes.length-1,TR=D.tr;ctx.globalAlpha=1;ctx.letterSpacing='0px';
  if(!last&&t>B-TR){const q=(t-(B-TR))/TR;renderScene(SA.getContext('2d'),i,t,1+.04*q);renderScene(SB.getContext('2d'),i+1,t,1.04-.04*q);
    ctx.drawImage(SA,0,0);ctx.globalAlpha=smooth(q);ctx.drawImage(SB,0,0);ctx.globalAlpha=1}
  else{renderScene(ctx,i,t,1);if(last&&t>B-.4){ctx.fillStyle=`rgba(0,0,0,${smooth((t-(B-.4))/.4)})`;ctx.fillRect(0,0,W,H)}}
  if(i===0&&D.hook)hookText(ctx,t);
  s.chips.forEach(c=>drawChip(ctx,c,t));s.pills.forEach(p=>drawPill(ctx,p,t));drawSubs(ctx,i,t);drawTag(ctx,t)};
window.ready=async function(){
  await Promise.all([document.fonts.load('700 40px Pop'),document.fonts.load('500 40px Pop'),document.fonts.load('300 40px Pop')]);
  await Promise.all(D.scenes.map((s,i)=>new Promise((res,rej)=>{const im=new Image();im.onload=()=>{IMGS[i]=im;res()};im.onerror=()=>rej('gagal memuat '+s.img);im.src=s.img})));
  window.frame(0);return true};
