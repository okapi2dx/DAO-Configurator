// Translate the SS001 experimental 8-slot snapshot ring into the original
// Beef Board view's six-slot input-report interface. Times are in 0.1 ms.
export enum ReportId { DiagnosticsStream = 5, ChatterCounts = 7 }
export type ChatterCounts = { edges: number[]; detected: number[] };
export type Diagnostics = { buttons: number; rawButtons: number; edgeSequence: number; chatterEdges: number[]; edgeEvents: number[]; edgeDetected: (boolean | undefined)[] };
export function parseChatterCounts(data: DataView): ChatterCounts {
  return { edges: Array.from({length: 7}, (_, i) => data.getUint16(i*2,true)), detected: Array.from({length: 7}, (_, i) => data.getUint16(14+i*2,true)) };
}
export function parseDiagnostics(data: DataView): Diagnostics {
  return { buttons:data.getUint16(0,true), rawButtons:data.getUint16(38,true), edgeSequence:data.getUint16(40,true), chatterEdges:Array(7).fill(0), edgeEvents:Array.from({length:18},(_,i)=>data.getUint8(42+i)), edgeDetected:Array(6).fill(undefined) };
}
export function connectSs001Chatter(emit: (e: {reportId:number;data:DataView}) => void, thresholds: (press: boolean) => number[], status: (message: string) => void): () => void {
  let previous: number | undefined, raw=0, seq=0, lastPoll=0;
  let previousClock: number | undefined, clock=0;
  const ring=Array(18).fill(0), edges=Array(7).fill(0), detected=Array(7).fill(0);
  const lastTick:(number|undefined)[]=Array(7).fill(undefined), phaseTick=Array(7).fill(0), phasePress=Array(7).fill(false);
  const sendCounts=()=>{ const b=new DataView(new ArrayBuffer(28)); for(let i=0;i<7;i++){b.setUint16(i*2,edges[i]&65535,true);b.setUint16(14+i*2,detected[i]&65535,true)} emit({reportId:ReportId.ChatterCounts,data:b}); };
  const send=()=>{const b=new DataView(new ArrayBuffer(60));b.setUint16(0,raw,true);b.setUint16(38,raw,true);b.setUint16(40,seq,true);ring.forEach((v,i)=>b.setUint8(42+i,v));emit({reportId:ReportId.DiagnosticsStream,data:b});};
  return window.daoNative?.monitorSS001Chatter?.(sample=>{
    if(!sample || sample.length!==19) { status('チャタリング監視の通信に失敗しました。接続を確認してください。'); return; }
    status('監視中');
    const now=performance.now(),current=sample[0]&127,wire=sample[2], currentClock=sample[1];
    if(previous===undefined){previous=wire;previousClock=currentClock;raw=current;lastPoll=now;sendCounts();send();return;}
    const n=(wire-previous+256)%256;
    if(n>8 || now-lastPoll>=200){
      // With no reported changes, retain the waveform but discard elapsed
      // times because the 8-bit clock may have wrapped during the pause.
      if(n!==0 || current!==raw){
        status('履歴の欠落または通信中断を検出しました。');
        seq=(seq+7)&65535;
        for(let i=0;i<6;i++)ring[i*3]=15;
      }
      lastTick.fill(undefined); previousClock=currentClock; clock=0;
      raw=current; previous=wire; lastPoll=now; send();return;
    }
    clock += (currentClock - previousClock! + 256) % 256;
    previousClock = currentClock;
    for(let j=1;j<=n;j++){
      const pos=3+(((previous+j)&255)&7)*2,state=sample[pos]&127,tick=sample[pos+1],changed=raw^state;
      const eventClock = clock - (currentClock - tick + 256) % 256;
      for(let i=0;i<7;i++) if(changed&(1<<i)){
        const pressed=!!(state&(1<<i)), old=lastTick[i];
        const interval=old===undefined ? 10001 : Math.min(10000, Math.max(0, eventClock-old)*10);
        const elapsed=old===undefined ? 160 : Math.max(0, eventClock-phaseTick[i])*10;
        const start=old===undefined||elapsed>=160;
        if(start){phaseTick[i]=eventClock;phasePress[i]=pressed;}
        const candidate=!start && pressed!==phasePress[i], threshold=thresholds(phasePress[i])[i]??0;
        seq=(seq+1)&65535;edges[i]++;
        if(candidate && threshold>0 && elapsed<threshold) detected[i]++;
        const slot=(seq%6)*3,code=(pressed?128:0)|(candidate?64:0)|(!phasePress[i]?32:0)|(start?16:0)|i;
        ring[slot]=code;ring[slot+1]=interval&255;ring[slot+2]=(interval>>8)&63;
        raw=(raw&~(1<<i))|(state&(1<<i));lastTick[i]=eventClock;sendCounts();send();
      }
      raw=state;
    }
    raw=current;previous=wire;lastPoll=now;if(!n)send();
  }) ?? (()=>{});
}
