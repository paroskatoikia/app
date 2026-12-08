import React, {useEffect, useMemo, useState, useRef} from 'react';
import {Lock, ShieldCheck, Users, House, Clock, Wallet, RefreshCw, FileText} from 'lucide-react';
import {BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid} from 'recharts';
import './ConfidentialWorkspace.css';

const pages = {
 'customers':['Customers','name','company_name','email','phone'],
 'villas':['Villas','name','customer_name','area'],
 'work-entries':['Work history','work_date','house_name','employee_name','service_name','hours','employee_cost','customer_charge','description'],
 'invoices':['Invoices','invoice_date','invoice_number','house_name','special_project_house_name','supplier','ownership_display','amount','description'],
 'customer-payments':['Customer payments','payment_date','customer_name','invoice_number','amount'],
 'supplier-payments':['Supplier payments','payment_date','supplier_name','invoice_number','amount'],
 'programs':['Villa programs','house_name','program_type','start_date','end_date','monthly_fee'],
 'service-prices':['Service prices','house_name','service_name','hourly_rate'],
 'special-projects':['Construction projects','project_number','house_name','title','billing_method','offer_amount','hourly_charge','completed'],
 'extra-checks':['Extra checks','house_name','title','check_date','description'],
 'department-costs':['Department costs','house','department','amount','description'],
 'employees':['Employees','full_name','department_name','salary_rate'],
 'house-inspections':['Inspections','house','check_date','status','notes'],
 'important-job-reminders':['Important jobs','customer','title','description','completed'],
};
const datasets = [...Object.keys(pages),'suppliers','departments','services'];
const num = v => Number.isFinite(Number(v)) ? Number(v) : 0;
const sum = (rows,key) => rows.reduce((a,r)=>a+num(r[key]),0);
const euro = v => new Intl.NumberFormat('en-IE',{style:'currency',currency:'EUR'}).format(v);
const label = k => k.replaceAll('_',' ').replace(/^./,s=>s.toUpperCase());
export default function ConfidentialWorkspace({apiRequest,session,onLock,DataTable,StatCard}) {
 const [data,setData]=useState(null), [error,setError]=useState(''), [revision,setRevision]=useState(0), [page,setPage]=useState('overview'), [search,setSearch]=useState('');
 useEffect(()=>{
  const controller=new AbortController(); let live=true;
  setData(null);setError('');
  (async()=>{try {
   const entries=[];
   for(const key of datasets){
    const rows=await apiRequest(`/confidential/records/${key}/`,{method:'GET',cache:'no-store',signal:controller.signal,headers:{'X-Confidential-Token':session.token}});
    if(!Array.isArray(rows)) throw new Error(`Unexpected response for ${key}`);
    entries.push([key,rows]);
   }
   if(live)setData(Object.fromEntries(entries));
  }catch(e){if(live&&!controller.signal.aborted)setError(e.message);}})();
  return ()=>{live=false;controller.abort();};
 },[session.token,revision]);
 const [month,setMonth]=useState(()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Athens',year:'numeric',month:'2-digit'}).format(new Date()));
 const [exportError,setExportError]=useState(''),[busy,setBusy]=useState(false),[preview,setPreview]=useState(null);
 const exportController=useRef(null);
 useEffect(()=>()=>exportController.current?.abort(),[]);
 useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview);},[preview]);
 async function statement(customer,format){
  if(busy||!month)return;
  setBusy(true);setExportError('');setPreview(null);
  const controller=new AbortController();exportController.current=controller;
  try{
   const output=format==='preview'?'pdf':format;
   const blob=await apiRequest(`/confidential/statements/${customer.id}/${output}/?month=${encodeURIComponent(month)}`,{method:'GET',responseType:'blob',cache:'no-store',signal:controller.signal,headers:{'X-Confidential-Token':session.token}});
   const signature=await blob.slice(0,5).text();
   if(output==='pdf'?signature!=='%PDF-':!signature.startsWith('PK'))throw new Error('Unexpected statement file format.');
   if(controller.signal.aborted)return;
   const url=URL.createObjectURL(blob);
   if(format==='preview'){setPreview(url);return;}
   const a=document.createElement('a');a.href=url;a.download=`Customer_${customer.id}_Statement_${month}.${output==='excel'?'xlsx':output}`;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){if(!controller.signal.aborted)setExportError(e.message);}finally{if(!controller.signal.aborted)setBusy(false);}
 }
 const monthly=useMemo(()=>{const m={};for(const r of data?.['work-entries']||[]){const k=String(r.work_date||'').slice(0,7);if(!k)continue;const v=m[k]??={month:k,labour:0,charges:0};v.labour+=num(r.employee_cost);v.charges+=num(r.customer_charge);}return Object.values(m).sort((a,b)=>a.month.localeCompare(b.month));},[data]);
 const navigate=k=>{setPage(k);setSearch('');setPreview(null);setExportError('');};
 const display=(r,k)=>{const refs={house:'villas',customer:'customers',supplier:'suppliers',department:'departments'};let v=r[k];if(refs[k]&&data){v=data[refs[k]]?.find(x=>String(x.id)===String(v))?.name??v;}if(v==null||v==='')return '—';if(typeof v==='boolean')return v?'Yes':'No';if(typeof v==='object')return '—';return String(v);};
 const keys=page==='overview'?[]:pages[page].slice(1).filter(k=>!data?.[page]?.length||data[page].some(r=>Object.hasOwn(r,k)));
 const rows=(data?.[page]||[]).filter(r=>keys.some(k=>display(r,k).toLowerCase().includes(search.toLowerCase())));
 return <div className="app-shell confidential-shell">
  <aside className="sidebar"><div className="brand"><ShieldCheck size={30}/><div><div className="brand-name">PAROS KATOIKIA</div><div className="brand-caption">CONFIDENTIAL</div></div></div><div className="private-nav"><button className={`nav-item ${page==='overview'?'active':''}`} onClick={()=>navigate('overview')}><Lock size={16}/> Overview</button>{Object.entries(pages).map(([k,v])=><button key={k} className={`nav-item ${page===k?'active':''}`} onClick={()=>navigate(k)}><Lock size={14}/>{v[0]}</button>)}</div><button className="nav-item private-lock" onClick={onLock}><Lock size={18}/> Lock & Return</button></aside>
  <main className="main-area"><header className="private-header"><div><p className="eyebrow">RESTRICTED WORKSPACE · READ ONLY</p><h1>{page==='overview'?'Private Overview':pages[page][0]}</h1></div><button className="refresh-button" onClick={()=>setRevision(v=>v+1)}><RefreshCw size={16}/> Refresh</button><button className="refresh-button" onClick={onLock}><Lock size={16}/> Lock & Return</button></header>
  {error?<section className="panel private-error" role="alert">Unable to load confidential records: {error}. Refresh or lock and unlock again.</section>:!data?<section className="panel">Loading protected records…</section>:page==='overview'?<><div className="stats-grid"><StatCard label="Customers" value={data.customers.length} icon={Users}/><StatCard label="Villas" value={data.villas.length} icon={House}/><StatCard label="Recorded hours" value={sum(data['work-entries'],'hours').toFixed(2)} icon={Clock}/><StatCard label="Recorded labour cost" value={euro(sum(data['work-entries'],'employee_cost'))} icon={Wallet}/><StatCard label="Recorded invoices" value={euro(sum(data.invoices,'amount'))} icon={FileText}/><StatCard label="Customer payments" value={euro(sum(data['customer-payments'],'amount'))} icon={Wallet}/></div><section className="panel"><h2>Monthly work-entry amounts</h2><p>Recorded labour cost and work-entry charges only. Not total revenue or profit.</p><div style={{height:300}}><ResponsiveContainer width="100%" height="100%"><BarChart data={monthly}><CartesianGrid stroke="#41454a" strokeDasharray="3 3"/><XAxis dataKey="month" stroke="#c9aa70"/><YAxis stroke="#c9aa70"/><Tooltip contentStyle={{background:'#202529',color:'#f5e8ce'}}/><Bar dataKey="labour" name="Labour cost" fill="#8b9399"/><Bar dataKey="charges" name="Work-entry charges" fill="#c9aa70"/></BarChart></ResponsiveContainer></div></section><section className="panel"><Lock size={16}/> Full profitability, outstanding balances and complete financial summaries are pending verified financial integration.</section></>:<>{page==='customers'&&<section className="panel"><label>Statement month <input type="month" value={month} onChange={e=>setMonth(e.target.value)}/></label>{exportError&&<p role="alert" className="private-error">{exportError}</p>}{busy&&<p>Preparing statement…</p>}{preview&&<div><button className="refresh-button" onClick={()=>setPreview(null)}>Close preview</button><iframe title="Confidential statement preview" src={preview} style={{width:'100%',height:'70vh',border:0}}/></div>}</section>}<DataTable title={pages[page][0]} columns={[...keys.map(k=>({label:label(k),render:r=>display(r,k)})),...(page==='customers'?[{label:'Statements',render:r=><div style={{display:'flex',gap:6,flexWrap:'wrap'}}>{['preview','pdf','zip','excel'].map(f=><button type="button" className="refresh-button" key={f} disabled={busy||!month} onClick={()=>statement(r,f)}>{f==='preview'?'Preview':f==='excel'?'Excel':f.toUpperCase()}</button>)}</div>}]:[])]} rows={rows} totalCount={rows.length} searchValue={search} onSearchChange={setSearch} emptyMessage="No matching confidential records."/></>}
  </main></div>;
}
