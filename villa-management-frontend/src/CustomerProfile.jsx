import {useEffect, useRef, useState} from 'react';

const normalize = value => String(value ?? '').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/ς/g,'σ');
export default function CustomerProfile({apiRequest, language}) {
  const t=(en,el)=>language==='el'?el:en;
  const customerFields = [
    ['name', t('Customer name', 'Όνομα πελάτη')],
    ['company_name', t('Company name', 'Επωνυμία εταιρείας')],
    ['email', 'Email'],
    ['phone', t('Phone', 'Τηλέφωνο')],
    ['address', t('Address', 'Διεύθυνση')],
    ['tax_number', t('Tax number', 'ΑΦΜ')],
    ['notes', t('Customer notes', 'Σημειώσεις πελάτη')],
  ];
  const [rows,setRows]=useState([]), [query,setQuery]=useState(''), [selected,setSelected]=useState(null), [detail,setDetail]=useState(null), [error,setError]=useState(''), [detailError,setDetailError]=useState(''), [busy,setBusy]=useState(true), [retry,setRetry]=useState(0);
  const [statusFilter,setStatusFilter]=useState('all');
  const [statusSort,setStatusSort]=useState(null);
  const dialog=useRef(null);
  const [draft,setDraft]=useState(null), [saving,setSaving]=useState(false), [saveError,setSaveError]=useState(''), [notice,setNotice]=useState('');
  const startEdit=()=>{setDraft({...detail,info:{...detail.info},technicians:detail.technicians.map(x=>({...x})),tanks:detail.tanks.map(x=>({...x}))});setSaveError('');};
  const change=(group,key,value,index)=>setDraft(d=>group==='root'?{...d,[key]:value}:group==='info'?{...d,info:{...d.info,[key]:value}}:{...d,[group]:d[group].map((x,i)=>i===index?{...x,[key]:value}:x)});
  const save = async (next) => {
    if (saving) return;
    setSaving(true);
    setSaveError('');
    try {
      const {customer_details: customerDraft, ...payload} = draft;
      if (customerDraft) {
        const changes = Object.fromEntries(
          customerFields.filter(([key]) => customerDraft[key] !== detail.customer_details[key])
            .map(([key]) => [key, customerDraft[key]])
        );
        if (Object.keys(changes).length) payload.customer_details = changes;
      }
      const result = await apiRequest(`/customer-profiles/${selected.id}/`, {
        method: 'POST', body: JSON.stringify(payload),
      });
      const following = visible[visible.findIndex(row => row.id === selected.id) + 1];
      setRows(old => old.map(row => {
        if (row.id === result.id) {
          return {...row, customer: result.customer, completeness: result.completeness};
        }
        if (result.customer_id != null && row.customer_id === result.customer_id) {
          return {...row, customer: result.customer};
        }
        return row;
      }));
      setDetail(result);
      setDraft(null);
      setNotice(t('Information saved.', 'Τα στοιχεία αποθηκεύτηκαν.'));
      if (next && following) open(following);
    } catch (e) {
      setSaveError(e.message);
    } finally {
      setSaving(false);
    }
  };
  const editField=(label,group,key,index)=>{const value=group==='root'?draft[key]:group==='info'?draft.info[key]:draft[group][index][key];return <label key={key} className="block text-sm font-medium">{label}<input className="mt-1 block w-full rounded-lg border border-slate-300 p-2" value={value??''} onChange={e=>change(group,key,e.target.value,index)}/></label>;};
  const statuses={complete:{label:t('Complete','Πλήρης'),style:'bg-green-100 text-green-800'},incomplete:{label:t('Incomplete','Ελλιπής'),style:'bg-yellow-100 text-yellow-800'},missing:{label:t('Missing','Χωρίς στοιχεία'),style:'bg-red-100 text-red-800'}};
  const sectionNames={villa:t('Villa information','Στοιχεία κατοικίας'),access:t('Access','Πρόσβαση'),utilities:t('Water and electricity','Ύδρευση και ηλεκτροδότηση'),technicians:t('Technicians','Τεχνικοί'),wifi:'Wi-Fi',alarm:t('Alarm','Συναγερμός'),tanks:t('Water tanks','Δεξαμενές νερού')};
  const statusBadge=c=>c&&statuses[c.status]?<span className={'inline-flex rounded-full px-3 py-1 text-xs font-semibold '+statuses[c.status].style}>{statuses[c.status].label} · {c.percent}%</span>:<span className="text-slate-500">—</span>;

  useEffect(()=>{const c=new AbortController();setBusy(true);setError('');apiRequest('/customer-profiles/',{signal:c.signal}).then(v=>{if(!c.signal.aborted)setRows(v);}).catch(e=>{if(!c.signal.aborted)setError(e.message);}).finally(()=>{if(!c.signal.aborted)setBusy(false);});return()=>c.abort();},[retry]);
  useEffect(()=>{if(!selected)return;const c=new AbortController();setDetail(null);setDetailError('');apiRequest(`/customer-profiles/${selected.id}/`,{signal:c.signal}).then(v=>{if(!c.signal.aborted)setDetail(v);}).catch(e=>{if(!c.signal.aborted)setDetailError(e.message);});return()=>c.abort();},[selected]);
  useEffect(()=>{if(!selected)return;const node=dialog.current;if(node&&!node.open)node.showModal();return()=>{if(node?.open)node.close();};},[selected]);
  const close=()=>{if(saving)return;if(draft&&!window.confirm(t("Discard unsaved changes?","Απόρριψη μη αποθηκευμένων αλλαγών;")))return;setDraft(null);setSelected(null);setDetail(null);setDetailError('');};
  const open=row=>{setDraft(null);setSaveError('');setDetail(null);setDetailError('');setSelected(row);};
  const visible=rows.filter(r=>normalize(query).trim().split(/\s+/).every(term=>normalize([r.customer,r.villa,r.area].join(' ')).includes(term)) && (statusFilter==='all'||r.completeness?.status===statusFilter));
  if(statusSort) visible.sort((a,b)=>{
    const rank={missing:0,incomplete:1,complete:2};
    const x=rank[a.completeness?.status], y=rank[b.completeness?.status];
    if(x===undefined||y===undefined) return x===y?0:x===undefined?1:-1;
    return (statusSort==='asc'?1:-1)*((x-y)||((Number(a.completeness.percent)||0)-(Number(b.completeness.percent)||0)));
  });
  const field=(label,value)=><div key={label} className="min-w-0 rounded-lg bg-slate-50 p-3"><dt className="text-xs font-semibold text-slate-500">{label}</dt><dd className="mt-1 whitespace-pre-wrap break-words text-sm text-slate-900">{value===null||value===undefined||value===''?'—':String(value)}</dd></div>;
  const section=(title,children)=><section className="space-y-3 rounded-xl border border-slate-200 p-4"><h3 className="font-bold text-teal-800">{title}</h3>{children}</section>;
  const grid=children=><dl className="grid gap-2 sm:grid-cols-2">{children}</dl>;
  const empty=<p className="text-sm text-slate-500">{t('No information registered.','Δεν έχουν καταχωρηθεί στοιχεία.')}</p>;
  const types={plumber:t('Plumber','Υδραυλικός'),electrician:t('Electrician','Ηλεκτρολόγος'),general:t('General technician','Τεχνικός'),pool:t('Pool technician','Τεχνικός πισίνας'),air_conditioning:t('Air conditioning','Κλιματισμός'),gardener:t('Gardener','Κηπουρός'),other:t('Other','Άλλο')};
  return <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 sm:p-6"><h1 className="text-2xl font-bold text-slate-900">{t('Customer Profile','Καρτέλα Πελάτη')}</h1><p className="text-sm text-slate-500">{t('Villa information and technical contacts','Στοιχεία κατοικιών και τεχνικών')}</p><div className="flex flex-wrap gap-2"><input className="min-w-0 flex-1 rounded-xl border border-slate-300 p-3" aria-label={t('Search customers or villas','Αναζήτηση πελατών ή κατοικιών')} placeholder={t('Search customers, villas or areas…','Αναζήτηση πελάτη, κατοικίας ή περιοχής…')} value={query} onChange={e=>setQuery(e.target.value)}/><button className="refresh-button" onClick={()=>setRetry(v=>v+1)}>{t('Refresh','Ανανέωση')}</button></div>{notice&&<p role="status" className="text-green-700">{notice}</p>}{busy?<p role="status">{t('Loading…','Φόρτωση…')}</p>:error?<p role="alert" className="error-banner">{error}</p>:<><div className="grid grid-cols-2 gap-2 sm:grid-cols-4">{['all','complete','incomplete','missing'].map(k=><button key={k} aria-pressed={statusFilter===k} onClick={()=>setStatusFilter(k)} className={'rounded-xl border p-3 text-left '+(k==='all'?'bg-slate-100 text-slate-800':statuses[k].style)+(statusFilter===k?' ring-2 ring-teal-600':'')}><span className="block text-xs font-semibold">{k==='all'?t('All villas','Όλες οι κατοικίες'):statuses[k].label}</span><span className="block text-2xl font-bold">{k==='all'?rows.length:rows.filter(r=>r.completeness?.status===k).length}</span></button>)}</div><p className="text-sm text-slate-500">{visible.length} / {rows.length} {t('villas','κατοικίες')}</p><div className="overflow-x-auto rounded-xl border border-slate-200"><table className="w-full text-left text-sm"><thead className="bg-slate-100"><tr>{[t('Customer','Πελάτης'),t('Villa','Κατοικία'),t('Area','Περιοχή')].map(x=><th key={x} className="p-3">{x}</th>)}<th className="p-3" aria-sort={statusSort==='asc'?'ascending':statusSort==='desc'?'descending':'none'}><button type="button" className="cursor-pointer text-left font-semibold" onClick={()=>setStatusSort(v=>v==='asc'?'desc':'asc')}>{t('Information status','Πληρότητα στοιχείων')} <span aria-hidden="true">{statusSort==='asc'?'↑':statusSort==='desc'?'↓':'↕'}</span></button></th></tr></thead><tbody className="divide-y divide-slate-100">{visible.map(r=><tr key={r.id} onClick={()=>open(r)} className="cursor-pointer hover:bg-teal-50"><td className="p-3"><button className="text-left font-semibold text-teal-800" onClick={e=>{e.stopPropagation();open(r);}}>{r.customer}</button></td><td className="p-3">{r.villa}</td><td className="p-3">{r.area||'—'}</td><td className="p-3">{statusBadge(r.completeness)}</td></tr>)}</tbody></table></div>{!visible.length&&empty}</>}
  {selected&&<dialog ref={dialog} aria-labelledby="customer-profile-heading" className="fixed inset-0 m-auto max-h-[95vh] w-[95vw] max-w-[1000px] overflow-hidden rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-900/50" onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===e.currentTarget)close();}}><div className="flex max-h-[95vh] flex-col"><header className="flex shrink-0 items-center gap-3 border-b border-teal-100 bg-teal-50 p-4 sm:px-6"><span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-teal-700 font-bold text-white">{(detail?.customer || selected.customer).slice(0,1)}</span><div className="min-w-0 flex-1"><p className="text-xs font-semibold text-teal-700">{selected.villa}</p><h2 id="customer-profile-heading" className="break-words text-xl font-bold">{detail?.customer || selected.customer}</h2></div><button autoFocus aria-label={t('Close','Κλείσιμο')} onClick={close} className="rounded-lg border border-teal-200 bg-white px-3 py-2">×</button></header><div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 sm:p-6">{detailError?<p role="alert">{detailError}</p>:!detail?<p role="status">{t('Loading…','Φόρτωση…')}</p>:<>
  {draft?<fieldset disabled={saving} className="space-y-4">
  {draft.customer_details && section(t('Customer information', 'Στοιχεία πελάτη'), <>
    <p className="text-sm text-slate-600">{t('Edits apply to all villas belonging to this customer.', 'Οι αλλαγές ισχύουν για όλες τις κατοικίες του πελάτη.')}</p>
    <div className="grid gap-3 sm:grid-cols-2">{customerFields.map(([key, label]) => {
      const Input = key === 'address' || key === 'notes' ? 'textarea' : 'input';
      return <label key={key} className="block text-sm font-medium">{label}
        <Input className="mt-1 block w-full rounded-lg border border-slate-300 p-2"
          type={Input === 'input' ? ({email: 'email', phone: 'tel'}[key] || 'text') : undefined}
          value={draft.customer_details[key] ?? ''}
          onChange={event => {
            const value = event.target.value;
            setDraft(previous => ({...previous, customer_details: {...previous.customer_details, [key]: value}}));
          }}/>
      </label>;
    })}</div>
  </>)}
  {section(t('Villa information','Στοιχεία κατοικίας'),editField(t('Description','Περιγραφή'),'root','description'))}
  {section(t('Access, Wi-Fi and alarm','Πρόσβαση, Wi-Fi και συναγερμός'),grid([[t('Access instructions','Οδηγίες πρόσβασης'),'access_instructions'],[t('Emergency notes','Σημειώσεις έκτακτης ανάγκης'),'emergency_notes'],[t('Wi-Fi network','Δίκτυο Wi-Fi'),'wifi_name'],[t('Wi-Fi password','Κωδικός Wi-Fi'),'wifi_password'],[t('Alarm code','Κωδικός συναγερμού'),'alarm_code'],[t('Alarm company','Εταιρεία συναγερμού'),'alarm_company'],[t('Alarm phone','Τηλέφωνο συναγερμού'),'alarm_phone']].map(([l,k])=>editField(l,'info',k))))}
  {section(t('Water and electricity','Ύδρευση και ηλεκτροδότηση'),grid([[t('Water meter number','Αριθμός ρολογιού νερού'),'water_meter_number'],[t('Water supply number','Αριθμός παροχής νερού'),'water_supply_number'],[t('Electricity meter number','Αριθμός ρολογιού ρεύματος'),'electricity_meter_number'],[t('Electricity supply number','Αριθμός παροχής ρεύματος'),'electricity_supply_number']].map(([l,k])=>editField(l,'info',k))))}
  {section(t('Technicians','Τεχνικοί'),<>{draft.technicians.map((x,i)=>x._delete?null:<div key={i} className="space-y-2 border-b pb-3"><select className="rounded border p-2" value={x.technician_type} onChange={e=>change('technicians','technician_type',e.target.value,i)}>{Object.entries(types).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>{grid([[t('Name','Όνομα'),'name'],[t('Phone','Τηλέφωνο'),'phone'],[t('Company','Εταιρεία'),'company'],['Email','email'],[t('Notes','Σημειώσεις'),'notes']].map(([l,k])=>editField(l,'technicians',k,i)))}<label><input type="checkbox" checked={!!x.is_primary} onChange={e=>change('technicians','is_primary',e.target.checked,i)}/> {t('Primary','Κύριος')}</label><button type="button" className="ml-4 text-red-700" onClick={()=>change('technicians','_delete',true,i)}>{t('Remove','Αφαίρεση')}</button></div>)}<button type="button" className="rounded border p-2" onClick={()=>setDraft(d=>({...d,technicians:[...d.technicians,{technician_type:'general',name:'',phone:'',is_primary:false}]}))}>+ {t('Add technician','Προσθήκη τεχνικού')}</button></>)}
  {section(t('Water tanks','Δεξαμενές νερού'),<>{draft.tanks.map((x,i)=><div key={i} className="space-y-2 border-b pb-3">{grid([[t('Name','Όνομα'),'name'],[t('Capacity (L)','Χωρητικότητα (L)'),'capacity_litres'],[t('Minimum level (L)','Ελάχιστη στάθμη (L)'),'minimum_level_litres'],[t('Notes','Σημειώσεις'),'notes']].map(([l,k])=>editField(l,'tanks',k,i)))}{!x.id&&<button type="button" onClick={()=>setDraft(d=>({...d,tanks:d.tanks.filter((_,j)=>j!==i)}))}>{t('Remove','Αφαίρεση')}</button>}</div>)}<button type="button" className="rounded border p-2" onClick={()=>setDraft(d=>({...d,tanks:[...d.tanks,{name:'',capacity_litres:'',minimum_level_litres:'0',notes:''}]}))}>+ {t('Add tank','Προσθήκη δεξαμενής')}</button></>)}
  </fieldset>:<><button className="rounded-lg bg-teal-700 px-4 py-2 text-white" onClick={startEdit}>{t('Edit','Επεξεργασία')}</button>
  {detail.customer_details && section(t('Customer information', 'Στοιχεία πελάτη'), grid([
    ...customerFields.map(([key, label]) => field(label, detail.customer_details[key])),
    field(t('Customer ID', 'Κωδικός πελάτη'), detail.customer_details.id),
    field(t('Registered on', 'Ημερομηνία καταχώρησης'), detail.customer_details.created_at &&
      new Date(detail.customer_details.created_at).toLocaleString(language === 'el' ? 'el-GR' : 'en-GB')),
  ]))}
  {detail.completeness&&section(t('Information completeness','Πληρότητα στοιχείων'),<><div className="flex items-center justify-between">{statusBadge(detail.completeness)}</div><div className="h-2 overflow-hidden rounded-full bg-slate-200"><div className={'h-full '+(detail.completeness.status==='complete'?'bg-green-600':detail.completeness.status==='missing'?'bg-red-600':'bg-yellow-500')} style={{width:`${detail.completeness.percent}%`}}/></div><div className="space-y-2">{detail.completeness.sections.map(s=><div key={s.key} className="flex flex-wrap items-center justify-between gap-2 text-sm"><span>{sectionNames[s.key]||s.key}</span><span className={s.optional?'text-slate-500':s.filled===s.total?'text-green-700':'text-yellow-800'}>{s.optional?t('Optional / not registered','Προαιρετικό / μη καταχωρημένο'):s.filled===s.total?t('Complete','Πλήρης'):`${t('Missing','Λείπουν')} ${s.total-s.filled} / ${s.total}`}</span></div>)}</div></>)}
  {section(t('Villa information','Στοιχεία κατοικίας'),grid([field(t('Villa','Κατοικία'),detail.villa),field(t('Area','Περιοχή'),detail.area),field(t('Description','Περιγραφή'),detail.description)]))}
  {section(t('Access and emergency information','Πρόσβαση και έκτακτη ανάγκη'),detail.info?grid([field(t('Access instructions','Οδηγίες πρόσβασης'),detail.info.access_instructions),field(t('Emergency notes','Σημειώσεις έκτακτης ανάγκης'),detail.info.emergency_notes),field(t('Alarm code','Κωδικός συναγερμού'),detail.info.alarm_code),field(t('Alarm company','Εταιρεία συναγερμού'),detail.info.alarm_company),field(t('Alarm phone','Τηλέφωνο συναγερμού'),detail.info.alarm_phone),field(t('Wi-Fi network','Δίκτυο Wi-Fi'),detail.info.wifi_name),field(t('Wi-Fi password','Κωδικός Wi-Fi'),detail.info.wifi_password)]):empty)}
  {section(t('Water and electricity','Ύδρευση και ηλεκτροδότηση'),detail.info?grid([field(t('Water meter number','Αριθμός ρολογιού νερού'),detail.info.water_meter_number),field(t('Water supply number','Αριθμός παροχής νερού'),detail.info.water_supply_number),field(t('Electricity meter number','Αριθμός ρολογιού ρεύματος'),detail.info.electricity_meter_number),field(t('Electricity supply number','Αριθμός παροχής ρεύματος'),detail.info.electricity_supply_number)]):empty)}
  {section(t('Water tanks','Δεξαμενές νερού'),detail.tanks.length?detail.tanks.map(r=><div key={r.id} className="space-y-2 border-b border-slate-100 pb-3"><h4 className="font-semibold">{r.name}</h4>{grid([field(t('Capacity (L)','Χωρητικότητα (L)'),r.capacity_litres),field(t('Minimum level (L)','Ελάχιστη στάθμη (L)'),r.minimum_level_litres),field(t('Notes','Σημειώσεις'),r.notes)])}</div>):empty)}
  {section(t('House technicians','Τεχνικοί κατοικίας'),detail.technicians.length?detail.technicians.map(r=><div key={r.id} className="space-y-2 border-b border-slate-100 pb-3"><h4 className="font-semibold">{r.name} · {types[r.technician_type]||r.technician_type}{r.is_primary?' · '+t('Primary','Κύριος'):''}</h4>{grid([field(t('Phone','Τηλέφωνο'),r.phone),field(t('Company','Εταιρεία'),r.company),field('Email',r.email),field(t('Notes','Σημειώσεις'),r.notes)])}</div>):empty)}
  </>}</>}</div>{draft&&<footer className="shrink-0 border-t p-4"><div role="alert" className="text-red-700">{saveError}</div><div className="flex flex-wrap justify-end gap-2"><button disabled={saving} className="rounded border px-4 py-2" onClick={()=>setDraft(null)}>{t('Cancel','Ακύρωση')}</button><button disabled={saving} className="rounded bg-teal-700 px-4 py-2 text-white" onClick={()=>save(false)}>{saving?t('Saving…','Αποθήκευση…'):t('Save','Αποθήκευση')}</button><button disabled={saving} className="rounded bg-teal-800 px-4 py-2 text-white" onClick={()=>save(true)}>{t('Save & Next Villa','Αποθήκευση και επόμενη κατοικία')}</button></div></footer>}</div></dialog>}</section>;
}
