import {useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Activity,CalendarDays,ChevronDown,ChevronRight,Download,FlaskConical,Pause,Play,RotateCcw,Settings2,X} from 'lucide-react'
import '@fontsource-variable/manrope'
import './style.css'
import {Sources} from './Sources'
import {Bars,Buddy,Line,fmt,stamp} from './charts'

type Trade={forecast?:{fit_at:string,snapshot:string},at:string,pair:string,side:'buy'|'sell'|'wait',price:number,previous:number,status:string,reason:string,ready_at:string,fill:null|{quantity:string,price:string,fee:string,order_at:string,fill_at:string},sources:{event_id:string,version:number,available_at:string}[]}
type Row={positions:Record<string,string>,at:string,equity:string,cash:string,fees:string,benchmark:string,decisions:Trade[]}
type Section={dataset:string,start:string,benchmark_start:string,rows:Row[],month:string,name:string}
const strategies:Record<string,string>={trend:'Часовой тренд',ridge:'Регрессия',cash:'Кэш',hold:'Удержание',passive:'Корзина'}
const months=['Январь','Февраль','Март','Апрель','Май','Июнь']
const actions={buy:'Покупка',sell:'Продажа',wait:'Ожидание'}
const states={normal:'Расчёт',loss:'Убыток',empty:'Нет данных',delay:'Задержка',error:'Ошибка'}
const money=(value:number)=>fmt(value)+' USDT'
const pct=(value:number)=>(value>=0?'+':'−')+fmt(Math.abs(value)*100)+'%'
function App(){
 const [source,view]=useState("demo"), [strategy,pick]=useState('trend')
 const [month,choose]=useState(6), [data,set]=useState<Section>(), [pair,change]=useState(0)
 const [state,mode]=useState(new URLSearchParams(location.search).get('state')||'normal')
 const [playing,play]=useState(false), [pos,go]=useState(48), [trade,inspect]=useState<Trade>()
 const [filter,select]=useState('all'), [motion,animate]=useState(!matchMedia('(prefers-reduced-motion: reduce)').matches)
 const [failure,fail]=useState(false)
 const prefs=useRef<HTMLDialogElement>(null), detail=useRef<HTMLDialogElement>(null)
 useEffect(()=>{
   let open=true
   set(undefined);fail(false);go(48);play(false)
   if(source!=='demo')return
   const target=state==='loss'?1:month
   fetch('/api/demo/'+strategy+'/2026-0'+target).then(r=>{
     if(!r.ok)throw Error()
     return r.json()
   }).then(d=>{if(open)set(d)}).catch(()=>{if(open)fail(true)})
   return ()=>{open=false}
 },[month,state,source,strategy])
 useEffect(()=>{
   if(!playing)return
   if(pos>=48){play(false);return}
   const timer=setTimeout(()=>go(pos+1),650)
   return ()=>clearTimeout(timer)
 },[pos,playing])
 const rows=data?.rows.slice(0,pos)??[], last=rows.at(-1)
 const journal=rows.flatMap(r=>r.decisions.map(t=>({...t,at:r.at}))).reverse().filter(t=>filter==='all'||filter===t.side)
 const prices=last?[rows[0].decisions[pair].previous,...rows.map(r=>r.decisions[pair].price)]:[]
 const equity=Number(last?.equity), net=equity/Number(data?.start)-1
 const current=prices.at(-1)??0, diff=current/prices[0]-1
 const blocked=source!=="demo"||state==='error'||failure||state==='empty'
 function download(){
   const a=document.createElement('a')
   a.href=URL.createObjectURL(new Blob([JSON.stringify({...data,rows},null,2)],{type:'application/json'}))
   a.download='signallab-'+data?.month+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 }
 return <div className={motion?'':'still'}>
 <header><nav><a className="brand" href="#overview"><b><Activity size={24}/></b>SignalLab</a>
 <div className="links"><a href="#overview">Обзор</a>{source==='demo'&&<a href="#log">Журнал</a>}</div>
 <label className="tag"><FlaskConical size={15}/><select aria-label="Источник" value={source} onChange={e=>{view(e.target.value);mode('normal')}}><option value="demo">Синтетика</option><option value="history">История</option><option value="paper">Поток</option></select></label>
 <button aria-label="Настройки" onClick={()=>prefs.current?.showModal()}><Settings2 size={19}/></button>
 <button className="export" disabled={!last||blocked||state==='delay'} onClick={download} aria-label="Скачать отчёт"><Download size={17}/><span>Отчёт</span></button></nav></header>
 <main id="overview">
 {source!=='demo'?<Sources key={source} source={source}/>:<>
 <div className="heading"><div><h1>Обзор портфеля</h1><p><select aria-label="Стратегия" value={strategy} onChange={e=>{pick(e.target.value);mode('normal')}}>{Object.entries(strategies).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select> · 2 актива · Виртуальный спот</p></div>
 <div className="controls"><label className="pick"><CalendarDays size={17}/><select aria-label="Месяц" value={state==='loss'?1:month} onChange={e=>{mode('normal');choose(+e.target.value)}}>{months.map((m,i)=><option value={i+1} key={m}>{m} 2026</option>)}</select><ChevronDown size={15}/></label>
 <button className="primary" disabled={!last||blocked||state==='delay'} onClick={()=>{if(pos===48)go(1);play(!playing)}}>{playing?<Pause size={15}/>:<Play size={15} fill="currentColor"/>}{playing?'Пауза':'Повтор'}</button></div></div>
 {state==='delay'&&<div className="warn">Сценарий задержки · Новые входы приостановлены. Показан последний снимок.</div>}
 {blocked||!last||!data?<section className="notice"><Activity/><h2>{failure||state==='error'?'Не удалось получить расчёт':state==='empty'?'Нет событий за период':'Загрузка…'}</h2>
 {blocked&&<button onClick={()=>{if(failure)location.reload();else mode('normal')}}>Вернуться к расчёту</button>}</section>:<>
 <div className="grid">
 <section className="capital"><div className="between"><h2>Капитал</h2><span className="muted">48 часов · UTC</span></div>
 <div className="total"><strong data-testid="equity">{fmt(equity)}</strong><span>USDT</span><em className={net<0?'negative':'positive'}>{pct(net)}</em></div>
 <div className="legend"><span>Стратегия</span><span>Пассивная корзина</span></div>
 <Line points={rows.map(r=>({at:r.at,equity:+r.equity,benchmark:+r.benchmark}))}/>
 <div className="timeline"><button aria-label="В начало" onClick={()=>{play(false);go(1)}}><RotateCcw size={16}/></button><input aria-label="Такт" type="range" min="1" max="48" value={pos} onChange={e=>{play(false);go(+e.target.value)}}/><span>{pos} / 48</span></div>
 </section>
 <div className="right"><section className="market"><div className="between"><h2>Котировки</h2>
 <label className="pick mini"><select aria-label="Актив" value={pair} onChange={e=>change(+e.target.value)}>{last.decisions.map((d,i)=><option key={i} value={i}>{d.pair}</option>)}</select><ChevronDown size={14}/></label></div>
 <div className="total"><strong>{fmt(current)}</strong><em className={diff<0?'negative':'positive'}>{pct(diff)}</em></div>
 <Bars prices={prices}/><small>Свечи 3 ч по часовым закрытиям · USDT</small></section>
 <section className="team"><div className="between"><h2>Модули</h2><span className="muted">{stamp(last.at)} UTC</span></div>
 <div className="assistants">{['Данные','Сигнал','Брокер'].map((name,i)=>{
 const active=[true,last.decisions.some(d=>d.side!=='wait'),last.decisions.some(d=>d.fill)][i]
 return <div key={name}><Buddy key={pos} index={i} active={active&&motion&&state!=='delay'}/><b>{name}</b><small>{state==='delay'?'Пауза':!active?'Ожидание':['Получены','Решение','Исполнено'][i]}</small></div>
 })}</div></section></div></div>
 <section className="source"><h2>Позиции и расходы</h2>
 <p>{Object.entries(last.positions).map(([asset,q])=>asset+' · '+q).join(' / ')}</p>
 <p>Деньги · {money(+last.cash)} · Комиссии с начала эксперимента · {money(+last.fees)}</p></section>
 <section id="log"><div className="between"><h2>Журнал решений <span>{journal.length}</span></h2>
 <label className="pick mini"><select aria-label="Фильтр" value={filter} onChange={e=>select(e.target.value)}><option value="all">Все решения</option>{Object.entries(actions).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select><ChevronDown size={14}/></label></div>
 <div className="row labels"><span>Время UTC</span><span>Пара</span><span>Решение</span><span>Цена, USDT</span><span>Обоснование</span></div>
 {journal.map(t=><button key={t.at+t.pair} className="row" onClick={()=>{inspect(t);play(false);detail.current?.showModal()}}>
 <span>{stamp(t.at)}</span><b>{t.pair}</b><span><em className={t.side}>{actions[t.side]}</em></span><span>{fmt(t.price)}</span><span>{t.reason}</span><ChevronRight size={16}/></button>)}
 {!journal.length&&<p>Нет решений по этому фильтру</p>}
 </section></>}
 </>}
 </main>
 <dialog ref={prefs}><div className="between"><h2>Настройки</h2><button aria-label="Закрыть" onClick={()=>prefs.current?.close()}><X/></button></div>
 <label><input type="checkbox" checked={!motion} onChange={()=>animate(!motion)}/> Без движения</label>
 <p>Состояние демо</p><select aria-label="Сценарий" value={state} onChange={e=>{if(e.target.value==='loss')pick('trend');mode(e.target.value);prefs.current?.close()}}>{Object.entries(states).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select></dialog>
 <dialog ref={detail}><div className="between"><h2>{trade&&actions[trade.side]} · {trade?.pair}</h2><button aria-label="Закрыть" onClick={()=>detail.current?.close()}><X/></button></div>
 {trade&&<><p>{trade.reason}</p><p>Решение · {trade.at}<br/>Цена сигнала · {money(trade.price)}<br/>Признак готов · {trade.ready_at}</p>
 {trade.fill&&<p>Заявка · {trade.fill.order_at}<br/>Исполнение · {trade.fill.fill_at}<br/>{trade.fill.quantity} × {trade.fill.price} USDT<br/>Комиссия · {trade.fill.fee} USDT</p>}
 {trade.forecast&&<p>Обучение · {trade.forecast.fit_at}<br/>ID снимка · {trade.forecast.snapshot}</p>}
 <h3>Источники · синтетика</h3>{trade.sources.map(s=><p key={s.event_id}>{s.event_id} v{s.version}<br/>Доступно · {s.available_at}</p>)}</>}
 </dialog></div>
}
createRoot(document.getElementById('root')!).render(<App/>)
