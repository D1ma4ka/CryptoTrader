import {useEffect,useState} from 'react'
import {fmt,stamp} from './charts'

type Data={dataset:string,message:string,report?:{start:string,end:string,pairs:Record<string,{rows:number,coverage:number}>},rows?:{at:string,position:string,cash:string,equity:string,bid:string,reason:string,fees:string,ask:string,fill:null|{side:string,quantity:string,price:string,fee:string}}[]}
export function Sources({source}:{source:string}){
 const [report,set]=useState<Data>(),[failed,fail]=useState(false),[version,refresh]=useState(0)
 useEffect(()=>{
   let active=true, busy=false
   async function load(){
     if(busy)return
     busy=true
     try{
       const r=await fetch('/api/'+source)
       if(!r.ok)throw Error()
       const data=await r.json()
       if(data.dataset!==source)throw Error()
       if(active){set(data);fail(false)}
     }catch{if(active)fail(true)}finally{busy=false}
   }
   load()
   const timer=source==='paper'?setInterval(load,5000):undefined
   return ()=>{active=false;clearInterval(timer)}
 },[source,version])
 return <section className="source">
 <div className="between"><h2>{source==='history'?'Архив рынка':'Виртуальный BTCUSDT'}</h2><button onClick={()=>refresh(version+1)}>Обновить</button></div>
 <p role="status">{failed?'Источник недоступен. Проверьте локальный журнал.':report?.message??'Загрузка…'}</p>
 {!failed&&report?.report&&<><p>{report.report.start.slice(0,10)} — {report.report.end.slice(0,10)} · UTC</p>
 {Object.entries(report.report.pairs).map(([pair,v])=><p key={pair}>{pair} · {v.rows} ч · покрытие {fmt(v.coverage*100)}%</p>)}</>}
 {!failed&&report?.rows?.map(r=><article key={r.at}><b>{stamp(r.at)} UTC · {r.reason}</b><p>Спрос {r.bid} · Предложение {r.ask} · BTC {r.position} · Деньги {fmt(+r.cash)} · Капитал {fmt(+r.equity)} USDT · Комиссии {r.fees} USDT</p>
 {r.fill&&<p>{r.fill.side==='buy'?'Покупка':'Продажа'} · {r.fill.quantity} BTC × {r.fill.price} USDT · Комиссия {r.fill.fee} USDT</p>}</article>)}
 {source==='paper'&&<p>Только чтение · Обновление каждые 5 с · Запуск через python -m signallab.paper live</p>}
 </section>
}
