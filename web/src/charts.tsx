import {useState} from 'react'

export const fmt=(n:number,d=2)=>n.toLocaleString('ru-RU',{minimumFractionDigits:d,maximumFractionDigits:d})
export const stamp=(at:string)=>at.slice(8,10)+'.'+at.slice(5,7)+' · '+at.slice(11,16)

export function Line({points}:{points:{at:string,equity:number,benchmark:number}[]}) {
  const [hover,set]=useState<number>()
  const values=points.flatMap(p=>[p.equity,p.benchmark])
  const low=Math.floor(Math.min(...values)/10)*10-10
  const high=Math.ceil(Math.max(...values)/10)*10+10
  const last=points.length-1
  const x=(i:number)=>i/Math.max(1,last)*690
  const y=(n:number)=>200-(n-low)/(high-low)*190
  const line=(key:'equity'|'benchmark')=>points.map((p,i)=>(i?'L':'M')+x(i)+' '+y(p[key])).join(' ')
  const i=Math.min(hover??last,last)
  const p=points[i]
  return <div className="plot" onPointerLeave={()=>set(undefined)}>
    <div className="ticks">{[0,1,2,3,4].map(t=><span key={t}>{fmt(high-t*(high-low)/4,0)}</span>)}</div>
    <svg viewBox="0 0 700 210" preserveAspectRatio="none" role="img" aria-label="Капитал стратегии и пассивной корзины" onPointerMove={e=>{
      const r=e.currentTarget.getBoundingClientRect();set(Math.max(0,Math.round((e.clientX-r.left)/r.width*last)))
    }}>
      <defs><linearGradient id="wash" x1="0" x2="0" y1="0" y2="1"><stop stopColor="#7957f9" stopOpacity=".25"/><stop offset="1" stopColor="#7957f9" stopOpacity=".01"/></linearGradient></defs>
      {[0,1,2,3,4].map(t=><path key={t} d={'M0 '+(10+t*47.5)+'H700'} stroke="#e9e9ef" strokeDasharray="4 4"/>)}
      <path d={line('equity')+'L'+x(last)+' 202 L0 202Z'} fill="url(#wash)"/>
      <path d={line('benchmark')} stroke="#8794aa" strokeWidth="2" fill="none" strokeDasharray="6 5"/>
      <path d={line('equity')} stroke="#6844ee" strokeWidth="3" fill="none" strokeLinejoin="round"/>
      <path d={'M'+x(i)+' 8V202'} stroke="#b09af8" strokeDasharray="4 4"/>
      <circle cx={x(i)} cy={y(p.equity)} r="6" fill="#6844ee" stroke="white" strokeWidth="2"/>
    </svg>
    {hover!==undefined&&<output style={{left:Math.min(66,Math.max(0,x(i)/7-10))+'%'}}>{stamp(p.at)} UTC<br/>{fmt(p.equity)} · {fmt(p.benchmark)}</output>}
    <div className="axis">{[0,.25,.5,.75,1].map(t=><span key={t}>{points[Math.round(t*last)].at.slice(11,16)}</span>)}</div>
  </div>
}

export function Bars({prices}:{prices:number[]}) {
  const candles=[]
  for(let i=0;i<prices.length-1;i+=3){
    const part=prices.slice(i,i+4)
    candles.push([part[0],Math.max(...part),Math.min(...part),part[part.length-1]])
  }
  const lo=Math.min(...prices)-2, hi=Math.max(...prices)+2
  const y=(v:number)=>136-(v-lo)/(hi-lo)*128
  return <div className="bars">
    <svg viewBox="0 0 320 144" preserveAspectRatio="none" role="img" aria-label="Трёхчасовые свечи из часовых закрытий">
    {[10,72,134].map(t=><path key={t} d={'M0 '+t+'H320'} stroke="#eaeaf0" strokeDasharray="3 4"/>)}
    {candles.map(([o,h,l,c],i)=>{
      const x=10+i*20, color=c>=o?'#12aa83':'#ef6978'
      return <g key={i} stroke={color} fill={color}><path d={'M'+x+' '+y(l)+'V'+y(h)} strokeWidth="1.5"/><rect x={x-5} y={Math.min(y(o),y(c))} rx="1.5" width="10" height={Math.max(1,Math.abs(y(c)-y(o)))}/></g>
    })}</svg>
    <div className="ticks">{[hi,(hi+lo)/2,lo].map(n=><span key={n}>{fmt(n,0)}</span>)}</div>
  </div>
}

export function Buddy({index,active}:{index:number,active:boolean}) {
  const color=['#a792ff','#52d8b7','#ffb76a'][index]
  return <svg viewBox="0 0 74 64" className={'buddy '+(active?'active':'')} aria-hidden="true">
    <ellipse cx="37" cy="58" rx="24" ry="3" fill="#222137" opacity=".09"/>
    <g stroke="#29253c" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
      <path d="M29 46l-3 10h-6m25-10 3 10h6M16 33Q8 31 7 24m50 10q8 4 10-6" fill="none"/>
      {index===0?<><path d="M37 18V8"/><circle cx="37" cy="7" r="3" fill={color}/><rect x="14" y="15" rx="12" width="46" height="34" fill={color}/></>:
       index===1?<path d="M11 35 6 24l12-1-2-12 12 6 7-13 6 12 14-7-2 14 13 1-7 12q-3 16-23 16T11 35Z" fill={color}/>:
       <path d="M13 39Q8 25 21 22Q22 6 36 8Q51 2 54 19Q67 27 58 42Q48 53 24 49Q16 47 13 39Z" fill={color}/>}
      <g fill="#fff"><ellipse cx="30" cy="30" rx="7" ry="9"/><ellipse cx="44" cy="30" rx="7" ry="9"/></g>
      <path d="M32 29v4m14-4v4M33 42q4 4 8 0" fill="none" strokeWidth="3"/>
    </g></svg>
}
