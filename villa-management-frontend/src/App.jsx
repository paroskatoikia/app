import CustomerProfile from "./CustomerProfile";
import ConfidentialWorkspace from './ConfidentialWorkspace';
import { createPortal } from "react-dom";

// Searchable record selector. Keep native form validation and original value semantics.
function SearchableSelect({children, searchText, searchPlaceholder, exactKind, exactCustomer, onExactPick, ...props}) {
  const [remote,setRemote]=useState([]), [chosen,setChosen]=useState(null);
  const [open,setOpen]=useState(false), [query,setQuery]=useState(''), [active,setActive]=useState(0);
  const searchLanguage = uiLanguage;
  useEffect(()=>{
    setRemote([]);
    if(!exactKind||!open||(searchLanguage!=="en"&&!query.trim()))return;
    const controller=new AbortController();
    const timer=setTimeout(async()=>{
      try {
        const token=localStorage.getItem('pk_access_token');
        if(!token)return;
        const response=await apiFetch(`${API_URL}/customers/exact-name/`,{method:'POST',headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json'},body:JSON.stringify({name:query,language:searchLanguage}),signal:controller.signal,cache:'no-store'});
        if(!response.ok)return;
        const result=await response.json();
        if(controller.signal.aborted)return;
        setRemote((result[exactKind]||[]).filter(r=>!exactCustomer||String(r.customer_id)===String(exactCustomer)).map(r=>({value:String(r.id),label:r.name,record:r,result,language:searchLanguage,query})));
      }catch(e){if(!controller.signal.aborted)setRemote([]);}
    },300);
    return()=>{clearTimeout(timer);controller.abort();};
  },[exactKind,exactCustomer,open,query,searchLanguage]);
  const root=useRef(null), input=useRef(null), trigger=useRef(null), popup=useRef(null);
  const [position,setPosition]=useState({});
  const flatten=(nodes)=>ReactChildren.toArray(nodes).flatMap(n=>n?.type==='option'?[n]:[]);
  const textOf=n=>Array.isArray(n)?n.map(textOf).join(' '):typeof n==='string'||typeof n==='number'?String(n):'';
  const options=flatten(children).map(n=>({value:String(n.props.value??textOf(n.props.children)),label:textOf(n.props.children),disabled:n.props.disabled}));
  const selected=options.find(o=>o.value===String(props.value??''))||(chosen?.value===String(props.value??'')?chosen:null);
  const matches=[...options.filter(o=>!o.disabled&&searchMatch([o.label,searchText?.(o.value)],query)),...remote.filter(o=>o.language===searchLanguage&&o.query===query&&!options.some(p=>p.value===o.value))];
  useEffect(()=>{if(!open)return;const place=()=>{const r=trigger.current?.getBoundingClientRect();if(!r)return;const below=window.innerHeight-r.bottom-8, above=r.top-8;const up=below<240&&above>below;setPosition({position:'fixed',left:Math.max(4,r.left),width:Math.min(r.width,window.innerWidth-r.left-8),...(up?{bottom:window.innerHeight-r.top+4}:{top:r.bottom+4}),maxHeight:Math.max(80,Math.min(320,up?above:below)),overflowY:'auto',zIndex:3000});};place();input.current?.focus();const outside=e=>{if(!root.current?.contains(e.target)&&!popup.current?.contains(e.target))setOpen(false);};document.addEventListener('pointerdown',outside);window.addEventListener('resize',place);window.addEventListener('scroll',place,true);return()=>{document.removeEventListener('pointerdown',outside);window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);};},[open]);
  useEffect(()=>{if(props.disabled)setOpen(false);},[props.disabled]);
  function pick(o){if(!o)return;if(o.record){setChosen(o);onExactPick?.(o.record,o.result);}else setChosen(null);props.onChange?.({target:{value:o.value},currentTarget:{value:o.value}});setOpen(false);setQuery('');trigger.current?.focus();}
  function toggle(){setRemote([]);setQuery('');setActive(0);setOpen(v=>!v);}
  return <div ref={root} className="relative min-w-0 w-full" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget)&&!popup.current?.contains(e.relatedTarget))setOpen(false);}}>
    <select {...props} tabIndex={-1} aria-hidden="true" style={{position:'absolute',opacity:0,width:1,height:1,pointerEvents:'none'}} onInvalid={e=>{e.preventDefault();setOpen(true);}}>{children}{chosen&&chosen.value===String(props.value??'')&&!options.some(o=>o.value===chosen.value)&&<option value={chosen.value}>{chosen.label}</option>}</select>
    <button ref={trigger} type="button" disabled={props.disabled} aria-label={props['aria-label']||selected?.label||tr('Select')} aria-expanded={open} onClick={toggle} className="flex min-h-11 w-full items-center justify-between gap-2 rounded-lg border border-teal-200 bg-white px-3 py-2 text-left text-sm font-medium text-slate-700 shadow-sm hover:border-teal-500 focus:ring-2 focus:ring-teal-500/30 disabled:opacity-60"><span className="min-w-0 break-words">{selected?.label||tr('Select')}</span><span aria-hidden="true">▾</span></button>
    {open&&createPortal(<div ref={popup} style={position} className="rounded-lg border border-teal-200 bg-white p-2 shadow-lg" onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();setOpen(false);trigger.current?.focus();}else if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();setActive(i=>Math.max(0,Math.min(matches.length-1,i+(e.key==='ArrowDown'?1:-1))));}else if(e.key==='Enter'&&e.target===input.current){e.preventDefault();pick(matches[active]);}}}>
      <input ref={input} aria-label={searchPlaceholder||tr('Search')} placeholder={searchPlaceholder||tr('Search')+'…'} value={query} onChange={e=>{setRemote([]);setQuery(e.target.value);setActive(0);}} className="w-full rounded-md border border-teal-200 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-teal-500/30"/>
      <div className="mt-1 max-h-56 overflow-y-auto" role="listbox">{matches.map((o,i)=><button type="button" key={o.value} role="option" aria-selected={o.value===String(props.value??'')} className={'block w-full rounded-md px-3 py-2 text-left text-sm hover:bg-teal-100 '+(i===active?'bg-teal-50':'')} onClick={()=>pick(o)}>{o.label}</button>)}{!matches.length&&<p className="p-2 text-sm text-slate-500">{tr('No matching records')}</p>}</div>
    </div>,document.body)}
  </div>;
}
// Shared accent-insensitive, order-independent search.
function searchNormalize(value) {
  return String(value ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/ς/g, "σ").trim();
}
function searchMatch(value, query) {
  const terms = searchNormalize(query).split(/\s+/).filter(Boolean);
  if (!terms.length) return true;
  const text = searchNormalize(Array.isArray(value) ? value.flat(Infinity).join(" ") : value);
  return terms.every(term => text.includes(term));
}
function customerSearchText(customer, data) {
  if (!customer) return "";
  return [customer.name, customer.company_name, customer.email, customer.phone, ...data.villas.filter(v => String(relationId(v.customer)) === String(customer.id)).map(v => [v.name,v.area])];
}
function workCustomerName(entry, data) {
  if (entry.ownership === "company") return tr("Company");
  const villa = data.villas.find(v => String(v.id) === String(relationId(entry.house)));
  const customer = villa && data.customers.find(c => String(c.id) === String(relationId(villa.customer)));
  return customer?.name || villa?.customer_name || entry.customer_name || "—";
}
function villaSearchText(villa, data) {
  if (!villa) return "";
  const customer = data.customers.find(c => String(c.id) === String(relationId(villa.customer)));
  return [villa.name, villa.area, villa.customer_name, customer?.name, customer?.company_name];
}
import { Children as ReactChildren, useEffect, useRef, useMemo, useState, createContext, useContext } from "react";
import {
  ArrowLeft, UploadCloud, CheckCircle2, Building2, Users, UserRound, BriefcaseBusiness,
  ClipboardList, Sprout, FileText, ChartNoAxesCombined, Settings,
  Search, Bell, Menu, X, RefreshCw, LogOut, CircleAlert, Wallet, Truck, CreditCard, Download, ClipboardCheck, Droplets, HardDrive, LockKeyhole, Mail
} from "lucide-react";
import {
  ResponsiveContainer, BarChart, Bar, Legend as RechartsLegend,
  XAxis as RechartsXAxis, YAxis as RechartsYAxis, CartesianGrid as RechartsGrid, Tooltip as RechartsTooltip,
  PieChart, Pie, Cell
} from "recharts";
import "./App.css";
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist";
import pdfWorker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
GlobalWorkerOptions.workerSrc = pdfWorker;
import { Toaster, toast } from "sonner";

// Shared analytics presentation; original data and formatters remain unchanged.
function Tooltip(props) {
  return <RechartsTooltip cursor={{ fill: "#e8f2f0", opacity: 0.65 }}
    contentStyle={{ background: "#fff", border: "1px solid #dce8e7", borderRadius: 12, padding: "12px 16px", boxShadow: "0 12px 32px #123c3d20", fontSize: 12 }}
    labelStyle={{ color: "#183a40", fontWeight: 800, marginBottom: 7 }}
    itemStyle={{ color: "#344e53", fontWeight: 600 }} {...props} />;
}
function Legend({ wrapperStyle, ...props }) {
  return <RechartsLegend iconType="circle" iconSize={8} {...props} wrapperStyle={{ fontSize: 11, paddingTop: 10, color: "#52686c", ...wrapperStyle }} />;
}
function XAxis({ tick, ...props }) {
  return <RechartsXAxis axisLine={false} tickLine={false} tickMargin={9} {...props} tick={{ fontSize: 11, ...tick, fill: "#52686c" }} />;
}
function YAxis({ tick, ...props }) {
  return <RechartsYAxis axisLine={false} tickLine={false} tickMargin={8} {...props} tick={{ fontSize: 11, ...tick, fill: "#52686c" }} />;
}
function CartesianGrid(props) {
  return <RechartsGrid {...props} stroke="#e1ebeb" strokeDasharray="4 5" />;
}

const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000/api").replace(/\/$/, "");


// The React session key stays stable when the bearer token rotates. Changing
// the key here would remount open forms and discard their unsaved fields.
let sessionKey = localStorage.getItem("pk_session_id");
let loginAccess = localStorage.getItem("pk_access_token");
let pendingRefresh = null;

function sessionChangedError() {
  return new Error(uiLanguage === "el"
    ? "Η σύνδεση άλλαξε. Συνδεθείτε ξανά."
    : "The signed-in session has changed. Sign in again.");
}

function currentAccess(expectedSession) {
  const access = localStorage.getItem("pk_access_token");
  if (!access || sessionKey !== expectedSession || localStorage.getItem("pk_session_id") !== expectedSession) {
    throw sessionChangedError();
  }
  return access;
}

function refreshAccess(expectedSession, rejectedAccess) {
  if (pendingRefresh?.session === expectedSession) return pendingRefresh.promise;

  async function renew() {
    const access = currentAccess(expectedSession);
    if (access !== rejectedAccess) return access;
    const refresh = localStorage.getItem("pk_refresh_token");
    if (!refresh) return null;
    const response = await fetch(API_URL + "/auth/refresh/", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({refresh}),
      cache: "no-store",
    });
    const data = await response.json().catch(() => null);
    const latest = currentAccess(expectedSession);
    if (latest !== rejectedAccess) return latest;
    if (!response.ok) {
      if (response.status === 401 || response.status === 403) return null;
      throw new Error(uiLanguage === "el" ? "Αδυναμία ανανέωσης σύνδεσης. Δοκιμάστε ξανά." : "Could not renew your session. Please try again.");
    }
    if (!data?.access || typeof data.access !== "string") throw sessionChangedError();
    if (data.refresh) localStorage.setItem("pk_refresh_token", data.refresh);
    localStorage.setItem("pk_access_token", data.access);
    return data.access;
  }

  // Coordinate refresh-token rotation across open tabs where Web Locks are available.
  const promise = navigator.locks?.request
    ? navigator.locks.request("pk-refresh-access", renew)
    : renew();
  const entry = {session: expectedSession, promise};
  pendingRefresh = entry;
  promise.then(clear, clear);
  function clear() { if (pendingRefresh === entry) pendingRefresh = null; }
  return promise;
}

async function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers);
  const authorization = headers.get("Authorization");
  if (!authorization?.startsWith("Bearer ")) return fetch(url, options);
  const base = new URL(API_URL + "/", window.location.href);
  const target = new URL(url, window.location.href);
  if (target.origin !== base.origin || !target.pathname.startsWith(base.pathname)) {
    throw new Error("Unexpected API URL");
  }

  const session = sessionKey;
  const access = currentAccess(session);
  const supplied = authorization.slice(7);
  if (supplied !== loginAccess && supplied !== access) throw sessionChangedError();
  headers.set("Authorization", "Bearer " + access);
  const response = await fetch(url, {...options, headers});
  if (response.status !== 401) return response;
  const body = await response.clone().json().catch(() => null);
  if (body?.code !== "token_not_valid" || options.signal?.aborted) return response;

  const renewed = await refreshAccess(session, access);
  if (!renewed) {
    throw new Error(uiLanguage === "el" ? "Η σύνδεση έληξε. Απαιτείται νέα είσοδος." : "Your session has expired. Please sign in again.");
  }
  options.signal?.throwIfAborted?.();
  headers.set("Authorization", "Bearer " + currentAccess(session));
  return fetch(url, {...options, headers});
}


let uiLanguage = typeof localStorage !== "undefined" && localStorage.getItem("pk_language") === "el" ? "el" : "en";
const greek = {
  "Customer Profile": "Καρτέλα Πελάτη",
  "Pool Maintenance — Included": "Συντήρηση πισίνας — Περιλαμβάνεται",
  "Configured weekly pool schedule": "Εβδομαδιαίο πρόγραμμα πισίνας",
  "Registered pool visits this week": "Καταχωρισμένες επισκέψεις πισίνας εβδομάδας",
  "Register weekly pool maintenance": "Καταχώριση εβδομαδιαίας συντήρησης πισίνας",
  "New visits": "Νέες επισκέψεις",
  "Already registered": "Ήδη καταχωρισμένες",
  "Schedules are configured in Django Admin. Only active programs and due dates are registered; holidays are excluded.": "Τα προγράμματα ρυθμίζονται στο Django Admin. Καταχωρίζονται μόνο ενεργά προγράμματα και ημερομηνίες έως σήμερα, εκτός αργιών.",
  "Register only if all eligible scheduled visits through today were completed. No extra customer charges.": "Καταχωρίστε μόνο εφόσον ολοκληρώθηκαν όλες οι προβλεπόμενες επισκέψεις έως σήμερα. Χωρίς επιπλέον χρέωση πελάτη.",
  "I confirm that all eligible scheduled visits through today were completed.": "Επιβεβαιώνω ότι ολοκληρώθηκαν όλες οι προβλεπόμενες επισκέψεις έως σήμερα.",
  "Special pricing":"Ειδική τιμολόγηση", "Agreed flat fee":"Συμφωνημένη σταθερή αμοιβή", "One fee for the entire job, including all employees.":"Μία αμοιβή για ολόκληρη την εργασία, για όλους τους εργαζομένους.", "Desalination Services":"Υπηρεσίες Αφαλάτωσης", "Photovoltaic Park Management":"Διαχείριση φωτοβολταϊκού πάρκου", "Basic Property Management":"Βασική διαχείριση κατοικίας", "Gardening Maintenance":"Συντήρηση κήπου", "Pool Maintenance":"Συντήρηση πισίνας", "Seasonal programs must not overlap in billing months.":"Τα εποχικά προγράμματα δεν πρέπει να επικαλύπτονται στους μήνες χρέωσης.",
  "Select an invoice to pay every outstanding invoice through that date.": "Επιλέξτε τιμολόγιο για εξόφληση όλων των ανεξόφλητων τιμολογίων έως και την ημερομηνία του.",
  "Select all":"Επιλογή όλων", "Pay up to here":"Εξόφληση έως εδώ", "Total to pay":"Σύνολο προς πληρωμή", "Remaining supplier balance":"Υπόλοιπο προμηθευτή μετά την πληρωμή", "Maximum 500 invoices per payment. Select a smaller batch.":"Μέγιστο 500 τιμολόγια ανά πληρωμή. Επιλέξτε λιγότερα.", "Account balance differs from linked invoice balances. Review general payments before settling invoices.":"Το υπόλοιπο λογαριασμού διαφέρει από τα υπόλοιπα τιμολογίων. Ελέγξτε τις γενικές πληρωμές πριν την εξόφληση.",
  "Bulk supplier payments":"Μαζικές πληρωμές προμηθευτών", "Select all (up to 500)":"Επιλογή όλων (έως 500)", "Clear selection":"Καθαρισμός επιλογής", "Customer balance":"Υπόλοιπο πελάτη", "Supplier invoice payment register":"Μητρώο εξόφλησης τιμολογίων προμηθευτών", "All customer payments reduce the customer account balance.":"Όλες οι εισπράξεις μειώνουν το υπόλοιπο πελάτη.",
  "Financial Projections": "Οικονομικές Προβλέψεις",
  "Petrol (Unleaded)": "Αμόλυβδη βενζίνη", "LPG": "Υγραέριο", "Other": "Άλλο", "Unknown": "Άγνωστο",

  "Costs": "Κόστη",
  "Remove": "Αφαίρεση",
  "files": "αρχεία",
  "No records match your search.": "Δεν βρέθηκαν καταχωρίσεις.",
  "INDIVIDUAL PERFORMANCE CHARTS": "ΓΡΑΦΗΜΑΤΑ ΑΠΟΔΟΣΗΣ",
  "performance by revenue": "απόδοση βάσει εσόδων",
  "Ordered from highest revenue to lowest revenue.": "Ταξινόμηση από τα υψηλότερα στα χαμηλότερα έσοδα.",
  "No charts match your search.": "Δεν βρέθηκαν γραφήματα.",
  "VILLA MANAGEMENT": "ΔΙΑΧΕΙΡΙΣΗ ΚΑΤΟΙΚΙΩΝ",
  "Sign in to manage your properties and operations.": "Συνδεθείτε για τη διαχείριση κατοικιών και εργασιών.",
  "Signing in...": "Σύνδεση...",
  "Use your Django account credentials.": "Χρησιμοποιήστε τα στοιχεία του λογαριασμού Django.",
  "COST DISTRIBUTION": "ΚΑΤΑΝΟΜΗ ΚΟΣΤΟΥΣ",
  "Each box shows the middle 50% of individual recorded amounts. Line = median; whiskers = minimum and maximum.": "Κάθε πλαίσιο δείχνει το μεσαίο 50% των ποσών. Γραμμή = διάμεσος, άκρα = ελάχιστο και μέγιστο.",
  "No departmental costs available.": "Δεν υπάρχουν διαθέσιμα κόστη τμημάτων.",
  "Total recorded amounts grouped by department.": "Σύνολο καταγεγραμμένων ποσών ανά τμήμα.",
  "No departmental amounts available.": "Δεν υπάρχουν διαθέσιμα ποσά τμημάτων.",
  "ACCOUNT BALANCES": "ΥΠΟΛΟΙΠΑ ΛΟΓΑΡΙΑΣΜΩΝ",
  "Totals by supplier": "Σύνολα ανά προμηθευτή",
  "Statement billing month": "Μήνας κατάστασης χρεώσεων",
  "Select the month before exporting a customer statement.": "Επιλέξτε μήνα πριν την εξαγωγή κατάστασης πελάτη.",
  "No matching accounts.": "Δεν βρέθηκαν λογαριασμοί.",
  "Supplier payments remain account-level.": "Οι πληρωμές προμηθευτών παραμένουν σε επίπεδο λογαριασμού.",
  "Service payments and invoice reimbursements are separate. Unmatched references do not settle either balance.": "Οι πληρωμές υπηρεσιών και οι εξοφλήσεις τιμολογίων είναι χωριστές. Οι μη αντιστοιχισμένες αναφορές δεν εξοφλούν κανένα υπόλοιπο.",
  "Negative balances are credits.": "Τα αρνητικά υπόλοιπα είναι πιστωτικά.",
  "Net account credit:": "Καθαρό πιστωτικό υπόλοιπο:",
  ". Credits are not included in the unpaid chart.": ". Τα πιστωτικά δεν περιλαμβάνονται στο γράφημα οφειλών.",
  "Supplier invoice costs by department": "Κόστη τιμολογίων προμηθευτών ανά τμήμα",
  "payment performance": "απόδοση πληρωμών",
  "Individual account charges, payments and outstanding balances.": "Χρεώσεις, πληρωμές και οφειλές ανά λογαριασμό.",
  "Customer charges by department": "Χρεώσεις πελατών ανά τμήμα",
  "Back": "Πίσω",
  "Work entry": "Καταχώριση εργασίας",
  "Select": "Επιλογή",
  "Add row": "Προσθήκη γραμμής",
  "Payment date": "Ημερομηνία πληρωμής",
  "Account charts include all payments; the customer invoice register separately shows explicitly referenced payments. Customer invoices attached to villas are treated as reimbursable; programs without start dates are excluded from historical totals.": "Τα γραφήματα λογαριασμών περιλαμβάνουν όλες τις πληρωμές. Το μητρώο τιμολογίων δείχνει χωριστά τις αντιστοιχισμένες πληρωμές. Τα τιμολόγια πελατών για κατοικίες θεωρούνται προς αποζημίωση. Προγράμματα χωρίς ημερομηνία έναρξης εξαιρούνται από τα ιστορικά σύνολα.",
  "Switch to": "Αλλαγή σε",
  "chart": "γράφημα",
  "Linked payments settle invoices; general payments remain at supplier account level.": "Οι συνδεδεμένες πληρωμές εξοφλούν τιμολόγια. Οι γενικές πληρωμές παραμένουν στον λογαριασμό προμηθευτή.",
  "The chart shows account-level payments and outstanding amounts, not invoice settlement status.": "Το γράφημα δείχνει πληρωμές και οφειλές λογαριασμών, όχι την εξόφληση τιμολογίων.",
  "Invoice costs by department": "Κόστη τιμολογίων ανά τμήμα",
  "INVOICE RECORDS": "ΚΑΤΑΧΩΡΙΣΕΙΣ ΤΙΜΟΛΟΓΙΩΝ",
  "Payment status is based on linked invoice payments.": "Η κατάσταση πληρωμής βασίζεται στις συνδεδεμένες πληρωμές τιμολογίων.",
  "Search invoices, customers, suppliers, villas...": "Αναζήτηση τιμολογίων, πελατών, προμηθευτών, κατοικιών...",
  "All customers": "Όλοι οι πελάτες",
  "INDIVIDUAL SUPPLIER CHARTS": "ΓΡΑΦΗΜΑΤΑ ΑΝΑ ΠΡΟΜΗΘΕΥΤΗ",
  "Invoice and payment performance by supplier": "Τιμολόγια και πληρωμές ανά προμηθευτή",
  "Each chart shows supplier-account payments and outstanding balances.": "Κάθε γράφημα δείχνει πληρωμές και οφειλές προμηθευτή.",
  "Invoiced:": "Τιμολογημένα:",
  "Paid:": "Εξοφλημένα:",
  "No matching supplier charts.": "Δεν βρέθηκαν γραφήματα προμηθευτών.",
  "Select a villa and valid date.": "Επιλέξτε κατοικία και έγκυρη ημερομηνία.",
  "Check date cannot be in the future.": "Η ημερομηνία ελέγχου δεν μπορεί να είναι μελλοντική.",
  "villas": "κατοικίες",
  "Dismiss success message": "Κλείσιμο μηνύματος επιτυχίας",
  "Water supply observations, leaks, pressure concerns, or follow-up actions...": "Παρατηρήσεις παροχής νερού, διαρροές, πίεση ή επόμενες ενέργειες...",
  "Describe the condition of the villa, maintenance issues, or recommended follow-up actions...": "Περιγράψτε την κατάσταση της κατοικίας, θέματα συντήρησης ή προτεινόμενες ενέργειες...",
  "Municipal meter and tank checks · newest first · 15 per page": "Έλεγχοι μετρητή και δεξαμενής · νεότεροι πρώτα · 15 ανά σελίδα",
  "measurements": "μετρήσεις",
  "Search villa, source, inspector, reading or notes...": "Αναζήτηση κατοικίας, πηγής, ελεγκτή, ένδειξης ή σημειώσεων...",
  "Search water measurement history": "Αναζήτηση ιστορικού μετρήσεων νερού",
  "Attachments": "Συνημμένα",
  "Loading measurement history...": "Φόρτωση ιστορικού μετρήσεων...",
  "All recorded inspections, newest first · 15 per page": "Όλοι οι έλεγχοι · νεότεροι πρώτα · 15 ανά σελίδα",
  "checks": "έλεγχοι",
  "Search villa, inspector, condition or notes...": "Αναζήτηση κατοικίας, ελεγκτή, κατάστασης ή σημειώσεων...",
  "Search house check history": "Αναζήτηση ιστορικού ελέγχων",
  "Loading inspection history...": "Φόρτωση ιστορικού ελέγχων...",
  "Critical": "Κρίσιμο",
  "Urgent": "Επείγον",
  "Important": "Σημαντικό",
  "Normal": "Κανονικό",
  "Email threshold reached": "Έφτασε το όριο ειδοποίησης email",
  "Within 1.5 × procedure days": "Εντός 1,5 × ημερών διαδικασίας",
  "PRIORITY DISTRIBUTION": "ΚΑΤΑΝΟΜΗ ΠΡΟΤΕΡΑΙΟΤΗΤΩΝ",
  "Pending workload": "Εκκρεμής φόρτος εργασίας",
  "Jobs": "Εργασίες",
  "No pending jobs to chart.": "Δεν υπάρχουν εκκρεμείς εργασίες.",
  "Search jobs": "Αναζήτηση εργασιών",
  "Loading reminders…": "Φόρτωση υπενθυμίσεων…",
  "Time remaining relative to notification window (": "Χρόνος που απομένει σε σχέση με το όριο ειδοποίησης (",
  "days)": "ημέρες)",
  "Remaining notification window": "Υπόλοιπο χρόνου ειδοποίησης",
  "Fuel expense": "Έξοδο καυσίμων",
  "No fuel expenses to chart.": "Δεν υπάρχουν έξοδα καυσίμων για το γράφημα.",
  "Loading fuel records…": "Φόρτωση καταχωρίσεων καυσίμων…",
  "Total fuel cost": "Συνολικό κόστος καυσίμων",
  "Selected records": "Επιλεγμένες καταχωρίσεις",
  "Fuel purchases": "Αγορές καυσίμων",
  "Recorded transactions": "Καταγεγραμμένες συναλλαγές",
  "With fuel expenses": "Με έξοδα καυσίμων",
  "Average purchase": "Μέση αγορά",
  "Cost per transaction": "Κόστος ανά συναλλαγή",
  "MONTHLY TREND": "ΜΗΝΙΑΙΑ ΤΑΣΗ",
  "Fuel expenses by month": "Έξοδα καυσίμων ανά μήνα",
  "Search employee, amount, date...": "Αναζήτηση εργαζομένου, ποσού, ημερομηνίας...",
  "Cost by employee": "Κόστος ανά εργαζόμενο",
  "Fuel type distribution": "Κατανομή τύπων καυσίμων",
  "No positive expenses to chart.": "Δεν υπάρχουν θετικά έξοδα για το γράφημα.",
  "Fuel expense records": "Καταχωρίσεις εξόδων καυσίμων",
  "Search employee, department, fuel, amount, date...": "Αναζήτηση εργαζομένου, τμήματος, καυσίμου, ποσού, ημερομηνίας...",
  "No matching fuel expenses.": "Δεν βρέθηκαν έξοδα καυσίμων.",
  "Showing": "Εμφάνιση",
  "Matching expenses:": "Αντίστοιχα έξοδα:",
  "PAROS KATOIKIA / STORAGE": "PAROS KATOIKIA / ΑΠΟΘΗΚΗ",
  "Properties registered in your database": "Κατοικίες καταχωρισμένες στη βάση δεδομένων",
  "Created": "Δημιουργήθηκε",
  "Customer details from Django": "Στοιχεία πελατών από το Django",
  "Email": "Email",
  "Phone": "Τηλέφωνο",
  "Read-only payments recorded in Django Admin": "Πληρωμές από το Django Admin μόνο για προβολή",
  "Supplier invoice costs, payments and outstanding balances": "Κόστη τιμολογίων, πληρωμές και οφειλές προμηθευτών",
  "Tax number": "ΑΦΜ",
  "Read-only supplier payments recorded in Django Admin": "Πληρωμές προμηθευτών από το Django Admin μόνο για προβολή",
  "Your employee records": "Καταχωρίσεις εργαζομένων",
  "Departments registered in your database": "Καταχωρισμένα τμήματα",
  "Services registered in your database": "Καταχωρισμένες υπηρεσίες",
  "Villa programs and their monthly prices": "Προγράμματα κατοικιών και μηνιαίες τιμές",
  "Supplier invoices from your database": "Τιμολόγια προμηθευτών από τη βάση δεδομένων",
  "Close menu": "Κλείσιμο μενού",
  "Toggle sidebar": "Εναλλαγή πλαϊνού μενού",
  "Some API sections could not be loaded.": "Ορισμένες ενότητες API δεν φορτώθηκαν.",
  "Loading records from Django...": "Φόρτωση καταχωρίσεων από το Django...",
  "Your villa management overview, bringing together operations, services and financial performance — all powered by your business data.": "Επισκόπηση διαχείρισης κατοικιών, εργασιών, υπηρεσιών και οικονομικής απόδοσης βάσει των επιχειρηματικών δεδομένων σας.",
  "Preparing business ZIP…": "Προετοιμασία επιχειρηματικού ZIP…",
  "Villas in your database": "Κατοικίες στη βάση δεδομένων",
  "Registered customers": "Καταχωρισμένοι πελάτες",
  "Employee records": "Καταχωρίσεις εργαζομένων",
  "Recorded work entries": "Καταγεγραμμένες εργασίες",
  "Work Revenue": "Έσοδα εργασιών",
  "Sum of recorded customer charges": "Σύνολο καταγεγραμμένων χρεώσεων πελατών",
  "Program Revenue": "Έσοδα προγραμμάτων",
  "Program fees for selected period": "Χρεώσεις προγραμμάτων επιλεγμένης περιόδου",
  "Recorded Costs": "Καταγεγραμμένα κόστη",
  "Revenue minus recorded costs": "Έσοδα μείον καταγεγραμμένα κόστη",
  "TOTAL FINANCIAL PERFORMANCE": "ΣΥΝΟΛΙΚΗ ΟΙΚΟΝΟΜΙΚΗ ΑΠΟΔΟΣΗ",
  "Totals": "Σύνολα",
  "By department": "Ανά τμήμα",
  "By villas": "Ανά κατοικία",
  "Company costs": "Εταιρικά κόστη",
  "Total revenue": "Συνολικά έσοδα",
  "No department work entries are available to chart yet.": "Δεν υπάρχουν ακόμη εργασίες ανά τμήμα για το γράφημα.",
  "No villas are available to chart yet.": "Δεν υπάρχουν ακόμη κατοικίες για το γράφημα.",
  "DATABASE SUMMARY": "ΣΥΝΟΨΗ ΒΑΣΗΣ ΔΕΔΟΜΕΝΩΝ",
  "Business records": "Επιχειρηματικές καταχωρίσεις",
  "Figures above are loaded from your Django API.": "Τα παραπάνω στοιχεία προέρχονται από το Django API.",
  "Recent work entries": "Πρόσφατες καταχωρίσεις εργασιών",
  "Switch the date used to sort work entries": "Αλλαγή ημερομηνίας ταξινόμησης εργασιών",
  "Sort:": "Ταξινόμηση:",
  "Created time": "Χρόνος δημιουργίας",
  "Work date": "Ημερομηνία εργασίας",
  "Compare villa revenue and recorded profit, with the highest-revenue properties first.": "Σύγκριση εσόδων και κέρδους κατοικιών, με τις υψηλότερες αποδόσεις πρώτα.",
  "Search villas by name or area...": "Αναζήτηση κατοικιών κατά όνομα ή περιοχή...",
  "Search villas table": "Αναζήτηση πίνακα κατοικιών",
  "No villas match your search.": "Δεν βρέθηκαν κατοικίες.",
  "INDIVIDUAL VILLA CHARTS": "ΓΡΑΦΗΜΑΤΑ ΑΝΑ ΚΑΤΟΙΚΙΑ",
  "Villa performance by revenue": "Απόδοση κατοικιών βάσει εσόδων",
  "Search villa charts by name...": "Αναζήτηση γραφημάτων κατοικιών κατά όνομα...",
  "Search villa charts": "Αναζήτηση γραφημάτων κατοικιών",
  "No villa charts match your search.": "Δεν βρέθηκαν γραφήματα κατοικιών.",
  "Revenue:": "Έσοδα:",
  "Expenses:": "Έξοδα:",
  "Compare department revenue and net operating profit, with the highest-revenue departments first.": "Σύγκριση εσόδων και καθαρού λειτουργικού κέρδους τμημάτων, με τα υψηλότερα έσοδα πρώτα.",
  "departments": "τμήματα",
  "Search departments...": "Αναζήτηση τμημάτων...",
  "Search departments table": "Αναζήτηση πίνακα τμημάτων",
  "No departments match your search.": "Δεν βρέθηκαν τμήματα.",
  "INDIVIDUAL DEPARTMENT CHARTS": "ΓΡΑΦΗΜΑΤΑ ΑΝΑ ΤΜΗΜΑ",
  "Department performance by revenue": "Απόδοση τμημάτων βάσει εσόδων",
  "Search department charts...": "Αναζήτηση γραφημάτων τμημάτων...",
  "Search department charts": "Αναζήτηση γραφημάτων τμημάτων",
  "No department charts match your search.": "Δεν βρέθηκαν γραφήματα τμημάτων.",
  "Compare revenue and gross profit generated by each service, with the highest-revenue services first.": "Σύγκριση εσόδων και μικτού κέρδους ανά υπηρεσία, με τα υψηλότερα έσοδα πρώτα.",
  "Review each employee's salary arrangement, customer revenue generated and net profit after recorded employee costs.": "Επισκόπηση αμοιβών, εσόδων πελατών και καθαρού κέρδους μετά τα κόστη κάθε εργαζομένου.",
  "Settings": "Ρυθμίσεις",
  "Your dashboard is connected to the Django API.": "Ο πίνακας ελέγχου συνδέεται με το Django API.",
  "Search records...": "Αναζήτηση καταχωρίσεων...",
  "No records have been added yet.": "Δεν έχουν προστεθεί καταχωρίσεις.",
  "Address": "Διεύθυνση",
  "Invoice number": "Αριθμός τιμολογίου",
  "Invoice date": "Ημερομηνία τιμολογίου",
  "Attachment": "Συνημμένο",
  "Company name": "Επωνυμία εταιρείας",
  "Company property": "Εταιρική κατοικία",
  "First name": "Όνομα",
  "Last name": "Επώνυμο",
  "Hourly": "Ωριαία",
  "Daily": "Ημερήσια",
  "Monthly salary": "Μηνιαίος μισθός",
  "Hourly rate": "Ωρομίσθιο",
  "Daily rate": "Ημερομίσθιο",
  "Hire date": "Ημερομηνία πρόσληψης",
  "Active": "Ενεργός",
  "Inactive": "Ανενεργός",
  "Add record": "Προσθήκη καταχώρισης",
  "Save": "Αποθήκευση",
  "Add Grouped Work Entries": "Ομαδική καταχώριση εργασιών",
  "Add Service Price": "Προσθήκη τιμής υπηρεσίας",
  "Add Department Cost": "Προσθήκη κόστους τμήματος",
  "Add IKA": "Προσθήκη ΙΚΑ",
  "Period": "Περίοδος",
  "Price": "Τιμή",
  "Quantity": "Ποσότητα",
  "Petrol": "Βενζίνη",
  "Diesel": "Πετρέλαιο",
  "Unleaded": "Αμόλυβδη",
  "Days": "Ημέρες",
  "days": "ημέρες",
  "days overdue": "ημέρες εκπρόθεσμα",
  "Email threshold reached — awaiting scheduled check": "Έφτασε το όριο email — αναμονή προγραμματισμένου ελέγχου",
  "Email threshold not reached": "Δεν έχει φτάσει το όριο email",
  "Last email:": "Τελευταίο email:",
"Compact table": "Συμπαγής πίνακας",
"Vertical cards": "Κάθετες κάρτες",
"Table display": "Προβολή πίνακα",
"ACTION REQUIRED": "ΑΠΑΙΤΕΙΤΑΙ ΕΝΕΡΓΕΙΑ",
"UP TO DATE": "ΕΝΗΜΕΡΩΜΕΝΑ",
"Houses to be checked": "Κατοικίες προς έλεγχο",
"Already checked houses": "Ελεγμένες κατοικίες",
"Search villa, customer or area...": "Αναζήτηση κατοικίας...",
"Overdue": "Εκπρόθεσμο",
"Never checked": "Χωρίς έλεγχο",
"Checked": "Ελεγμένο",
"Record check": "Καταχώριση ελέγχου",
"No houses match your search.": "Δεν βρέθηκαν κατοικίες.",
"Inspection date & time": "Ημερομηνία και ώρα ελέγχου",
"Full name of inspector": "Ονοματεπώνυμο ελεγκτή",
"Property condition": "Κατάσταση κατοικίας",
"Good condition": "Καλή κατάσταση",
"Needs attention": "Χρειάζεται προσοχή",
"Urgent issue": "Επείγον πρόβλημα",
"Measurement type": "Τύπος μέτρησης",
"Municipal meter": "Δημοτικός μετρητής",
"Water tank": "Δεξαμενή νερού",
"Both sources": "Και οι δύο πηγές",
"Municipal meter reading (litres)": "Ένδειξη δημοτικού μετρητή (λίτρα)",
"Visual tank level": "Οπτική στάθμη δεξαμενής",
"Full (100%)": "Πλήρης (100%)",
"Three quarters (75%)": "Τρία τέταρτα (75%)",
"Half (50%)": "Μισή (50%)",
"Quarter (25%)": "Ένα τέταρτο (25%)",
"Nearly empty": "Σχεδόν άδεια",
"Empty (0%)": "Άδεια (0%)",
"Unable to determine": "Αδυναμία εκτίμησης",
"Water measurement notes": "Σημειώσεις μέτρησης νερού",
"Inspection notes": "Σημειώσεις ελέγχου",
"(optional)": "(προαιρετικό)",
"Saving record...": "Αποθήκευση καταχώρισης...",
"Save measurement": "Αποθήκευση μέτρησης",
"Save house check": "Αποθήκευση ελέγχου",
"MEASUREMENT HISTORY": "ΙΣΤΟΡΙΚΟ ΜΕΤΡΗΣΕΩΝ",
"Last Water Measurements": "Τελευταίες μετρήσεις νερού",
"INSPECTION HISTORY": "ΙΣΤΟΡΙΚΟ ΕΛΕΓΧΩΝ",
"Last House Checks": "Τελευταίοι έλεγχοι κατοικιών",
"Enter the cumulative meter value, not consumption since last visit.": "Εισαγάγετε τη συνολική ένδειξη του μετρητή, όχι την κατανάλωση από την τελευταία επίσκεψη.",
"No tank is configured for this villa. Add one in Django Admin.": "Δεν έχει οριστεί δεξαμενή για αυτή την κατοικία.",
"Attachments will be saved with both readings.": "Τα αρχεία θα αποθηκευτούν και στις δύο μετρήσεις.",
"10 MiB / photo · 50 MiB / video": "10 MiB / φωτογραφία · 50 MiB / βίντεο",
"Mandatory at least once every 7 days.": "Υποχρεωτικά τουλάχιστον κάθε 7 ημέρες.",
"A municipal meter reading or tank level is sufficient; both can be recorded.": "Αρκεί η ένδειξη μετρητή ή η στάθμη δεξαμενής. Μπορούν να καταχωριστούν και τα δύο.",
"Record the villa condition independently from water measurements.": "Καταχωρίστε την κατάσταση κατοικίας ανεξάρτητα από τις μετρήσεις νερού.",
  "Storage data unavailable — total incomplete":"Μη διαθέσιμα στοιχεία αποθήκης — ελλιπές σύνολο",
  "Storage Manager":"Διαχείριση αποθήκης",
  "Storage & Archive":"Αποθήκευση & Αρχειοθέτηση",
  "Statement Emails":"Αποστολή Email",
  "Gift type":"Είδος δώρου", "Christmas gift":"Δώρο Χριστουγέννων", "Leave gift":"Δώρο Άδειας", "Easter gift":"Δώρο Πάσχα",
  "Add IKA Gift":"Προσθήκη δώρου ΙΚΑ", "IKA Gift / month":"Δώρο ΙΚΑ / μήνα", "Salary cost + IKA + gifts":"Μισθολογικό κόστος + ΙΚΑ + δώρα",
  "Service":"Υπηρεσία", "Payment details":"Στοιχεία πληρωμής", "Invoice summary":"Σύνοψη τιμολογίου", "After this payment":"Μετά την πληρωμή", "Choose receipt":"Επιλογή αποδεικτικού", "Back to payments":"Επιστροφή στις πληρωμές", "Select a party and invoice to see the balance.":"Επιλέξτε συναλλασσόμενο και τιμολόγιο για το υπόλοιπο.", "Register a service payment":"Καταχώριση πληρωμής υπηρεσίας", "Saving...":"Αποθήκευση...", "Payment exceeds outstanding balance":"Το ποσό υπερβαίνει το υπόλοιπο", "PDF or image":"PDF ή εικόνα",
  "Save payment":"Αποθήκευση πληρωμής", "Select invoice":"Επιλογή τιμολογίου", "No outstanding invoices":"Δεν υπάρχουν ανεξόφλητα τιμολόγια", "Invoice Payment":"Πληρωμή τιμολογίου", "Services & Programs":"Υπηρεσίες και προγράμματα",
  "Company invoice payment register": "Μητρώο εξόφλησης εταιρικών τιμολογίων",
  "Search invoice number or supplier": "Αναζήτηση αριθμού τιμολογίου ή προμηθευτή",
  "View receipt": "Προβολή αποδεικτικού",
  "All suppliers": "Όλοι οι προμηθευτές",
  "Partially paid": "Μερικώς εξοφλημένο",
  "Unavailable": "Μη διαθέσιμο",
  "This Month": "Αυτός ο μήνας", "This Year": "Αυτό το έτος", "Financial period": "Οικονομική περίοδος",
  "COMPANY": "ΕΤΑΙΡΕΙΑ", "CUSTOMERS": "ΠΕΛΑΤΕΣ", "OPERATIONS": "ΛΕΙΤΟΥΡΓΙΕΣ",
  "Company": "Εταιρεία", "Ownership": "Ιδιοκτησία", "Company Invoices": "Τιμολόγια εταιρείας", "Customer Invoices": "Τιμολόγια πελατών", "Payment status": "Κατάσταση πληρωμής",
  "Company Invoice Payments": "Πληρωμές τιμολογίων εταιρείας",
  "Customer Payments & Invoices": "Εισπράξεις & τιμολόγια πελατών",
  "Company Invoice Payments table": "Πίνακας πληρωμών τιμολογίων εταιρείας",
  "Customer Payments & Invoices table": "Πίνακας εισπράξεων πελατών",
  "All Invoices": "Όλα τα τιμολόγια",
  "Unpaid services": "Ανεξόφλητες υπηρεσίες",
  "Paid services": "Εξοφλημένες υπηρεσίες",
  "Unpaid invoices": "Ανεξόφλητα τιμολόγια",
  "Paid invoices": "Εξοφλημένα τιμολόγια",
  "charts": "γραφήματα",
  "Search supplier charts...": "Αναζήτηση γραφημάτων προμηθευτών...",
  "Search customer charts...": "Αναζήτηση γραφημάτων πελατών...",
  "Supplier Payments table": "Πίνακας πληρωμών προμηθευτών",
  "Customer Payments table": "Πίνακας εισπράξεων πελατών",
  "Only payments linked to an invoice are allocated. General payments remain at account level.": "Μόνο πληρωμές με αναφορά αριθμού τιμολογίου αντιστοιχίζονται σε τιμολόγια. Οι γενικές πληρωμές παραμένουν στον λογαριασμό.",
  "Account-level payments and outstanding balances, sorted by total paid.": "Πληρωμές και ανεξόφλητα υπόλοιπα ανά λογαριασμό, κατά σύνολο πληρωμών.",
  "Switch to bar charts": "Προβολή ραβδογραμμάτων",
  "Switch to pie charts": "Προβολή κυκλικών γραφημάτων",
  "Switch to bar chart": "Προβολή ραβδογράμματος",
  "Switch to pie chart": "Προβολή κυκλικού γραφήματος",
  "Search payments, names, references...": "Αναζήτηση πληρωμών, ονομάτων, αναφορών...",
  "Search invoice number, customer, villa or supplier": "Αναζήτηση αριθμού τιμολογίου, πελάτη, κατοικίας ή προμηθευτή",
  "No matching charts.": "Δεν βρέθηκαν αντίστοιχα γραφήματα.",
  "No matching payments.": "Δεν βρέθηκαν αντίστοιχες πληρωμές.",
  "No matching invoices.": "Δεν βρέθηκαν αντίστοιχα τιμολόγια.",
  "All": "Όλα",
  "Ambiguous reference": "Ασαφής αναφορά",
  "Payments / receipts": "Πληρωμές / αποδεικτικά",
  "Allocated payments": "Αντιστοιχισμένες πληρωμές",
  "Invoiced": "Τιμολογημένα",
  "Customer invoice payment register": "Μητρώο εξόφλησης τιμολογίων πελατών",
  "Receipt": "Αποδεικτικό πληρωμής",
  "Invoice reference": "Αναφορά τιμολογίου",
  "Payment type": "Τύπος πληρωμής",
  "Payment performance by supplier": "Πληρωμές ανά προμηθευτή",
  "Payment performance by customer": "Πληρωμές ανά πελάτη",
  "INDIVIDUAL ACCOUNT CHARTS": "ΓΡΑΦΗΜΑΤΑ ΑΝΑ ΛΟΓΑΡΙΑΣΜΟ",
  "PAYMENT RECORDS": "ΚΑΤΑΧΩΡΙΣΕΙΣ ΠΛΗΡΩΜΩΝ",
  "Paid vs outstanding": "Εξοφλημένα και ανεξόφλητα υπόλοιπα",
  "Paid vs unpaid": "Εξοφλημένα και ανεξόφλητα",
  "Total outstanding": "Συνολικό ανεξόφλητο υπόλοιπο",
  "Unmatched payments": "Μη αντιστοιχισμένες πληρωμές",
  "Invoice paid": "Εξοφλήσεις τιμολογίων",
  "Invoice charges": "Χρεώσεις τιμολογίων",
  "Service paid": "Εξοφλήσεις υπηρεσιών",
  "Service charges": "Χρεώσεις υπηρεσιών",
  "Total charges": "Σύνολο χρεώσεων",
  "Credit": "Πίστωση",
  "Charged": "Χρεώσεις",
  "Unmatched": "Μη αντιστοιχισμένες πληρωμές",
  "Invoice balance": "Υπόλοιπο τιμολογίων",
  "Invoice Outstanding": "Υπόλοιπο τιμολογίων",
  "Service balance": "Υπόλοιπο υπηρεσιών",
  "Invoice reimbursements": "Εξοφλήσεις τιμολογίων",
  "Services & subscriptions": "Υπηρεσίες & συνδρομές",
  "Unpaid": "Ανεξόφλητα",
  "Customer statement": "Μηνιαία κατάσταση πελάτη",
  "Download PDF": "Λήψη PDF",
  "Download ZIP": "Λήψη ZIP",
  "Preview": "Προεπισκόπηση",
  "Preview PDF": "Προεπισκόπηση PDF",
  "Preview Excel": "Προεπισκόπηση Excel",
  "Download Excel": "Λήψη Excel",
  "Close preview": "Κλείσιμο προεπισκόπησης",
  "Group by": "Ομαδοποίηση κατά",
  "No grouping": "Χωρίς ομαδοποίηση",
  "Month": "Μήνας",
  "Rows per page": "Γραμμές ανά σελίδα",
  "Page": "Σελίδα",
  "of": "από",
  "records": "καταχωρίσεις",
  "DATABASE RECORDS": "ΚΑΤΑΧΩΡΙΣΕΙΣ ΒΑΣΗΣ",
  "No work entries match your search.": "Δεν βρέθηκαν εργασίες.",
  "Recorded work and charges from Django": "Καταγεγραμμένες εργασίες και χρεώσεις",

  "Overview": "Επισκόπηση",
  "Important Jobs": "Σημαντικές εργασίες",
  "Villas": "Κατοικίες",
  "House Checks": "Έλεγχοι κατοικιών",
  "Water Measurements": "Μετρήσεις νερού",
  "Customers": "Πελάτες",
  "Customer Payments": "Εισπράξεις πελατών",
  "Suppliers": "Προμηθευτές",
  "Supplier Payments": "Πληρωμές προμηθευτών",
  "Employees": "Εργαζόμενοι",
  "Employee Attendance": "Παρουσιολόγιο",
  "Company Gas": "Καύσιμα εταιρείας",
  "Departments": "Τμήματα",
  "Services": "Υπηρεσίες",
  "Work Entries": "Καταχωρίσεις εργασιών",
  "Programs": "Προγράμματα",
  "Invoices": "Τιμολόγια",
  "Add Villa": "Προσθήκη κατοικίας",
  "Add Customer": "Προσθήκη πελάτη",
  "Add Supplier": "Προσθήκη προμηθευτή",
  "Add Employee": "Προσθήκη εργαζομένου",
  "Add Department": "Προσθήκη τμήματος",
  "Add Service": "Προσθήκη υπηρεσίας",
  "Add Work Entry": "Καταχώριση εργασίας",
  "Add Program": "Προσθήκη προγράμματος",
  "Add Invoice": "Προσθήκη τιμολογίου",
  "Add Customer Payment": "Καταχώριση είσπραξης",
  "Add Supplier Payment": "Καταχώριση πληρωμής",
  "Add Fuel Expense": "Καταχώριση καυσίμων",
  "Add Job": "Προσθήκη εργασίας",
  "Add House Check": "Καταχώριση ελέγχου",
  "Add Measurement": "Καταχώριση μέτρησης",
  "Refresh data": "Ανανέωση δεδομένων",
  "Refresh": "Ανανέωση",
  "Sign out": "Αποσύνδεση",
  "Django API connected": "Σύνδεση με Django API",
  "Open menu": "Άνοιγμα μενού",
  "Data Analytics": "Ανάλυση δεδομένων",
  "Revenue": "Έσοδα",
  "Expenses": "Έξοδα",
  "Gross profit": "Μικτό κέρδος",
  "Gross margin": "Μικτό περιθώριο",
  "Reimbursable invoices": "Τιμολόγια προς αποζημίωση",
  "Employee work costs + company invoices": "Κόστος εργασίας + εταιρικά τιμολόγια",
  "Employee work costs + company invoices + fuel + IKA + gifts + department costs": "Κόστος εργασίας + εταιρικά τιμολόγια + καύσιμα + ΙΚΑ + δώρα + έξοδα τμημάτων",
  "Fuel or IKA/gift costs unavailable — total incomplete": "Μη διαθέσιμο κόστος καυσίμων — ελλιπές σύνολο",
  "Employee cost": "Κόστος εργαζομένων",
  "Date": "Ημερομηνία",
  "Amount": "Ποσό",
  "Invoice": "Τιμολόγιο",
  "Supplier": "Προμηθευτής",
  "Customer": "Πελάτης",
  "Department": "Τμήμα",
  "Villa": "Κατοικία",
  "Employee": "Εργαζόμενος",
  "Service": "Υπηρεσία",
  "Hours": "Ώρες",
  "Notes": "Σημειώσεις",
  "Description": "Περιγραφή",
  "Name": "Όνομα",
  "Area": "Περιοχή",
  "Status": "Κατάσταση",
  "Action": "Ενέργεια",
  "Reference": "Αναφορά",
  "Charges": "Χρεώσεις",
  "Paid": "Εξοφλημένα",
  "Outstanding": "Υπόλοιπο",
  "Unpaid balance": "Ανεξόφλητο υπόλοιπο",
  "Credit balance": "Πιστωτικό υπόλοιπο",
  "Unpaid / credit": "Οφειλή / πίστωση",
  "Department breakdown": "Ανάλυση ανά τμήμα",
  "Export data": "Εξαγωγή δεδομένων",
  "Export data ZIP": "Εξαγωγή δεδομένων ZIP",
  "Total invoiced": "Σύνολο τιμολογίων",
  "Total payments": "Σύνολο πληρωμών",
  "Payment records": "Καταχωρίσεις πληρωμών",
  "Average payment": "Μέση πληρωμή",
  "Supplier invoices": "Τιμολόγια προμηθευτών",
  "Customer charges": "Χρεώσεις πελατών",
  "Supplier payments": "Πληρωμές προμηθευτών",
  "Customer payments": "Εισπράξεις πελατών",
  "Customer statistics": "Στατιστικά πελατών",
  "Supplier statistics": "Στατιστικά προμηθευτών",
  "Salary": "Μισθός",
  "Hourly Wage": "Ωρομίσθιο",
  "Social Security Contributions / month": "Ασφαλιστικές εισφορές / μήνα",
  "Total Revenue": "Συνολικά έσοδα",
  "IKA / month": "ΙΚΑ / μήνα",
  "Salary type": "Τύπος αμοιβής",
  "Service type": "Τύπος υπηρεσίας",
  "Revenue earned": "Παραγόμενα έσοδα",
  "Total revenue & net profit": "Συνολικά έσοδα και καθαρό κέρδος",
  "Net profit": "Καθαρό κέρδος",
  "Salary cost + IKA + gifts + fuel": "Μισθολογικό κόστος + ΙΚΑ + δώρα + καύσιμα",
  "Salary, revenue earned & net profit": "Μισθός, έσοδα και καθαρό κέρδος",
  "Net operating profit": "Καθαρό λειτουργικό κέρδος",
  "Villa revenue & recorded profit": "Έσοδα και κέρδος βάσει καταχωρίσεων κατοικιών",
  "Gross earned": "Μικτές αποδοχές",
  "Subscription revenue": "Έσοδα συνδρομών",
  "Direct work revenue": "Έσοδα επιπλέον εργασιών",
  "Employee financial data incomplete": "Ελλιπή οικονομικά στοιχεία εργαζομένων",
  "Salary cost + IKA": "Μισθολογικό κόστος + ΙΚΑ",
  "Recorded salary cost": "Καταγεγραμμένο μισθολογικό κόστος",
  "Program": "Πρόγραμμα",
  "Monthly price": "Μηνιαία τιμή",
  "Start date": "Ημερομηνία έναρξης",
  "End date": "Ημερομηνία λήξης",
  "Customer charge": "Χρέωση πελάτη",
  "Villa name": "Όνομα κατοικίας",
  "Total villas": "Σύνολο κατοικιών",
  "Registered Villas": "Καταχωρισμένες κατοικίες",
  "Need checking": "Χρειάζονται έλεγχο",
  "Already checked": "Ελεγμένες",
  "Last check": "Τελευταίος έλεγχος",
  "Next due": "Επόμενος έλεγχος",
  "Checked by": "Ελέγχθηκε από",
  "Condition": "Κατάσταση",
  "Inspection date": "Ημερομηνία ελέγχου",
  "Measurement date": "Ημερομηνία μέτρησης",
  "Source": "Πηγή",
  "Reading / level": "Ένδειξη / στάθμη",
  "Select a villa": "Επιλέξτε κατοικία",
  "Select a water tank": "Επιλέξτε δεξαμενή",
  "Select customer": "Επιλέξτε πελάτη",
  "Water Measurement Program": "Πρόγραμμα μετρήσεων νερού",
  "House Checking Program": "Πρόγραμμα ελέγχων κατοικιών",
  "water measurement": "μέτρηση νερού",
  "house check": "έλεγχος κατοικίας",
  "Record": "Καταχώριση",
  "Record saved successfully": "Η καταχώριση αποθηκεύτηκε επιτυχώς",
  "Loading inspection status...": "Φόρτωση κατάστασης ελέγχων...",
  "Pending jobs": "Εκκρεμείς εργασίες",
  "Completed": "Ολοκληρωμένες",
  "Critical / overdue": "Κρίσιμες / εκπρόθεσμες",
  "Deadline": "Προθεσμία",
  "Procedure days": "Ημέρες διαδικασίας",
  "Procedure": "Διάρκεια διαδικασίας",
  "Recommended start": "Προτεινόμενη έναρξη",
  "Latest start": "Τελευταία δυνατή έναρξη",
  "Time remaining": "Χρόνος που απομένει",
  "Spare days": "Περιθώριο ημερών",
  "Edit job": "Επεξεργασία εργασίας",
  "New job": "Νέα εργασία",
  "Save job": "Αποθήκευση εργασίας",
  "Cancel": "Ακύρωση",
  "Edit": "Επεξεργασία",
  "Reopen job": "Επαναφορά εργασίας",
  "Mark completed": "Σήμανση ως ολοκληρωμένη",
  "Pending duties": "Εκκρεμείς εργασίες",
  "Completed duties": "Ολοκληρωμένες εργασίες",
  "No matching jobs.": "Δεν βρέθηκαν εργασίες.",
  "Fuel": "Καύσιμο",
  "Fuel type": "Τύπος καυσίμου",
  "Month": "Μήνας",
  "All employees": "Όλοι οι εργαζόμενοι",
  "All fuels": "Όλα τα καύσιμα",
  "Clear filters": "Καθαρισμός φίλτρων",
  "Rows per page": "Γραμμές ανά σελίδα",
  "Open PDF ↗": "Άνοιγμα PDF ↗",
  "Invalid invoice link": "Μη έγκυρος σύνδεσμος τιμολογίου",
  "Previous": "Προηγούμενη",
  "Next": "Επόμενη",
  "Monthly": "Μηνιαία",
  "Yearly": "Ετήσια",
  "Search employee, villa, department or date...": "Αναζήτηση εργαζομένου, κατοικίας, τμήματος ή ημερομηνίας...",
  "Click to group or ungroup": "Πατήστε για ομαδοποίηση ή κατάργηση ομαδοποίησης",
  "Search work entries...": "Αναζήτηση εργασιών...",
  "Search customer or job...": "Αναζήτηση πελάτη ή εργασίας...",
  "Search customer or villa...": "Αναζήτηση πελάτη ή κατοικίας...",
  "Search customer, villa or job...": "Αναζήτηση πελάτη, κατοικίας ή εργασίας...",
  "Search employees, departments or salary type...": "Αναζήτηση εργαζομένων, τμημάτων ή τύπου αμοιβής...",
  "Search employee charts...": "Αναζήτηση γραφημάτων εργαζομένων...",
  "Search services or departments...": "Αναζήτηση υπηρεσιών ή τμημάτων...",
  "Search service charts...": "Αναζήτηση γραφημάτων υπηρεσιών...",
  "PROPERTY PERFORMANCE": "ΑΠΟΔΟΣΗ ΚΑΤΟΙΚΙΩΝ",
  "DEPARTMENT PERFORMANCE": "ΑΠΟΔΟΣΗ ΤΜΗΜΑΤΩΝ",
  "SERVICE PERFORMANCE": "ΑΠΟΔΟΣΗ ΥΠΗΡΕΣΙΩΝ",
  "EMPLOYEE PERFORMANCE": "ΑΠΟΔΟΣΗ ΕΡΓΑΖΟΜΕΝΩΝ",
  "PROPERTY OPERATIONS": "ΔΙΑΧΕΙΡΙΣΗ ΚΑΤΟΙΚΙΩΝ",
  "SUPPLIER INVOICE ANALYTICS": "ΑΝΑΛΥΣΗ ΤΙΜΟΛΟΓΙΩΝ ΠΡΟΜΗΘΕΥΤΩΝ",
  "PAYMENT STATISTICS": "ΣΤΑΤΙΣΤΙΚΑ ΠΛΗΡΩΜΩΝ",
  "SUPPLIER ACCOUNTS": "ΛΟΓΑΡΙΑΣΜΟΙ ΠΡΟΜΗΘΕΥΤΩΝ",
  "CUSTOMER ACCOUNTS": "ΛΟΓΑΡΙΑΣΜΟΙ ΠΕΛΑΤΩΝ",
  "PAYMENT STATUS": "ΚΑΤΑΣΤΑΣΗ ΠΛΗΡΩΜΩΝ",
  "VILLA FINANCIAL SUMMARY": "ΟΙΚΟΝΟΜΙΚΗ ΣΥΝΟΨΗ ΚΑΤΟΙΚΙΩΝ",
  "DEPARTMENT FINANCIAL SUMMARY": "ΟΙΚΟΝΟΜΙΚΗ ΣΥΝΟΨΗ ΤΜΗΜΑΤΩΝ",
  "SERVICE FINANCIAL SUMMARY": "ΟΙΚΟΝΟΜΙΚΗ ΣΥΝΟΨΗ ΥΠΗΡΕΣΙΩΝ",
  "EMPLOYEE EARNINGS SUMMARY": "ΣΥΝΟΨΗ ΑΠΟΔΟΧΩΝ ΕΡΓΑΖΟΜΕΝΩΝ",
  "PAROS KATOIKIA DATABASE": "ΒΑΣΗ ΔΕΔΟΜΕΝΩΝ PAROS KATOIKIA",
  "OPERATIONS / DEADLINES": "ΕΡΓΑΣΙΕΣ / ΠΡΟΘΕΣΜΙΕΣ",
  "JOB REGISTER": "ΜΗΤΡΩΟ ΕΡΓΑΣΙΩΝ",
  "COMPANY EXPENSES / FUEL": "ΕΤΑΙΡΙΚΑ ΕΞΟΔΑ / ΚΑΥΣΙΜΑ",
  "Villa revenue & gross profit": "Έσοδα και μικτό κέρδος κατοικιών",
  "Department revenue & net operating profit": "Έσοδα και καθαρό λειτουργικό κέρδος τμημάτων",
  "Service revenue & gross profit": "Έσοδα και μικτό κέρδος υπηρεσιών",
  "Salary, revenue earned & gross earned": "Μισθός, έσοδα και μικτές αποδοχές",
  "Supplier payments vs outstanding": "Πληρωμές προμηθευτών και οφειλές",
  "Fuel expenses paid by the company for employees.": "Έξοδα καυσίμων εργαζομένων που πληρώνει η εταιρεία.",
  "Plan ahead, track urgency and complete your duties.": "Προγραμματίστε και παρακολουθήστε τις εκκρεμείς εργασίες.",
  "Invoice totals, departmental costs, supplier balances and individual charts.": "Σύνολα τιμολογίων, έξοδα τμημάτων, υπόλοιπα προμηθευτών και γραφήματα.",
  "Recorded charges, payments, outstanding balances and cost distributions by department.": "Χρεώσεις, πληρωμές, υπόλοιπα και κατανομή κόστους ανά τμήμα.",
  "Recorded payments, outstanding account balances and individual payment charts.": "Καταγεγραμμένες πληρωμές, υπόλοιπα και γραφήματα πληρωμών.",
  "Total recorded": "Σύνολο καταχωρίσεων",
  "Payments recorded": "Καταγεγραμμένες πληρωμές",
  "Charges minus payments": "Χρεώσεις μείον πληρωμές",
  "Accounts": "Λογαριασμοί",
  "Transactions": "Συναλλαγές",
  "Per transaction": "Ανά συναλλαγή",
  "All recorded payments": "Όλες οι καταγεγραμμένες πληρωμές",
  "Unpaid across accounts": "Ανεξόφλητα όλων των λογαριασμών",
  "All invoice records": "Όλες οι καταχωρίσεις τιμολογίων",
  "Recorded through today": "Καταχωρίσεις έως σήμερα",
  "Positive supplier balances": "Θετικά υπόλοιπα προμηθευτών",
  "Managed properties": "Διαχειριζόμενες κατοικίες",
  "Overdue or never checked": "Εκπρόθεσμες ή χωρίς έλεγχο",
  "Within the last 7 days": "Εντός των τελευταίων 7 ημερών",
  "All open duties": "Όλες οι εκκρεμότητες",
  "Immediate attention": "Άμεση προσοχή",
  "Job history": "Ιστορικό εργασιών",
  "Sign in": "Σύνδεση",
  "Username": "Όνομα χρήστη",
  "Password": "Κωδικός πρόσβασης",
  "Villa Management": "Διαχείριση κατοικιών"
};
function tr(value) { return uiLanguage === "el" && typeof value === "string" ? (greek[value] || greek[value.trim()] || value) : value; }
function saveFeedbackStart() {
  return toast.loading(uiLanguage === "el" ? "Αποθήκευση σε εξέλιξη…" : "Saving your record…", {description: uiLanguage === "el" ? "Παρακαλώ περιμένετε." : "Please wait while your data is submitted."});
}
function saveFeedbackSuccess(id) {
 window.dispatchEvent(new Event("pk-record-saved"));
  toast.success(uiLanguage === "el" ? "Η καταχώριση αποθηκεύτηκε επιτυχώς!" : "Record saved successfully!", {id, duration: 4500});
  requestAnimationFrame(() => window.scrollTo({top: 0, behavior: "smooth"}));
}
function saveFeedbackError(id, error) {
  toast.error(uiLanguage === "el" ? "Η αποθήκευση απέτυχε" : "Unable to save record", {id, duration: 12000, description: String(error?.message || error || (uiLanguage === "el" ? "Άγνωστο σφάλμα" : "Unknown error"))});
}

const addModels = {
  villas: ["house", "Add Villa"], customers: ["customer", "Add Customer"],
  suppliers: ["supplier", "Add Supplier"], employees: ["employee", "Add Employee"],
  departments: ["department", "Add Department"], services: ["servicecategory", "Add Service"],
  companyInvoices: ["invoice", "Add Invoice"], customerInvoices: ["invoice", "Add Invoice"], workEntries: ["workentry", "Add Work Entry"], invoices: ["invoice", "Add Invoice"],
  customerPayments: ["customerpayment", "Add Customer Payment"], supplierPayments: ["supplierpayment", "Add Supplier Payment"],
  companyGas: ["company_gas", "Add Fuel Expense"], groupedWork: ["workentry", "Add Grouped Work Entries"], servicePrices: ["villaserviceprice", "Add Service Price"], departmentCosts: ["departmentcost", "Add Department Cost"], ika: ["ika", "Add IKA"], ikaGifts: ["ikagift", "Add IKA Gift"], programs: ["house", "Add Program"]
};
const EntryContext = createContext(null);
function AddRecord({page}) {
  const open=useContext(EntryContext); const entry=addModels[page];
  if (!entry) return null;
  if (page === "villas") {
    const href = new URL("/admin/core/house/add/", new URL(API_URL, window.location.origin).origin).href;
    return <div style={{display:"flex",gap:8,flexWrap:"wrap"}}><a className="refresh-button" href={href} target="_blank" rel="noopener noreferrer" style={{textDecoration:"none"}}>+ {tr(entry[1])}</a>{open&&<><button className="refresh-button" onClick={()=>open("constructionNew")}>+ {tr("Add Construction Work")}</button><button className="refresh-button" onClick={()=>open("constructionList")}>{tr("Construction Work")}</button></>}</div>;
  }
  if (!open) return null;
  return <button type="button" className="refresh-button" onClick={()=>open(page)}>+ {tr(entry[1])}</button>;
}
function InvoiceLink({record}) {
  const label = record.invoice_number || "—";
  if (!record.attachment) return label;
  try {
    const url = new URL(record.attachment, new URL(API_URL, window.location.origin).origin + "/");
    if (!["http:", "https:"].includes(url.protocol)) return label;
    return <a href={url.href} target="_blank" rel="noopener noreferrer">{label} ↗</a>;
  } catch { return label; }
}

const ENDPOINTS = {
  villaSummaries: "/villa-financial-summaries/?period_type=monthly",
  departmentSummaries: "/department-financial-summaries/?period_type=monthly",
  villas: "/villas/",
  customers: "/customers/",
  employees: "/employees/",
  employeeGroups: "/employee-groups/",
  groupedVillas: "/grouped-villas/",
  departments: "/departments/",
  services: "/services/",
  workEntries: "/work-entries/",
  programs: "/programs/",
  invoices: "/invoices/",
  ledgerInvoices: "/invoices/?scope=supplier-ledger",
  ledgerPayments: "/supplier-payments/?scope=supplier-ledger",
  companyGas: "/company-gas/",
  ika: "/ika/", ikaGifts: "/ika-gifts/",
  servicePrices: "/service-prices/",
  departmentCosts: "/department-costs/",
  suppliers: "/suppliers/",
  supplierPayments: "/supplier-payments/",
  customerPayments: "/customer-payments/",
};

const navigation = [
  { id: "projections", label: "Financial Projections", icon: ChartNoAxesCombined },
  { id: "invoices", label: "All Invoices", icon: FileText, group: "COMPANY" },
  { id: "supplierPayments", label: "Supplier Payments", icon: CreditCard },
  { id: "companyGas", label: "Company Gas", icon: Truck },
  { id: "storage", label: "Storage Manager", icon: ClipboardList },
  { id: "monthlyArchive", label: "Storage & Archive", icon: HardDrive },
  { id: "customers", label: "Customers", icon: Users, group: "CUSTOMERS" },
  { id: "customerProfile", label: "Customer Profile", icon: Users },
  { id: "statementEmails", label: "Statement Emails", icon: Mail },
  { id: "villas", label: "Villas", icon: Building2 },
  { id: "groupedVillas", label: "Communal expenses", icon: Building2 },
  { id: "customerPayments", label: "Customer Payments", icon: Wallet },
  { id: "importantJobs", label: "Important Jobs", icon: Bell, group: "OPERATIONS" },
  { id: "houseChecks", label: "House Checks", icon: ClipboardCheck },
  { id: "waterMeasurements", label: "Water Measurements", icon: Droplets },
  { id: "poolMaintenance", label: "Pool Maintenance", icon: Droplets },
  { id: "employees", label: "Employees", icon: UserRound },
  { id: "attendance", label: "Employee Attendance", icon: ClipboardCheck },
  { id: "departments", label: "Departments", icon: BriefcaseBusiness },
  { id: "services", label: "Services", icon: Sprout },
  { id: "workEntries", label: "Work Entries", icon: ClipboardList },
  { id: "suppliers", label: "Suppliers", icon: Truck },
];

const emptyData = {
  villaSummaries: [], departmentSummaries: [],
  villas: [], groupedVillas: [], customers: [], employees: [], departments: [],
  services: [], workEntries: [], programs: [], invoices: [],
  servicePrices: [], departmentCosts: [], companyGas: [], ika: [], ikaGifts: [],
  suppliers: [], supplierPayments: [], customerPayments: [], ledgerInvoices: [], ledgerPayments: [],
};


function VisitFilePreview({file, disabled, onRemove}) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const objectUrl = URL.createObjectURL(file);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file]);
  const video = /\.(mp4|mov|webm)$/i.test(file.name);
  return <div style={{minWidth:0,border:"1px solid #dfe7ea",padding:8,borderRadius:8,display:"grid",gap:6}}>
    {url && (video ? <video src={url} controls preload="metadata" playsInline style={{width:"100%",maxHeight:160}}/> : <img src={url} alt={file.name} style={{width:"100%",maxHeight:160,objectFit:"contain"}}/>)}
    <small style={{overflowWrap:"anywhere"}}>{file.name} · {(file.size/1048576).toFixed(1)} MiB</small>
    <button type="button" className="refresh-button" disabled={disabled} onClick={onRemove}>{uiLanguage === "el" ? "Αφαίρεση" : "Remove"}</button>
  </div>;
}

function VisitMediaHistory({record}) {
  const files = [...(record.photo ? [{id:"legacy",file:record.photo,media_type:"photo"}] : []), ...(Array.isArray(record.attachments) ? record.attachments : [])];
  const links = files.flatMap((item,index) => {
    if (!item.file) return [];
    try {
      const url = new URL(item.file, new URL(API_URL, window.location.origin).origin + "/");
      if (!["http:","https:"].includes(url.protocol)) return [];
      return [{url:url.href,video:item.media_type === "video",key:`${item.id}-${index}`}];
    } catch { return []; }
  });
  if (!links.length) return "—";
  return <details><summary style={{cursor:"pointer"}}>{links.length} {uiLanguage === "el" ? "αρχεία" : "files"}</summary>
    <div style={{display:"grid",gap:8,paddingTop:8}}>{links.map((item,index) => <a key={item.key} href={item.url} target="_blank" rel="noopener noreferrer" className="text-teal-700 underline">{item.video ? (uiLanguage === "el" ? "Βίντεο" : "Video") : (uiLanguage === "el" ? "Φωτογραφία" : "Photo")} {index+1} ↗</a>)}</div>
  </details>;
}

function getArray(payload) {
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload?.results)) return payload.results;
  if (Array.isArray(payload?.data)) return payload.data;
  return [];
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function money(value) {
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 2,
  }).format(number(value));
}

function dateLabel(value) {
  if (!value) return "—";
  const iso = typeof value === "string" && /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (iso) return `${iso[3]}/${iso[2]}/${iso[1]}`;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return `${String(date.getDate()).padStart(2,"0")}/${String(date.getMonth()+1).padStart(2,"0")}/${date.getFullYear()}`;
}
function dateTimeLabel(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value ?? "—") : `${dateLabel(date)} ${String(date.getHours()).padStart(2,"0")}:${String(date.getMinutes()).padStart(2,"0")}`;
}

// Uses the computer's local date rather than UTC.
function getTodayLocalDate() {
  const today = new Date();

  const year = today.getFullYear();
  const month = String(today.getMonth() + 1).padStart(2, "0");
  const day = String(today.getDate()).padStart(2, "0");

  return `${year}-${month}-${day}`;
}

function getRelatedName(value, fallback = "—") {
  if (value && typeof value === "object") {
    return value.name || value.title || value.full_name ||
      [value.first_name, value.last_name].filter(Boolean).join(" ") || fallback;
  }
  return value ?? fallback;
}

// Programs provide house_name directly in the Django API.
function getVillaName(entry, villas) {
  if (entry.ownership === "company") return tr("Company");
  if (entry.house_name) return entry.house_name;

  const relation = entry.house ?? entry.villa;

  if (relation && typeof relation === "object") {
    return relation.name || "Villa";
  }

  const id = relation ?? entry.house_id ?? entry.villa_id;
  const villa = villas.find((item) => String(item.id) === String(id));

  return villa?.name || (id ? `Villa #${id}` : "—");
}

function getEmployeeName(entry) {
  // Work-entry API responses include employee_name even when employee is only an ID.
  if (entry.employee_name) return entry.employee_name;

  const employee = entry.employee;
  if (employee && typeof employee === "object") {
    return employee.full_name ||
      [employee.first_name, employee.last_name].filter(Boolean).join(" ") ||
      employee.name || "Employee";
  }
  return employee ? `Employee #${employee}` : "—";
}

function getServiceName(entry, services = []) {
  // Prefer the readable value supplied by the WorkEntry serializer.
  if (entry.service_name) return entry.service_name;

  const relation = entry.service;
  if (relation && typeof relation === "object") {
    return getRelatedName(relation);
  }

  const serviceId = relation ?? entry.service_id;
  const service = services.find((item) => String(item.id) === String(serviceId));
  return service?.name || (serviceId ? `Service #${serviceId}` : "—");
}

// Groups work-entry revenue and gross margin by service department.
function buildDepartmentChart(workEntries, services, departments) {
  const serviceMap = new Map(
    services.map((service) => [String(service.id), service])
  );

  const departmentMap = new Map(
    departments.map((department) => [String(department.id), department])
  );

  const totals = new Map();

  workEntries.forEach((entry) => {
    const serviceValue = entry.service;

    const serviceId =
      serviceValue && typeof serviceValue === "object"
        ? serviceValue.id
        : serviceValue;

    const service =
      serviceMap.get(String(serviceId)) ||
      (serviceValue && typeof serviceValue === "object"
        ? serviceValue
        : null);

    const departmentValue = service?.department;

    const departmentId =
      departmentValue && typeof departmentValue === "object"
        ? departmentValue.id
        : departmentValue;

    const department =
      (departmentId != null
        ? departmentMap.get(String(departmentId))
        : null) ||
      (departmentValue && typeof departmentValue === "object"
        ? departmentValue
        : null);

    const departmentName =
      service?.department_name ||
      department?.name ||
      (departmentId != null
        ? `Department #${departmentId}`
        : "Unassigned");

    const revenue = number(entry.customer_charge);
    const employeeCost = number(entry.employee_cost);

    const current = totals.get(departmentName) || {
      department: departmentName,
      revenue: 0,
      grossMargin: 0,
    };

    current.revenue += revenue;
    current.grossMargin += revenue - employeeCost;

    totals.set(departmentName, current);
  });

  return [...totals.values()].sort((a, b) => b.revenue - a.revenue);
}


// Builds department financial performance from work entries.
// Gross profit follows the existing department chart calculation:
// work-entry revenue minus employee work costs.
function buildDepartmentPerformance(departments, services, workEntries) {
  const serviceMap = new Map(
    services.map((service) => [String(service.id), service])
  );

  const departmentMap = new Map(
    departments.map((department) => [
      String(department.id),
      {
        id: department.id,
        department: department.name || `Department #${department.id}`,
        description: department.description || "",
        revenue: 0,
        expenses: 0,
        grossProfit: 0,
      },
    ])
  );

  const departmentNameMap = new Map(
    [...departmentMap.values()].map((item) => [
      item.department.toLowerCase(),
      item,
    ])
  );

  workEntries.forEach((entry) => {
    const serviceValue = entry.service;
    const serviceId =
      serviceValue && typeof serviceValue === "object"
        ? serviceValue.id
        : serviceValue;

    const service =
      serviceMap.get(String(serviceId)) ||
      (serviceValue && typeof serviceValue === "object" ? serviceValue : null);

    const departmentValue = service?.department;
    const departmentId =
      departmentValue && typeof departmentValue === "object"
        ? departmentValue.id
        : departmentValue;

    let current = departmentId != null
      ? departmentMap.get(String(departmentId))
      : null;

    if (!current && service?.department_name) {
      current = departmentNameMap.get(String(service.department_name).toLowerCase());
    }

    if (!current && departmentValue && typeof departmentValue === "object" && departmentValue.name) {
      current = departmentNameMap.get(String(departmentValue.name).toLowerCase());
    }

    if (!current && typeof departmentValue === "string") {
      current = departmentNameMap.get(departmentValue.toLowerCase());
    }

    if (!current) return;

    current.revenue += number(entry.customer_charge);
    current.expenses += number(entry.employee_cost);
  });

  return [...departmentMap.values()]
    .map((item) => ({
      ...item,
      grossProfit: item.revenue - item.expenses,
    }))
    .sort((a, b) => b.revenue - a.revenue);
}


// Builds service performance from the work entries assigned to each service.
// Gross profit = customer charges - recorded employee work costs.
function buildServicePerformance(services, workEntries, departments) {
  const departmentMap = new Map(
    departments.map((department) => [String(department.id), department.name])
  );

  const totals = new Map(
    services.map((service) => {
      const departmentValue = service.department;
      const departmentId =
        departmentValue && typeof departmentValue === "object"
          ? departmentValue.id
          : departmentValue;
      const departmentName =
        (departmentId != null ? departmentMap.get(String(departmentId)) : null) ||
        (departmentValue && typeof departmentValue === "object"
          ? departmentValue.name
          : null) ||
        (typeof departmentValue === "string" ? departmentValue : "—");

      return [String(service.id), {
        id: service.id,
        name: service.name || `Service #${service.id}`,
        department: departmentName,
        revenue: 0,
        expenses: 0,
        grossProfit: 0,
      }];
    })
  );

  workEntries.forEach((entry) => {
    const serviceValue = entry.service;
    const serviceId =
      serviceValue && typeof serviceValue === "object"
        ? serviceValue.id
        : serviceValue;
    const current = totals.get(String(serviceId));
    if (!current) return;

    current.revenue += number(entry.customer_charge);
    current.expenses += number(entry.employee_cost);
  });

  return [...totals.values()]
    .map((item) => ({
      ...item,
      grossProfit: item.revenue - item.expenses,
      searchText: [item.name, item.department].join(" ").toLowerCase(),
    }))
    .sort((a, b) => b.revenue - a.revenue);
}

// Attribute each villa/program/month fee once, in proportion to covered hours.
function allocateEmployeeSubscriptionRevenue(workEntries, programs, services, departments, villas) {
  const normalize = (value) => String(value ?? "").trim().toLowerCase();
  const types = new Map([
    ["basic property management", "bp"],
    ["garden maintenance (monthly)", "gardening"],
    ["pool maintenance (monthly)", "pool"],
  ]);
  const serviceMap = new Map(services.map(s => [String(s.id), s]));
  const departmentMap = new Map(departments.map(d => [String(d.id), d.name]));
  const internal = new Set(villas.filter(v => v.is_company_property).map(v => String(v.id)));
  const programMap = new Map();
  for (const p of programs) { const key = `${relationId(p.house)}|${p.program_type}`; if (!programMap.has(key)) programMap.set(key, []); programMap.get(key).push(p); }
  const groups = new Map();
  const today = getTodayLocalDate();
  for (const entry of workEntries) {
    if (entry.ownership !== "customer") continue;
    const date = entry.work_date;
    const hours = number(entry.hours);
    if (!date || date > today || hours <= 0 || (entry.is_special || number(entry.customer_charge) !== 0)) continue;
    const service = serviceMap.get(String(relationId(entry.service)));
    if (!service) continue;
    const type = types.get(normalize(service.name));
    if (!type || types.get(normalize(departmentMap.get(String(relationId(service.department))))) !== type) continue;
    const house = String(relationId(entry.house));
    if (internal.has(house)) continue;
    const program = (programMap.get(`${house}|${type}`) || []).find(p => (!p.start_date || date >= p.start_date) && (!p.end_date || date <= p.end_date));
    if (!program || (program.start_date && date < program.start_date) || (program.end_date && date > program.end_date)) continue;
    const employee = relationId(entry.employee);
    if (employee == null) continue;
    const key = `${house}|${type}|${date.slice(0, 7)}`;
    if (!groups.has(key)) groups.set(key, { cents: Math.round(number(program.price) * 100), hours: new Map() });
    const group = groups.get(key);
    const id = String(employee);
    group.hours.set(id, (group.hours.get(id) || 0) + hours);
  }
  const allocated = new Map();
  for (const { cents, hours } of groups.values()) {
    const total = [...hours.values()].reduce((sum, h) => sum + h, 0);
    let cumulative = 0, previous = 0;
    for (const [id, h] of [...hours.entries()].sort(([a], [b]) => a.localeCompare(b))) {
      cumulative += h;
      const current = Math.round(cents * cumulative / total);
      allocated.set(id, (allocated.get(id) || 0) + current - previous);
      previous = current;
    }
  }
  return allocated;
}

// Builds employee performance from their recorded work entries.
// Gross earned = direct work revenue + allocated subscription revenue - recorded employee work cost - accrued IKA.
function buildEmployeePerformance(employees, workEntries, departments, ikaRecords, programs, services, villas, fuelRecords = []) {
  const subscription = allocateEmployeeSubscriptionRevenue(workEntries, programs, services, departments, villas);
  const departmentMap = new Map(
    departments.map((department) => [String(department.id), department.name])
  );

  const totals = new Map(
    employees.map((employee) => {
      const departmentValue = employee.department;
      const departmentId =
        departmentValue && typeof departmentValue === "object"
          ? departmentValue.id
          : departmentValue;
      const departmentName =
        (departmentId != null ? departmentMap.get(String(departmentId)) : null) ||
        (departmentValue && typeof departmentValue === "object"
          ? departmentValue.name
          : null) ||
        (typeof departmentValue === "string" ? departmentValue : "—");

      const salaryType = employee.salary_type || "—";
      const salaryField = salaryType === "hourly"
        ? employee.hourly_rate
        : salaryType === "daily"
          ? employee.daily_rate
          : salaryType === "monthly"
            ? employee.monthly_salary
            : null;
      const salaryUnit = salaryType === "hourly"
        ? "/ hour"
        : salaryType === "daily"
          ? "/ day"
          : salaryType === "monthly"
            ? "/ month"
            : "";

      return [String(employee.id), {
        id: employee.id,
        name: [employee.first_name, employee.last_name].filter(Boolean).join(" ") ||
          employee.name || `Employee #${employee.id}`,
        department: departmentName,
        salaryType,
        hourlyWage: salaryField == null || salaryField === "" ? null : number(salaryField) / (salaryType === "monthly" ? 208 : salaryType === "daily" ? 8 : 1),
        salaryDisplay: salaryField === null || salaryField === undefined
          ? "—"
          : `${money(salaryField)} ${salaryUnit}`,
        subscriptionRevenue: (subscription.get(String(employee.id)) || 0) / 100,
        revenue: (subscription.get(String(employee.id)) || 0) / 100,
        expenses: 0,
        grossProfit: 0,
      }];
    })
  );

  workEntries.forEach((entry) => {
    const employeeValue = entry.employee;
    const employeeId =
      employeeValue && typeof employeeValue === "object"
        ? employeeValue.id
        : employeeValue;
    const current = totals.get(String(employeeId));
    if (!current) return;

    current.revenue += number(entry.customer_charge);
    current.expenses += number(entry.employee_cost);
  });

  ikaRecords.forEach((record) => {
    const current = totals.get(String(relationId(record.employee)));
    if (current) current.expenses += number(record.amount);
  });
  fuelRecords.forEach((record) => {
    const current = totals.get(String(relationId(record.employee)));
    if (current) current.expenses += number(record.price_total);
  });

  return [...totals.values()]
    .map((item) => ({
      ...item,
      grossProfit: item.revenue - item.expenses,
      searchText: [item.name, item.department, item.salaryType].join(" ").toLowerCase(),
    }))
    .sort((a, b) => b.revenue - a.revenue);
}

// Switchable financial chart used on the Villas, Employees, Departments and Services pages.
function FinancialBreakdownChart({ displayType, revenue, expenses, grossProfit, profitLabel = "Gross profit" }) {
  const pieData = [
    { name: tr(profitLabel), value: Math.max(0, number(grossProfit)), color: "#187e91" },
    { name: tr("Costs"), value: Math.max(0, number(expenses)), color: "#c65e61" },
  ];

  if (displayType === "pie") {
    return (
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie cornerRadius={5}
            data={pieData}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="50%"
            innerRadius="48%"
            outerRadius="76%"
            paddingAngle={3}
            stroke="none"
            label={({ percent }) => `${(percent * 100).toFixed(0)}%`}
            labelLine={false}
            labelStyle={{ fill: "#ffffff", fontSize: 11, fontWeight: 600 }}
          >
            {pieData.map((slice) => (
              <Cell key={slice.name} fill={slice.color} />
            ))}
          </Pie>
          <Tooltip formatter={(value) => money(value)} />
          <Legend wrapperStyle={{ fontSize: "10px" }} />
        </PieChart>
      </ResponsiveContainer>
    );
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={[
          { metric: tr("Revenue"), amount: revenue },
          { metric: tr("Costs"), amount: expenses },
          { metric: tr(profitLabel), amount: grossProfit },
        ]}
        margin={{ top: 8, right: 4, left: -18, bottom: 4 }}
      >
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#eee9df" />
        <XAxis dataKey="metric" tick={{ fill: "#8b887f", fontSize: 9 }} axisLine={false} tickLine={false} interval={0} />
        <YAxis
          tick={{ fill: "#8b887f", fontSize: 9 }}
          axisLine={false}
          tickLine={false}
          tickFormatter={(value) => new Intl.NumberFormat("en-GB", {
            notation: "compact",
            maximumFractionDigits: 1,
          }).format(value)}
        />
        <Tooltip formatter={(value) => money(value)} />
        <Bar dataKey="amount" name={tr("Amount")} radius={[8, 8, 2, 2]} maxBarSize={42}>{["#187e91", "#c65e61", number(grossProfit) < 0 ? "#c65e61" : "#238878"].map((color, i) => <Cell key={i} fill={color}/>)}</Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

// Shared searchable, paginated table and three-chart-per-row performance page.
function PerformancePage({
  eyebrow,
  title,
  subtitle,
  tableEyebrow,
  tableTitle,
  items,
  tableColumns,
  searchPlaceholder,
  chartSearchPlaceholder,
  revenueLabel = "Revenue",
  expenseLabel = "Expenses",
  grossLabel = "Gross profit",
  onRefresh,
}) {
  const [tableSearch, setTableSearch] = useState("");
  const [tablePage, setTablePage] = useState(1);
  const [chartSearch, setChartSearch] = useState("");
  const [chartPage, setChartPage] = useState(1);
  const [chartDisplay, setChartDisplay] = useState("bar");
  const tablePageSize = 10;
  const chartPageSize = 9;

  const filteredTable = useMemo(() => {
    const term = tableSearch.trim().toLowerCase();
    return term
      ? items.filter((item) => searchMatch(item.searchText, term))
      : items;
  }, [items, tableSearch]);

  const filteredCharts = useMemo(() => {
    const term = chartSearch.trim().toLowerCase();
    return term
      ? items.filter((item) => searchMatch(item.searchText, term))
      : items;
  }, [items, chartSearch]);

  const tableTotalPages = Math.max(1, Math.ceil(filteredTable.length / tablePageSize));
  const chartTotalPages = Math.max(1, Math.ceil(filteredCharts.length / chartPageSize));
  const paginatedTable = filteredTable.slice(
    (tablePage - 1) * tablePageSize,
    tablePage * tablePageSize
  );
  const paginatedCharts = filteredCharts.slice(
    (chartPage - 1) * chartPageSize,
    chartPage * chartPageSize
  );

  useEffect(() => {
    if (tablePage > tableTotalPages) setTablePage(tableTotalPages);
  }, [tablePage, tableTotalPages]);

  useEffect(() => {
    if (chartPage > chartTotalPages) setChartPage(chartTotalPages);
  }, [chartPage, chartTotalPages]);

  return (
    <>
      <div className="welcome-row">
        <div>
          <p className="eyebrow">{tr(eyebrow)}</p>
          <h1>{tr(title)}</h1>
          <p className="muted">{tr(subtitle)}</p>
        </div>
        {onRefresh && (
          <><AddRecord page={title === "Services" ? "services" : "employees"}/>{title!=="Services"&&<><AddRecord page="ika"/><AddRecord page="ikaGifts"/></>}</>
        )}
      </div>

      <section className="panel table-panel">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">{tr(tableEyebrow)}</p>
            <h2>{tr(tableTitle)}</h2>
          </div>
          <span className="record-count">{filteredTable.length} {tr("records")}</span>
        </div>

        <div className="search-box" style={{ maxWidth: "360px", marginBottom: "16px" }}>
          <Search size={17} />
          <input
            value={tableSearch}
            onChange={(event) => {
              setTableSearch(event.target.value);
              setTablePage(1);
            }}
            placeholder={tr(searchPlaceholder)}
            aria-label={`Search ${title.toLowerCase()} table`}
          />
        </div>

        {paginatedTable.length === 0 ? (
          <div className="empty-state">{tr("No records match your search.")}</div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>{tableColumns.map((column) => <th key={column.label}>{tr(column.label)}</th>)}</tr>
              </thead>
              <tbody>
                {paginatedTable.map((item) => (
                  <tr key={item.id}>
                    {tableColumns.map((column) => (
                      <td key={column.label}>
                        {column.render ? column.render(item) : (item[column.key] ?? "—")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <PaginationControls
          page={tablePage}
          totalPages={tableTotalPages}
          totalItems={filteredTable.length}
          onPageChange={setTablePage}
        />
      </section>

      <section className="panel" style={{ marginTop: "22px" }}>
        <div className="panel-heading">
          <div>
            <p className="eyebrow">{tr("INDIVIDUAL PERFORMANCE CHARTS")}</p>
            <h2>{tr(title)} {tr("performance by revenue")}</h2>
            <p className="muted" style={{ marginTop: "6px" }}>
              {tr("Ordered from highest revenue to lowest revenue.")}
            </p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
            <button
              type="button"
              className="refresh-button"
              onClick={() => setChartDisplay(chartDisplay === "bar" ? "pie" : "bar")}
              style={{ padding: "7px 10px", fontSize: "11px" }}
            >
              {chartDisplay === "bar" ? tr("Switch to pie charts") : tr("Switch to bar charts")}
            </button>
            <span className="record-count">{filteredCharts.length} {tr("charts")}</span>
          </div>
        </div>

        <div className="search-box" style={{ maxWidth: "360px", marginBottom: "18px" }}>
          <Search size={17} />
          <input
            value={chartSearch}
            onChange={(event) => {
              setChartSearch(event.target.value);
              setChartPage(1);
            }}
            placeholder={tr(chartSearchPlaceholder)}
            aria-label={`Search ${title.toLowerCase()} charts`}
          />
        </div>

        {paginatedCharts.length === 0 ? (
          <div className="empty-state">{tr("No charts match your search.")}</div>
        ) : (
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
              gap: "18px",
            }}
          >
            {paginatedCharts.map((item) => (
              <div
                key={item.id}
                style={{
                  minWidth: 0,
                  border: "1px solid #eee9df",
                  borderRadius: "12px",
                  padding: "14px 10px 8px",
                  background: "rgba(255,255,255,0.55)",
                }}
              >
                <h3 style={{ margin: "0 0 4px", fontSize: "14px", fontWeight: 600, color: "#3f493f" }}>
                  {item.name}
                </h3>
                <p className="muted" style={{ margin: "0 0 8px", fontSize: "11px" }}>
                  {tr(revenueLabel)}: {money(item.revenue)}
                </p>
                <div style={{ width: "100%", height: chartDisplay === "pie" ? "270px" : "190px" }}>
                  <FinancialBreakdownChart
                    displayType={chartDisplay}
                    revenue={item.revenue}
                    expenses={item.expenses}
                    grossProfit={item.grossProfit}
                    profitLabel={grossLabel}
                  />
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "6px", flexWrap: "wrap", fontSize: "10px", color: "#718477", padding: "2px 4px 4px" }}>
                  <span>{tr(expenseLabel)}: {money(item.expenses)}</span>
                  <strong>{tr(grossLabel)}: {money(item.grossProfit)}</strong>
                </div>
              </div>
            ))}
          </div>
        )}

        <PaginationControls
          page={chartPage}
          totalPages={chartTotalPages}
          totalItems={filteredCharts.length}
          onPageChange={setChartPage}
        />
      </section>
    </>
  );
}

// Ownership is authoritative; villa assignment is not a classification.
function isCompanyInvoice(invoice) { return invoice.ownership === "company"; }
function isCustomerInvoice(invoice) { return invoice.ownership === "customer"; }

// Builds total income, outcome and net result for every villa.
// Accrued monthly program fees through today, including ended programs.
function accruedProgramRevenue(program, villa, today = getTodayLocalDate(), periodStart = "0001-01-01") {
  if (!villa || villa.is_company_property) return 0;
  const originalStart = program.start_date || villa.created_at?.slice(0, 10);
  if (!originalStart) return 0;
  const start = originalStart > periodStart ? originalStart : periodStart;
  if (!start || start > today || (program.end_date && program.end_date < start)) return 0;
  const end = program.end_date && program.end_date < today ? program.end_date : today;
  const [sy, sm] = start.slice(0, 7).split("-").map(Number);
  const [ey, em] = end.slice(0, 7).split("-").map(Number);
  return number(program.price) * Math.max(0, (ey - sy) * 12 + em - sm + 1);
}

function buildVillaChart(villas, workEntries, programs, invoices, periodStart = "0001-01-01", materialMovements = []) {
  const today = getTodayLocalDate();

  const totals = new Map(
    villas.map((villa) => [
      String(villa.id),
      {
        id: villa.id,
        area: villa.area,
        villa: villa.name || `Villa #${villa.id}`,
        income: 0,
        outcome: 0,
        netResult: 0,
        reimbursableInvoices: 0,
      },
    ])
  );

  function getHouseId(item) {
    const house = item.house ?? item.villa;

    if (house && typeof house === "object") {
      return house.id;
    }

    return house ?? item.house_id ?? item.villa_id;
  }

  // Add work revenue and employee costs.
  workEntries.forEach((entry) => {
    const houseId = getHouseId(entry);
    const current = totals.get(String(houseId));

    if (!current) return;

    current.income += number(entry.customer_charge);
    current.outcome += number(entry.employee_cost);
  });

  // Add currently active program revenue.
  programs.forEach((program) => {
    const houseId = getHouseId(program);
    const current = totals.get(String(houseId));

    if (!current) return;

    current.income += accruedProgramRevenue(program, villas.find(v => String(v.id) === String(houseId)), today, periodStart);
  });

  for (const m of materialMovements) {
    const villa = villas.find(v => String(v.id) === String(relationId(m.house)));
    if (villa && !villa.is_company_property && villa.customer && m.kind === "issue" && m.sale_total != null && m.date >= periodStart && m.date <= today) totals.get(String(villa.id)).income += number(m.sale_total);
  }

  // Add invoices assigned to each villa.
  invoices.forEach((invoice) => {
    const houseId = getHouseId(invoice);
    const current = totals.get(String(houseId));

    if (!current) return;

    if (isCompanyInvoice(invoice, villas)) {
      current.outcome += number(invoice.amount);
    } else {
      current.reimbursableInvoices += number(invoice.amount);
    }
  });

  return [...totals.values()]
    .map((item) => ({
      ...item,
      netResult: item.income - item.outcome,
    }))
    .sort((a, b) => b.income - a.income);
}

function summaryVillas(data, start = "0001-01-01") {
  const end = getTodayLocalDate();
  const rows = new Map(data.villas.map(v => [String(v.id), {id:v.id, villa:v.name, area:v.area, customerSearch:villaSearchText(v,data), income:0, outcome:0, netResult:0, reimbursableInvoices:0}]));
  for (const r of data.villaSummaries) {
    if (r.period_type !== "monthly" || r.period_start < start || r.period_start > end) continue;
    const v = rows.get(String(relationId(r.house))); if (!v) continue;
    v.income += number(r.total_revenue); v.outcome += number(r.total_cost);
    v.netResult += number(r.gross_margin); v.reimbursableInvoices += number(r.invoice_expenses);
  }
  return [...rows.values()].sort((a,b)=>b.income-a.income);
}
function summaryDepartments(data, start = "0001-01-01") {
  const end = getTodayLocalDate();
  const rows = new Map(data.departments.map(d => [String(d.id), {id:d.id, department:d.name, description:d.description, revenue:0, expenses:0, grossProfit:0}]));
  for (const r of data.departmentSummaries) {
    if (r.house != null || r.period_type !== "monthly" || r.period_start < start || r.period_start > end) continue;
    const d = rows.get(String(relationId(r.department))); if (!d) continue;
    d.revenue += number(r.total_revenue); d.expenses += number(r.total_cost); d.grossProfit += number(r.gross_margin);
  }
  return [...rows.values()].sort((a,b)=>b.revenue-a.revenue);
}

function StatCard({ label, value, detail, icon: Icon }) {
  return (
    <div className="stat-card">
      <div className="stat-top">
        <span>{tr(label)}</span>
        <span className="stat-icon"><Icon size={19} /></span>
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-detail">{tr(detail)}</div>
    </div>
  );
}

function LoginScreen({ onLogin, loading, error }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  function submit(event) {
    event.preventDefault();
    onLogin(username, password);
  }

  return (
    <main className="login-page">
      <form className="login-card" onSubmit={submit}>
        <div className="brand-mark">PK</div>
        <p className="eyebrow">{tr("VILLA MANAGEMENT")}</p>
        <h1>PAROS KATOIKIA</h1>
        <p className="login-subtitle">
          {tr("Sign in to manage your properties and operations.")}
        </p>

        {error && <div className="error-message">{error}</div>}

        <label htmlFor="username">{tr("Username")}</label>
        <input
          id="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoComplete="username"
          required
        />

        <label htmlFor="password">{tr("Password")}</label>
        <input
          id="password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          required
        />

        <button className="primary-button login-button" disabled={loading}>
          {loading ? tr("Signing in...") : tr("Sign in")}
        </button>

        <p className="login-footnote">{tr("Use your Django account credentials.")}</p>
      </form>
    </main>
  );
}

function DataTable({
  title,
  columns,
  rows,
  totalCount = rows.length,
  searchValue,
  onSearchChange,
  searchPlaceholder = "Search records...",
  headerActions,
  emptyMessage = "No records have been added yet."
}) {
  return (
    <section className="panel table-panel">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">{tr("DATABASE RECORDS")}</p>
          <h2>{tr(title)}</h2>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
          {headerActions}
          <span className="record-count">{totalCount} {tr("records")}</span>
        </div>
      </div>

      {onSearchChange && (
        <div className="search-box" style={{ maxWidth: "360px", marginBottom: "16px" }}>
          <Search size={17} />
          <input
            value={searchValue}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder={tr(searchPlaceholder)}
            aria-label={tr(searchPlaceholder)}
          />
        </div>
      )}

      {rows.length === 0 ? (
        <div className="empty-state">{tr(emptyMessage)}</div>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column.label}>{tr(column.label)}</th>
                ))}
              </tr>
            </thead>

            <tbody>
              {rows.map((row, index) => (
                <tr key={row.id ?? index}>
                  {columns.map((column) => (
                    <td key={column.label}>
                      {column.render
                        ? column.render(row)
                        : (row[column.key] ?? "—")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}


function WorkEntryTable({ rows, columns, search, onSearchChange, data }) {
  const [groupBy, setGroupBy] = useState("none");
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const groupColumns = { Date: "date", Villa: "villa", Employee: "employee", Department: "department", Service: "service" };
  useEffect(() => { setPage(1); }, [search]);
  const groupName = (r) => {
    switch (groupBy) {
      case "villa": return getVillaName(r, data.villas);
      case "employee": return getEmployeeName(r);
      case "service": return getServiceName(r, data.services);
      case "department": return r.department_name || "—";
      case "date": return dateLabel(r.work_date);
      case "month": return r.work_date ? String(r.work_date).slice(0, 7) : "—";
      default: return "";
    }
  };
  const groups = new Map();
  rows.forEach(r => {
    const name = groupName(r);
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(r);
  });
  const ordered = [...groups.entries()].sort(([a], [b]) => a.localeCompare(b, uiLanguage === "el" ? "el" : "en", { numeric: true }));
  const flattened = ordered.flatMap(([name, items]) => items.map(row => ({ name, row, count: items.length })));
  const totalPages = Math.max(1, Math.ceil(flattened.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const visible = flattened.slice((safePage - 1) * pageSize, safePage * pageSize);
  return <section className="panel table-panel">
    <div className="panel-heading"><div><p className="eyebrow">{tr("DATABASE RECORDS")}</p><h2>{tr("Work Entries")}</h2></div><span className="record-count">{rows.length} {tr("records")}</span></div>
    <div style={{display:"flex", gap:12, flexWrap:"wrap", alignItems:"center", marginBottom:16}}>
      <div className="search-box" style={{maxWidth:360}}><Search size={17}/><input value={search} onChange={e => {onSearchChange(e.target.value); setPage(1);}} placeholder={tr("Search employee, villa, department or date...")} aria-label={tr("Search employee, villa, department or date...")}/></div>
    </div>
    {visible.length ? <div className="table-scroll"><table><thead><tr>{columns.map(c => <th key={c.label} scope="col">{groupColumns[c.label] ? <button type="button" aria-pressed={groupBy === groupColumns[c.label]} title={tr("Click to group or ungroup")} onClick={() => {setGroupBy(prev => prev === groupColumns[c.label] ? "none" : groupColumns[c.label]); setPage(1);}} style={{background:"transparent",border:0,padding:0,color:"inherit",font:"inherit",cursor:"pointer",textAlign:"left"}}>{tr(c.label)} {groupBy === groupColumns[c.label] ? "▼" : "↕"}</button> : tr(c.label)}</th>)}</tr></thead><tbody>
      {visible.flatMap(({name,row,count}, i) => [
        groupBy !== "none" && (i === 0 || visible[i-1].name !== name) ? <tr key={`group-${name}`}><td colSpan={columns.length}><strong>{name} · {count} {tr("records")}</strong></td></tr> : null,
        <tr key={`work-${row.id ?? i}`}>{columns.map(c => <td key={c.label}>{c.render ? c.render(row) : (row[c.key] ?? "—")}</td>)}</tr>
      ])}
    </tbody></table></div> : <div className="empty-state">{tr("No work entries match your search.")}</div>}
    {rows.length > 0 && <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",gap:12,flexWrap:"wrap",padding:"14px 2px 2px"}}><span className="muted">{tr("Page")} {safePage} {tr("of")} {totalPages} · {rows.length} {tr("records")}</span><div style={{display:"flex",gap:8}}><button type="button" className="refresh-button" disabled={safePage <= 1} onClick={() => setPage(safePage-1)}>{tr("Previous")}</button><button type="button" className="refresh-button" disabled={safePage >= totalPages} onClick={() => setPage(safePage+1)}>{tr("Next")}</button></div></div>}
  </section>;
}

function PaginationControls({ page, totalPages, onPageChange, totalItems }) {
  if (totalItems === 0) return null;

  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: "12px",
        flexWrap: "wrap",
        padding: "14px 2px 2px",
      }}
    >
      <span className="muted" style={{ fontSize: "12px" }}>
        {tr("Page")} {page} {tr("of")} {totalPages} · {totalItems} {tr("records")}
      </span>
      <div style={{ display: "flex", gap: "8px" }}>
        <button
          type="button"
          className="refresh-button"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          style={{ opacity: page <= 1 ? 0.45 : 1 }}
        >
          {tr("Previous")}
        </button>
        <button
          type="button"
          className="refresh-button"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          style={{ opacity: page >= totalPages ? 0.45 : 1 }}
        >
          {tr("Next")}
        </button>
      </div>
    </div>
  );
}


// Payment records are linked to the party, not to an individual invoice.
// Therefore departmental costs can be grouped, but department-level paid/unpaid
// cannot be asserted from these records.
function relationId(value) {
  if (value && typeof value === "object") return value.id ?? null;
  return value ?? null;
}

function resolveName(value, records, suppliedName) {
  if (suppliedName) return suppliedName;
  if (value && typeof value === "object") return getRelatedName(value);
  const found = records.find((r) => String(r.id) === String(value));
  return found?.name || (value != null ? `#${value}` : "Unassigned");
}

function departmentName(value, departments) {
  return resolveName(value, departments);
}

function percentile(values, fraction) {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const position = (sorted.length - 1) * fraction;
  const lower = Math.floor(position);
  const upper = Math.ceil(position);
  return sorted[lower] + (sorted[upper] - sorted[lower]) * (position - lower);
}

function DepartmentBoxplots({ records, title }) {
  const groups = useMemo(() => {
    const byDepartment = new Map();
    records.forEach(({ department, amount }) => {
      if (!byDepartment.has(department)) byDepartment.set(department, []);
      byDepartment.get(department).push(number(amount));
    });
    return [...byDepartment.entries()]
      .map(([name, values]) => ({
        name, count: values.length,
        min: Math.min(...values), q1: percentile(values, 0.25),
        median: percentile(values, 0.5), q3: percentile(values, 0.75),
        max: Math.max(...values), total: values.reduce((a, b) => a + b, 0),
      }))
      .sort((a, b) => b.total - a.total);
  }, [records]);

  const maxValue = Math.max(1, ...groups.map((g) => g.max));
  const scale = (value) => 190 + (value / maxValue) * 550;

  return (
    <section className="panel" style={{ marginTop: 20 }}>
      <div className="panel-heading">
        <div>
          <p className="eyebrow">{tr("COST DISTRIBUTION")}</p>
          <h2>{tr(title)}</h2>
          <p className="muted">{tr("Each box shows the middle 50% of individual recorded amounts. Line = median; whiskers = minimum and maximum.")}</p>
        </div>
      </div>
      {!groups.length ? <div className="empty-state">{tr("No departmental costs available.")}</div> : (
        <div style={{ overflowX: "auto" }}>
          <svg viewBox={`0 0 820 ${Math.max(110, groups.length * 55 + 40)}`} style={{ width: "100%", minWidth: 570, height: Math.max(110, groups.length * 55 + 40) }} role="img" aria-label={tr(title)}>
            {groups.map((g, i) => {
              const y = 34 + i * 55;
              return (
                <g key={g.name}>
                  <text x="4" y={y + 5} fill="#526357" fontSize="12">{g.name.slice(0, 25)}</text>
                  <line x1={scale(g.min)} x2={scale(g.max)} y1={y} y2={y} stroke="#718477" strokeWidth="2"/>
                  <line x1={scale(g.min)} x2={scale(g.min)} y1={y - 9} y2={y + 9} stroke="#718477" strokeWidth="2"/>
                  <line x1={scale(g.max)} x2={scale(g.max)} y1={y - 9} y2={y + 9} stroke="#718477" strokeWidth="2"/>
                  <rect x={scale(g.q1)} y={y - 13} width={Math.max(1, scale(g.q3) - scale(g.q1))} height="26" rx="3" fill="#b99b65" fillOpacity=".55" stroke="#8a754e"/>
                  <line x1={scale(g.median)} x2={scale(g.median)} y1={y - 13} y2={y + 13} stroke="#3f493f" strokeWidth="3"/>
                  <title>{`${g.name}: ${g.count} records | min ${money(g.min)} | Q1 ${money(g.q1)} | median ${money(g.median)} | Q3 ${money(g.q3)} | max ${money(g.max)} | total ${money(g.total)}`}</title>
                  <text x="812" textAnchor="end" y={y + 5} fontSize="11" fill="#526357">{money(g.total)}</text>
                </g>
              );
            })}
          </svg>
        </div>
      )}
    </section>
  );
}

function PaymentComparisonChart({ displayType, paid, unpaid }) {
  const values = [
    { name: tr("Paid"), amount: Math.max(0, paid), color: "#238878" },
    { name: tr("Unpaid"), amount: Math.max(0, unpaid), color: "#c49a49" },
  ];
  if (displayType === "pie") {
    return <ResponsiveContainer width="100%" height="100%"><PieChart>
      <Pie cornerRadius={5} data={values} dataKey="amount" nameKey="name" cx="50%" cy="50%" innerRadius="45%" outerRadius="75%" label={({ percent }) => `${(percent * 100).toFixed(0)}%`}>
        {values.map((v) => <Cell key={v.name} fill={v.color}/>)}
      </Pie>
      <Tooltip formatter={(v) => money(v)}/><Legend wrapperStyle={{ fontSize: 11 }}/>
    </PieChart></ResponsiveContainer>;
  }
  return <ResponsiveContainer width="100%" height="100%"><BarChart data={values} margin={{ top: 8, right: 10, left: 0, bottom: 5 }}>
    <CartesianGrid strokeDasharray="3 3" vertical={false}/>
    <XAxis dataKey="name"/><YAxis tickFormatter={(v) => new Intl.NumberFormat("en-GB", { notation: "compact" }).format(v)}/>
    <Tooltip formatter={(v) => money(v)}/>
    <Bar dataKey="amount" name={tr("Amount")} maxBarSize={55} radius={[8, 8, 2, 2]}>
      {values.map((v) => <Cell key={v.name} fill={v.color}/>)}
    </Bar>
  </BarChart></ResponsiveContainer>;
}

function DepartmentCostBars({ records, title }) {
  const grouped = useMemo(() => {
    const totals = new Map();
    records.forEach(({ department, amount }) => totals.set(department, (totals.get(department) || 0) + number(amount)));
    return [...totals.entries()].map(([department, amount]) => ({ department, amount })).sort((a, b) => b.amount - a.amount);
  }, [records]);
  return <section className="panel" style={{ marginTop: 20 }}>
    <div className="panel-heading"><div><p className="eyebrow">{tr("COST DISTRIBUTION")}</p><h2>{tr(title)}</h2><p className="muted">{tr("Total recorded amounts grouped by department.")}</p></div></div>
    {grouped.length ? <div style={{ width: "100%", height: Math.max(290, grouped.length * 52 + 55) }}>
      <ResponsiveContainer width="100%" height="100%"><BarChart data={grouped} layout="vertical" margin={{ top: 5, right: 35, left: 40, bottom: 5 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false}/>
        <XAxis type="number" tickFormatter={(v) => new Intl.NumberFormat("en-GB", { notation: "compact" }).format(v)}/>
        <YAxis type="category" dataKey="department" width={120} tick={{ fontSize: 11 }}/>
        <Tooltip formatter={(v) => money(v)}/>
        <Bar dataKey="amount" name={tr("Amount")} fill="#c49a49" radius={[2, 8, 8, 2]} maxBarSize={26}/>
      </BarChart></ResponsiveContainer>
    </div> : <div className="empty-state">{tr("No departmental amounts available.")}</div>}
  </section>;
}

function AccountAnalytics({ kind, data, onRefresh, token }) {
  const [exportingId, setExportingId] = useState(null);
  const [exportError, setExportError] = useState("");
  const [exportMonth, setExportMonth] = useState(() => getTodayLocalDate().slice(0, 7));

  function previewCustomerStatement(customer) {
    if (!exportMonth) { setExportError("Select a billing month."); return; }
    if (exportingId !== null) return;
    const preview = window.open("about:blank", "_blank");
    if (!preview) { setExportError("Allow pop-ups to preview the statement."); return; }
    preview.opener = null;
    downloadCustomerStatement(customer,"pdf",preview);
  }

  async function downloadCustomerStatement(customer, output = "zip", preview = null) {
    if (!exportMonth) { setExportError("Select a billing month."); return; }
    setExportingId(customer.id);
    setExportError("");
    try {
      const endpoint = {zip: "export-statement", pdf: "statement-pdf", excel: "statement-excel"}[output];
      const response = await apiFetch(`${API_URL}/customers/${customer.id}/${endpoint}/?month=${encodeURIComponent(exportMonth)}`, {
        cache: "no-store",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || `Statement ${output} failed (HTTP ${response.status}). Check the backend deployment and endpoint ${endpoint}.`);
      }
      const blob = await response.blob();
      const signature = await blob.slice(0, 5).text();
      if (output === "excel") {
        // XLSX is a ZIP container, but a normal report ZIP is not an Excel workbook.
        const bytes = await blob.arrayBuffer();
        const archiveText = new TextDecoder().decode(bytes);
        if (!signature.startsWith("PK") || !archiveText.includes("xl/workbook.xml") || !archiveText.includes("[Content_Types].xml")) {
          throw new Error("The server did not return an Excel workbook. Deploy the updated backend statement files first.");
        }
      }
      if (output === "pdf" && signature !== "%PDF-") {
        throw new Error(`Expected PDF but received ${blob.type || "unknown content type"}. Check the backend statement-pdf endpoint.`);
      }
      if (output === "zip" && !signature.startsWith("PK")) {
        throw new Error("The server did not return a ZIP archive.");
      }
      const url = URL.createObjectURL(blob);
      if (preview && !preview.closed) {
        preview.location.href = url;
        setTimeout(() => URL.revokeObjectURL(url), 300000);
        return;
      }
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `Customer_${customer.id}_Statement_${exportMonth}.${output === "excel" ? "xlsx" : output === "pdf" ? "pdf" : "zip"}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      if(preview && !preview.closed) preview.close();
      setExportError(err.message || "Could not export statement");
    } finally {
      setExportingId(null);
    }
  }
  const isSupplier = kind === "supplier";
  const parties = isSupplier ? data.suppliers : data.customers;
  const payments = isSupplier ? data.supplierPayments : data.customerPayments;
  const today = getTodayLocalDate();
  const [paymentDisplay, setPaymentDisplay] = useState("bar");
  const [accountDisplay, setAccountDisplay] = useState("bar");
  const [accountSearch, setAccountSearch] = useState("");
  const [accountPage, setAccountPage] = useState(1);
  const [chartSearch, setChartSearch] = useState("");
  const [chartPage, setChartPage] = useState(1);
  const PAGE_SIZE = 10;
  const CHART_PAGE_SIZE = 9;

  const { rows, costs } = useMemo(() => {
    const partyMap = new Map(parties.map((p) => [String(p.id), {
      id: p.id, name: p.name || `#${p.id}`, charged: 0, paid: 0,
      departments: new Map(),
    }]));
    const split = isSupplier ? null : customerAccountSplit(data, today);
    const costRecords = [];
    const villaCustomer = new Map(data.villas.map((v) => [String(v.id), relationId(v.customer)]));

    function addCharge(partyId, department, amount) {
      const party = partyMap.get(String(partyId));
      if (!party || !Number.isFinite(Number(amount))) return;
      const value = number(amount);
      party.charged += value;
      party.departments.set(department, (party.departments.get(department) || 0) + value);
      costRecords.push({ department, amount: value });
    }

    if (isSupplier) {
      data.invoices.forEach((invoice) => {

        if (invoice.invoice_date && invoice.invoice_date > today) return;
        const id = relationId(invoice.supplier ?? invoice.supplier_entity);
        addCharge(id, departmentName(invoice.department, data.departments), invoice.amount);
      });
    } else {
      data.workEntries.forEach((entry) => {
        if ((entry.grouped_villa != null && !entry.grouped_as_normal)) return;
        if (entry.work_date && entry.work_date > today) return;
        const houseId = relationId(entry.house ?? entry.villa ?? entry.house_id);
        const customerId = villaCustomer.get(String(houseId));
        const serviceId = relationId(entry.service);
        const service = data.services.find((s) => String(s.id) === String(serviceId));
        const dept = service?.department ?? entry.department;
        addCharge(customerId, departmentName(dept, data.departments), entry.customer_charge);
      });
      // Supplier invoices attached to villas are treated as reimbursable.
      data.invoices.forEach((invoice) => {
        if ((invoice.grouped_villa != null && !invoice.grouped_as_normal)) return;
        if (invoice.invoice_date && invoice.invoice_date > today) return;
        const customerId = villaCustomer.get(String(relationId(invoice.house ?? invoice.house_id)));
        addCharge(customerId, departmentName(invoice.department, data.departments), invoice.amount);
      });
      // Use the same full-month overlap rule as get_monthly_program_revenue.
      // Missing start dates cannot establish a historical opening balance,
      // so these programs are excluded until a start date is supplied.
      data.programs.forEach((program) => {
        const houseId = relationId(program.house ?? program.villa ?? program.house_id);
        const customerId = villaCustomer.get(String(houseId));
        if (!program.start_date || !customerId) return;
        const first = program.start_date.slice(0, 7);
        const last = (program.end_date || today).slice(0, 7);
        const current = today.slice(0, 7);
        let [year, month] = first.split("-").map(Number);
        let count = 0;
        while (`${year}-${String(month).padStart(2, "0")}` <= last &&
               `${year}-${String(month).padStart(2, "0")}` <= current &&
               count < 2400) {
          count++;
          month++;
          if (month > 12) { year++; month = 1; }
        }
        if (count) addCharge(customerId, "Villa programs (not departmental)", number(program.price) * count);
      });
    }

    payments.forEach((payment) => {
      if (payment.payment_date && payment.payment_date > today) return;
      const id = relationId(isSupplier ? payment.supplier : payment.customer);
      const party = partyMap.get(String(id));
      if (party) party.paid += number(payment.amount);
    });

    return {
      rows: [...partyMap.values()].map((p) => ({
        ...p, ...(split?.get(String(p.id)) || {}), balance: isSupplier ? p.charged - p.paid : split.get(String(p.id)).balance,
        searchText: isSupplier ? [p.name, parties.find(x=>x.id===p.id)?.tax_number] : customerSearchText(parties.find(x=>x.id===p.id),data),
      })).sort((a, b) => b.charged - a.charged),
      costs: costRecords,
    };
  }, [parties, payments, data, isSupplier, today]);

  const total = rows.reduce((a, r) => a + (isSupplier ? r.charged : r.serviceCharges+r.invoiceCharges), 0);
  const paid = rows.reduce((a, r) => a + r.paid, 0);
  const balance = isSupplier ? total - paid : rows.reduce((a,r)=>a+r.balance,0);
  const filteredAccounts = rows.filter((r) => searchMatch(r.searchText, accountSearch.trim().toLowerCase()));
  const accountPages = Math.max(1, Math.ceil(filteredAccounts.length / PAGE_SIZE));
  const safeAccountPage = Math.min(accountPage, accountPages);
  const visibleAccounts = filteredAccounts.slice((safeAccountPage - 1) * PAGE_SIZE, safeAccountPage * PAGE_SIZE);
  const filteredCharts = rows.filter((r) => searchMatch(r.searchText, chartSearch.trim().toLowerCase()));
  const chartPages = Math.max(1, Math.ceil(filteredCharts.length / CHART_PAGE_SIZE));
  const safeChartPage = Math.min(chartPage, chartPages);
  const visibleCharts = filteredCharts.slice((safeChartPage - 1) * CHART_PAGE_SIZE, safeChartPage * CHART_PAGE_SIZE);

  return (
    <>
      <div className="welcome-row">
        <div>
          <p className="eyebrow">{isSupplier ? tr("SUPPLIER ACCOUNTS") : tr("CUSTOMER ACCOUNTS")}</p>
          <h1>{isSupplier ? tr("Supplier statistics") : tr("Customer statistics")}</h1>
          <p className="muted">{tr("Recorded charges, payments, outstanding balances and cost distributions by department.")}</p>
        </div>
        <AddRecord page={isSupplier ? "suppliers" : "customers"}/>
      </div>
      <div className="stats-grid">
        <StatCard label={isSupplier ? tr("Supplier invoices") : tr("Customer charges")} value={money(total)} detail={tr("Total recorded")} icon={FileText}/>
        <StatCard label={tr("Paid")} value={money(paid)} detail={tr("Payments recorded")} icon={Wallet}/>
        <StatCard label={balance >= 0 ? tr("Unpaid balance") : tr("Credit balance")} value={money(Math.abs(balance))} detail={tr("Charges minus payments")} icon={CreditCard}/>
        <StatCard label={isSupplier ? tr("Suppliers") : tr("Customers")} value={rows.length} detail={tr("Accounts")} icon={Users}/>
      </div>
      <section className="panel table-panel" style={{ marginTop: 20 }}>
        <div className="panel-heading">
          <div><p className="eyebrow">{tr("ACCOUNT BALANCES")}</p><h2>{isSupplier ? tr("Totals by supplier") : tr("Customers")}</h2></div>
          <span className="record-count">{filteredAccounts.length} {tr("records")}</span>
        </div>
        {!isSupplier && (
          <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 16 }}>
            <label htmlFor="customer-statement-month"><strong>{tr("Statement billing month")}</strong></label>
            <input
              id="customer-statement-month"
              type="month"
              value={exportMonth}
              max={today.slice(0, 7)}
              onChange={(event) => { setExportMonth(event.target.value); }}
              style={{ padding: "10px 14px", border: "1px solid #d9e2d9", borderRadius: 8 }}
            />
            <span className="muted">{tr("Select the month before exporting a customer statement.")}</span>
          </div>
        )}
        <div className="search-box" style={{ maxWidth: 360, marginBottom: 16 }}>
          <Search size={17}/>
          <input value={accountSearch} onChange={(e) => {setAccountSearch(e.target.value);setAccountPage(1);}} placeholder={`Search ${isSupplier ? "suppliers" : "customers"}...`} />
        </div>
        <div className="table-scroll"><table>
          <thead><tr><th>{tr("Name")}</th>{isSupplier ? <><th>{tr("Charges")}</th><th>{tr("Paid")}</th><th>{tr("Unpaid / credit")}</th></> : <>{["Service charges","Invoice charges","Total charges","Paid","Unpaid / credit"].map(x=><th key={x}>{tr(x)}</th>)}</>}{isSupplier && <th>{tr("Department breakdown")}</th>}{!isSupplier && <th style={{textAlign:"right"}}>{tr("Customer statement")}</th>}</tr></thead>
          <tbody>{visibleAccounts.map((r) => <tr key={r.id}>
            <td>{r.name}</td>
            {isSupplier ? <><td>{money(r.charged)}</td><td>{money(r.paid)}</td><td>{money(r.balance)}</td></> : <>{[r.serviceCharges,r.invoiceCharges,r.charged,r.paid,r.balance].map((v,i)=><td key={i}>{money(v)}</td>)}</>}
            {isSupplier && <td>{[...r.departments.entries()].map(([d, amount]) => `${d}: ${money(amount)}`).join(" · ") || "—"}</td>}
            {!isSupplier && <td><div style={{display:"flex",justifyContent:"flex-end",alignItems:"center",gap:6,whiteSpace:"nowrap"}}>
              <button type="button" className="refresh-button" title={tr("Preview")} aria-label={`${tr("Preview")} — ${r.name}`} onClick={() => previewCustomerStatement(r)} style={{padding:"5px 8px",fontSize:11,gap:4,whiteSpace:"nowrap"}}><FileText size={12}/> {tr("Preview")}</button>
              <button type="button" className="refresh-button" title={tr("Download ZIP")} aria-label={`${tr("Download ZIP")} — ${r.name}`} disabled={exportingId !== null} onClick={() => downloadCustomerStatement(r, "zip")} style={{padding:"5px 8px",fontSize:11,gap:4,whiteSpace:"nowrap"}}><Download size={12}/> ZIP</button>
              <button type="button" className="refresh-button" title={tr("Download PDF")} aria-label={`${tr("Download PDF")} — ${r.name}`} disabled={exportingId !== null} onClick={() => downloadCustomerStatement(r, "pdf")} style={{padding:"5px 8px",fontSize:11,gap:4,whiteSpace:"nowrap"}}><FileText size={12}/> PDF</button>
              <button type="button" className="refresh-button" title={tr("Download Excel")} aria-label={`${tr("Download Excel")} — ${r.name}`} disabled={exportingId !== null} onClick={() => downloadCustomerStatement(r, "excel")} style={{padding:"5px 8px",fontSize:11,gap:4,whiteSpace:"nowrap"}}><FileText size={12}/> Excel</button>
            </div></td>}
          </tr>)}</tbody>
        </table></div>
        {exportError && <p role="alert" style={{color:"#b42318",marginTop:12}}>{exportError}</p>}
        {!visibleAccounts.length && <div className="empty-state">{tr("No matching accounts.")}</div>}
        <PaginationControls page={safeAccountPage} totalPages={accountPages} totalItems={filteredAccounts.length} onPageChange={setAccountPage}/>
        <p className="muted" style={{ marginTop: 12 }}>{isSupplier ? tr("Supplier payments remain account-level.") : tr("All customer payments reduce the customer account balance.")} {!isSupplier && "Customer programs without start dates are excluded from historical totals. "}{tr("Negative balances are credits.")}</p>
      </section>
      <section className="panel" style={{ marginTop: 20 }}>
        <div className="panel-heading">
          <div><p className="eyebrow">{tr("PAYMENT STATUS")}</p><h2>{tr("Paid vs outstanding")}</h2></div>
          <button className="refresh-button" type="button" onClick={() => setPaymentDisplay((v) => v === "bar" ? "pie" : "bar")}>{tr(`Switch to ${paymentDisplay === "bar" ? "pie" : "bar"} chart`)}</button>
        </div>
        <div style={{ width: "100%", height: isSupplier ? 280 : "auto" }}>
          {isSupplier ? <PaymentComparisonChart displayType={paymentDisplay} paid={paid} unpaid={Math.max(0, balance)} /> : <SplitAccountCharts displayType={paymentDisplay} row={sumSplit(rows)}/>}
        </div>
        {balance < 0 && <p className="muted">{tr("Net account credit:")} {money(-balance)}{tr(". Credits are not included in the unpaid chart.")}</p>}
      </section>
      {isSupplier && <DepartmentCostBars records={costs} title={tr("Supplier invoice costs by department")}/>}
      <section className="panel" style={{ marginTop: 22 }}>
        <div className="panel-heading">
          <div>
            <p className="eyebrow">{tr("INDIVIDUAL ACCOUNT CHARTS")}</p>
            <h2>{isSupplier ? tr("Supplier") : tr("Customer")} {tr("payment performance")}</h2>
            <p className="muted">{tr("Individual account charges, payments and outstanding balances.")}</p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button className="refresh-button" type="button" onClick={() => setAccountDisplay((v) => v === "bar" ? "pie" : "bar")}>{tr(`Switch to ${accountDisplay === "bar" ? "pie" : "bar"} charts`)}</button>
            <span className="record-count">{filteredCharts.length} {tr("charts")}</span>
          </div>
        </div>
        <div className="search-box" style={{ maxWidth: 360, marginBottom: 18 }}>
          <Search size={17}/>
          <input value={chartSearch} onChange={(e) => {setChartSearch(e.target.value);setChartPage(1);}} placeholder={tr(`Search ${isSupplier ? "supplier" : "customer"} charts...`)} />
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 18 }}>
          {visibleCharts.map((r) => <div key={r.id} style={{ minWidth: 0, border: "1px solid #eee9df", borderRadius: 12, padding: "14px 10px 8px", background: "rgba(255,255,255,0.55)" }}>
            <h3 style={{ margin: "0 0 4px", fontSize: 14, color: "#3f493f" }}>{r.name}</h3>
            <p className="muted" style={{ fontSize: 11 }}>{tr("Total charges")}: {money(r.charged)}</p>
            <div style={{ width: "100%", height: isSupplier ? 210 : "auto" }}>
              {isSupplier ? <PaymentComparisonChart displayType={accountDisplay} paid={r.paid} unpaid={Math.max(0, r.balance)}/> : <SplitAccountCharts row={r} displayType={accountDisplay}/>}
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", fontSize: 11, color: "#718477" }}>
              <span>{tr("Paid")}: {money(r.paid)}</span>
              <strong>{r.balance < 0 ? `${tr("Credit")}: ${money(-r.balance)}` : `${tr("Unpaid")}: ${money(r.balance)}`}</strong>
            </div>
          </div>)}
        </div>
        {!visibleCharts.length && <div className="empty-state">{tr("No matching charts.")}</div>}
        <PaginationControls page={safeChartPage} totalPages={chartPages} totalItems={filteredCharts.length} onPageChange={setChartPage}/>
      </section>
      {!isSupplier && <DepartmentCostBars records={costs} title={tr("Customer charges by department")}/>}
    </>
  );
}

function PaymentReceipt({record}) {
  if (!record.receipt) return "—";
  try {
    const url = new URL(record.receipt, new URL(API_URL, window.location.origin).origin + "/");
    if (!["http:", "https:"].includes(url.protocol)) return "—";
    return <a href={url.href} target="_blank" rel="noopener noreferrer">{tr("View receipt")} #{record.id}</a>;
  } catch { return "—"; }
}

function customerAccountSplit(data, today) {
  const villas = new Map(data.villas.map(v => [String(v.id), v]));
  const map = new Map(data.customers.map(c => [String(c.id), {serviceCharges:0, invoiceCharges:0, paid:0}]));
  const account = house => { const v = villas.get(String(relationId(house))); return v && !v.is_company_property ? map.get(String(relationId(v.customer))) : null; };
  for (const w of data.workEntries) { if (w.ownership !== "customer" || (w.grouped_villa != null && !w.grouped_as_normal)) continue; const a=account(w.house ?? w.villa ?? w.house_id); if(a && w.work_date <= today) a.serviceCharges += number(w.customer_charge)+number(w.additional_charges); }
  for (const p of data.programs) { const a=account(p.house ?? p.villa ?? p.house_id); if(!a || !p.start_date || p.start_date>today) continue; let [y,m]=p.start_date.slice(0,7).split('-').map(Number); for(let n=0;n<2400;n++){const k=`${y}-${String(m).padStart(2,'0')}`; if(k>today.slice(0,7)||k>(p.end_date||today).slice(0,7))break; a.serviceCharges+=number(p.price); if(++m>12){m=1;y++;}} }
  for (const m of (data.materialMovements || [])) { const a=account(m.house); if(a && m.kind==="issue" && m.date<=today && m.sale_total!=null) a.serviceCharges += number(m.sale_total); }
  const eligible = new Map();
  for (const i of data.invoices) { if (!isCustomerInvoice(i) || (i.grouped_villa != null && !i.grouped_as_normal)) continue; const a=account(i.house); if(!a || i.invoice_date>today) continue; a.invoiceCharges+=number(i.amount); eligible.set(String(i.id),a); }
  for (const p of data.customerPayments) { const a=map.get(String(relationId(p.customer))); if(a && (!p.payment_date || p.payment_date<=today)) a.paid+=number(p.amount); }
  for(const a of map.values()){a.charged=a.serviceCharges+a.invoiceCharges; a.balance=a.charged-a.paid; a.outstanding=Math.max(0,a.balance);}
  return map;
}
function sumSplit(rows){return rows.reduce((a,r)=>({paid:a.paid+r.paid,outstanding:a.outstanding+r.outstanding,balance:a.balance+r.balance}),{paid:0,outstanding:0,balance:0});}
function SplitAccountCharts({row,displayType}) {return <><div style={{height:260,width:"100%"}}><PaymentComparisonChart displayType={displayType} paid={row.paid} unpaid={row.outstanding}/></div><p className="muted">{tr("Unpaid / credit")}: {money(row.balance)}</p></>;}
function CompanyInvoiceRegister({data, paymentsReady}) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("All");
  const [page, setPage] = useState(1);
  const today = getTodayLocalDate();
  const [supplier, setSupplier] = useState("");
  const rows = data.invoices.filter(i => !i.invoice_date || i.invoice_date <= today).flatMap(i => {

    const payments = data.supplierPayments.filter(p => String(relationId(p.invoice)) === String(i.id) && String(relationId(p.supplier)) === String(relationId(i.supplier)) && (!p.payment_date || p.payment_date <= today));
    const amount = Math.round(number(i.amount)*100);
    const paid = payments.reduce((sum,p) => sum + Math.round(number(p.amount)*100),0);
    return [{...i, supplierName:resolveName(i.supplier,data.suppliers), payments, paid:paid/100, balance:Math.max(0,amount-paid)/100, excess:Math.max(0,paid-amount)/100, status:!paymentsReady?"Unavailable":paid>=amount?"Paid":paid>0?"Partially paid":"Unpaid"}];
  });
  const filtered = rows.filter(r => (!supplier || String(relationId(r.supplier)) === supplier) && (status === "All" || r.status === status || (status === "Unpaid" && r.status === "Partially paid")) && searchMatch([r.id,r.invoice_number,r.supplierName,r.description], query.toLowerCase()));
  const pages = Math.max(1,Math.ceil(filtered.length/10));
  const current = Math.min(page,pages);
  return <section className="panel table-panel" style={{marginTop:20}}>
    <div className="panel-heading"><div><h2>{tr("Supplier invoice payment register")}</h2><p className="muted">{tr("Only payments linked to an invoice are allocated. General payments remain at account level.")}</p></div></div>
    <div className="stats-grid"><StatCard label={tr("Invoiced")} value={money(filtered.reduce((s,r)=>s+number(r.amount),0))} icon={FileText}/><StatCard label={tr("Allocated payments")} value={paymentsReady?money(filtered.reduce((s,r)=>s+r.paid,0)):"—"} icon={Wallet}/><StatCard label={tr("Outstanding")} value={paymentsReady?money(filtered.reduce((s,r)=>s+r.balance,0)):"—"} icon={CreditCard}/></div>
    <div className="mb-4 flex flex-wrap items-center gap-3"><div className="search-box"><Search size={17}/><input value={query} onChange={e=>{setQuery(e.target.value);setPage(1);}} placeholder={tr("Search invoice number or supplier")}/></div>
    <SearchableSelect aria-label={tr("Supplier")} className="h-11 w-full min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 sm:w-auto sm:min-w-60" value={supplier} onChange={e=>{setSupplier(e.target.value);setPage(1);}}><option value="">{tr("All suppliers")}</option>{[...data.suppliers].sort((a,b)=>a.name.localeCompare(b.name)).map(x=><option key={x.id} value={String(x.id)}>{x.name}</option>)}</SearchableSelect>
    <select aria-label={tr("Status")} className="h-11 w-full min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 sm:w-auto sm:min-w-44" value={status} onChange={e=>{setStatus(e.target.value);setPage(1);}}>{["All","Paid","Unpaid","Partially paid"].map(x=><option key={x} value={x}>{tr(x)}</option>)}</select></div>
    <div className="table-scroll"><table><thead><tr>{["ID","Invoice","Date","Supplier","Description","Amount","Paid","Status","Payments / receipts"].map(x=><th key={x}>{tr(x)}</th>)}</tr></thead><tbody>{filtered.slice((current-1)*10,current*10).map(r=><tr key={r.id}><td>{r.id}</td><td><InvoiceLink record={r}/></td><td>{dateLabel(r.invoice_date)}</td><td>{r.supplierName}</td><td>{r.description}</td><td>{money(r.amount)}</td><td>{paymentsReady?money(r.paid):"—"}</td><td>{tr(r.status)}</td><td>{!paymentsReady?"—":r.payments.length?r.payments.map(p=><div key={p.id}>{dateLabel(p.payment_date)} · {money(p.amount)} · <PaymentReceipt record={p}/></div>):"—"}</td></tr>)}</tbody></table></div>
    {!filtered.length && <div className="empty-state">{tr("No matching invoices.")}</div>}
    <PaginationControls page={current} totalPages={pages} totalItems={filtered.length} onPageChange={setPage}/>
  </section>;
}

function EntryHeader({title,Icon=ClipboardList}) {
 return <header style={{display:"flex",alignItems:"center",gap:16,padding:"26px 30px",background:"linear-gradient(115deg,#123b46,#17645e 75%,#238479)",color:"white"}}><div style={{display:"grid",placeItems:"center",width:48,height:48,border:"1px solid #ffffff40",borderRadius:12,background:"#ffffff20"}}><Icon size={24}/></div><h1 style={{margin:0,color:"white",fontSize:26}}>{tr(title)}</h1></header>;
}
const entryLabels={"Save record":"Αποθήκευση καταχώρισης","Back":"Επιστροφή","Name":"Όνομα","Company name":"Επωνυμία","Tax number":"ΑΦΜ","Address":"Διεύθυνση","First name":"Όνομα","Last name":"Επώνυμο","Salary type":"Τύπος αμοιβής","Hourly rate":"Ωριαία αμοιβή","Daily rate":"Ημερήσια αμοιβή","Monthly salary":"Μηνιαίος μισθός","Hire date":"Ημερομηνία πρόσληψης","Active":"Ενεργός","Add Grouped Work Entries":"Ομαδική καταχώριση εργασιών","Add Service Price":"Προσθήκη τιμής υπηρεσίας","Add Department Cost":"Προσθήκη εξόδου τμήματος","Add IKA":"Προσθήκη ΙΚΑ","Add row":"Προσθήκη γραμμής","Remove":"Αφαίρεση","Attachment":"Συνημμένο","Start date":"Ημερομηνία έναρξης","End date":"Ημερομηνία λήξης","Program type":"Τύπος προγράμματος","Monthly price":"Μηνιαία τιμή","Company property":"Εταιρική κατοικία","Fuel type":"Τύπος καυσίμου","Package":"Πακέτο","Additional charges notes":"Σημειώσεις πρόσθετων χρεώσεων"};
Object.assign(greek,entryLabels,{"Was with":"Μαζί με","Optional — same villa, service, date, hours and description for each employee.":"Προαιρετικά — ίδια κατοικία, υπηρεσία, ημερομηνία, ώρες και περιγραφή για κάθε εργαζόμενο.","Total labour hours":"Συνολικές εργατοώρες","Select at most 49 additional employees":"Επιλέξτε έως 49 επιπλέον εργαζομένους"});
Object.assign(greek,{"Saved employee group":"Αποθηκευμένη ομάδα εργαζομένων","Manual selection":"Χειροκίνητη επιλογή","Hours per employee":"Ώρες ανά εργαζόμενο","Total group hours":"Συνολικές ώρες ομάδας","Enter at least 0.01 hours per employee":"Εισάγετε τουλάχιστον 0,01 ώρες ανά εργαζόμενο","Was group":"Ομαδική εργασία","Add another employee to group":"Προσθήκη εργαζομένου στην ομάδα","Search employee...":"Αναζήτηση εργαζομένου...","Select all group employees":"Επιλέξτε όλους τους εργαζομένους της ομάδας","No matching employees":"Δεν βρέθηκαν εργαζόμενοι"});
function GroupEmployeePicker({value,options,onChange}) {
 return <div style={{flex:"1 1 0",minWidth:0}}><SearchableSelect value={value} onChange={e=>onChange(e.target.value)}><option value="">{tr("Select")}</option>{options.map(e=><option key={e.id} value={String(e.id)}>{e.full_name||e.name||`${e.first_name||""} ${e.last_name||""}`}</option>)}</SearchableSelect></div>;
}
function RecordEntry({page,data,apiRequest,loadProjects,onClose,onSaved,communalGroup=null}) {
 const [more,setMore]=useState([]);

 const lockedCommunalWork=page==="workEntries"&&!!communalGroup?.id;
 const lockedCommunalInvoice=page==="invoices"&&!!communalGroup?.id;
 const lockedCommunal=lockedCommunalWork||lockedCommunalInvoice;
 const villaGroup=lockedCommunalWork?String(communalGroup.id):"";

 const today=getTodayLocalDate();
 const f=(key,label,type="text",required=false,options=null,initial="")=>({key,label,type,required,options,initial});
 const opts=(rows,label=r=>r.name)=>rows.map(r=>[String(r.id),label(r)]);
 const choice=(key,label,options,initial="",required=true)=>f(key,label,"select",required,options,initial);
 const relation=(key,label,rows,required=true)=>choice(key,label,opts(rows,r=>r.full_name||r.name||`${r.first_name||""} ${r.last_name||""}`),"",required);
 const txt=(key,label,required=false)=>f(key,label,"text",required);
 const num=(key,label,initial="",required=true)=>f(key,label,"number",required,null,initial);
 const dt=(key,label,required=true,initial=today)=>f(key,label,"date",required,null,initial);
 const notes=f("notes","Notes","textarea"); const desc=f("description","Description","textarea");
 const villas=data.villas.filter(v=>!v.is_company_property); const employees=data.employees.filter(e=>e.is_active!==false);
 const contact=[txt("name","Name",true),f("email","Email","email"),txt("phone","Phone"),txt("tax_number","Tax number"),f("address","Address","textarea"),notes];
 function cleaningDepartment(employeeId){
   const employee=employees.find(e=>String(e.id)===String(employeeId));
   const dept=relationId(employee?.department);
   const name=String(employee?.department_name||data.departments.find(d=>String(d.id)===String(dept))?.name||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
   return dept&&/cleaning|housekeeping|καθαριοτ|καθαρισ|οικιακ/.test(name)?dept:null;
 }
 function servicesFor(employeeId){
   const dept=cleaningDepartment(employeeId);
   return data.services.filter(s=>!["Construction Work","Extra Check"].includes(s.name)&&(!dept||String(relationId(s.department))===String(dept)));
 }
 const work=[relation("house","Villa",villas),relation("employee","Employee",employees),relation("service","Service",servicesFor(null)),dt("work_date","Work date",true,lockedCommunal&&communalGroup.month&&communalGroup.month!==today.slice(0,7)?communalGroup.month+"-01":today),num("hours","Hours"),desc];
 const invoice=[choice("ownership","Ownership",[["company","Company"],["customer","Customer"]],page==="companyInvoices"?"company":"customer"),relation("supplier","Supplier",data.suppliers),relation("department","Department",data.departments),relation("customer_ui","Customer",data.customers),relation("house","Villa",villas),txt("invoice_number","Invoice number",true),dt("invoice_date","Invoice date",true,lockedCommunalInvoice&&communalGroup.month&&communalGroup.month!==today.slice(0,7)?communalGroup.month+"-01":today),num("amount","Amount"),desc,f("attachment","Attachment","file")];
 const configs={customers:["/customers/",[...contact.slice(0,1),txt("company_name","Company name"),...contact.slice(1)]],suppliers:["/suppliers/",contact],villas:["/villas/",[txt("name","Name",true),f("is_company_property","Company property","checkbox",false,null,false),relation("customer","Customer",data.customers),txt("area","Area"),desc]],departments:["/departments/",[txt("name","Name",true),desc]],services:["/services/",[relation("department","Department",data.departments),txt("name","Name",true),desc]],employees:["/employees/",[txt("first_name","First name",true),txt("last_name","Last name",true),f("email","Email","email"),txt("phone","Phone"),relation("department","Department",data.departments),choice("salary_type","Salary type",[["hourly","Hourly"],["daily","Daily"],["monthly","Monthly salary"]],"hourly"),num("hourly_rate","Hourly rate","0"),num("daily_rate","Daily rate","0"),num("monthly_salary","Monthly salary","0"),dt("hire_date","Hire date",false,""),f("is_active","Active","checkbox",false,null,true),notes]],workEntries:["/work-entries/",work],groupedWork:["/work-entries/batch/",work],companyInvoices:["/invoices/",invoice],customerInvoices:["/invoices/",invoice],invoices:["/invoices/",invoice],programs:["/programs/",[relation("house","Villa",villas),choice("program_type","Program type",[["bp","Basic Property Management"],["gardening","Gardening Maintenance"],["pool","Pool Maintenance"],["photovoltaic","Photovoltaic Park Management"],["desalination","Desalination Services"]]),num("price","Monthly price"),dt("start_date","Start date",false,today),dt("end_date","End date",false,"")]],servicePrices:["/service-prices/",[relation("house","Villa",villas),relation("service","Service",data.services),num("hourly_price","Hourly rate")]],departmentCosts:["/department-costs/",[relation("department","Department",data.departments),relation("house","Villa",data.villas,false),dt("cost_date","Date"),f("description","Description","textarea",true),num("amount","Amount"),notes]],companyGas:["/company-gas/",[relation("employee","Employee",employees),num("price_total","Amount"),dt("date","Date")]],ika:["/ika/",[relation("employee","Employee",data.employees),choice("month","Month",Array.from({length:12},(_,i)=>[String(i+1),new Date(2026,i,1).toLocaleString(uiLanguage==="el"?"el-GR":"en-GB",{month:"long"})]),String(new Date().getMonth()+1)),num("amount","Amount"),notes]],ikaGifts:["/ika-gifts/",[relation("employee","Employee",data.employees),choice("month","Month",Array.from({length:12},(_,i)=>[String(i+1),new Date(2026,i,1).toLocaleString(uiLanguage==="el"?"el-GR":"en-GB",{month:"long"})]),String(new Date().getMonth()+1)),choice("gift_type","Gift type",[["christmas","Christmas gift"],["leave","Leave gift"],["easter","Easter gift"]]),num("amount","Amount"),notes]]};
 const [endpoint,fields]=configs[page]||["",[]];
 const blank=()=>Object.fromEntries(fields.map(x=>[x.key,x.initial]));
 const [rows,setRows]=useState(()=>[blank()]); const [busy,setBusy]=useState(false);const [error,setError]=useState("");
 const [selectedGroup,setSelectedGroup]=useState("");
 const [flatPricing,setFlatPricing]=useState(false); const [flatFee,setFlatFee]=useState("");
 const groups=(data.employeeGroups||[]).filter(g=>g.is_active!==false);
 const activeIds=new Set(employees.map(e=>String(e.id)));
 const matchingGroups=id=>groups.filter(g=>id&&(g.employees||[]).map(String).includes(String(id)));
 function applyGroup(group,id){setSelectedGroup(group?String(group.id):"");setCompanions(group?[...new Set((group.employees||[]).map(String))].filter(v=>v!==String(id)&&activeIds.has(v)): [""]);}
 function suggestGroup(id){const matches=matchingGroups(id);applyGroup(matches.length===1?matches[0]:null,id);}
 const [companions,setCompanions]=useState([]); const [wasGroup,setWasGroup]=useState(false); const [hoursMode,setHoursMode]=useState("individual");
 const [extra,setExtra]=useState(false);const [extraTitle,setExtraTitle]=useState("");const [extraFee,setExtraFee]=useState("0");const [special,setSpecial]=useState(false);const [project,setProject]=useState("");const [projects,setProjects]=useState([]);const [projectLoading,setProjectLoading]=useState(false);const [projectError,setProjectError]=useState("");
 const houseId=rows[0]?.house;
 useEffect(()=>{setProject("");setProjects([]);setProjectError("");if(page!=="workEntries"||!special||!houseId){setProjectLoading(false);return;}let live=true;setProjectLoading(true);loadProjects(`/special-projects/?house=${encodeURIComponent(houseId)}&status=accepted`).then(async records=>{const ongoing=await loadProjects(`/special-projects/?house=${encodeURIComponent(houseId)}&status=in_progress`);if(live)setProjects([...records,...ongoing].filter(p=>!p.completed&&String(p.house)===String(houseId)));}).catch(e=>{if(live)setProjectError(e.message);}).finally(()=>{if(live)setProjectLoading(false);});return()=>{live=false;};},[page,special,houseId]);
 const isInvoice=endpoint==="/invoices/";

 const invoiceVillaGroup=lockedCommunalInvoice?String(communalGroup.id):"";
 const [invoiceProjects,setInvoiceProjects]=useState([]);
 const [invoiceProjectId,setInvoiceProjectId]=useState("");
 const [invoiceProjectLoading,setInvoiceProjectLoading]=useState(false);
 const [invoiceProjectError,setInvoiceProjectError]=useState("");
 const [purchaseType,setPurchaseType]=useState("materials");
 const invoiceProject=invoiceProjects.find(p=>String(p.id)===invoiceProjectId);
 useEffect(()=>{if(!isInvoice||lockedCommunalInvoice)return;let live=true;setInvoiceProjectLoading(true);loadProjects("/special-projects/").then(records=>{if(live)setInvoiceProjects(records);}).catch(e=>{if(live)setInvoiceProjectError(e.message);}).finally(()=>{if(live)setInvoiceProjectLoading(false);});return()=>{live=false;};},[isInvoice,lockedCommunalInvoice]);
 function visible(x,row){if(lockedCommunalInvoice&&x.key==="ownership")return false;if(isInvoice&&invoiceVillaGroup&&["house","customer_ui"].includes(x.key))return false;if(page==="workEntries"&&villaGroup&&x.key==="house")return false;if(isInvoice&&invoiceProject&&["ownership","house","customer_ui"].includes(x.key))return false;if(page==="workEntries"&&(special||extra)&&x.key==="service")return false;if(isInvoice&&x.key==="ownership"&&page!=="invoices")return false;if(isInvoice&&["house","customer_ui"].includes(x.key))return row.ownership==="customer";if(page==="villas"&&x.key==="customer")return !row.is_company_property;if(page==="employees"&&["hourly_rate","daily_rate","monthly_salary"].includes(x.key))return x.key===({hourly:"hourly_rate",daily:"daily_rate",monthly:"monthly_salary"}[row.salary_type]);return true;}
 function change(i,key,value){
   if(key==="employee"&&["workEntries","groupedWork"].includes(page)){
     if(page==="workEntries"&&cleaningDepartment(value)&&(special||extra)){
       setSpecial(false);setExtra(false);setProject("");setMore([]);setFlatPricing(false);setFlatFee("");
     }
     const allowed=new Set(servicesFor(value).map(s=>String(s.id)));
     const clearInvalid=r=>r.service&&!allowed.has(String(r.service))?{...r,service:""}:r;
     if(page==="workEntries"&&wasGroup)suggestGroup(value);
     setRows(old=>old.map((r,j)=>i===j?clearInvalid({...r,employee:value}):r));
     if(page==="workEntries")setMore(old=>old.map(clearInvalid));
     return;
   }
   setRows(old=>old.map((r,j)=>j!==i?r:{...r,[key]:value,...(key==="customer_ui"||key==="ownership"?{house:""}:{}),...(key==="is_company_property"?{customer:""}:{})}));}
 async function submit(e){e.preventDefault();if(busy)return;const addMore=page==="companyGas"&&e.nativeEvent?.submitter?.value==="add-more";setBusy(true);setError("");const feedback=saveFeedbackStart();try{const payload=rows.map(row=>{const result={};for(const x of fields){if(x.key==="customer_ui"||(!visible(x,row)&&x.key!=="ownership"))continue;const v=row[x.key];if(v!==""&&v!==null)result[x.key]=v;}if(lockedCommunalInvoice)result.ownership="customer";else if(isInvoice&&row.ownership==="company")result.house=null;if(isInvoice&&invoiceProjectId){if(!invoiceProject||!["fixed","actual"].includes(invoiceProject.billing_method))throw new Error(tr("Select a valid construction project"));result.special_project=invoiceProject.id;result.project_cost_type=purchaseType;result.ownership=invoiceProject.billing_method==="fixed"?"company":"customer";result.house=invoiceProject.billing_method==="fixed"?null:invoiceProject.house;}if(page==="villas"&&row.is_company_property)result.customer=null;if(endpoint.includes("work-entries"))result.ownership="customer";if(page==="workEntries"&&special){if(projectLoading||!projects.some(p=>String(p.id)===project))throw new Error(tr("Select an active project"));result.special_project=project;}return result;});if(isInvoice&&invoiceVillaGroup){if(invoiceProjectId||payload[0].ownership!=="customer")throw new Error("Grouped invoices require a normal customer invoice.");const body=new FormData();for(const [k,v] of Object.entries(payload[0]))if(v!==null)body.append(k,v);body.append("grouped_villa",invoiceVillaGroup);body.append("grouped_as_normal",String(false));await apiRequest("/invoices/grouped/",{method:"POST",body});onClose();saveFeedbackSuccess(feedback);await onSaved();return;}if(page==="workEntries"&&wasGroup&&(!companions.length||companions.some(id=>!id)))throw new Error(tr("Select all group employees"));const team=page==="workEntries"&&wasGroup?[...new Set(companions)].filter(id=>id&&id!==String(payload[0].employee)):[];if(team.length>49)throw new Error(tr("Select at most 49 additional employees"));const groupEntries=[payload[0],...team.map(employee=>({...payload[0],employee}))];if(page==="workEntries"&&wasGroup&&hoursMode==="total"){const cents=Math.round(Number(payload[0].hours)*100);if(!Number.isSafeInteger(cents)||cents<groupEntries.length)throw new Error(tr("Enter at least 0.01 hours per employee"));const base=Math.floor(cents/groupEntries.length), remainder=cents%groupEntries.length;groupEntries.forEach((entry,i)=>{entry.hours=((base+(i<remainder?1:0))/100).toFixed(2);});}if(page==="workEntries"&&villaGroup){if(special||extra||more.length)throw new Error("Grouped villas support one regular job at a time.");if(flatPricing&&(flatFee===""||!Number.isFinite(Number(flatFee))||Number(flatFee)<0))throw new Error(tr("Enter a title and valid flat fee"));await apiRequest("/work-entries/batch/",{method:"POST",body:JSON.stringify({grouped_villa:Number(villaGroup),grouped_as_normal:false,entries:groupEntries,...(flatPricing?{special_fee:flatFee}:{})})});onClose();saveFeedbackSuccess(feedback);await onSaved();return;}if(page==="workEntries"&&more.length){const jobs=[{...payload[0],fee:extra?extraFee:flatPricing?flatFee:"",title:extraTitle},...more.map(({flatPricing:rowSpecial,...r})=>({...r,fee:extra||rowSpecial?r.fee:"",employee:payload[0].employee,work_date:payload[0].work_date,ownership:"customer"}))].map(r=>{const {fee,title,...entry}=r;const entries=[entry,...team.map(employee=>({...entry,employee}))];if(hoursMode==="total"&&wasGroup){const cents=Math.round(Number(entry.hours)*100);if(!Number.isSafeInteger(cents)||cents<entries.length)throw Error(tr("Enter at least 0.01 hours per employee"));entries.forEach((v,i)=>v.hours=((Math.floor(cents/entries.length)+(i<cents%entries.length?1:0))/100).toFixed(2));}return extra?{kind:"extra",payload:{check:{house:r.house,check_date:r.work_date,title,description:r.description||"",flat_fee:fee},entries}}:{kind:"work",payload:fee!==""?{entries,special_fee:fee}:entries};});await apiRequest("/work-entries/multi-job/",{method:"POST",body:JSON.stringify({jobs})});onClose();saveFeedbackSuccess(feedback);await onSaved();return;}const requestEndpoint=extra&&page==="workEntries"?"/work-entries/extra-check/":team.length?"/work-entries/batch/":endpoint;let body;if(extra&&page==="workEntries"){if(!extraTitle.trim()||extraFee===""||!Number.isFinite(Number(extraFee))||Number(extraFee)<0)throw new Error(tr("Enter a title and valid flat fee"));body=JSON.stringify({check:{house:payload[0].house,check_date:payload[0].work_date,title:extraTitle.trim(),description:payload[0].description||"",flat_fee:extraFee},entries:groupEntries});}else if(flatPricing&&(page==="workEntries"||page==="groupedWork")){if(flatFee===""||!Number.isFinite(Number(flatFee))||Number(flatFee)<0)throw new Error(tr("Enter a title and valid flat fee"));body=JSON.stringify(page==="groupedWork"?{entries:payload,special_fee:flatFee}:team.length?{entries:groupEntries,special_fee:flatFee}:{...payload[0],is_special:true,special_fee:flatFee});}else if(team.length)body=JSON.stringify(groupEntries);else if(page==="groupedWork")body=JSON.stringify(payload);else if(fields.some(x=>x.type==="file")){body=new FormData();for(const [k,v] of Object.entries(payload[0]))if(v!==null)body.append(k,v);}else body=JSON.stringify(payload[0]);await apiRequest(requestEndpoint,{method:"POST",body});if(addMore){setRows([{...blank(),date:rows[0].date}]);}else onClose();saveFeedbackSuccess(feedback);await onSaved();}catch(e){setError(e.message);saveFeedbackError(feedback,e);}finally{setBusy(false);}}
 const control={width:"100%",boxSizing:"border-box",padding:"11px 12px",border:"1px solid #d0d5dd",borderRadius:7,background:"white",color:"#172b3a",font:"inherit",minHeight:44};
 const label={display:"grid",gap:7,fontSize:13,fontWeight:600,color:"#344054",minWidth:0};
 return <section style={{maxWidth:1080,margin:"0 auto",display:"grid",gap:16}}><div><button className="refresh-button" disabled={busy} onClick={onClose}><ArrowLeft size={17}/> {tr("Back")}</button></div><div style={{border:"1px solid #dbe5e7",borderRadius:16,overflow:"hidden",background:"#f8fafb",boxShadow:"0 12px 36px #123b4612"}}><EntryHeader title={lockedCommunal?(lockedCommunalInvoice?(uiLanguage==="el"?"Προσθήκη κοινόχρηστου τιμολογίου":"Add communal invoice"):(uiLanguage==="el"?"Προσθήκη κοινόχρηστης εργασίας":"Add communal work"))+" — "+communalGroup.name:addModels[page]?.[1]||"Add record"}/><form onSubmit={submit} style={{padding:"clamp(16px,3vw,30px)"}}><fieldset disabled={busy} style={{border:0,padding:0,margin:0,minWidth:0}}>{rows.map((row,i)=><section key={i} style={{padding:24,background:"white",border:"1px solid #dfe7ea",borderRadius:16,marginBottom:16,boxShadow:"0 2px 8px #123b4608"}}>{page==="groupedWork"&&<div style={{display:"flex",justifyContent:"space-between",marginBottom:16}}><strong>{tr("Work entry")} {i+1}</strong>{rows.length>1&&<button type="button" className="refresh-button" onClick={()=>setRows(r=>r.filter((_,j)=>j!==i))}>{tr("Remove")}</button>}</div>}<div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(100%,260px),1fr))",gap:20}}>{page==="workEntries"&&!lockedCommunal&&<div style={{...label,gridColumn:"1 / -1"}}>{tr("Work type")}<div style={{display:"flex",gap:10,flexWrap:"wrap"}}>{[["regular","Regular Work"],["construction","Construction Work"],["extra","Extra Check"]].filter(([key])=>key==="regular"||!cleaningDepartment(rows[0]?.employee)).map(([value,name])=><button key={name} type="button" aria-pressed={(extra?"extra":special?"construction":"regular")===value} className={(extra?"extra":special?"construction":"regular")===value?"primary-button":"refresh-button"} onClick={()=>{setMore([]);setSpecial(value==="construction");setExtra(value==="extra");setProject("");setFlatPricing(false);setFlatFee("");}}>{tr(name)}</button>)}</div>{extra&&<div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(100%,260px),1fr))",gap:20}}><label style={label}>{tr("Extra Check title")} *<input style={control} required maxLength={200} value={extraTitle} onChange={e=>setExtraTitle(e.target.value)}/></label><label style={label}>{tr("Flat customer charge (€)")} *<input style={control} required type="number" min="0" step="0.01" value={extraFee} onChange={e=>setExtraFee(e.target.value)}/><span>{tr("One fee for the entire check, including group work.")}</span></label></div>}{special&&<label style={label}>{tr("Construction project")} *<SearchableSelect className="h-11 w-full rounded-lg border border-teal-200 bg-white px-4 text-sm text-slate-700 focus:ring-2 focus:ring-teal-500/30" required value={project} disabled={!houseId||projectLoading} onChange={e=>setProject(e.target.value)}><option value="">{tr(projectLoading?"Loading...":"Select an active project")}</option>{projects.map(p=><option key={p.id} value={String(p.id)}>{p.title}</option>)}</SearchableSelect>{projectError&&<span role="alert">{projectError}</span>}{houseId&&!projectLoading&&!projectError&&!projects.length&&<span>{tr("No active construction projects for this villa.")}</span>}</label>}</div>}{isInvoice&&!lockedCommunalInvoice&&<div style={{...label,gridColumn:"1 / -1",border:"1px solid #dfe7ea",borderRadius:7,padding:16}}><label style={label}>{tr("Construction project")}<SearchableSelect style={control} value={invoiceProjectId} disabled={invoiceProjectLoading} onChange={e=>{setInvoiceProjectId(e.target.value);}}><option value="">{tr(invoiceProjectLoading?"Loading...":"Normal invoice (no project)")}</option>{invoiceProjects.map(p=><option key={p.id} value={String(p.id)}>{p.customer_name} — {p.house_name} — {p.title}{p.completed?` (${tr("Completed")})`:""}</option>)}</SearchableSelect></label>{invoiceProjectError&&<span role="alert">{invoiceProjectError}</span>}{invoiceProject&&<><span>{tr("Villa")}: {invoiceProject.house_name} · {tr("Ownership")}: {tr(invoiceProject.billing_method==="fixed"?"Company":"Customer")}</span><label style={label}>{tr("Purchase type")}<select style={control} value={purchaseType} onChange={e=>setPurchaseType(e.target.value)}>{[["materials","Materials"],["subcontractor","Subcontractor"],["other","Other direct cost"]].map(([v,l])=><option key={v} value={v}>{tr(l)}</option>)}</select></label></>}</div>}{fields.filter(x=>visible(x,row)).map(x=>{let options=x.key==="service"&&["workEntries","groupedWork"].includes(page)?opts(servicesFor(row.employee)):x.options||[];if(isInvoice&&x.key==="house")options=opts(villas.filter(v=>String(relationId(v.customer))===row.customer_ui));return <label key={x.key} style={{...label,...(["textarea","file"].includes(x.type)?{gridColumn:"1 / -1"}:{})}}>{tr(x.key==="hours"&&page==="workEntries"&&wasGroup&&hoursMode==="total"?"Total group hours":x.label)}{x.required?" *":""}{x.type==="select"?<SearchableSelect exactKind={["customer","customer_ui"].includes(x.key)?"customers":x.key==="house"?"villas":undefined} exactCustomer={isInvoice&&x.key==="house"?row.customer_ui:undefined} searchText={id=>["customer","customer_ui"].includes(x.key)?customerSearchText(data.customers.find(c=>String(c.id)===id),data):x.key==="house"?villaSearchText(data.villas.find(v=>String(v.id)===id),data):""} className="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full" required={x.required} value={row[x.key]} onChange={e=>change(i,x.key,e.target.value)}><option value="">{tr("Select")}</option>{options.map(([v,l])=><option key={v} value={v}>{tr(l)}</option>)}</SearchableSelect>:x.type==="textarea"?<textarea style={{...control,minHeight:90}} required={x.required} value={row[x.key]} onChange={e=>change(i,x.key,e.target.value)}/>:x.type==="checkbox"?<input type="checkbox" checked={!!row[x.key]} onChange={e=>change(i,x.key,e.target.checked)}/>:x.type==="file"?<div style={{display:"grid",justifyItems:"center",gap:10,padding:28,border:"1px dashed #80aaa4",borderRadius:10,background:"#f0f8f7",color:"#24564e"}}><UploadCloud size={38}/>{tr("Choose receipt")}<input type="file" accept={page==="companyGas"?".pdf":".pdf,image/*"} style={control} onChange={e=>change(i,x.key,e.target.files[0]||null)}/></div>:<input style={control} lang="en-GB" type={x.type} required={x.required} min={x.type==="number"?0:undefined} step={x.type==="number"?"0.01":undefined} value={row[x.key]} onChange={e=>change(i,x.key,e.target.value)}/>}</label>})}{page==="workEntries"&&<div style={{...label,gridColumn:"1 / -1",border:"1px solid #dfe7ea",borderRadius:7,padding:16,background:"white",width:"100%",justifySelf:"stretch",boxSizing:"border-box"}}><label style={{display:"flex",alignItems:"center",gap:8}}><input type="checkbox" checked={wasGroup} onChange={e=>{setWasGroup(e.target.checked);if(e.target.checked)suggestGroup(row.employee);else{setSelectedGroup("");setCompanions([]);}}}/>{tr("Was group")}</label>{wasGroup&&<><label style={label}>{tr("Saved employee group")}<SearchableSelect value={selectedGroup} onChange={e=>applyGroup(matchingGroups(row.employee).find(g=>String(g.id)===e.target.value),row.employee)}><option value="">{tr("Manual selection")}</option>{matchingGroups(row.employee).map(g=><option key={g.id} value={String(g.id)}>{g.name}</option>)}</SearchableSelect></label><div className="flex flex-wrap gap-2">{[["individual","Hours per employee"],["total","Total group hours"]].map(([mode,label])=><button key={mode} type="button" aria-pressed={hoursMode===mode} className={hoursMode===mode?"primary-button":"rounded-lg border border-teal-200 bg-white px-3 py-2 text-sm text-teal-800"} onClick={()=>setHoursMode(mode)}>{tr(label)}</button>)}</div>{companions.map((id,j)=><div key={j} style={{display:"flex",alignItems:"center",gap:6}}><GroupEmployeePicker value={id} options={employees.filter(e=>String(e.id)!==String(row.employee)&&!companions.some((v,k)=>k!==j&&v===String(e.id)))} onChange={v=>setCompanions(old=>old.map((x,k)=>k===j?v:x))}/><button type="button" style={{background:"white",color:"#344054",border:"1px solid #d0d5dd",borderRadius:6,padding:"7px 10px",width:"fit-content",maxWidth:"100%",cursor:"pointer",font:"inherit"}} onClick={()=>setCompanions(old=>old.filter((_,k)=>k!==j))}>{tr("Remove")}</button></div>)}<button type="button" style={{background:"white",color:"#344054",border:"1px solid #d0d5dd",borderRadius:6,padding:"7px 10px",width:"fit-content",maxWidth:"100%",cursor:"pointer",font:"inherit"}} disabled={!row.employee||companions.length>=49} onClick={()=>setCompanions(old=>[...old,""])}>+ {tr("Add another employee to group")}</button><span>{tr("Employees")}: {row.employee?1+companions.filter(Boolean).length:0} · {tr("Total labour hours")}: {row.employee?Number(((Number(row.hours)||0)*(hoursMode==="total"?1:1+companions.filter(Boolean).length)).toFixed(2)):0}{hoursMode==="total"&&row.employee&&(()=>{const n=1+companions.filter(Boolean).length,c=Math.round((Number(row.hours)||0)*100),b=Math.floor(c/n),r=c%n;return ` · ${tr("Hours per employee")}: ${r?`${(b/100).toFixed(2)}–${((b+1)/100).toFixed(2)}`:(b/100).toFixed(2)}`;})()}</span></>}</div>}</div></section>)}{page==="groupedWork"&&<button type="button" className="refresh-button" disabled={rows.length>=50} onClick={()=>setRows(r=>[...r,blank()])}>+ {tr("Add row")}</button>}{((page==="workEntries"&&!special&&!extra)||page==="groupedWork")&&<div className="my-4"><RegistrationPricing checked={flatPricing} onChange={e=>setFlatPricing(e.target.checked)}><label style={label}>{tr("Agreed flat fee")} (€) *<input style={control} type="number" min="0" max="99999999.99" step="0.01" required value={flatFee} onChange={e=>setFlatFee(e.target.value)}/></label></RegistrationPricing></div>}{page==="workEntries"&&!special&&!villaGroup&&<><div className="space-y-4">{more.map((r,i)=><section key={i} className="overflow-hidden rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6"><div className="mb-5 flex items-center justify-between gap-3 border-b border-slate-100 pb-4"><strong className="flex items-center gap-3 text-sm text-slate-800"><span className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-50 font-bold text-teal-700">{String(i+2).padStart(2,"0")}</span>{tr(extra?"Extra Check":"Work entry")}</strong><button type="button" className="refresh-button" onClick={()=>setMore(old=>old.filter((_,j)=>j!==i))}>{tr("Remove")}</button></div><div className="grid gap-5 md:grid-cols-2">{!extra&&<RegistrationPricing checked={!!r.flatPricing} onChange={e=>setMore(old=>old.map((v,j)=>j===i?{...v,flatPricing:e.target.checked,fee:e.target.checked?v.fee:""}:v))}/>}{[...work.filter(x=>["house","hours","description",...(!extra?["service"]:[])].includes(x.key)),...(extra?[txt("title","Extra Check title",true)]:[]),...((extra||r.flatPricing)?[num("fee",extra?"Flat customer charge (€)":"Agreed flat fee", "",true)]:[])].map(x=><label key={x.key} style={label}>{tr(x.label)}{x.type==="select"?<SearchableSelect exactKind={x.key==="house"?"villas":undefined} style={control} required value={r[x.key]} onChange={e=>setMore(old=>old.map((v,j)=>j===i?{...v,[x.key]:e.target.value}:v))}><option value="">{tr("Select")}</option>{(x.key==="service"?opts(servicesFor(rows[0].employee)):x.options).map(([v,l])=><option key={v} value={v}>{tr(l)}</option>)}</SearchableSelect>:x.type==="textarea"?<textarea style={control} value={r[x.key]} onChange={e=>setMore(old=>old.map((v,j)=>j===i?{...v,[x.key]:e.target.value}:v))}/>:<input style={control} type={x.type} required={x.required} min={x.key==="hours"?"0.01":"0"} step="0.01" value={r[x.key]} onChange={e=>setMore(old=>old.map((v,j)=>j===i?{...v,[x.key]:e.target.value}:v))}/>}</label>)}</div></section>)}</div><button type="button" className="my-4 flex w-full items-center justify-center rounded-xl border-2 border-dashed border-teal-300 bg-teal-50 px-4 py-4 text-sm font-semibold text-teal-800 transition-colors hover:bg-teal-100 disabled:opacity-50" disabled={more.length>=49} onClick={()=>setMore(old=>[...old,{house:"",service:old.at(-1)?.service||rows[0].service,hours:"",description:"",fee:"",title:""}])}>+ {tr("Add more entries")}</button></>}{page==="programs"&&<p className="text-sm text-slate-600">{tr("Seasonal programs must not overlap in billing months.")}</p>}{(error)&&<p role="alert" style={{padding:16,background:"#fee2e2",color:"#991b1b",borderRadius:10}}>{error}</p>}<div style={{display:"flex",justifyContent:"flex-end",flexWrap:"wrap",gap:12,marginTop:24,paddingTop:20,borderTop:"1px solid #dfe7ea"}}><button type="button" className="refresh-button" onClick={onClose}>{tr("Cancel")}</button><button type="submit" className="primary-button" disabled={busy} style={{background:"#24564e",color:"white",padding:"11px 22px",borderRadius:7}}><CheckCircle2 size={18}/> {tr(busy?"Saving...":"Save record")}</button>{page==="companyGas"&&<button type="submit" value="add-more" className="rounded-lg border border-teal-700 bg-white px-5 py-3 text-sm font-semibold text-teal-800 transition-colors hover:bg-teal-50 disabled:opacity-50" disabled={busy}>{uiLanguage==="el"?"Αποθήκευση και προσθήκη άλλης":"Save and add more"}</button>}</div></fieldset></form></div></section>;
}

function RegistrationPricing({checked,onChange,children}) {
 return <div className={`col-span-full rounded-xl border p-4 transition-colors ${checked?"border-teal-400 bg-teal-50":"border-slate-200 bg-slate-50"}`}><label className="flex cursor-pointer items-center justify-between gap-4"><span className="flex items-center gap-3"><span className="flex h-9 w-9 items-center justify-center rounded-lg bg-white text-lg font-bold text-teal-700 shadow-sm">€</span><span className="grid gap-1"><span className="text-sm font-semibold text-slate-800">{tr("Special pricing")}</span><span className="text-xs font-normal text-slate-500">{tr("One fee for the entire job, including all employees.")}</span></span></span><input type="checkbox" className="h-5 w-5 shrink-0 cursor-pointer accent-teal-700" checked={checked} onChange={onChange}/></label>{checked&&children&&<div className="mt-4 border-t border-teal-200 pt-4">{children}</div>}</div>;
}


function PaymentEntryForm({kind,data,ready,apiRequest,onRefresh,onClose}) {
  const supplier=kind==="supplier";
  const [party,setParty]=useState("");
  const [mode,setMode]=useState(supplier?"invoice":"account");
  const [invoice,setInvoice]=useState("");
  const [amount,setAmount]=useState("");
  const [date,setDate]=useState(getTodayLocalDate());
  const [receipt,setReceipt]=useState(null);
  const [notes,setNotes]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const parties=supplier?data.suppliers:data.customers;
  const payments=supplier?data.supplierPayments:data.customerPayments;
  const cents=v=>Math.round(Number(v)*100);
  const options=data.invoices.filter(i=>party && (supplier ? String(relationId(i.supplier))===party : i.ownership==="customer" && String(relationId(data.villas.find(v=>String(v.id)===String(relationId(i.house)))?.customer))===party)).map(i=>({...i,remaining:cents(i.amount)-payments.filter(p=>String(relationId(p.invoice))===String(i.id)).reduce((a,p)=>a+cents(p.amount),0)})).filter(i=>i.remaining>0);
  const selected=options.find(i=>String(i.id)===invoice);
  const valid=ready && party && date && Number.isFinite(Number(amount)) && cents(amount)>0 && (mode!=="invoice" || (selected && cents(amount)<=selected.remaining));
  async function submit(e){
    e.preventDefault(); if(!valid||busy)return; setBusy(true);setError("");const feedback=saveFeedbackStart();
    const body=new FormData();body.append(supplier?"supplier":"customer",party);body.append("payment_date",date);body.append("amount",amount);body.append("notes",notes);if(mode==="invoice")body.append("invoice",invoice);if(receipt)body.append("receipt",receipt);
    try{await apiRequest(supplier?"/supplier-payments/":"/customer-payments/",{method:"POST",body});onClose();saveFeedbackSuccess(feedback);await onRefresh();}catch(e){setError(e.message);saveFeedbackError(feedback,e);}finally{setBusy(false);}
  }
  const field={display:"grid",gap:7,fontWeight:600,fontSize:13,color:"#344054",minWidth:0};
  const control={width:"100%",boxSizing:"border-box",padding:"11px 12px",border:"1px solid #d0d5dd",borderRadius:7,background:"#fff",color:"#172b3a",font:"inherit",fontWeight:400,minHeight:44};
  const customerBalance=!supplier?customerAccountSplit(data,getTodayLocalDate()).get(party)?.balance:undefined;
  const total=selected?cents(selected.amount):0;
  const paid=selected?total-selected.remaining:0;
  const after=selected?Math.max(0,selected.remaining-(Number.isFinite(Number(amount))?cents(amount):0)):0;
  const percent=total>0?Math.min(100,Math.max(0,paid/total*100)):0;
  return <section style={{maxWidth:1080,margin:"0 auto",display:"grid",gap:16}}>
    <div><button type="button" className="refresh-button" disabled={busy} onClick={onClose}><ArrowLeft size={17}/> {tr("Back to payments")}</button></div>
    <div style={{border:"1px solid #dbe5e7",borderRadius:16,overflow:"hidden",background:"#fff",boxShadow:"0 12px 36px #123b4612"}}><header style={{display:"flex",alignItems:"center",gap:16,padding:"26px 30px",background:"linear-gradient(115deg,#123b46 0%,#17645e 75%,#238479 100%)",borderBottom:"1px solid #17645e",flexWrap:"wrap"}}><div style={{display:"grid",placeItems:"center",width:48,height:48,border:"1px solid #ffffff40",borderRadius:12,background:"#ffffff20",color:"white"}}><Wallet size={23}/></div><div><h1 style={{margin:0,fontSize:28,fontWeight:650,letterSpacing:"-0.8px",color:"#fff"}}>{tr(supplier?"Add Supplier Payment":"Add Customer Payment")}</h1><p style={{margin:"6px 0 0",color:"#d6eeeb",fontSize:14}}>{tr(supplier?"Company Invoice Payments":"Customer Payments & Invoices")}</p></div></header>
    <form onSubmit={submit} style={{padding:"clamp(16px,3vw,30px)",background:"#f8fafb"}}><fieldset disabled={busy} style={{border:0,padding:0,margin:0,minWidth:0}}>
    <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(100%,320px),1fr))",gap:20,alignItems:"stretch"}}>
    <section className="panel" style={{padding:24,borderRadius:12,border:"1px solid #dfe7ea",boxShadow:"0 2px 6px #10182808",background:"#fff",display:"grid",gap:20}}><h2 style={{margin:0,fontSize:17,fontWeight:650,color:"#101828",paddingBottom:14,borderBottom:"1px solid #eaecf0"}}>{tr("Payment details")}</h2>
    <label style={field}>{tr(supplier?"Supplier":"Customer")}<SearchableSelect exactKind={supplier?undefined:"customers"} className="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full" required value={party} onChange={e=>{setParty(e.target.value);setInvoice("");setAmount("");}}><option value="">{tr("Select")}</option>{[...parties].sort((a,b)=>a.name.localeCompare(b.name)).map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</SearchableSelect></label>

    {mode==="invoice"&&<label style={field}>{tr("Invoice")}<SearchableSelect className="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full" required disabled={!party} value={invoice} onChange={e=>{setInvoice(e.target.value);const i=options.find(i=>String(i.id)===e.target.value);setAmount(i?(i.remaining/100).toFixed(2):"");}}><option value="">{tr(!party||options.length?"Select invoice":"No outstanding invoices")}</option>{options.map(i=><option key={i.id} value={i.id}>{i.invoice_number} — {money(i.remaining/100)}</option>)}</SearchableSelect></label>}
    {!supplier&&party&&customerBalance!==undefined&&<p>{tr("Unpaid / credit")}: {money(customerBalance)} · {tr("After this payment")}: {money(customerBalance-number(amount))}</p>}
    <label style={field}>{tr("Payment date")}<input style={control} required lang="en-GB" type="date" value={date} onChange={e=>setDate(e.target.value)}/></label>
    <label style={field}>{tr("Amount")} (€)<input style={{...control,fontSize:20,fontWeight:600}} required type="number" min="0.01" step="0.01" max={mode==="invoice"&&selected?selected.remaining/100:undefined} value={amount} onChange={e=>setAmount(e.target.value)}/></label>
    <label style={field}>{tr("Notes")}<textarea style={{...control,minHeight:90,resize:"vertical"}} value={notes} onChange={e=>setNotes(e.target.value)}/></label></section>
    <div style={{display:"flex",flexDirection:"column",gap:20,minWidth:0}}>{(mode!=="invoice"||selected)&&<section className="panel" style={{padding:24,borderRadius:12,border:"1px solid #dfe7ea",boxShadow:"0 2px 6px #10182808",background:"#fff",display:"grid",gap:18}}><h2 style={{margin:0,fontSize:17,fontWeight:650,color:"#101828",paddingBottom:14,borderBottom:"1px solid #eaecf0"}}>{tr(mode==="invoice"?"Invoice summary":"Customer balance")}</h2>
    {mode==="invoice"?(selected?<><div style={{color:"#64748b"}}>{tr("Amount")}<div style={{fontSize:32,fontWeight:750,color:"#183b40"}}>{money(total/100)}</div></div><div style={{display:"flex",justifyContent:"space-between",color:"#27805c"}}><span>{tr("Paid")}</span><strong>{money(paid/100)}</strong></div><div role="progressbar" aria-label={tr("Paid")} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} style={{height:6,background:"#eaecf0",borderRadius:20,overflow:"hidden"}}><div style={{height:"100%",width:`${percent}%`,background:"#27805c"}}/></div><div style={{padding:"16px 0",borderTop:"1px solid #eaecf0",color:"#344054"}}>{tr("Outstanding")}<div style={{fontSize:30,fontWeight:750}}>{money(selected.remaining/100)}</div></div><div style={{padding:16,background:"#f8faf9",border:"1px solid #e4e7ec",color:"#24564e",borderRadius:8}}><CheckCircle2 size={20}/> {tr("After this payment")}<div style={{fontSize:26,fontWeight:700}}>{money(after/100)}</div></div>{cents(amount)>selected.remaining&&<p role="alert" style={{color:"#b91c1c"}}>{tr("Payment exceeds outstanding balance")}</p>}</>:null):<><p>{tr("Register a service payment")}</p><strong style={{fontSize:30}}>{money(Number(amount)||0)}</strong></>}
    </section>}<section className="panel" style={{padding:24,borderRadius:12,border:"1px solid #dfe7ea",boxShadow:"0 2px 6px #10182808",background:"#fff",marginTop:"auto",marginBottom:"auto"}}><h2 style={{marginTop:0,fontSize:18}}>{tr("Receipt")}</h2><label style={{...field,border:"1px dashed #80aaa4",borderRadius:10,padding:"32px 20px",minHeight:210,alignContent:"center",textAlign:"center",justifyItems:"center",background:"#f0f8f7",color:"#24564e",cursor:"pointer"}}><UploadCloud size={38}/><strong>{tr("Choose receipt")}</strong><span>{tr("PDF or image")}</span><input style={{...control,fontSize:12,padding:8,minHeight:36}} type="file" accept=".pdf,image/*,.heic,.heif" onChange={e=>setReceipt(e.target.files[0]||null)}/>{receipt&&<span style={{overflowWrap:"anywhere"}}>{receipt.name}</span>}</label></section></div></div>
    {error&&<p role="alert" style={{padding:16,background:"#fee2e2",color:"#991b1b",borderRadius:10}}>{error}</p>}
    <div style={{display:"flex",justifyContent:"flex-end",gap:12,marginTop:24,paddingTop:20,borderTop:"1px solid #dfe7ea",flexWrap:"wrap"}}><button type="button" className="refresh-button" onClick={onClose}>{tr("Cancel")}</button><button type="submit" className="primary-button" style={{padding:"11px 22px",borderRadius:7,background:"#24564e",color:"white",opacity:valid&&!busy?1:0.5}} disabled={!valid||busy}><CheckCircle2 size={18}/> {tr(busy?"Saving...":"Save payment")}</button></div></fieldset></form></div></section>;

}

function SupplierAccountPayment({data,ready,apiRequest,onRefresh,onClose}) {
  const [supplier,setSupplier]=useState(""), [selectedIds,setSelectedIds]=useState([]), [date,setDate]=useState(getTodayLocalDate()), [notes,setNotes]=useState(""), [busy,setBusy]=useState(false), [error,setError]=useState(""), [partial,setPartial]=useState(""), [receipt,setReceipt]=useState(null);
  const cents=v=>Math.round(number(v)*100);
  const invoices=data.invoices.filter(i=>supplier&&String(relationId(i.supplier))===supplier);
  const payments=data.supplierPayments.filter(p=>supplier&&String(relationId(p.supplier))===supplier);
  const rows=invoices.map(i=>({...i,remaining:cents(i.amount)-payments.filter(p=>String(relationId(p.invoice))===String(i.id)).reduce((a,p)=>a+cents(p.amount),0)})).filter(i=>i.remaining>0).sort((a,b)=>String(a.invoice_date).localeCompare(String(b.invoice_date))||Number(a.id)-Number(b.id));
  const invoiced=invoices.reduce((a,i)=>a+cents(i.amount),0), paid=payments.reduce((a,p)=>a+cents(p.amount),0), balance=invoiced-paid;
  const selected=rows.filter(i=>selectedIds.includes(String(i.id))), total=selected.reduce((a,i)=>a+i.remaining,0), outstanding=rows.reduce((a,i)=>a+i.remaining,0);
  const amount=partial===""?total:cents(partial), single=selected.length===1;
  const mismatch=balance!==outstanding;
  const valid=ready&&!busy&&supplier&&date&&selected.length>0&&selected.length<=500&&amount>0&&amount<=total&&(single||amount===total)&&amount<=balance&&!mismatch;
  function choose(ids){setSelectedIds(ids);setPartial("");setError("");}
  function toggleInvoice(id){const key=String(id);setSelectedIds(prev=>prev.includes(key)?prev.filter(v=>v!==key):[...prev,key]);setPartial("");setError("");}
  function selectThrough(invoice){choose(rows.filter(i=>String(i.invoice_date)<=String(invoice.invoice_date)).map(i=>String(i.id)));}
  async function submit(e){e.preventDefault();if(!valid)return;if(!window.confirm(`${tr("Save payment")}: ${money(amount/100)} (${selected.length} ${tr("Invoices")})?`))return;setBusy(true);setError("");const feedback=saveFeedbackStart();try{if(single){const body=new FormData();body.append("supplier",supplier);body.append("invoice",selected[0].id);body.append("payment_date",date);body.append("amount",(amount/100).toFixed(2));body.append("notes",notes);if(receipt)body.append("receipt",receipt);await apiRequest("/supplier-payments/?scope=supplier-ledger",{method:"POST",body});}else{const body=new FormData();body.append("supplier",supplier);selected.forEach(i=>body.append("invoice_ids",String(i.id)));body.append("payment_date",date);body.append("notes",notes);if(receipt)body.append("receipt",receipt);await apiRequest("/supplier-payments/bulk-pay/?scope=supplier-ledger",{method:"POST",body});}choose([]);saveFeedbackSuccess(feedback);onClose();await onRefresh();}catch(e){setError(e.message);saveFeedbackError(feedback,e);}finally{setBusy(false);}}
  return <section className="panel" style={{maxWidth:1100,margin:"0 auto"}}><button type="button" className="refresh-button" disabled={busy} onClick={onClose}><ArrowLeft size={17}/> {tr("Back to payments")}</button><h1>{tr("Add Supplier Payment")}</h1><form onSubmit={submit}><fieldset disabled={busy||!ready} style={{border:0,padding:0,minWidth:0}}><label>{tr("Supplier")}<SearchableSelect required value={supplier} onChange={e=>{setSupplier(e.target.value);setReceipt(null);choose([]);}}><option value="">{tr("Select")}</option>{[...data.suppliers].sort((a,b)=>a.name.localeCompare(b.name)).map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</SearchableSelect></label>{supplier&&<><div style={{display:"flex",flexWrap:"wrap",gap:24,margin:"20px 0"}}>{[["Total invoiced",invoiced],["Total payments",paid],["Outstanding",balance]].map(([label,value])=><div key={label}><div className="muted">{tr(label)}</div><strong style={{fontSize:24}}>{money(value/100)}</strong></div>)}</div>{mismatch&&<p role="alert">{tr("Account balance differs from linked invoice balances. Review general payments before settling invoices.")}</p>}<p>{uiLanguage==="el"?"Επιλέξτε ή αποεπιλέξτε τιμολόγια με κλικ. Χρησιμοποιήστε το κουμπί ημερομηνίας για επιλογή όλων έως εκείνη την ημερομηνία.":"Click invoices to select or deselect them. Use the date button to select all outstanding invoices through that date."}</p><div style={{display:"flex",gap:12,margin:"12px 0"}}><button type="button" className="refresh-button" disabled={!rows.length} onClick={()=>choose(rows.map(i=>String(i.id)))}>{tr("Select all")}</button><button type="button" className="refresh-button" onClick={()=>choose([])}>{tr("Clear selection")}</button></div><div className="table-scroll" style={{maxHeight:420,overflow:"auto"}}><table><thead><tr>{["Select","Invoice","Ownership","Date","Outstanding"].map(x=><th key={x}>{tr(x)}</th>)}</tr></thead><tbody>{rows.map(i=><tr key={i.id} onClick={()=>toggleInvoice(i.id)} style={{cursor:"pointer",background:selectedIds.includes(String(i.id))?"#e5f4ef":undefined}}><td><input type="checkbox" aria-label={`${tr("Pay up to here")} ${i.invoice_number}`} checked={Boolean(selectedIds.includes(String(i.id)))} onClick={e=>e.stopPropagation()} onChange={()=>toggleInvoice(i.id)}/></td><td><button type="button" className="refresh-button" onClick={e=>{e.stopPropagation();toggleInvoice(i.id);}}>{i.invoice_number}</button></td><td>{tr(i.ownership==="company"?"Company":"Customer")}</td><td><button type="button" className="refresh-button" title={tr("Pay up to here")} onClick={e=>{e.stopPropagation();selectThrough(i);}}>{dateLabel(i.invoice_date)} · {uiLanguage==="el"?"Έως εδώ":"Pay through"}</button></td><td>{money(i.remaining/100)}</td></tr>)}</tbody></table>{!rows.length&&<p>{tr("No outstanding invoices")}</p>}</div><div className="mt-6 overflow-hidden rounded-2xl border border-teal-200 bg-white shadow-sm">
  <div className="grid gap-4 bg-teal-50 p-5 sm:grid-cols-3 sm:p-6">
    <div><p className="m-0 text-xs font-semibold uppercase tracking-wide text-teal-800">{tr("Selected invoices")}</p><p className="mt-2 text-2xl font-bold tabular-nums text-slate-800">{selected.length} <span className="text-sm font-medium text-slate-500">/ {rows.length}</span></p></div>
    <div><p className="m-0 text-xs font-semibold uppercase tracking-wide text-teal-800">{tr("Total to pay")}</p><p className="mt-2 text-3xl font-bold tabular-nums text-teal-800">{money(amount/100)}</p></div>
    <div><p className="m-0 text-xs font-semibold uppercase tracking-wide text-teal-800">{tr("Remaining supplier balance")}</p><p className="mt-2 text-2xl font-bold tabular-nums text-slate-800">{money((balance-amount)/100)}</p></div>
  </div>
  <div className="grid gap-5 p-5 sm:p-6">
    {selected.length>500&&<p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{tr("Maximum 500 invoices per payment. Select a smaller batch.")}</p>}
    <h2 className="m-0 flex items-center gap-2 text-lg font-semibold text-slate-800"><CreditCard size={20}/> {tr("Payment details")}</h2>
    <div className="grid gap-4 sm:grid-cols-2">
      <label className="grid gap-2 text-sm font-semibold text-slate-700">{tr("Payment date")}<input className="h-11 w-full rounded-lg border border-teal-200 bg-white px-3 text-sm focus:ring-2 focus:ring-teal-500/30" required type="date" value={date} onChange={e=>setDate(e.target.value)}/></label>
      {single&&<label className="grid gap-2 text-sm font-semibold text-slate-700">{tr("Amount")} (€)<input className="h-11 w-full rounded-lg border border-teal-200 bg-white px-3 text-sm" type="number" min="0.01" max={total/100} step="0.01" value={partial===""?(total/100).toFixed(2):partial} onChange={e=>setPartial(e.target.value)}/></label>}
      <label className="grid gap-2 text-sm font-semibold text-slate-700 sm:col-span-2">{tr("Notes")}<textarea className="min-h-24 w-full rounded-lg border border-teal-200 bg-white p-3 text-sm focus:ring-2 focus:ring-teal-500/30" value={notes} onChange={e=>setNotes(e.target.value)}/></label>
    </div>
    <div className="grid gap-2"><span className="text-sm font-semibold text-slate-700">{tr("Receipt")} {tr("(optional)")}</span><label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed border-teal-300 bg-teal-50/50 p-6 text-center text-teal-800 hover:bg-teal-50"><UploadCloud size={30}/><span className="font-semibold">{tr("Choose receipt")}</span><span className="text-xs text-slate-500">{tr("PDF or image")}</span><input key={supplier} className="max-w-full text-sm" type="file" accept=".pdf,.jpg,.jpeg,.png,.webp,.gif,.bmp,.tif,.tiff,.heic,.heif" onChange={e=>setReceipt(e.target.files[0]||null)}/>{receipt&&<span className="break-all text-sm font-medium">{receipt.name}</span>}</label></div>
    <button type="submit" disabled={!valid} className="flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-teal-700 px-5 py-3 font-semibold text-white shadow-sm hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50"><CheckCircle2 size={20}/>{tr(busy?"Saving...":"Save payment")} · {money(amount/100)}</button>
  </div>
</div></>}</fieldset></form>{error&&<p role="alert">{error}</p>}</section>;
}

function PaymentsAnalytics({ kind, data, onRefresh, paymentsReady, apiRequest }) {
  const [adding,setAdding]=useState(false);
  const isSupplier = kind === "supplier";
  const payments = isSupplier ? data.supplierPayments : data.customerPayments;
  const parties = isSupplier ? data.suppliers : data.customers;
  const title = isSupplier ? "Company Invoice Payments" : "Customer Payments & Invoices";
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [chartSearch, setChartSearch] = useState("");
  const [chartPage, setChartPage] = useState(1);
  const [chartDisplay, setChartDisplay] = useState("bar");
  const [totalDisplay, setTotalDisplay] = useState("bar");
  const today = getTodayLocalDate();
  const enriched = useMemo(() => payments.map((payment) => ({
    ...payment,
    partyName: resolveName(isSupplier ? payment.supplier : payment.customer, parties,
      isSupplier ? payment.supplier_name : payment.customer_name),
  })), [payments, parties, isSupplier]);
  const visiblePayments = enriched.filter((r) =>
    searchMatch([r.partyName, r.reference, r.notes, r.payment_date, r.amount], search.trim().toLowerCase())
  );
  const paymentPages = Math.max(1, Math.ceil(visiblePayments.length / 10));
  const safePage = Math.min(page, paymentPages);
  const pageRows = visiblePayments.slice((safePage - 1) * 10, safePage * 10);
  const totals = useMemo(() => {
    const map = new Map(parties.map((p) => [String(p.id), { id: p.id, name: p.name || `#${p.id}`, paid: 0, charged: 0 }]));
    if (!isSupplier) { const split=customerAccountSplit(data,today); return [...map.values()].map(r=>{const a=split.get(String(r.id));return {...r,...a,paid:a.paid,charged:a.charged,balance:a.balance,unpaid:a.outstanding};}); }
    enriched.forEach((payment) => {
      if (payment.payment_date && payment.payment_date > today) return;
      const id = relationId(isSupplier ? payment.supplier : payment.customer);
      const party = map.get(String(id));
      if (party) party.paid += number(payment.amount);
    });
    if (isSupplier) {
      data.invoices.forEach((invoice) => {

        if (invoice.invoice_date && invoice.invoice_date > today) return;
        const party = map.get(String(relationId(invoice.supplier)));
        if (party) party.charged += number(invoice.amount);
      });
    } else {
      const villaCustomer = new Map(data.villas.map((v) => [String(v.id), relationId(v.customer)]));
      data.workEntries.forEach((entry) => {
        if (entry.work_date && entry.work_date > today) return;
        const customerId = villaCustomer.get(String(relationId(entry.house ?? entry.villa ?? entry.house_id)));
        const party = map.get(String(customerId));
        if (party) party.charged += number(entry.customer_charge);
      });
      data.invoices.forEach((invoice) => {
        if (invoice.invoice_date && invoice.invoice_date > today) return;
        const customerId = villaCustomer.get(String(relationId(invoice.house ?? invoice.house_id)));
        const party = map.get(String(customerId));
        if (party) party.charged += number(invoice.amount);
      });
      data.programs.forEach((program) => {
        const customerId = villaCustomer.get(String(relationId(program.house ?? program.villa ?? program.house_id)));
        const party = map.get(String(customerId));
        if (!party || !program.start_date) return;
        let [year, month] = program.start_date.slice(0, 7).split("-").map(Number);
        const last = (program.end_date || today).slice(0, 7);
        let count = 0;
        while (`${year}-${String(month).padStart(2, "0")}` <= last &&
               `${year}-${String(month).padStart(2, "0")}` <= today.slice(0, 7) && count < 2400) {
          count++; month++;
          if (month > 12) { year++; month = 1; }
        }
        party.charged += count * number(program.price);
      });
    }
    return [...map.values()].map((r) => ({ ...r, unpaid: Math.max(0, r.charged - r.paid), balance: r.charged - r.paid }))
      .sort((a, b) => b.paid - a.paid);
  }, [parties, enriched, data, isSupplier, today]);
  const totalPaid = totals.reduce((sum, r) => sum + r.paid, 0);
  const totalUnpaid = totals.reduce((sum, r) => sum + r.unpaid, 0);
  const filteredCharts = totals.filter((r) => searchMatch(r.name.toLowerCase(), chartSearch.trim().toLowerCase()));
  const chartPages = Math.max(1, Math.ceil(filteredCharts.length / 9));
  const safeChartPage = Math.min(chartPage, chartPages);
  const chartRows = filteredCharts.slice((safeChartPage - 1) * 9, safeChartPage * 9);

  if (adding && isSupplier) return <SupplierAccountPayment data={data} ready={paymentsReady} apiRequest={apiRequest} onRefresh={onRefresh} onClose={()=>setAdding(false)}/>;
  if (adding) return <PaymentEntryForm key={kind} kind={kind} data={data} ready={paymentsReady} apiRequest={apiRequest} onRefresh={onRefresh} onClose={()=>setAdding(false)}/>;
  return <>
    <div className="welcome-row"><div>
      <p className="eyebrow">{tr("PAYMENT STATISTICS")}</p><h1>{tr(title)}</h1>
      <p className="muted">{tr("Recorded payments, outstanding account balances and individual payment charts.")}</p>
    </div><button className="refresh-button" disabled={!paymentsReady} onClick={()=>{setAdding(true);window.scrollTo(0,0);}}>{tr(isSupplier ? "Add Supplier Payment" : "Add Customer Payment")}</button></div>

    <div className="stats-grid">
      <StatCard label={tr("Total payments")} value={money(enriched.reduce((a, r) => a + number(r.amount), 0))} detail={tr("All recorded payments")} icon={Wallet}/>
      <StatCard label={tr("Payment records")} value={enriched.length} detail={tr("Transactions")} icon={CreditCard}/>
      <StatCard label={tr("Average payment")} value={money(enriched.length ? enriched.reduce((a, r) => a + number(r.amount), 0) / enriched.length : 0)} detail={tr("Per transaction")} icon={ChartNoAxesCombined}/>
      <StatCard label={tr("Outstanding")} value={money(totalUnpaid)} detail={tr("Unpaid across accounts")} icon={FileText}/>
    </div>
    <section className="panel" style={{ marginTop: 20 }}>
      <div className="panel-heading"><div><p className="eyebrow">{tr("PAYMENT STATUS")}</p><h2>{tr("Paid vs unpaid")}</h2></div>
        <button className="refresh-button" type="button" onClick={() => setTotalDisplay(v => v === "bar" ? "pie" : "bar")}>{tr(`Switch to ${totalDisplay === "bar" ? "pie" : "bar"} chart`)}</button>
      </div>
      <div style={{ height: isSupplier ? 280 : "auto", width: "100%" }}>{isSupplier ? <PaymentComparisonChart displayType={totalDisplay} paid={totalPaid} unpaid={totalUnpaid}/> : <SplitAccountCharts row={sumSplit(totals)} displayType={totalDisplay}/>} </div>
    </section>
    <section className="panel table-panel" style={{ marginTop: 20 }}>
      <div className="panel-heading"><div><p className="eyebrow">{tr("PAYMENT RECORDS")}</p><h2>{tr(`${title} table`)}</h2></div><span className="record-count">{visiblePayments.length} {tr("records")}</span></div>
      <div className="search-box" style={{ maxWidth: 360, marginBottom: 16 }}><Search size={17}/>
        <input value={search} onChange={e => {setSearch(e.target.value);setPage(1);}} placeholder={tr("Search payments, names, references...")}/>
      </div>
      <div className="table-scroll"><table><thead><tr><th>{tr("Date")}</th><th>{isSupplier ? tr("Supplier") : tr("Customer")}</th><th>{tr("Amount")}</th><th>{tr("Reference")}</th><th>{tr("Notes")}</th><th>{tr("Receipt")}</th></tr></thead>
        <tbody>{pageRows.map((r) => <tr key={r.id}><td>{dateLabel(r.payment_date)}</td><td>{r.partyName}</td><td>{money(r.amount)}</td><td>{r.invoice_number || r.reference || "—"}</td><td>{r.notes || "—"}</td><td><PaymentReceipt record={r}/></td></tr>)}</tbody>
      </table></div>
      {!pageRows.length && <div className="empty-state">{tr("No matching payments.")}</div>}
      <PaginationControls page={safePage} totalPages={paymentPages} totalItems={visiblePayments.length} onPageChange={setPage}/>
    </section>
    {isSupplier && <><CompanyInvoiceRegister data={data} paymentsReady={paymentsReady}/></>}
    <section className="panel" style={{ marginTop: 22 }}>
      <div className="panel-heading"><div><p className="eyebrow">{tr("INDIVIDUAL ACCOUNT CHARTS")}</p><h2>{tr(isSupplier ? "Payment performance by supplier" : "Payment performance by customer")}</h2>
        <p className="muted">{tr("Account-level payments and outstanding balances, sorted by total paid.")}</p></div>
        <button className="refresh-button" type="button" onClick={() => setChartDisplay(v => v === "bar" ? "pie" : "bar")}>{tr(`Switch to ${chartDisplay === "bar" ? "pie" : "bar"} charts`)}</button>
      </div>
      <div className="search-box" style={{ maxWidth: 360, marginBottom: 18 }}><Search size={17}/>
        <input value={chartSearch} onChange={e => {setChartSearch(e.target.value);setChartPage(1);}} placeholder={tr(`Search ${isSupplier ? "supplier" : "customer"} charts...`)}/>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 340px), 1fr))", gap: 18 }}>
        {chartRows.map((r) => <div key={r.id} style={{ minWidth: 0, border: "1px solid #eee9df", borderRadius: 12, padding: 14 }}>
          <h3 style={{ fontSize: 14, margin: "0 0 5px" }}>{r.name}</h3>
          <p className="muted" style={{ fontSize: 11 }}>{tr("Paid")}: {money(r.paid)}</p>
          <div style={{ height: isSupplier ? 205 : "auto" }}>{isSupplier ? <PaymentComparisonChart displayType={chartDisplay} paid={r.paid} unpaid={r.unpaid}/> : <SplitAccountCharts row={r} displayType={chartDisplay}/>} </div>
          <p className="muted" style={{ fontSize: 11 }}>{tr("Charged")}: {money(r.charged)} · {r.balance < 0 ? `${tr("Credit")}: ${money(-r.balance)}` : `${tr("Unpaid")}: ${money(r.unpaid)}`}</p>
        </div>)}
      </div>
      {!chartRows.length && <div className="empty-state">{tr("No matching charts.")}</div>}
      <PaginationControls page={safeChartPage} totalPages={chartPages} totalItems={filteredCharts.length} onPageChange={setChartPage}/>
      <p className="muted" style={{ marginTop: 12 }}>{tr("Account charts include all payments. Programs without start dates are excluded from historical totals.")}</p>
    </section>
  </>;
}


// Invoices have no invoice-level settlement link. Paid/unpaid is supplier-account level.
function InvoiceAnalytics({ data, onRefresh, paymentsReady, ownership, apiRequest, loadAll, token }) {
  const [utilities,setUtilities]=useState(false);
  const [search, setSearch] = useState("");
  const [customerFilter, setCustomerFilter] = useState("");
  const [page, setPage] = useState(1);
  const [chartSearch, setChartSearch] = useState("");
  const [chartPage, setChartPage] = useState(1);
  const [summaryDisplay, setSummaryDisplay] = useState("bar");
  const [individualDisplay, setIndividualDisplay] = useState("bar");
  const today = getTodayLocalDate();

  const customerByVilla = useMemo(() => new Map(data.villas.map(v => [String(v.id), v.is_company_property ? null : relationId(v.customer)])), [data.villas]);
  const customerOptions = [...data.customers].sort((a,b) => resolveName(a.id,data.customers).localeCompare(resolveName(b.id,data.customers)));
  const invoices = useMemo(() => data.invoices.filter(r => !ownership || r.ownership === ownership).map((r) => ({
    ...r,
    supplierId: relationId(r.supplier),
    supplierName: resolveName(r.supplier, data.suppliers, r.supplier_name),
    departmentName: departmentName(r.department, data.departments),
    villaName: getVillaName(r, data.villas),
    customerId: customerByVilla.get(String(relationId(r.house))),
    searchText: [r.id, r.invoice_number, r.description, r.invoice_date, resolveName(customerByVilla.get(String(relationId(r.house))), data.customers),
      resolveName(r.supplier, data.suppliers, r.supplier_name),
      departmentName(r.department, data.departments), getVillaName(r, data.villas)]
      .join(" ").toLowerCase(),
  })), [data.invoices, data.suppliers, data.departments, data.villas, data.customers, customerByVilla, ownership]);

  const { accounts, paid, invoiced, outstanding, credit } = useMemo(() => {
    const map = new Map(data.suppliers.map((supplier) => [String(supplier.id), {
      id: supplier.id, name: supplier.name || `Supplier #${supplier.id}`,
      invoiced: 0, paid: 0, invoiceCount: 0,
    }]));
    invoices.forEach((invoice) => {

      if (invoice.invoice_date && invoice.invoice_date > today) return;
      const account = map.get(String(invoice.supplierId));
      if (!account) return;
      account.invoiced += number(invoice.amount);
      account.invoiceCount++;
    });
    data.supplierPayments.forEach((payment) => {
      if (payment.payment_date && payment.payment_date > today) return;
      const account = map.get(String(relationId(payment.supplier)));
      if (account) account.paid += number(payment.amount);
    });
    const accounts = [...map.values()].map((account) => ({
      ...account, balance: account.invoiced - account.paid,
    })).filter((account) => account.invoiceCount || account.paid)
      .sort((a, b) => b.invoiced - a.invoiced);
    return {
      accounts,
      paid: accounts.reduce((sum, account) => sum + account.paid, 0),
      invoiced: accounts.reduce((sum, account) => sum + account.invoiced, 0),
      outstanding: accounts.reduce((sum, account) => sum + Math.max(0, account.balance), 0),
      credit: accounts.reduce((sum, account) => sum + Math.max(0, -account.balance), 0),
    };
  }, [data.suppliers, data.supplierPayments, invoices, data.villas, today]);

  const paymentDetails = useMemo(() => {
    return new Map(invoices.map(r => {
      if (!paymentsReady) return [String(r.id), {status: "Unavailable", payments: []}];
      const records = data.supplierPayments;
      const payments = records.filter(p => String(relationId(p.invoice)) === String(r.id) && (!p.payment_date || p.payment_date <= today));
      const paid = payments.reduce((sum,p) => sum + Math.round(number(p.amount)*100), 0);
      const amount = Math.round(number(r.amount)*100);
      const status = r.invoice_date && r.invoice_date > today ? "Not yet due" : paid >= amount ? "Paid" : paid > 0 ? "Partially paid" : "Unpaid";
      return [String(r.id), {status, payments, paid: paid/100, balance: Math.max(0,amount-paid)/100}];
    }));
  }, [invoices, data.villas, data.customerPayments, data.supplierPayments, today, paymentsReady]);

  const filtered = invoices.filter((r) => (!customerFilter || String(r.customerId) === customerFilter) && searchMatch(r.searchText, search.trim().toLowerCase()));
  const pages = Math.max(1, Math.ceil(filtered.length / 10));
  const safePage = Math.min(page, pages);
  const visible = filtered.slice((safePage - 1) * 10, safePage * 10);
  const filteredCharts = accounts.filter((r) => searchMatch(r.name.toLowerCase(), chartSearch.trim().toLowerCase()));
  const chartPages = Math.max(1, Math.ceil(filteredCharts.length / 9));
  const safeChartPage = Math.min(chartPage, chartPages);
  const visibleCharts = filteredCharts.slice((safeChartPage - 1) * 9, safeChartPage * 9);
  const costRecords = invoices.map((r) => ({ department: r.departmentName, amount: r.amount }));

  return <>
    <div className="welcome-row">
      <div><p className="eyebrow">{tr("SUPPLIER INVOICE ANALYTICS")}</p><h1>{tr(ownership === "company" ? "Company Invoices" : ownership === "customer" ? "Customer Invoices" : "All Invoices")}</h1>
        <p className="muted">{tr("Invoice totals, departmental costs, supplier balances and individual charts.")}</p></div>
      <div className="pk-invoice-actions"><AddRecord page={ownership === "company" ? "companyInvoices" : "invoices"}/>{!ownership && <><InvoiceWorkspaceButton/>
        <button type="button" className="primary-button" aria-expanded={utilities} onClick={()=>setUtilities(v=>!v)}>{uiLanguage==="el"?"Προσθήκη λογαριασμού":"Add utility bill"}</button></>}</div>
    </div>
    {!ownership&&utilities&&<VillaUtilityPanel data={data} apiRequest={apiRequest}/>}
    <div className="stats-grid">
      <StatCard label={tr("Total invoiced")} value={money(invoices.reduce((sum, r) => sum + number(r.amount), 0))} detail={tr("All invoice records")} icon={FileText}/>
      <StatCard label={tr("Supplier payments")} value={money(paid)} detail={tr("Recorded through today")} icon={Wallet}/>
      <StatCard label={tr("Outstanding")} value={money(outstanding)} detail={tr("Positive supplier balances")} icon={CreditCard}/>
      <StatCard label={tr("Invoices")} value={invoices.length} detail={`Average ${money(invoices.length ? invoices.reduce((sum, r) => sum + number(r.amount), 0) / invoices.length : 0)}`} icon={ChartNoAxesCombined}/>
    </div>
    <section className="panel" style={{ marginTop: 20 }}>
      <div className="panel-heading"><div><p className="eyebrow">{tr("PAYMENT STATUS")}</p><h2>{tr("Supplier payments vs outstanding")}</h2></div>
        <button className="refresh-button" type="button" onClick={() => setSummaryDisplay(v => v === "bar" ? "pie" : "bar")}>{tr("Switch to")} {summaryDisplay === "bar" ? "pie" : "bar"} {tr("chart")}</button>
      </div>
      <div style={{ width: "100%", height: 280 }}><PaymentComparisonChart displayType={summaryDisplay} paid={paid} unpaid={outstanding}/></div>
      <p className="muted">{tr("Linked payments settle invoices; general payments remain at supplier account level.")} {credit > 0 ? `Supplier credits: ${money(credit)}. ` : ""}{tr("The chart shows account-level payments and outstanding amounts, not invoice settlement status.")}</p>
    </section>
    <DepartmentCostBars records={costRecords} title={tr("Invoice costs by department")}/>
    <section className="panel table-panel" style={{ marginTop: 20 }}>
      <div className="panel-heading"><div><p className="eyebrow">{tr("INVOICE RECORDS")}</p><h2>{tr(ownership === "company" ? "Company Invoices" : ownership === "customer" ? "Customer Invoices" : "All Invoices")}</h2><p className="muted">{tr("Payment status is based on linked invoice payments.")}</p></div><span className="record-count">{filtered.length} {tr("records")}</span></div>
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 16 }}>
        <div className="search-box" style={{ maxWidth: 360 }}><Search size={17}/>
          <input value={search} onChange={e => { setSearch(e.target.value); setPage(1); }} placeholder={tr("Search invoices, customers, suppliers, villas...")}/>
        </div>
        <label>{tr("Customer")} <SearchableSelect aria-label={tr("Customer")} className="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full sm:w-auto sm:min-w-60" value={customerFilter} onChange={e => { setCustomerFilter(e.target.value); setPage(1); }}>
          <option value="">{tr("All customers")}</option>
          {customerOptions.map(c => <option key={c.id} value={String(c.id)}>{resolveName(c.id,data.customers)}</option>)}
        </SearchableSelect></label>
      </div>
      <div className="table-scroll"><table><thead><tr><th>{tr("Invoice")}</th><th>{tr("Ownership")}</th><th>{tr("Date")}</th><th>{tr("Supplier")}</th><th>{tr("Department")}</th><th>{tr("Villa")}</th><th>{tr("Amount")}</th><th>{tr("Payment status")}</th><th>{tr("Receipt")}</th></tr></thead>
        <tbody>{visible.map((r, i) => <tr key={r.id ?? i}><td><InvoiceLink record={r}/></td><td>{tr(r.ownership === "company" ? "Company" : "Customer")}</td><td>{dateLabel(r.invoice_date)}</td><td>{r.supplierName}</td><td>{r.departmentName}</td><td>{r.villaName}</td><td>{money(r.amount)}</td><td>{tr(paymentDetails.get(String(r.id))?.status || "Unavailable")}</td><td>{(paymentDetails.get(String(r.id))?.payments || []).filter(p=>p.receipt).length ? paymentDetails.get(String(r.id)).payments.filter(p=>p.receipt).map(p=><div key={p.id}><PaymentReceipt record={p}/></div>) : "—"}</td></tr>)}</tbody>
      </table></div>
      {!visible.length && <div className="empty-state">{tr("No matching invoices.")}</div>}
      <PaginationControls page={safePage} totalPages={pages} totalItems={filtered.length} onPageChange={setPage}/>
    </section>
    <section className="panel" style={{ marginTop: 22 }}>
      <div className="panel-heading"><div><p className="eyebrow">{tr("INDIVIDUAL SUPPLIER CHARTS")}</p><h2>{tr("Invoice and payment performance by supplier")}</h2>
        <p className="muted">{tr("Each chart shows supplier-account payments and outstanding balances.")}</p></div>
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button className="refresh-button" type="button" onClick={() => setIndividualDisplay(v => v === "bar" ? "pie" : "bar")}>{tr("Switch to")} {individualDisplay === "bar" ? "pie" : "bar"} {tr("charts")}</button>
          <span className="record-count">{filteredCharts.length} {tr("charts")}</span>
        </div>
      </div>
      <div className="search-box" style={{ maxWidth: 360, marginBottom: 18 }}><Search size={17}/>
        <input value={chartSearch} onChange={e => { setChartSearch(e.target.value); setChartPage(1); }} placeholder={tr("Search supplier charts...")}/>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 18 }}>
        {visibleCharts.map((r) => <div key={r.id} style={{ minWidth: 0, border: "1px solid #eee9df", borderRadius: 12, padding: "14px 10px 8px", background: "rgba(255,255,255,0.55)" }}>
          <h3 style={{ margin: "0 0 4px", fontSize: 14, color: "#3f493f" }}>{r.name}</h3>
          <p className="muted" style={{ fontSize: 11 }}>{tr("Invoiced:")} {money(r.invoiced)} · {r.invoiceCount} invoices</p>
          <div style={{ height: 210 }}><PaymentComparisonChart displayType={individualDisplay} paid={r.paid} unpaid={Math.max(0, r.balance)}/></div>
          <p className="muted" style={{ fontSize: 11 }}>{tr("Paid:")} {money(r.paid)} · {r.balance < 0 ? `Credit: ${money(-r.balance)}` : `Outstanding: ${money(r.balance)}`}</p>
        </div>)}
      </div>
      {!visibleCharts.length && <div className="empty-state">{tr("No matching supplier charts.")}</div>}
      <PaginationControls page={safeChartPage} totalPages={chartPages} totalItems={filteredCharts.length} onPageChange={setChartPage}/>
    </section>
  </>;
}

// Form-only presentation styles. No changes to App.css or index.css are required.
const operationLabelStyle = { display: "grid", gap: 7, fontSize: 13, fontWeight: 600, color: "#344054", minWidth: 0 };
const operationInputStyle = {width:"100%",boxSizing:"border-box",padding:"11px 12px",border:"1px solid #d0d5dd",borderRadius:7,background:"white",color:"#172b3a",font:"inherit",minHeight:44};
const operationHelpStyle = { fontSize: 11, lineHeight: 1.5, fontWeight: 400, color: "#788279" };

// Operational pages use the same panel, search and pagination components as the dashboard.
// Printable weekly field programs. The browser's Print dialog can save these as PDFs.
function openWeeklyFieldProgram({ rows, isWater, generatedAt, printWindow }) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
  const dateText = (value) => {
    if (!value) return "Never checked";
    const parsed = new Date(value);
    return Number.isFinite(parsed.getTime())
      ? dateTimeLabel(parsed)
      : "Not available";
  };
  const groups = new Map();
  rows.forEach((house) => {
    const area = String(house.area || "Unassigned area").trim() || "Unassigned area";
    if (!groups.has(area)) groups.set(area, []);
    groups.get(area).push(house);
  });
  const sortedGroups = [...groups.entries()].sort(([a], [b]) => a.localeCompare(b, undefined, { sensitivity: "base" }));
  sortedGroups.forEach(([, houses]) => houses.sort((a, b) =>
    String(a.house_name || "").localeCompare(String(b.house_name || ""), undefined, { sensitivity: "base" })));
  const title = isWater ? "Water Measurement Program" : "House Checking Program";
  const lastKey = isWater ? "last_water_check" : "last_house_check";
  const dueKey = isWater ? "next_water_due" : "next_house_due";
  const groupMarkup = sortedGroups.map(([area, houses]) => `
    <section class="area-group">
      <div class="area-heading"><h2>${escapeHtml(area)}</h2><span>${houses.length} ${houses.length === 1 ? "villa" : "villas"}</span></div>
      <table><thead><tr><th class="done">Done</th><th>Villa / Customer</th><th>Last ${isWater ? "measurement" : "check"}</th><th>Due date</th><th>{tr("Employee")}</th></tr></thead>
      <tbody>${houses.map((house) => `<tr>
        <td class="done"><span class="checkbox"></span></td>
        <td><strong>${escapeHtml(house.house_name || "Unnamed villa")}</strong><small>${escapeHtml(house.customer_name || "")}</small></td>
        <td>${escapeHtml(dateText(house[lastKey]))}</td>
        <td>${escapeHtml(house[dueKey] ? dateText(house[dueKey]) : "Due now")}</td>
        <td><div class="write-line"></div></td>
      </tr><tr class="record-row"><td colspan="5">
        ${isWater ? `<div class="record-fields">
          <div class="record-label">WATER MEASUREMENT RECORD <span class="hint">Complete municipal, tank, or both</span></div>
          <div class="record-line"><strong>Municipal meter:</strong> Reading _____________ L &nbsp;&nbsp; <strong>Tank:</strong> ______________________</div>
          <div class="record-line"><strong>Tank visual level:</strong> &#9633; Full &nbsp; &#9633; 3/4 &nbsp; &#9633; Half &nbsp; &#9633; 1/4 &nbsp; &#9633; Nearly empty &nbsp; &#9633; Empty &nbsp; &#9633; Unknown</div>
          <div class="record-line"><strong>Date / time:</strong> __________________ &nbsp;&nbsp; <strong>Checked by:</strong> __________________________</div>
          <div class="record-line"><strong>Notes:</strong> __________________________________________________________________________</div>
        </div>` : `<div class="record-fields">
          <div class="record-label">HOUSE INSPECTION RECORD</div>
          <div class="record-line"><strong>Condition:</strong> &#9633; Good &nbsp;&nbsp; &#9633; Needs attention &nbsp;&nbsp; &#9633; Urgent issue</div>
          <div class="record-line"><strong>Date / time:</strong> __________________ &nbsp;&nbsp; <strong>Checked by:</strong> __________________________</div>
          <div class="record-line"><strong>Notes / issues:</strong> ___________________________________________________________________</div>
        </div>`}
      </td></tr>`).join("")}</tbody></table>
    </section>`).join("");
  const documentHtml = `<!doctype html><html lang="en"><head><meta charset="utf-8" />
    <title>${escapeHtml(title)} - PAROS KATOIKIA</title>
    <style>
      @page { size: A4 portrait; margin: 15mm 12mm; }
      * { box-sizing: border-box; }
      body { margin: 0; font-family: Arial, Helvetica, sans-serif; color: #24332b; background: #fff; font-size: 11px; }
      .topline { border-top: 5px solid #6d816c; margin-bottom: 18px; }
      .brand { font-size: 11px; letter-spacing: 2.2px; font-weight: 700; color: #6d816c; }
      h1 { font-size: 25px; margin: 7px 0 8px; letter-spacing: -.4px; }
      .subtitle { color: #637269; font-size: 11px; line-height: 1.6; }
      .summary { display: flex; gap: 22px; padding: 13px 0; border-bottom: 1px solid #d9e0d9; margin-bottom: 17px; }
      .summary strong { font-size: 16px; display: block; margin-bottom: 3px; }
      .summary span { color: #637269; font-size: 10px; }
      .area-group { margin: 0 0 20px; break-inside: avoid-page; }
      .area-heading { background: #eef3ed; border-left: 4px solid #6d816c; padding: 9px 11px; display: flex; justify-content: space-between; align-items: center; }
      .area-heading h2 { font-size: 14px; margin: 0; }
      .area-heading span { color: #5c6c61; font-size: 10px; }
      table { width: 100%; border-collapse: collapse; table-layout: fixed; }
      thead { display: table-header-group; }
      th { text-align: left; color: #66776a; font-size: 9px; text-transform: uppercase; letter-spacing: .4px; border-bottom: 1px solid #d9e0d9; padding: 9px 6px; }
      td { border-bottom: 1px solid #e4e9e3; padding: 12px 6px; vertical-align: middle; overflow-wrap: anywhere; }
      tr { break-inside: avoid; }
      .record-row td { padding: 0 6px 14px 6px; border-bottom: 2px solid #d8e2d8; }
      .record-fields { padding: 9px 12px 11px; background: #f6f8f5; border-radius: 5px; line-height: 1.8; }
      .record-label { font-size: 9px; font-weight: 700; letter-spacing: .7px; color: #516a57; margin-bottom: 4px; }
      .record-label .hint { font-weight: 400; letter-spacing: 0; color: #67766a; margin-left: 8px; }
      .record-line { padding: 3px 0; font-size: 10px; }
      .record-line strong { font-size: 10px; }

      th.done, td.done { width: 8%; text-align: center; }
      th:nth-child(2) { width: 30%; } th:nth-child(3) { width: 23%; } th:nth-child(4) { width: 22%; } th:nth-child(5) { width: 17%; }
      td strong { font-size: 11px; } td small { display: block; color: #78837a; font-size: 9px; margin-top: 4px; }
      .checkbox { display: inline-block; width: 17px; height: 17px; border: 1.5px solid #7b8c7c; border-radius: 3px; }
      .write-line { border-bottom: 1px solid #c9d2c9; height: 15px; }
      .empty { padding: 25px 0; font-size: 13px; }
      .footer { margin-top: 25px; padding-top: 12px; border-top: 1px solid #d9e0d9; color: #6c7a6e; font-size: 10px; }
      .print-controls { padding: 12px 0 18px; }
      .print-controls button { background: #526e59; color: white; padding: 10px 16px; border: 0; border-radius: 6px; cursor: pointer; font-weight: 700; }
      @media print { .print-controls { display: none; } }
    </style></head><body>
    <div class="print-controls"><button onclick="window.print()">Print / Save as PDF</button></div>
    <div class="topline"></div><div class="brand">PAROS KATOIKIA · FIELD OPERATIONS</div>
    <h1>${escapeHtml(title)}</h1>
    <div class="subtitle">Villas requiring ${isWater ? "a water measurement" : "a house inspection"} because no check was recorded within the last 7 days. Grouped by area. Fill in the fields on paper during each visit; enter the results in the dashboard afterward.</div>
    <div class="summary"><div><strong>${rows.length}</strong><span>Villas to visit</span></div>
      <div><strong>${sortedGroups.length}</strong><span>Areas</span></div>
      <div><strong>${escapeHtml(dateText(generatedAt))}</strong><span>Generated</span></div></div>
    ${rows.length ? groupMarkup : '<p class="empty">All villas are up to date. No visits are required.</p>'}
    <div class="footer">Employee: __________________________ &nbsp;&nbsp; Visit date: __________________ &nbsp;&nbsp; Supervisor: __________________________</div>
    </body></html>`;
  printWindow.document.open();
  printWindow.document.write(documentHtml);
  printWindow.document.close();
  printWindow.focus();
  // The print window retains a visible Print / Save as PDF button if automatic printing is blocked.
  printWindow.setTimeout(() => { try { printWindow.print(); } catch (_) { /* use visible button */ } }, 400);
}

function PoolFinancialDashboard({apiRequest}) {
  const today=getTodayLocalDate().slice(0,7);
  const [selectedMonth,setSelectedMonth]=useState(today);
  const [year,month]=selectedMonth.split("-").map(Number);
  const [report,setReport]=useState(null);
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(true);
  const t=(en,el)=>uiLanguage==="el"?el:en;

  useEffect(()=>{
    let alive=true;
    const controller=new AbortController();
    setLoading(true);setError("");setReport(null);
    apiRequest(`/pool-maintenance/?financials=1&year=${year}`,{cache:"no-store",signal:controller.signal})
      .then(data=>{if(alive)setReport(data);})
      .catch(e=>{if(alive)setError(e.message);})
      .finally(()=>{if(alive)setLoading(false);});
    return ()=>{alive=false;controller.abort();};
  },[year]);

  const current=Number(report?.year)===year?report.months?.find(row=>row.month===month):null;
  const monthLabel=new Date(year,month-1,1).toLocaleString(uiLanguage==="el"?"el-GR":"en-GB",{month:"long",year:"numeric"});
  return <section className="panel mb-4 p-5">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2>{t("Pool Department Finances","Οικονομικά τμήματος πισίνας")}</h2>
        <p className="muted">{t("Monthly programs and extra work, less salaries, IKA, annual gifts spread over 12 months and fuel.","Μηνιαία προγράμματα και επιπλέον εργασίες, μείον μισθοί, ΙΚΑ, δώρα κατανεμημένα σε 12 μήνες και καύσιμα.")}</p>
      </div>
      <label className="grid gap-1 text-sm font-medium text-slate-600">{t("Month","Μήνας")}
        <input type="month" value={selectedMonth} min="1900-01" max={today}
          onChange={e=>{const value=e.target.value;if(/^\d{4}-(0[1-9]|1[0-2])$/.test(value)&&value>= "1900-01"&&value<=today)setSelectedMonth(value);}}
          className="rounded-lg border border-teal-200 bg-white px-3 py-2 text-slate-700"/>
      </label>
    </div>
    {loading?<p className="muted mt-4">{tr("Loading records from Django...")}</p>:
      error?<p role="alert" className="error-banner mt-4">{error}</p>:
      current?<div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        {[
          ["revenue",t("Monthly revenue","Μηνιαία έσοδα"),"border-teal-200 bg-white text-teal-800"],
          ["costs",t("Monthly expenses","Μηνιαία έξοδα"),"border-slate-200 bg-slate-50 text-slate-800"],
          ["profit",t("Monthly profit","Μηνιαίο κέρδος"),Number(current.profit)<0?"border-red-200 bg-red-50 text-red-700":"border-emerald-200 bg-emerald-50 text-emerald-800"]
        ].map(([key,label,colors])=><div key={key} className={"rounded-xl border p-4 "+colors}>
          <div className="text-sm font-semibold">{label}</div>
          <div className="mt-2 text-2xl font-bold tabular-nums">{money(current[key])}</div>
          <div className="mt-1 text-xs text-slate-500">{monthLabel}</div>
          {key==="costs"&&current.gift_monthly!=null&&<div className="mt-1 text-xs text-slate-500">{t("Monthly IKA gift share","Μηνιαία αναλογία δώρων ΙΚΑ")}: {money(current.gift_monthly)}</div>}
        </div>)}
      </div>:<p className="muted mt-4">{t("No monthly figures available.","Δεν υπάρχουν διαθέσιμα μηνιαία στοιχεία.")}</p>}
  </section>;
}

function PoolYearlyProjection({apiRequest}) {
  const t=(en,el)=>uiLanguage==="el"?el:en;
  const today=getTodayLocalDate().slice(0,7);
  const [startMonth,setStartMonth]=useState(today);
  const [report,setReport]=useState(null);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState("");
  const storageKey="pool_12_month_fuel_estimate";
  const [fuel,setFuel]=useState(()=>{try{return localStorage.getItem(storageKey)??localStorage.getItem("pool_yearly_fuel_estimate_"+today.slice(0,4))??"";}catch{return "";}});
  function changeFuel(value) {
    setFuel(value);
    try {if(value===""||(Number.isFinite(Number(value))&&Number(value)>=0))localStorage.setItem(storageKey,value);}catch{}
  }
  const [year,month]=startMonth.split("-").map(Number);
  const locale=uiLanguage==="el"?"el-GR":"en-GB";
  const monthLabel=d=>d.toLocaleString(locale,{month:"short",year:"numeric"});
  const periodLabel=monthLabel(new Date(year,month-1,1))+" – "+monthLabel(new Date(year,month+10,1));
  useEffect(()=>{
    let alive=true;
    const controller=new AbortController();
    setLoading(true);setError("");setReport(null);
    apiRequest(`/pool-maintenance/?financials=1&year=${year}&projection_start=${startMonth}`,{cache:"no-store",signal:controller.signal})
      .then(data=>{if(alive)setReport(data);})
      .catch(e=>{if(alive)setError(e.message);})
      .finally(()=>{if(alive)setLoading(false);});
    return ()=>{alive=false;controller.abort();};
  },[startMonth]);
  const projection=report?.projection?.start_month===startMonth&&report.projection.month_count===12?report.projection:null;
  const fuelReady=fuel.trim()!==""&&Number.isFinite(Number(fuel))&&Number(fuel)>=0&&Number(fuel)<=99999999.99;
  const cents=value=>Math.round(number(value)*100);
  const income=cents(projection?.program_revenue);
  const wages=cents(projection?.salary);
  const ika=cents(projection?.ika);
  const gifts=cents(projection?.gifts);
  const gas=fuelReady?cents(fuel):0;
  const staff=wages+ika+gifts;
  const cost=staff+gas;
  const profit=income-cost;
  const fmt=value=>money(value/100);
  return <section className="panel mb-4 p-5">
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex min-w-0 items-start gap-3">
        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-teal-100 text-teal-800"><Wallet size={22}/></div>
        <div><h2>{t("12-month pool projection","Πρόβλεψη πισινών 12 μηνών")}</h2><p className="muted mt-1">{periodLabel}</p></div>
      </div>
      <label className="grid gap-1 text-sm font-medium text-slate-600">{t("Starting month","Μήνας έναρξης")}
        <input type="month" value={startMonth} min="1900-01" max="9997-12" onChange={e=>{const value=e.target.value;if(/^\d{4}-(0[1-9]|1[0-2])$/.test(value)&&value>="1900-01"&&value<="9997-12")setStartMonth(value);}} className="rounded-lg border border-teal-200 bg-white px-4 py-2 font-semibold text-slate-800"/>
      </label>
    </div>
    <div className="mt-4 flex flex-wrap items-end gap-3 rounded-xl border border-teal-100 bg-slate-50 p-4">
      <label className="grid min-w-0 flex-1 gap-1 text-sm font-semibold text-slate-700">{t("Estimated yearly fuel cost (€)","Εκτιμώμενο ετήσιο κόστος καυσίμων (€)")}
        <input type="number" step="0.01" min="0" max="99999999.99" value={fuel} onChange={e=>changeFuel(e.target.value)} placeholder={t("Enter yearly estimate","Εισάγετε ετήσια εκτίμηση")} className="max-w-sm rounded-lg border border-teal-200 bg-white px-3 py-2.5 text-slate-900 tabular-nums focus:ring-2 focus:ring-teal-500/20"/>
      </label>
      <p className="text-xs text-slate-500">{t("One fuel estimate for the entire 12-month period, saved on this browser.","Μία εκτίμηση καυσίμων για ολόκληρο το δωδεκάμηνο, αποθηκευμένη σε αυτόν τον browser.")}</p>
    </div>
    {loading?<p className="muted mt-4">{tr("Loading records from Django...")}</p>:error?<p role="alert" className="error-banner mt-4">{error}</p>:!projection?<p role="alert" className="error-banner mt-4">{t("Yearly projection unavailable. Update the backend.","Η ετήσια πρόβλεψη δεν είναι διαθέσιμη. Ενημερώστε τον διακομιστή.")}</p>:<>
      <div className="my-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        {[
          [t("Annual program revenue","Ετήσια έσοδα προγραμμάτων"),fmt(income),"border-teal-200 bg-teal-50 text-teal-800"],
          [t("Estimated annual expenses","Εκτιμώμενα ετήσια έξοδα"),fuelReady?fmt(cost):"—","border-slate-200 bg-white text-slate-800"],
          [t("Projected operating profit","Εκτιμώμενο λειτουργικό κέρδος"),fuelReady?fmt(profit):"—",!fuelReady?"border-slate-200 bg-slate-50 text-slate-700":profit<0?"border-red-200 bg-red-50 text-red-700":"border-teal-700 bg-teal-800 text-white"]
        ].map(([label,value,classes])=><div key={label} className={"rounded-2xl border p-4 "+classes}><p className="text-sm font-semibold">{label}</p><p className="mt-2 text-2xl font-bold tabular-nums">{value}</p><p className="mt-1 text-xs opacity-70">{periodLabel}</p></div>)}
      </div>
      <div className="table-scroll rounded-xl border border-teal-200">
        <table className="w-full text-sm"><thead><tr className="bg-teal-50 text-teal-900"><th scope="col">{t("Description","Περιγραφή")}</th><th scope="col" className="text-right">{periodLabel}</th></tr></thead><tbody>
          {[
            [t("Villa and plot subscriptions","Συνδρομές βιλών και οικοπέδων"),income],
            [t("Employee salaries","Μισθοί εργαζομένων"),wages],
            ["IKA",ika],
            [t("Annual IKA gifts","Ετήσια δώρα ΙΚΑ"),gifts],
            [t("Total personnel costs","Σύνολο κόστους προσωπικού"),staff],
            [t("Estimated yearly fuel","Εκτιμώμενα ετήσια καύσιμα"),fuelReady?gas:null],
            [t("Total estimated expenses","Σύνολο εκτιμώμενων εξόδων"),fuelReady?cost:null],
            [t("Projected operating profit","Εκτιμώμενο λειτουργικό κέρδος"),fuelReady?profit:null]
          ].map(([label,value],i)=><tr key={label} className={i===7?(profit<0&&fuelReady?"bg-red-50 font-bold text-red-700":"bg-teal-50 font-bold text-teal-900"):i===0||i===4||i===6?"bg-slate-50 font-bold":"border-t border-slate-100"}><td>{label}</td><td className="text-right tabular-nums font-semibold">{value===null?"—":fmt(value)}</td></tr>)}
        </tbody></table>
      </div>
      {!fuelReady&&<p className="mt-3 text-sm text-slate-600">{t("Enter a yearly fuel estimate to calculate total expenses and profit.","Εισάγετε την ετήσια εκτίμηση καυσίμων για τον υπολογισμό εξόδων και κέρδους.")}</p>}
      <p className="muted mt-3">{t("Revenue uses full fees for every contract month, including confidential customers and grouped plots. Salaries use current active monthly employees and hire dates. IKA uses recorded months or the latest known monthly amount; gifts use only the recorded total for the latest 12 months up to the forecast end or today, whichever is earlier. Extra work and actual fuel entries are excluded from this projection.","Τα έσοδα υπολογίζονται για κάθε μήνα συμβολαίου, μαζί με εμπιστευτικούς πελάτες και οικόπεδα. Οι μισθοί βασίζονται στους ενεργούς μισθωτούς και τις ημερομηνίες πρόσληψης. Το ΙΚΑ χρησιμοποιεί καταχωρισμένα ποσά ή το τελευταίο μηνιαίο ποσό, ενώ τα δώρα υπολογίζονται μόνο από το σύνολο των καταχωρίσεων του τελευταίου δωδεκαμήνου έως τη λήξη της πρόβλεψης ή σήμερα, όποιο προηγείται. Επιπλέον εργασίες και πραγματικές καταχωρίσεις καυσίμων δεν περιλαμβάνονται στην πρόβλεψη.")}</p>
      {(projection.missing_ika_employees>0||projection.missing_gift_employees>0||projection.non_monthly_employees>0)&&<p role="status" className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">{t("Some employee costs have no recorded basis and are not estimated. Review missing IKA/gift records and any non-monthly employees before relying on the profit projection.","Ορισμένα κόστη προσωπικού δεν έχουν καταχωρισμένη βάση και δεν εκτιμώνται. Ελέγξτε τυχόν ελλιπείς εγγραφές ΙΚΑ/δώρων και μη μισθωτούς πριν χρησιμοποιήσετε την πρόβλεψη κέρδους.")}</p>}
    </>}
  </section>;
}

// One row per customer, with each villa's individual contract fee.
function monthlyCustomerPricing(records, month, includeOtherPeriods) {
  const start = month + "-01";
  const [year, monthNumber] = month.split("-").map(Number);
  const end = month + "-" + String(new Date(year, monthNumber, 0).getDate()).padStart(2, "0");
  const customers = new Map();
  for (const p of records) {
    const isInMonth = !!p.start_date && p.start_date <= end && (!p.end_date || p.end_date >= start);
    if (!isInMonth && !includeOtherPeriods) continue;
    const id = String(p.customer_id);
    if (!customers.has(id)) customers.set(id, {
      id, name:p.customer_name, isPlot:!!p.is_plot, programs:{}, total:0, villas:new Set(),
    });
    const row = customers.get(id);
    const cents = Math.round(number(p.price)*100);
    row.villas.add(p.house_name);
    (row.programs[p.program_type] ||= []).push({...p, cents, isInMonth});
    if (isInMonth) row.total += cents;
  }
  return [...customers.values()].sort((a,b)=>b.total-a.total || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
}

function pricingPageWindow(totalItems, requestedPage, pageSize) {
  const totalPages=Math.max(1,Math.ceil(totalItems/pageSize));
  const page=Math.min(Math.max(1,requestedPage),totalPages);
  const start=(page-1)*pageSize;
  const end=Math.min(start+pageSize,totalItems);
  const firstButton=Math.max(1,Math.min(page-2,totalPages-4));
  const buttons=Array.from({length:Math.min(5,totalPages)},(_,i)=>firstButton+i);
  return {page,totalPages,start,end,buttons};
}

function usePricingPagination(rows) {
  const [requestedPage,setPage]=useState(1);
  const [pageSize,setSize]=useState(10);
  const window=pricingPageWindow(rows.length,requestedPage,pageSize);
  useEffect(()=>{
    if(requestedPage!==window.page)setPage(window.page);
  },[requestedPage,window.page]);
  return {
    ...window, pageSize,totalItems:rows.length,visibleRows:rows.slice(window.start,window.end),
    setPage,resetPage:()=>setPage(1),setPageSize:size=>{setSize(size);setPage(1);},
  };
}

function PricingTablePagination({pagination}) {
  const t=(en,el)=>uiLanguage==='el'?el:en;
  const {page,totalPages,start,end,totalItems,buttons,pageSize,setPage,setPageSize}=pagination;
  const buttonClass="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-600 hover:border-teal-400 hover:text-teal-800 disabled:cursor-not-allowed disabled:opacity-40";
  return <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
    <div className="flex flex-wrap items-center gap-3">
      <span role="status" aria-live="polite" className="text-sm tabular-nums text-slate-600">
        {totalItems?`${start+1}–${end}`:"0"} {t("of","από")} <strong className="text-slate-800">{totalItems}</strong> {t("records","εγγραφές")}
      </span>
      <label className="flex items-center gap-2 text-sm text-slate-600">
        {t("Rows","Γραμμές")}
        <select value={pageSize} onChange={e=>setPageSize(Number(e.target.value))} aria-label={t("Rows per page","Γραμμές ανά σελίδα")} className="rounded-lg border border-slate-200 bg-white px-2 py-2 font-semibold text-slate-700">
          {[10,25,50].map(n=><option key={n} value={n}>{n}</option>)}
        </select>
      </label>
    </div>
    <nav aria-label={t("Table pagination","Σελιδοποίηση πίνακα")} className="flex flex-wrap items-center gap-1">
      <button type="button" className={buttonClass} disabled={page<=1} onClick={()=>setPage(page-1)}>{t("Previous","Προηγούμενη")}</button>
      {buttons.map(n=><button type="button" key={n} aria-label={`${t("Page","Σελίδα")} ${n}`} aria-current={page===n?"page":undefined} onClick={()=>setPage(n)} className={"min-w-9 rounded-lg border px-3 py-2 text-sm font-bold tabular-nums "+(n===page?"border-teal-700 bg-teal-700 text-white shadow-sm":"border-slate-200 bg-white text-slate-600 hover:border-teal-400 hover:text-teal-800")}>{n}</button>)}
      <button type="button" className={buttonClass} disabled={page>=totalPages} onClick={()=>setPage(page+1)}>{t("Next","Επόμενη")}</button>
    </nav>
  </div>;
}

function PricingPdfButton({apiRequest,path,filename,disabled}) {
  const [exporting,setExporting]=useState(false);
  const [error,setError]=useState("");
  const t=(en,el)=>uiLanguage==="el"?el:en;
  async function exportPdf() {
    setExporting(true);
    setError("");
    try {
      const file=await apiRequest(path,{responseType:"blob",cache:"no-store"});
      if(!file || file.type!=="application/pdf") throw new Error("Invalid PDF response.");
      const url=URL.createObjectURL(file);
      const link=document.createElement("a");
      link.href=url;
      link.download=filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(()=>URL.revokeObjectURL(url),60000);
    } catch(e) {
      setError(t("PDF export failed. Please try again.","Η εξαγωγή PDF απέτυχε. Δοκιμάστε ξανά."));
    } finally {setExporting(false);}
  }
  return <div className="flex flex-col items-end gap-1">
    <button type="button" disabled={disabled||exporting} onClick={exportPdf} className="inline-flex items-center gap-2 rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-teal-800 focus-visible:ring-2 focus-visible:ring-teal-500 disabled:cursor-not-allowed disabled:opacity-50">
      <Download size={18}/>{exporting?t("Preparing PDF…","Δημιουργία PDF…"):t("Export PDF","Εξαγωγή PDF")}
    </button>
    {error&&<p role="alert" className="text-xs text-red-700">{error}</p>}
  </div>;
}

function DepartmentCustomerPricing({apiRequest, dashboardLoading}) {
  const [records,setRecords]=useState([]);
  const [loading,setLoading]=useState(true);
  const [unavailable,setUnavailable]=useState(false);
  const t=(en,el)=>uiLanguage==='el'?el:en;
  useEffect(()=>{
    if(dashboardLoading)return;
    let alive=true;
    setLoading(true);
    setUnavailable(false);
    const controller=new AbortController();
    apiRequest("/departments/monthly-program-pricing/",{cache:"no-store",signal:controller.signal})
      .then(result=>{
        if (!Array.isArray(result)) throw new Error("Invalid program pricing response.");
        if(alive)setRecords(result);
      })
      .catch(()=>{if(alive)setUnavailable(true);})
      .finally(()=>{if(alive)setLoading(false);});
    return ()=>{alive=false;controller.abort();};
  },[dashboardLoading]);
  const [month,setMonth]=useState(getTodayLocalDate().slice(0,7));
  const [query,setQuery]=useState("");
  const [includeOther,setIncludeOther]=useState(false);
  const types = [
    ["bp",t("Basic management","Βασική διαχείριση")],
    ["gardening",t("Gardening","Κηπουρική")],
    ["pool",t("Pool","Πισίνα")],
    ["photovoltaic",t("Photovoltaic","Φωτοβολταϊκά")],
    ["desalination",t("Desalination","Αφαλάτωση")],
  ];
  for (const type of new Set(records.map(p=>p.program_type))) {
    if (!types.some(([key])=>key===type)) types.push([type,type]);
  }
  const grouped=monthlyCustomerPricing(records,month,includeOther);
  const rows=grouped.filter(r=>searchMatch([r.name,...r.villas],query));
  const pagination=usePricingPagination(rows);
  // Hide categories with no relevant contracts in this period, retaining the main three.
  const columns=types.filter(([key])=>["bp","gardening","pool"].includes(key)||grouped.some(r=>r.programs[key]?.length));
  const programSum=(row,key)=>(row.programs[key]||[]).reduce((sum,p)=>sum+(p.isInMonth?p.cents:0),0);
  const total=rows.reduce((sum,r)=>sum+r.total,0);
  const columnTotals=columns.map(([key,label])=>({key,label,cents:rows.reduce((sum,r)=>sum+programSum(r,key),0)}));
  const isReady=!loading&&!dashboardLoading&&!unavailable;
  const maxColumn=Math.max(1,...columnTotals.map(c=>c.cents));
  return <section className="panel mb-5 p-5">
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex min-w-0 items-start gap-3">
        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-teal-100 text-teal-800"><Users size={22}/></div>
        <div>
          <h2>{t("Customer monthly program pricing","Μηνιαίες χρεώσεις προγραμμάτων ανά πελάτη")}</h2>
          <p className="muted mt-1">{t("Compare monthly contract prices across customers and villas.","Σύγκριση μηνιαίων τιμών προγραμμάτων ανά πελάτη και βίλα.")}</p>
          <p className="muted">{t("Includes all customers, including confidential.","Περιλαμβάνονται όλοι οι πελάτες, και οι εμπιστευτικοί.")}</p>
        </div>
      </div>
      <PricingPdfButton apiRequest={apiRequest} disabled={!isReady}
        path={"/departments/monthly-program-pricing/?"+new URLSearchParams({output:"pdf",month,query,include_other:includeOther?"1":"0",language:uiLanguage})}
        filename={`department-program-pricing-${month}.pdf`}/>
    </div>
    {isReady&&<div className="my-5 grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
      <div className="flex flex-col justify-between rounded-2xl bg-linear-to-br from-teal-900 to-teal-700 p-5 text-white shadow-sm">
        <div className="flex items-center justify-between gap-2"><span className="text-sm font-medium text-teal-100">{t("Monthly total (all matching customers and plots)","Μηνιαίο σύνολο πελατών και οικοπέδων")}</span><Wallet size={21}/></div>
        <div className="mt-3 text-3xl font-bold tabular-nums break-all">{money(total/100)}</div>
        <div className="mt-3 text-xs text-teal-100">{rows.length} {t("matching customers / plots","πελάτες / οικόπεδα")}</div>
      </div>
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-teal-100 bg-slate-50/60 p-4 sm:grid-cols-2">
        {columnTotals.map(c=><div key={c.key} className="min-w-0 rounded-lg bg-white p-3 shadow-sm">
          <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
            <span className="text-xs font-medium text-slate-600">{c.label}</span>
            <strong className="text-sm tabular-nums text-teal-900">{money(c.cents/100)}</strong>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-teal-50" aria-hidden="true">
            <div className="h-full rounded-full bg-teal-500" style={{width:`${Math.max(0,c.cents/maxColumn*100)}%`}}/>
          </div>
        </div>)}
      </div>
    </div>}
    <div className="my-4 flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm font-medium text-slate-600">{t("Pricing month","Μήνας χρέωσης")}
        <input type="month" value={month} min="1900-01" max="9998-12" onChange={e=>{if(/^\d{4}-\d{2}$/.test(e.target.value)){setMonth(e.target.value);pagination.resetPage();}}} className="rounded-lg border border-teal-200 bg-white px-3 py-2 text-slate-700"/>
      </label>
      <label className="grid min-w-48 flex-1 gap-1 text-sm font-medium text-slate-600">{t("Customer, villa or plot","Πελάτης, βίλα ή οικόπεδο")}
        <input type="search" value={query} onChange={e=>{setQuery(e.target.value);pagination.resetPage();}} placeholder={t("Search customers, villas or plots…","Αναζήτηση πελατών, βιλών ή οικοπέδων…")} className="w-full rounded-lg border border-teal-200 bg-white px-3 py-2 text-slate-700"/>
      </label>
      <label className="flex items-center gap-2 pb-2 text-sm text-slate-600">
        <input type="checkbox" checked={includeOther} onChange={e=>{setIncludeOther(e.target.checked);pagination.resetPage();}}/>
        {t("Show other contract periods","Εμφάνιση άλλων περιόδων συμβολαίων")}
      </label>
    </div>
    <p className="muted mb-3">{t("Totals use full subscription fees for contracts overlapping the selected month, excluding extra work and invoices.","Τα σύνολα αφορούν ολόκληρη τη μηνιαία χρέωση των ενεργών συμβολαίων του επιλεγμένου μήνα, χωρίς επιπλέον εργασίες και τιμολόγια.")}</p>
    {(loading||dashboardLoading)?<p className="muted">{tr("Loading records from Django...")}</p>:unavailable?<p role="alert" className="error-banner">{t("Program pricing could not be loaded. Refresh before relying on totals.","Δεν ήταν δυνατή η φόρτωση των χρεώσεων. Ανανεώστε τη σελίδα.")}</p>:<>
      <div className="table-scroll rounded-xl border border-teal-200 shadow-sm">
        <table className="w-full text-sm">
          <thead><tr className="bg-teal-50 text-teal-900">
            <th scope="col" className="text-left">{t("Customer / plot","Πελάτης / οικόπεδο")}</th>
            {columns.map(([key,label])=><th key={key} scope="col" className="text-left">{label}</th>)}
            <th scope="col" aria-sort="descending" className="text-right">{t("Monthly total","Μηνιαίο σύνολο")} ↓</th>
          </tr></thead>
          <tbody>
            {pagination.visibleRows.map(r=><tr key={r.id} className="align-top even:bg-slate-50/60">
              <td className="align-top"><div className="flex items-start gap-2">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-teal-100 text-xs font-bold text-teal-800" aria-hidden="true">{r.name.trim().slice(0,2).toUpperCase()}</span>
                <div className="min-w-0"><strong className="block whitespace-normal text-slate-800">{r.name}</strong><span className="text-xs text-slate-500">{r.isPlot?t("Plot","Οικόπεδο"):`${r.villas.size} ${t("villas","βίλες")}`}</span></div>
              </div></td>
              {columns.map(([key])=><td key={key} className="align-top">
                {r.programs[key]?.length?<div className="space-y-2 min-w-28">
                  {r.programs[key].map(p=><div key={p.id} className={"rounded-lg border px-2.5 py-2 "+(p.isInMonth?"border-teal-100 bg-white":"border-slate-200 bg-slate-50 opacity-70")}>
                    <div className="font-semibold tabular-nums text-teal-800">{money(p.cents/100)}</div>
                    <div className="whitespace-normal text-xs text-slate-600">{p.house_name}</div>
                    <div className="whitespace-normal text-xs text-slate-500">{p.start_date?dateLabel(p.start_date):"—"} – {p.end_date?dateLabel(p.end_date):t("Open-ended","Χωρίς λήξη")}</div>
                    {!p.isInMonth&&<span className="text-xs text-slate-500">{t("Outside selected month","Εκτός επιλεγμένου μήνα")}</span>}
                  </div>)}
                  {r.programs[key].length>1&&<div className="border-t border-teal-100 pt-1 font-bold text-teal-900">{money(programSum(r,key)/100)}</div>}
                </div>:<span className="text-slate-400">—</span>}
              </td>)}
              <td className="bg-teal-50 text-right align-top"><span className="inline-block rounded-lg bg-teal-100 px-2.5 py-2 font-bold tabular-nums text-teal-900">{money(r.total/100)}</span></td>
            </tr>)}
            {!rows.length&&<tr><td colSpan={columns.length+2} className="py-6 text-center text-slate-500">{t("No matching monthly programs","Δεν βρέθηκαν μηνιαία προγράμματα")}</td></tr>}
            {!!rows.length&&<tr className="border-t border-teal-200 bg-teal-50 font-bold text-teal-900">
              <td>{t("All matching totals","Σύνολα αναζήτησης")} · {rows.length} {t("customers / plots","πελάτες / οικόπεδα")}</td>
              {columnTotals.map(c=><td key={c.key}>{money(c.cents/100)}</td>)}
              <td className="text-right">{money(total/100)}</td>
            </tr>}
          </tbody>
        </table>
      </div>
      <PricingTablePagination pagination={pagination}/>
    </>}
  </section>;
}

function PoolSubscriptions({data,apiRequest}) {
  const [query,setQuery]=useState("");
  const t=(en,el)=>uiLanguage==='el'?el:en;
  const subscriptions=data?.subscriptions;
  const rows=(Array.isArray(subscriptions)?subscriptions:[]).filter(p=>searchMatch(p.house__name,query));
  const pagination=usePricingPagination(rows);
  const villaCount=new Set(rows.map(p=>String(p.house_id))).size;
  const contractCount=rows.reduce((sum,p)=>sum+(p.contract_count??1),0);
  const noEndCount=rows.reduce((sum,p)=>sum+(p.open_ended_count??(!p.end_date?1:0)),0);
  return <section className="panel mb-4 p-5">
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div className="flex items-start gap-3">
        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-cyan-100 text-cyan-800"><Droplets size={22}/></div>
        <div>
          <h2>{t('Pool subscriptions','Συνδρομές πισίνας')}</h2>
          <p className="muted">{t('Monthly fees and weighted seasonal averages for all customers','Μηνιαίες χρεώσεις και σταθμισμένοι μέσοι όροι εποχικών προγραμμάτων για όλους τους πελάτες')}</p>
        </div>
      </div>
      <div className="relative w-full sm:w-64">
        <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-teal-700" aria-hidden="true"/>
        <input type="search" value={query} onChange={e=>{setQuery(e.target.value);pagination.resetPage();}}
          aria-label={t('Search villas','Αναζήτηση βιλών')}
          placeholder={t('Search villas or plots…','Αναζήτηση βιλών ή οικοπέδων…')}
          className="w-full rounded-lg border border-teal-200 bg-white py-2.5 pr-3 pl-9 text-sm text-slate-700 focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20"/>
      </div>
      <PricingPdfButton apiRequest={apiRequest} disabled={!Array.isArray(subscriptions)}
        path={"/pool-maintenance/?"+new URLSearchParams({subscriptions_pdf:"1",query,language:uiLanguage})}
        filename="pool-subscriptions.pdf"/>
    </div>
    {Array.isArray(subscriptions)&&<div className="my-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
      {[
        [t("Matching contracts","Συμβόλαια αναζήτησης"),contractCount,"border-cyan-200 bg-cyan-50 text-cyan-900"],
        [t("Villas / plots","Βίλες / οικόπεδα"),villaCount,"border-teal-200 bg-teal-50 text-teal-900"],
        [t("Open-ended contracts","Συμβόλαια χωρίς λήξη"),noEndCount,"border-slate-200 bg-slate-50 text-slate-800"]
      ].map(([label,value,classes])=><div key={label} className={"rounded-xl border p-4 "+classes}>
        <p className="text-xs font-semibold">{label}</p>
        <p className="mt-1 text-2xl font-bold tabular-nums">{value}</p>
      </div>)}
    </div>}
    {!data?<p className="muted">{t('Loading pool subscriptions…','Φόρτωση συνδρομών πισίνας…')}</p>:
      !Array.isArray(subscriptions)?<p role="alert" className="muted">{t('Pool subscriptions unavailable. Update the backend and refresh.','Οι συνδρομές δεν είναι διαθέσιμες. Ενημερώστε τον διακομιστή και ανανεώστε τη σελίδα.')}</p>:
      <>
      <div className="table-scroll rounded-xl border border-teal-200 shadow-sm">
        <table className="w-full text-sm">
          <thead><tr className="bg-teal-50 text-teal-900">
            <th scope="col" className="px-4 py-3 text-left">{t('Villa / plot','Βίλα / οικόπεδο')}</th>
            <th scope="col" className="px-4 py-3 text-right">{t('Monthly subscription','Μηνιαία συνδρομή')}</th>
            <th scope="col" className="px-4 py-3 text-left">{t('Start date','Ημερομηνία έναρξης')}</th>
            <th scope="col" className="px-4 py-3 text-left">{t('End date','Ημερομηνία λήξης')}</th>
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {pagination.visibleRows.map(p=><tr key={p.id} className="odd:bg-white even:bg-slate-50/60 hover:bg-teal-50">
              <td className="px-4 py-3"><div className="flex items-center gap-3">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-cyan-50 text-cyan-700"><Building2 size={16}/></span>
                <span className="font-semibold whitespace-normal text-slate-800">{p.house__name}{p.is_plot&&<span className="ml-2 text-xs font-medium text-teal-700">{t("Plot","Οικόπεδο")}</span>}</span>
              </div></td>
              <td className="px-4 py-3 text-right"><span className="inline-block rounded-lg bg-teal-50 px-3 py-2 font-bold tabular-nums text-teal-800">{money(p.price)}</span>
                {p.average_months>0&&<div className="mt-1 text-xs font-medium text-slate-500">
                  {t("Avg.","Μ.Ο.")} · {p.average_months} {t("months","μήνες")}
                  {p.average_is_forecast&&<span className="block">{t("12-month forecast","12μηνη πρόβλεψη")}</span>}
                </div>}
              </td>
              <td className="px-4 py-3 text-slate-600">{p.start_date?dateLabel(p.start_date):'—'}</td>
              <td className="px-4 py-3 text-slate-600">{p.end_date?dateLabel(p.end_date):<span className="inline-block rounded-full bg-teal-50 px-2.5 py-1 text-xs font-medium text-teal-800">{t('No end date','Χωρίς λήξη')}</span>}</td>
            </tr>)}
            {!rows.length&&<tr><td colSpan={4} className="py-6 text-center text-slate-500">{t('No matching pool programs','Δεν βρέθηκαν προγράμματα πισίνας')}</td></tr>}
          </tbody>
        </table>
      </div>
      <PricingTablePagination pagination={pagination}/>
      </>}
  </section>;
}

function PoolMaintenancePage({ apiRequest }) {
  const [data, setData] = useState(null);
  const [rows, setRows] = useState(Array.from({length:7},()=>[]));
  const [busy, setBusy] = useState(true);
  const [dirty, setDirty] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const t = (en,el) => uiLanguage === 'el' ? el : en;
  function apply(result) {
    setData(result);
    setRows(days.map((_,day)=>(result.schedule||[]).filter(r=>r.weekday===day).map(r=>String(r.house_id))));
    setDirty(false);
  }
  useEffect(()=>{let alive=true; apiRequest('/pool-maintenance/',{cache:'no-store'}).then(result=>{if(alive)apply(result);}).catch(e=>{if(alive)setError(e.message);}).finally(()=>{if(alive)setBusy(false);});return()=>{alive=false;};},[]);
  function change(day, fn) {setRows(prev=>prev.map((r,i)=>i===day?fn(r):r));setDirty(true);setNotice('');}
  async function save() {
    if(busy||!data||!dirty)return;
    if(rows.some(r=>r.some(v=>!v)||new Set(r).size!==r.length)){setError(t('Select a different villa in every row, or remove empty rows.','Επιλέξτε διαφορετική βίλα σε κάθε γραμμή ή αφαιρέστε τις κενές γραμμές.'));return;}
    if(!window.confirm(t('Save this permanent schedule? It replaces the existing schedule.','Αποθήκευση μόνιμου προγράμματος; Αντικαθιστά το υπάρχον πρόγραμμα.')))return;
    setBusy(true);setError('');setNotice('');
    try {apply(await apiRequest('/pool-maintenance/',{method:'PUT',body:JSON.stringify({schedule:rows.flatMap((r,weekday)=>r.map(id=>({house_id:Number(id),weekday})))})}));setEditing(false);setNotice(t('Permanent schedule saved.','Το μόνιμο πρόγραμμα αποθηκεύτηκε.'));}catch(e){setError(e.message);}finally{setBusy(false);}
  }
  return <>
    <PoolFinancialDashboard apiRequest={apiRequest}/>
    <PoolYearlyProjection apiRequest={apiRequest}/>
    <PoolSubscriptions data={data} apiRequest={apiRequest}/>
    <section className="panel" style={{padding:20}}>
      <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:12,flexWrap:'wrap'}}>
        <h2>{t('Permanent Pool Schedule','Μόνιμο πρόγραμμα πισίνας')}</h2>
        {data&&!editing&&<button type="button" className="refresh-button" disabled={busy} onClick={()=>{setEditing(true);setNotice('');setError('');}}>{t('Edit schedule','Επεξεργασία προγράμματος')}</button>}
      </div>
      {data&&!editing&&<>
        <div style={{display:'grid',gridTemplateColumns:'repeat(3,minmax(0,1fr))',gap:12,margin:'18px 0'}}>
          {[[new Set((data.schedule||[]).map(r=>r.house_id)).size,t('Scheduled villas','Προγραμματισμένες βίλες')],[(data.schedule||[]).length,t('Weekly visits','Εβδομαδιαίες επισκέψεις')],[new Set((data.schedule||[]).map(r=>r.weekday)).size,t('Working days','Ημέρες εργασίας')]].map(([value,label])=><div key={label} style={{background:'#eef6fa',color:'#145a78',padding:14,borderRadius:10}}><strong style={{fontSize:26,display:'block'}}>{value}</strong>{label}</div>)}
        </div>
        <div style={{overflowX:'auto',paddingBottom:8}}><div style={{display:'grid',gridTemplateColumns:`repeat(${(data.schedule||[]).some(r=>r.weekday===6)?7:6},minmax(130px,1fr))`,gap:8}}>
          {days.map((day,i)=>{const scheduled=(data.schedule||[]).filter(r=>r.weekday===i).slice().sort((a,b)=>a.house_name.localeCompare(b.house_name));if(i===6&&!scheduled.length)return null;return <div key={day} style={{background:'#eaf1f5',border:'1px solid #dce7ed',borderRadius:10,overflow:'hidden',color:'#183247'}}>
            <div style={{background:'#145a78',color:'white',padding:12}}><strong>{tr(day)}</strong><div style={{fontSize:12,marginTop:4}}>{scheduled.length} {t('villas','βίλες')}</div></div>
            <div style={{padding:7,display:'grid',gap:7}}>{scheduled.map(r=>{const h=(data.houses||[]).find(h=>h.id===r.house_id);return <div key={r.house_id} style={{background:'white',border:'1px solid #d9e7ee',borderLeft:'3px solid #20a6bd',borderRadius:6,padding:10,overflowWrap:'anywhere'}}><strong>{r.house_name}</strong>{h?.area&&<div style={{fontSize:12,color:'#64748b',marginTop:4}}>{h.area}</div>}</div>})}{!scheduled.length&&<small>{t('No villas scheduled','Δεν υπάρχουν προγραμματισμένες βίλες')}</small>}</div>
          </div>;})}
        </div></div>
        <p className="muted">{t('Repeats every week · Maintenance recorded automatically','Επαναλαμβάνεται κάθε εβδομάδα · Αυτόματη καταχώριση συντήρησης')}</p>
      </>}
      {editing&&<>
      <p className="muted">{t('Assign villas to recurring weekdays. Save once; edit later in Django Admin.','Αντιστοιχίστε βίλες στις ημέρες της εβδομάδας. Αποθηκεύστε μία φορά και επεξεργαστείτε αργότερα στο Django Admin.')}</p>
      {data && <>
        <p className="muted">{(data.houses||[]).length} {t("available villas (including confidential customers)","διαθέσιμες βίλες (και εμπιστευτικοί πελάτες)")} · {(data.houses||[]).filter(h=>h.customer__is_confidential).length} {t("confidential villas","εμπιστευτικές βίλες")}</p>
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(min(100%,290px),1fr))',gap:16,margin:'20px 0'}}>
          {days.map((day,i)=><div key={day} style={{border:'1px solid #99d5d5',borderRadius:14,padding:16,background:'white',color:'#164e63'}}>
            <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:12}}><strong>{tr(day)}</strong><span style={{fontSize:12}}>{rows[i].filter(Boolean).length} {t('villas','βίλες')}</span></div>
            {rows[i].map((id,j)=><div key={j} style={{display:'flex',gap:8,alignItems:'center',marginBottom:8}}>
              <div style={{flex:1,minWidth:0}}><SearchableSelect searchText={value=>{const h=(data.houses||[]).find(h=>String(h.id)===String(value));return h?[h.name,h.area,h.customer__name,h.customer__company_name]:"";}} aria-label={`${tr(day)} ${j+1}`} value={id} disabled={busy} onChange={e=>change(i,r=>r.map((v,k)=>k===j?e.target.value:v))}><option value="">{t('Select villa','Επιλέξτε βίλα')}</option>{(data.houses||[]).filter(h=>String(h.id)===id||!rows[i].includes(String(h.id))).map(h=><option key={h.id} value={String(h.id)}>{[h.name,h.customer__name,h.customer__company_name,h.area].filter(Boolean).join(" — ")}</option>)}</SearchableSelect></div>
              <button type="button" className="refresh-button" disabled={busy} aria-label={t('Remove villa','Αφαίρεση βίλας')} onClick={()=>change(i,r=>r.filter((_,k)=>k!==j))}>×</button>
            </div>)}
            <button type="button" className="refresh-button" style={{width:'100%',marginTop:8}} disabled={busy||rows[i].length>=(data.houses||[]).length} onClick={()=>change(i,r=>[...r,''])}>+ {t('Add more villas','Προσθήκη βιλών')}</button>
          </div>)}
        </div>
        <button type="button" className="refresh-button" disabled={busy||!dirty} onClick={save}>{t('Save permanent schedule','Αποθήκευση μόνιμου προγράμματος')}</button>
      </>}
      {data&&<button type="button" className="refresh-button" style={{marginLeft:8}} disabled={busy} onClick={()=>{if(dirty&&!window.confirm(t('Discard unsaved changes?','Απόρριψη μη αποθηκευμένων αλλαγών;')))return;apply(data);setEditing(false);setError('');setNotice('');}}>{t('Cancel','Ακύρωση')}</button>}
      </>}
      {busy&&<p>{tr('Loading records from Django...')}</p>}
      {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    </section>
  </>;
}

function WeeklyOperationsPage({ kind, token, villas: businessVillas, technicianUsername = "" }) {
  const isWater = kind === "water";
  const title = isWater ? "Water Measurements" : "House Checks";
  const [records, setRecords] = useState([]);
  const villas = technicianUsername ? records.map(row => ({ id: row.house_id, name: row.house_name })) : businessVillas;
  const [tanks, setTanks] = useState([]);
  const [inspectionHistory, setInspectionHistory] = useState([]);
  const [waterHistory, setWaterHistory] = useState([]);
  const [historySearch, setHistorySearch] = useState("");
  const [historyPage, setHistoryPage] = useState(1);
  const [historyError, setHistoryError] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => setNotice(""), 6500);
  return () => window.clearTimeout(timer);
  }, [notice]);
  const [needsSearch, setNeedsSearch] = useState("");
  const [checkedSearch, setCheckedSearch] = useState("");
  const [needsPage, setNeedsPage] = useState(1);
  const [checkedPage, setCheckedPage] = useState(1);
  const [selectedHouse, setSelectedHouse] = useState("");
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    checked_by: technicianUsername, condition: "good", notes: "", water_notes: "",
    method: "municipal", meter_litres: "", tank: "", visual_level: "full",
  });
  const PAGE_SIZE = 10;
  const nowValue = () => {
    const d = new Date();
    return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  };
  const [checkedAt, setCheckedAt] = useState(nowValue);
  const [multiChecks,setMultiChecks]=useState([]);


  const [attachments, setAttachments] = useState([]);
  useEffect(() => { setAttachments([]); }, [isWater, selectedHouse]);
  const [preparing, setPreparing] = useState(false);
  async function addAttachments(event) {
    const input = event.currentTarget;
    const files = Array.from(input.files || []);
    if (!files.length || preparing || saving) return;
    if (attachments.length + files.length > 20) { setError("Maximum 20 attachments per record."); input.value = ""; return; }
    setPreparing(true);
    setError("");
    const feedback = toast.loading(uiLanguage === "el" ? "Προετοιμασία αρχείων…" : "Preparing attachments…");
    try {
      const prepared = [];
      for (const file of files) {
        const ext = file.name.split(".").pop().toLowerCase();
        const video = ["mp4", "mov", "webm"].includes(ext);
        const types = {jpg:"image/jpeg",jpeg:"image/jpeg",png:"image/png",webp:"image/webp",heic:"image/heic",heif:"image/heif",mp4:"video/mp4",mov:"video/quicktime",webm:"video/webm"};
        if (!types[ext]) throw new Error(`Unsupported file: ${file.name}`);
        if (!file.size || file.size > (video ? 50 : 40) * 1048576) throw new Error(`Invalid file size: ${file.name} (maximum ${video ? 50 : 40} MiB before preparation).`);
        let bytes;
        try { bytes = await file.arrayBuffer(); } catch { throw new Error(uiLanguage === "el" ? `Αδυναμία ανάγνωσης αρχείου: ${file.name}` : `Cannot read ${file.name}. Download it to your phone and select it again.`); }
        let blob = new Blob([bytes], {type: types[ext]});
        let outputExt = ext;
        if (!video && !["heic", "heif"].includes(ext)) {
          const url = URL.createObjectURL(blob);
          try {
            const image = new Image();
            await new Promise((resolve, reject) => { image.onload = resolve; image.onerror = reject; image.src = url; });
            const scale = Math.min(1, 1920 / Math.max(image.naturalWidth, image.naturalHeight));
            const canvas = document.createElement("canvas");
            canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
            canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
            const ctx = canvas.getContext("2d");
            ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
            const jpeg = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.85));
            if (jpeg && jpeg.size && (jpeg.size < blob.size || scale < 1)) { blob = jpeg; outputExt = "jpg"; }
            canvas.width = canvas.height = 1;
          } catch { /* Keep the locally copied original if decoding is unavailable. */ }
          finally { URL.revokeObjectURL(url); }
        }
        if (blob.size > (video ? 50 : 10) * 1048576) throw new Error(`File too large after preparation: ${file.name}`);
        const unique = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        prepared.push(new File([blob], `visit-${unique}.${outputExt}`, {type: blob.type, lastModified: file.lastModified}));
      }
      setAttachments(previous => [...previous, ...prepared]);
      toast.success(uiLanguage === "el" ? "Τα αρχεία είναι έτοιμα" : "Attachments ready", {id: feedback});
    } catch (err) { setError(err.message); saveFeedbackError(feedback, err); }
    finally { input.value = ""; setPreparing(false); }
  }
  const photoBody = values => {
    const body = new FormData();
    Object.entries(values).forEach(([k,v]) => body.append(k,v));
    attachments.forEach((file, index) => body.append(`attachment_files[${index}]`, file));
    return body;
  };

  async function request(path, options = {}) {
    const response = await apiFetch(path.startsWith(`${API_URL}/`) ? path : `${API_URL}${path}`, {
      ...options,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(options.body && !(options.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      },
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      const message = payload.detail || Object.entries(payload).map(([key, val]) => `${key}: ${Array.isArray(val) ? val.join(", ") : val}`).join("; ");
      throw new Error(message || `API request failed (${response.status})`);
    }
    return response.status === 204 ? null : response.json();
  }

  async function loadPaginatedHistory(endpoint) {
    const all = [];
    let next = `${endpoint}?page=1`;
    let pages = 0;
    while (next && pages < 1000) {
      const result = await request(next);
      if (Array.isArray(result)) { all.push(...result); break; }
      if (!Array.isArray(result?.results)) throw new Error("Unexpected measurement history response.");
      all.push(...result.results);
      next = result.next || null;
      pages += 1;
    }
    return all;
  }

  async function loadInspectionHistory() {
    const all = [];
    let next = "/house-inspections/?page=1";
    let pages = 0;
    while (next && pages < 1000) {
      const result = await request(next);
      if (Array.isArray(result)) {
        all.push(...result);
        break;
      }
      if (!Array.isArray(result?.results)) {
        throw new Error("Unexpected inspection history response.");
      }
      all.push(...result.results);
      next = result.next || null;
      pages += 1;
    }
    return all.sort((a, b) => {
      const dateDiff = new Date(b.inspection_date).getTime() - new Date(a.inspection_date).getTime();
      return dateDiff || Number(b.id || 0) - Number(a.id || 0);
    });
  }

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [status, tankData] = await Promise.all([
        request("/weekly-checks/"),
        isWater ? request("/water-tanks/") : Promise.resolve([]),
      ]);
      setRecords(Array.isArray(status?.results) ? status.results : []);
      setTanks(Array.isArray(tankData) ? tankData : (tankData?.results || []));
      if (isWater) {
        try {
          const [meters, levels] = await Promise.all([
            loadPaginatedHistory("/water-readings/"),
            loadPaginatedHistory("/water-tank-readings/"),
          ]);
          const tankById = new Map((Array.isArray(tankData) ? tankData : (tankData?.results || [])).map((tank) => [String(tank.id), tank]));
          const combined = [
            ...meters.map((reading) => ({ ...reading, source_type: "municipal", house_id: reading.house, date: reading.reading_date })),
            ...levels.map((reading) => {
              const tank = tankById.get(String(reading.tank));
              return { ...reading, source_type: "tank", house_id: tank?.house, tank_name: tank?.name || `Tank #${reading.tank}`, date: reading.reading_date };
            }),
          ];
          combined.sort((a, b) => (new Date(b.date).getTime() - new Date(a.date).getTime()) || (Number(b.id || 0) - Number(a.id || 0)));
          setWaterHistory(combined);
          setHistoryError("");
        } catch (historyErr) {
          setHistoryError(historyErr.message || "Unable to load water measurement history.");
        }
      } else {
        try {
          setInspectionHistory(await loadInspectionHistory());
          setHistoryError("");
        } catch (historyErr) {
          setHistoryError(historyErr.message || "Unable to load inspection history.");
        }
      }
    } catch (err) {
      setError(err.message || "Unable to load weekly checks.");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { if (token) load(); }, [token, isWater]);

  const field = isWater ? "water_missing" : "house_missing";
  const dateField = isWater ? "last_water_check" : "last_house_check";
  const dueField = isWater ? "next_water_due" : "next_house_due";
  const missing = records.filter((item) => item[field]).sort((a,b) => String(a[dateField] || "").localeCompare(String(b[dateField] || "")) || String(a.house_name).localeCompare(String(b.house_name)));
  const checked = records.filter((item) => !item[field]);
  const matches = (item, search) => searchMatch([item.house_name, item.customer_name, item.area], search.trim().toLowerCase());
  const missingFiltered = missing.filter((item) => matches(item, needsSearch));
  const checkedFiltered = checked.filter((item) => matches(item, checkedSearch));
  const missingPages = Math.max(1, Math.ceil(missingFiltered.length / PAGE_SIZE));
  const checkedPages = Math.max(1, Math.ceil(checkedFiltered.length / PAGE_SIZE));
  const missingSafePage = Math.min(needsPage, missingPages);
  const checkedSafePage = Math.min(checkedPage, checkedPages);
  const historyMatches = (isWater ? waterHistory : inspectionHistory).filter((item) => {
    if (isWater) {
      const villaName = villas.find((villa) => String(villa.id) === String(item.house_id))?.name || "";
      const sourceLabel = item.source_type === "municipal" ? "Municipal meter" : "Water tank";
      const levelLabel = (item.visual_level || "").replace(/_/g, " ");
      return searchMatch([villaName, sourceLabel, item.tank_name, item.checked_by, item.notes, item.date, item.meter_litres, levelLabel], historySearch.trim().toLowerCase());
    }
    const villaName = item.house_name || villas.find((villa) => String(villa.id) === String(item.house))?.name || "";
    const conditionLabel = item.condition_display || ({ good: "Good", attention: "Needs attention", urgent: "Urgent issue" }[item.condition] || item.condition || "");
    return searchMatch([villaName, item.checked_by, conditionLabel, item.notes, item.inspection_date], historySearch.trim().toLowerCase());
  });
  const historyPages = Math.max(1, Math.ceil(historyMatches.length / 15));
  const historySafePage = Math.min(historyPage, historyPages);
  const visibleHistory = historyMatches.slice((historySafePage - 1) * 15, historySafePage * 15);
  const houseTanks = tanks.filter((tank) => String(tank.house) === String(selectedHouse));
  const parsedCheckDate = checkedAt ? new Date(checkedAt) : null;
  const localIso = parsedCheckDate && Number.isFinite(parsedCheckDate.getTime()) ? parsedCheckDate.toISOString() : null;
  const nextCheckDates = checked.map((item) => new Date(item[dueField]).getTime()).filter(Number.isFinite);
  const nextCheckText = nextCheckDates.length
    ? `Next ${isWater ? "measurement" : "check"}: ${dateTimeLabel(new Date(Math.min(...nextCheckDates)))}`
    : `No upcoming ${isWater ? "water measurements" : "house checks"} scheduled.`;

  async function printProgram() {
    // Open synchronously with the click so browser popup blockers do not prevent the PDF view.
    const printWindow = window.open("", "_blank");
    if (!printWindow) {
      setError("Allow pop-ups for this site to print or save the checking program as a PDF.");
      return;
    }
    printWindow.document.write("<html><head><title>Preparing field program...</title></head><body><p>Preparing the latest villa checking program...</p></body></html>");
    setError("");
    try {
      // Always get current statuses from Django, not the current table page or search filter.
      const status = await request("/weekly-checks/");
      if (!Array.isArray(status?.results)) throw new Error("Unexpected weekly checks response.");
      const field = isWater ? "water_missing" : "house_missing";
      const outstanding = status.results.filter((house) => house[field]);
      openWeeklyFieldProgram({ rows: outstanding, isWater, generatedAt: new Date(), printWindow });
    } catch (err) {
      printWindow.close();
      setError(err.message || "Could not prepare the field program.");
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (saving || preparing) return;
    setError(""); setNotice("");
    if (!selectedHouse || !localIso) { setError("Select a villa and valid date."); saveFeedbackError(undefined, tr("Select a villa and valid date.")); return; }
    if (new Date(localIso).getTime() > Date.now()) { setError("Check date cannot be in the future."); saveFeedbackError(undefined, tr("Check date cannot be in the future.")); return; }
    setSaving(true);
    const feedback = saveFeedbackStart();
    try {
      if (!isWater && multiChecks.length) {
        const checks=[{house:selectedHouse,condition:form.condition,notes:form.notes,files:attachments},...multiChecks];
        const body=new FormData();body.append("rows",JSON.stringify(checks.map(({files,...r})=>({...r,inspection_date:localIso,checked_by:form.checked_by}))));checks.forEach((r,i)=>(r.files||[]).forEach(f=>body.append(`files_${i}`,f)));await request("/house-inspections/batch/",{method:"POST",body});setMultiChecks([]);
      } else if (!isWater) {
        await request("/house-inspections/", { method: "POST", body: photoBody({
          house: Number(selectedHouse), inspection_date: localIso,
          checked_by: form.checked_by, condition: form.condition, notes: form.notes,
        }) });
      } else {
        const municipal = form.method === "municipal" || form.method === "both";
        const tank = form.method === "tank" || form.method === "both";
        if (municipal) {
          await request("/water-readings/", { method: "POST", body: photoBody({
            house: Number(selectedHouse), reading_date: localIso,
            meter_litres: form.meter_litres, checked_by: form.checked_by, notes: form.water_notes,
          }) });
        }
        if (tank) {
          await request("/water-tank-readings/", { method: "POST", body: photoBody({
            tank: Number(form.tank), reading_date: localIso,
            visual_level: form.visual_level, checked_by: form.checked_by, notes: form.water_notes,
          }) });
        }
      }
      setAttachments([]);
      setCheckedAt(nowValue());
      setForm((prev) => ({ ...prev, notes: "", water_notes: "", meter_litres: "" }));
      await load();
      setNotice(uiLanguage === "el" ? "Η καταχώριση αποθηκεύτηκε επιτυχώς." : "Record saved successfully.");
      saveFeedbackSuccess(feedback);
    } catch (err) {
      setError(err.message || "Could not save the check.");
      saveFeedbackError(feedback, err);
    } finally {
      setSaving(false);
    }
  }

  function statusTable(rows, query, setQuery, page, setPage, isMissing) {
    const totalPages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    const safePage = Math.min(page, totalPages);
    const shown = rows.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
    return <section className="panel table-panel" style={{ marginTop: 22 }}>
      <div className="panel-heading"><div>
        <p className="eyebrow">{isMissing ? tr("ACTION REQUIRED") : tr("UP TO DATE")}</p>
        <h2>{isMissing ? tr("Houses to be checked") : tr("Already checked houses")}</h2>
      </div><span className="record-count">{rows.length} {tr("villas")}</span></div>
      <div className="search-box" style={{ maxWidth: 360, marginBottom: 16 }}>
        <Search size={17}/><input value={query} onChange={(e) => { setQuery(e.target.value); setPage(1); }}
          placeholder={tr("Search villa, customer or area...")} aria-label={`Search ${isMissing ? "unchecked" : "checked"} houses`}/>
      </div>
      {shown.length ? <div className="table-scroll"><table><thead><tr>
        <th>{tr("Villa")}</th><th>{tr("Last check")}</th><th>{tr("Status")}</th><th>{tr("Action")}</th>
      </tr></thead><tbody>{shown.map((item) => <tr key={item.house_id}>
        <td><strong>{item.house_name}</strong></td>
        <td>{dateLabel(item[dateField])}</td>
        <td><span style={{ color: isMissing ? "#b4534b" : "#527b5b", fontWeight: 600 }}>
          {isMissing ? (item[dateField] ? tr("Overdue") : tr("Never checked")) : tr("Checked")}
        </span></td>
        <td><button type="button" className="refresh-button" onClick={() => {
          if (preparing || saving) return; setSelectedHouse(String(item.house_id)); setCheckedAt(nowValue());
          document.getElementById("weekly-record-form")?.scrollIntoView({ behavior: "smooth", block: "start" });
        }}>{tr("Record check")}</button></td>
      </tr>)}</tbody></table></div> : <div className="empty-state">{isMissing ? (!query.trim() ? nextCheckText : tr("No houses match your search.")) : tr("No houses match your search.")}</div>}
      <PaginationControls page={safePage} totalPages={totalPages} totalItems={rows.length} onPageChange={setPage}/>
    </section>;
  }

  return <>
    <div className="welcome-row"><div><p className="eyebrow">{tr("PROPERTY OPERATIONS")}</p><h1>{tr(title)}</h1>
      <p className="muted">{tr("Mandatory at least once every 7 days.")} {isWater ? tr("A municipal meter reading or tank level is sufficient; both can be recorded.") : tr("Record the villa condition independently from water measurements.")}</p>
    </div><div style={{display:"flex",gap:8,flexWrap:"wrap"}}><button type="button" className="refresh-button" onClick={()=>document.getElementById("weekly-record-form")?.scrollIntoView({behavior:"smooth"})}>{"+ " + tr(isWater ? "Add Measurement" : "Add House Check")}</button><button type="button" className="refresh-button" onClick={printProgram}><Download size={16}/> {isWater ? tr("Water Measurement Program") : tr("House Checking Program")}</button></div></div>
    <div className="stats-grid">
      <StatCard label={tr("Total villas")} value={records.length} detail={tr("Managed properties")} icon={Building2}/>
      <StatCard label={tr("Need checking")} value={missing.length} detail={tr("Overdue or never checked")} icon={CircleAlert}/>
      <StatCard label={tr("Already checked")} value={checked.length} detail={tr("Within the last 7 days")} icon={ClipboardCheck}/>
    </div>
    {error && <div className="warning-banner" role="alert"><CircleAlert size={18}/>{error}</div>}
    {notice && <div role="status" aria-live="polite" style={{
      position: "fixed", top: 22, right: 22, zIndex: 9999, maxWidth: 410,
      display: "flex", alignItems: "flex-start", gap: 13,
      padding: "17px 18px", borderRadius: 14,
      border: "1px solid #bfd8c5", background: "#f0f8f1",
      boxShadow: "0 14px 38px rgba(36, 66, 44, 0.17)", color: "#315b3c"
    }}>
      <ClipboardCheck size={23} style={{ flexShrink: 0, marginTop: 2 }}/>
      <div style={{ flex: 1, minWidth: 0 }}>
        <strong style={{ display: "block", fontSize: 15, marginBottom: 4 }}>{tr("Record saved successfully")}</strong>
        <span style={{ fontSize: 12, lineHeight: 1.5 }}>{notice}</span>
      </div>
      <button type="button" aria-label={tr("Dismiss success message")} onClick={() => setNotice("")}
        style={{ border: 0, background: "transparent", color: "#527b5b", cursor: "pointer", padding: 2 }}>
        <X size={18}/>
      </button>
    </div>}
    {loading && <p className="muted">{tr("Loading inspection status...")}</p>}
    {statusTable(missingFiltered, needsSearch, setNeedsSearch, missingSafePage, setNeedsPage, true)}
    {statusTable(checkedFiltered, checkedSearch, setCheckedSearch, checkedSafePage, setCheckedPage, false)}
    <section id="weekly-record-form" style={{maxWidth:1080,margin:"24px auto 0",border:"1px solid #dbe5e7",borderRadius:16,overflow:"hidden",background:"#f8fafb",boxShadow:"0 12px 36px #123b4612"}}>
      <EntryHeader title={isWater?tr("Add Measurement"):tr("Add House Check")} Icon={isWater?Droplets:ClipboardCheck}/>

            <form onSubmit={submit} style={{ padding:"clamp(16px,3vw,30px)" }}>
        <div style={{ border: "1px solid #dfe7ea", borderRadius: 12, padding: "24px", background: "#fff" }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(min(100%,260px),1fr))", gap: 20 }}>
            <label style={operationLabelStyle}>{tr("Villa")} <span style={{ color: "#b55d53" }}>*</span>
              <SearchableSelect exactKind="villas" className="h-11 w-full min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60" disabled={saving || preparing} required value={selectedHouse} onChange={(e) => { setSelectedHouse(e.target.value); setForm((prev) => ({ ...prev, tank: "" })); }}>
                <option value="">{tr("Select a villa")}</option>{villas.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
              </SearchableSelect>
            </label>
            <label style={operationLabelStyle}>{tr("Inspection date & time")} <span style={{ color: "#b55d53" }}>*</span>
              <input required lang="en-GB" type="datetime-local" value={checkedAt} max={nowValue()} onChange={(e) => setCheckedAt(e.target.value)} style={operationInputStyle}/>
            </label>
            <label style={operationLabelStyle}>{tr("Checked by")} <span style={{ color: "#b55d53" }}>*</span>
              <input required readOnly={Boolean(technicianUsername)} value={form.checked_by} onChange={(e) => setForm((p) => ({ ...p, checked_by: e.target.value }))} placeholder={tr("Full name of inspector")} style={operationInputStyle}/>
            </label>
            {!isWater ? <label style={operationLabelStyle}>{tr("Property condition")} *
              <select className="h-11 w-full min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm" value={form.condition} onChange={e=>setForm(p=>({...p,condition:e.target.value}))} required>
                <option value="good">{tr("Good condition")}</option><option value="attention">{tr("Needs attention")}</option><option value="urgent">{tr("Urgent issue")}</option>
              </select>
            </label> : <>
              <label style={operationLabelStyle}>{tr("Measurement type")} *
                <select className="h-11 w-full min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm" value={form.method} onChange={e=>setForm(p=>({...p,method:e.target.value}))} required>
                  <option value="municipal">{tr("Municipal meter")}</option><option value="tank">{tr("Water tank")}</option><option value="both">{tr("Both sources")}</option>
                </select>
              </label>
              {(form.method === "municipal" || form.method === "both") && <label style={operationLabelStyle}>{tr("Municipal meter reading (litres)")} <span style={{ color: "#b55d53" }}>*</span>
                <input type="number" required min="0" step="0.01" value={form.meter_litres} onChange={(e) => setForm((p) => ({ ...p, meter_litres: e.target.value }))} placeholder="e.g. 12500" style={operationInputStyle}/>
                <span style={operationHelpStyle}>{tr("Enter the cumulative meter value, not consumption since last visit.")}</span>
              </label>}
              {(form.method === "tank" || form.method === "both") && <>
                <label style={operationLabelStyle}>{tr("Water tank")} <span style={{ color: "#b55d53" }}>*</span>
                  <SearchableSelect className="h-11 w-full min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60" required value={form.tank} onChange={(e) => setForm((p) => ({ ...p, tank: e.target.value }))}>
                    <option value="">{tr("Select a water tank")}</option>{houseTanks.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </SearchableSelect>
                  {!houseTanks.length && <span style={{ ...operationHelpStyle, color: "#ad5751" }}>{tr("No tank is configured for this villa. Add one in Django Admin.")}</span>}
                </label>
                <label style={operationLabelStyle}>{tr("Visual tank level")} <span style={{ color: "#b55d53" }}>*</span>
                  <select className="h-11 w-full min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60" value={form.visual_level} onChange={(e) => setForm((p) => ({ ...p, visual_level: e.target.value }))}>
                    <option value="full">{tr("Full (100%)")}</option><option value="three_quarters">{tr("Three quarters (75%)")}</option><option value="half">{tr("Half (50%)")}</option><option value="quarter">{tr("Quarter (25%)")}</option><option value="nearly_empty">{tr("Nearly empty")}</option><option value="empty">{tr("Empty (0%)")}</option><option value="unknown">{tr("Unable to determine")}</option>
                  </select>
                </label>
              </>}
          </>}
          <label style={{...operationLabelStyle,gridColumn:"1 / -1"}}>{isWater ? tr("Water measurement notes") : tr("Inspection notes")} <span style={{ color: "#8b938c", fontWeight: 400 }}>{tr("(optional)")}</span>
            <textarea value={isWater ? form.water_notes : form.notes} onChange={(e) => setForm((p) => ({ ...p, [isWater ? "water_notes" : "notes"]: e.target.value }))} rows={4} placeholder={isWater ? tr("Water supply observations, leaks, pressure concerns, or follow-up actions...") : tr("Describe the condition of the villa, maintenance issues, or recommended follow-up actions...")} style={{ ...operationInputStyle, resize: "vertical", minHeight: 90 }}/>
          </label>
          <div style={{gridColumn:"1 / -1",display:"grid",gap:10}}>
            <strong>{uiLanguage === "el" ? "Φωτογραφίες και βίντεο (προαιρετικά)" : "Photos and videos (optional)"} · {attachments.length}/20</strong>
            <div style={{display:"grid",gap:10,padding:16,border:"1px dashed #80aaa4",borderRadius:10,background:"#f0f8f7"}}>
              <UploadCloud size={30}/>
              <label>{uiLanguage === "el" ? "Επιλογή φωτογραφιών" : "Choose from gallery"}<input style={operationInputStyle} type="file" multiple accept="image/*,.heic,.heif" disabled={saving || preparing} onChange={addAttachments}/></label>
              <label>{uiLanguage === "el" ? "Λήψη φωτογραφίας" : "Take photo"}<input style={operationInputStyle} type="file" accept="image/*" capture="environment" disabled={saving || preparing} onChange={addAttachments}/></label>
              <label>{uiLanguage === "el" ? "Λήψη βίντεο" : "Record video"}<input style={operationInputStyle} type="file" accept="video/*" capture="environment" disabled={saving || preparing} onChange={addAttachments}/></label>
              <label>{uiLanguage === "el" ? "Επιλογή βίντεο" : "Choose videos"}<input style={operationInputStyle} type="file" multiple accept="video/*" disabled={saving || preparing} onChange={addAttachments}/></label>
              {preparing && <small role="status">{uiLanguage === "el" ? "Προετοιμασία αρχείων…" : "Preparing attachments…"}</small>}
              <small>{tr("10 MiB / photo · 50 MiB / video")}</small>
              {isWater && form.method === "both" && <small>{tr("Attachments will be saved with both readings.")}</small>}
            </div>
            <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(140px,1fr))",gap:10}}>
              {attachments.map((file,index) => <VisitFilePreview key={`${file.name}-${file.lastModified}-${index}`} file={file} disabled={saving || preparing} onRemove={() => setAttachments(previous => previous.filter((_,i) => i !== index))}/>)}
            </div>
          </div>
          </div>
        </div>
        {!isWater&&<div className="mt-4 space-y-4">{multiChecks.map((r,i)=><section key={i} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6"><div className="mb-5 flex items-center justify-between gap-3 border-b border-slate-100 pb-4"><strong className="flex items-center gap-3 text-sm text-slate-800"><span className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-50 font-bold text-teal-700">{String(i+2).padStart(2,"0")}</span>{tr("Add House Check")}</strong><button type="button" className="refresh-button" disabled={saving} onClick={()=>setMultiChecks(old=>old.filter((_,j)=>j!==i))}>{tr("Remove")}</button></div><div className="grid gap-5 md:grid-cols-2"><label style={operationLabelStyle}>{tr("Villa")}<SearchableSelect exactKind="villas" required value={r.house} onChange={e=>setMultiChecks(old=>old.map((x,j)=>j===i?{...x,house:e.target.value}:x))}><option value="">{tr("Select a villa")}</option>{villas.map(v=><option key={v.id} value={String(v.id)}>{v.name}</option>)}</SearchableSelect></label><label style={operationLabelStyle}>{tr("Property condition")}<select style={operationInputStyle} value={r.condition} onChange={e=>setMultiChecks(old=>old.map((x,j)=>j===i?{...x,condition:e.target.value}:x))}>{[["good","Good condition"],["attention","Needs attention"],["urgent","Urgent issue"]].map(([v,l])=><option key={v} value={v}>{tr(l)}</option>)}</select></label><label style={operationLabelStyle}>{tr("Notes")}<textarea style={operationInputStyle} value={r.notes} onChange={e=>setMultiChecks(old=>old.map((x,j)=>j===i?{...x,notes:e.target.value}:x))}/></label><label style={operationLabelStyle}>{tr("Attachments")}<input type="file" multiple accept="image/*,video/*" disabled={saving} onChange={e=>{const files=Array.from(e.target.files);setMultiChecks(old=>old.map((x,j)=>j===i?{...x,files}:x));}}/></label></div></section>)}<button type="button" className="flex w-full items-center justify-center rounded-xl border-2 border-dashed border-teal-300 bg-teal-50 px-4 py-4 text-sm font-semibold text-teal-800 hover:bg-teal-100 disabled:opacity-50" disabled={saving||multiChecks.length>=49} onClick={()=>setMultiChecks(old=>[...old,{house:"",condition:"good",notes:"",files:[]}])}>+ {tr("Add more entries")}</button></div>}
        <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 12, flexWrap: "wrap", marginTop: 8, paddingTop: 20, borderTop: "1px solid #dfe7ea" }}>
          <button type="submit" className="primary-button" disabled={saving || preparing} style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 9, background: "#24564e", color: "white", padding: "11px 22px", borderRadius: 7 }}>
            {saving ? <RefreshCw size={17}/> : <CheckCircle2 size={18}/>} {saving ? tr("Saving record...") : isWater ? tr("Save measurement") : tr("Save house check")}
          </button>
        </div>
      </form>
    </section>
    {isWater && <section className="panel table-panel" style={{ marginTop: 24 }}>
      <div className="panel-heading">
        <div>
          <p className="eyebrow">{tr("MEASUREMENT HISTORY")}</p>
          <h2>{tr("Last Water Measurements")}</h2>
          <p className="muted" style={{ marginTop: 6, fontSize: 13 }}>{tr("Municipal meter and tank checks · newest first · 15 per page")}</p>
        </div>
        <span className="record-count">{historyMatches.length} {tr("measurements")}</span>
      </div>
      <div className="search-box" style={{ maxWidth: 420, marginBottom: 16 }}>
        <Search size={17}/>
        <input value={historySearch} onChange={(e) => { setHistorySearch(e.target.value); setHistoryPage(1); }}
          placeholder={tr("Search villa, source, inspector, reading or notes...")} aria-label={tr("Search water measurement history")}/>
      </div>
      {historyError && <div className="warning-banner" role="alert"><CircleAlert size={18}/>{historyError}</div>}
      {!historyError && (visibleHistory.length ? <div className="table-scroll"><table>
        <thead><tr><th>{tr("Measurement date")}</th><th>{tr("Villa")}</th><th>{tr("Source")}</th><th>{tr("Reading / level")}</th><th>{tr("Checked by")}</th><th>{tr("Notes")}</th><th>{uiLanguage==='el'?'Αρχεία':'Attachments'}</th></tr></thead>
        <tbody>{visibleHistory.map((item) => {
          const villaName = villas.find((villa) => String(villa.id) === String(item.house_id))?.name || (item.house_id ? `Villa #${item.house_id}` : "—");
          const dt = new Date(item.date);
          const displayDate = Number.isFinite(dt.getTime()) ? dateTimeLabel(dt) : dateLabel(item.date);
          const source = item.source_type === "municipal" ? tr("Municipal meter") : `Tank · ${item.tank_name}`;
          const reading = item.source_type === "municipal"
            ? `${item.meter_litres ?? "—"} L`
            : ({ full: tr("Full (100%)"), three_quarters: tr("Three quarters (75%)"), half: tr("Half (50%)"), quarter: tr("Quarter (25%)"), nearly_empty: tr("Nearly empty"), empty: tr("Empty (0%)"), unknown: "Unknown" }[item.visual_level] || item.visual_level || "—");
          return <tr key={`${item.source_type}-${item.id}`}>
            <td>{displayDate}</td><td><strong>{villaName}</strong></td><td>{source}</td><td>{reading}</td>
            <td>{item.checked_by || "—"}</td>
            <td style={{ maxWidth: 380, whiteSpace: "normal", overflowWrap: "anywhere" }}>{item.notes || "—"}</td><td><VisitMediaHistory record={item}/></td>
          </tr>;
        })}</tbody>
      </table></div> : <div className="empty-state">{loading ? tr("Loading measurement history...") : historySearch ? "No measurements match your search." : "No water measurements have been recorded yet."}</div>)}
      <PaginationControls page={historySafePage} totalPages={historyPages} totalItems={historyMatches.length} onPageChange={setHistoryPage}/>
    </section>}
    {!isWater && <section className="panel table-panel" style={{ marginTop: 24 }}>
      <div className="panel-heading">
        <div>
          <p className="eyebrow">{tr("INSPECTION HISTORY")}</p>
          <h2>{tr("Last House Checks")}</h2>
          <p className="muted" style={{ marginTop: 6, fontSize: 13 }}>{tr("All recorded inspections, newest first · 15 per page")}</p>
        </div>
        <span className="record-count">{historyMatches.length} {tr("checks")}</span>
      </div>
      <div className="search-box" style={{ maxWidth: 420, marginBottom: 16 }}>
        <Search size={17} />
        <input
          value={historySearch}
          onChange={(e) => { setHistorySearch(e.target.value); setHistoryPage(1); }}
          placeholder={tr("Search villa, inspector, condition or notes...")}
          aria-label={tr("Search house check history")}
        />
      </div>
      {historyError && <div className="warning-banner" role="alert"><CircleAlert size={18}/>{historyError}</div>}
      {!historyError && (visibleHistory.length ? (
        <div className="table-scroll">
          <table>
            <thead><tr>
              <th>{tr("Inspection date")}</th><th>{tr("Villa")}</th><th>{tr("Checked by")}</th><th>{tr("Condition")}</th><th>{tr("Notes")}</th><th>{uiLanguage==='el'?'Αρχεία':'Attachments'}</th>
            </tr></thead>
            <tbody>{visibleHistory.map((item) => {
              const villaName = item.house_name || villas.find((villa) => String(villa.id) === String(item.house))?.name || `Villa #${item.house}`;
              const conditionLabel = item.condition_display || ({ good: "Good", attention: tr("Needs attention"), urgent: tr("Urgent issue") }[item.condition] || item.condition || "—");
              const conditionColor = item.condition === "urgent" ? "#ad5751" : item.condition === "attention" ? "#a37a35" : "#527b5b";
              const inspectionDate = item.inspection_date ? new Date(item.inspection_date) : null;
              const displayDate = inspectionDate && !Number.isNaN(inspectionDate.getTime())
                ? dateTimeLabel(inspectionDate)
                : dateLabel(item.inspection_date);
              return <tr key={item.id}>
                <td>{displayDate}</td>
                <td><strong>{villaName}</strong></td>
                <td>{item.checked_by || "—"}</td>
                <td><span style={{ color: conditionColor, fontWeight: 600 }}>{conditionLabel}</span></td>
                <td style={{ maxWidth: 380, whiteSpace: "normal", overflowWrap: "anywhere" }}>{item.notes || "—"}</td><td><VisitMediaHistory record={item}/></td>
              </tr>;
            })}</tbody>
          </table>
        </div>
      ) : <div className="empty-state">{loading ? tr("Loading inspection history...") : historySearch ? "No inspections match your search." : "No house inspections have been recorded yet."}</div>)}
      <PaginationControls page={historySafePage} totalPages={historyPages} totalItems={historyMatches.length} onPageChange={setHistoryPage}/>
    </section>}
  </>;
}

const JOB_LEVELS = [
  { key: 'overdue', label: 'Overdue', color: '#991b1b', score: 5 },
  { key: 'critical', label: 'Critical', color: '#dc2626', score: 4 },
  { key: 'urgent', label: 'Urgent', color: '#ea580c', score: 3 },
  { key: 'important', label: 'Important', color: '#a16207', score: 2 },
  { key: 'normal', label: 'Normal', color: '#52765b', score: 1 },
];

function ImportantJobsPage({ token, customers, villas = [] }) {
  const [jobs, setJobs] = useState([]);
  const [tab, setTab] = useState('pending');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(null);
  const [revision, setRevision] = useState(0);
  const endpoint = '/important-job-reminders/';
  const levelFor = (job) => JOB_LEVELS.find(l => l.key === job.importance) || JOB_LEVELS[4];
  async function request(path, options = {}) {
    const url = new URL(path.startsWith('http') ? path : `${API_URL}${path}`);
    if (url.origin !== new URL(API_URL).origin) throw new Error('Unexpected API origin');
    const response = await apiFetch(url, { ...options, headers: { Authorization: `Bearer ${token}`, ...(options.body ? {'Content-Type':'application/json'} : {}) } });
    const body = await response.json().catch(() => null);
    if (!response.ok) throw new Error(body?.detail || JSON.stringify(body) || `Request failed (${response.status})`);
    return body;
  }
  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true); setError('');
      try {
        let next = `${endpoint}?completed=all`;
        const records = [];
        while (next) {
          const body = await request(next);
          records.push(...getArray(body));
          next = body?.next;
        }
        if (!cancelled) setJobs(records);
      } catch (err) { if (!cancelled) setError(err.message); }
      finally { if (!cancelled) setLoading(false); }
    }
    load();
    const timer = setInterval(() => setRevision(v => v + 1), 300000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [token, revision]);
  const pending = jobs.filter(j => !j.completed);
  const completed = jobs.filter(j => j.completed);
  const chart = JOB_LEVELS.map(l => ({ ...l, label: tr(l.label), value: pending.filter(j => j.importance === l.key).length }));
  const customerById = new Map(customers.map(c => [String(c.id), c]));
  const searchCustomer = id => customerSearchText(customerById.get(String(id)) || {id}, {villas});
  const visible = (tab === 'pending' ? pending : completed).filter(j => searchMatch([j.customer_name,j.description,searchCustomer(relationId(j.customer))],search)).sort((a,b) => tab === 'pending' ? levelFor(b).score - levelFor(a).score || a.deadline.localeCompare(b.deadline) || a.id-b.id : String(b.completed_at || '').localeCompare(String(a.completed_at || '')));
  async function mutate(path, body, method='POST') {
    if (busy) return;
    setBusy(true); setError('');
    const feedback = saveFeedbackStart();
    try {
      const saved = await request(path, { method, ...(body ? {body:JSON.stringify(body)} : {}) });
      setJobs(old => [...old.filter(j => j.id !== saved.id), saved]);
      setEditing(null); setRevision(v => v+1);
      saveFeedbackSuccess(feedback);
    } catch(err) { setError(err.message); saveFeedbackError(feedback,err); }
    finally { setBusy(false); }
  }
  const field = {padding:'10px', border:'1px solid #d9e2d9', borderRadius:8, width:'100%', boxSizing:'border-box'};
  const blank = {customer:'', description:'', deadline:getTodayLocalDate(), procedure_days:1};
  return <>
    <div className="welcome-row"><div><p className="eyebrow">{tr("OPERATIONS / DEADLINES")}</p><h1>{tr("Important Jobs")}</h1><p className="muted">{tr("Plan ahead, track urgency and complete your duties.")}</p></div><div style={{display:'flex',gap:8,flexWrap:'wrap'}}><button className="refresh-button" disabled={loading || busy} onClick={()=>setRevision(v=>v+1)}><RefreshCw size={16}/> {tr("Refresh")}</button><button className="primary-button" disabled={busy} onClick={()=>setEditing({...blank})}>{"+ " + tr("Add Job")}</button></div></div>
    {error && <div className="error-banner" role="alert">{error}</div>}
    <div className="stats-grid"><StatCard label={tr("Pending jobs")} value={pending.length} detail={tr("All open duties")} icon={ClipboardList}/><StatCard label={tr("Critical / overdue")} value={pending.filter(j=>['critical','overdue'].includes(j.importance)).length} detail={tr("Immediate attention")} icon={CircleAlert}/><StatCard label={tr("Email threshold reached")} value={pending.filter(j=>j.email_required).length} detail={tr("Within 1.5 × procedure days")} icon={Bell}/><StatCard label={tr("Completed")} value={completed.length} detail={tr("Job history")} icon={ClipboardCheck}/></div>
    <section className="panel" style={{marginTop:20}}><div className="panel-heading"><div><p className="eyebrow">{tr("PRIORITY DISTRIBUTION")}</p><h2>{tr("Pending workload")}</h2></div></div>{pending.length ? <div style={{height:240}}><ResponsiveContainer width="100%" height="100%"><BarChart data={chart}><CartesianGrid vertical={false} strokeDasharray="3 3"/><XAxis dataKey="label" tick={{fontSize:11}}/><YAxis allowDecimals={false}/><Tooltip/><Bar dataKey="value" name={tr("Jobs")} radius={[8, 8, 2, 2]} maxBarSize={55}>{chart.map(l=><Cell key={l.key} fill={l.color}/>)}</Bar></BarChart></ResponsiveContainer></div> : <p className="muted">{tr("No pending jobs to chart.")}</p>}</section>
    {editing && <form className="panel" style={{marginTop:20,borderRadius:16,overflow:"hidden",padding:24,background:"#f8fafb"}} onSubmit={e=>{e.preventDefault();mutate(editing.id?`${endpoint}${editing.id}/`:endpoint,{customer:editing.customer,description:editing.description,deadline:editing.deadline,procedure_days:Number(editing.procedure_days)},editing.id?'PATCH':'POST');}}><EntryHeader title={editing.id?tr("Edit job"):tr("New job")} Icon={Bell}/><div style={{height:20}}/><div style={{display:'grid',gap:12,gridTemplateColumns:'repeat(auto-fit,minmax(180px,1fr))'}}><label>{tr("Customer")}<SearchableSelect exactKind="customers" searchText={searchCustomer} searchPlaceholder={tr("Search customer or villa...")} required className="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full" value={editing.customer} onChange={e=>setEditing({...editing,customer:e.target.value})}><option value="">{tr("Select customer")}</option>{customers.map(c=><option key={c.id} value={c.id}>{c.name || c.full_name || `Customer #${c.id}`}</option>)}</SearchableSelect></label><label>{tr("Deadline")}<input required lang="en-GB" type="date" style={field} value={editing.deadline} onChange={e=>setEditing({...editing,deadline:e.target.value})}/></label><label>{tr("Procedure days")}<input required type="number" min="1" step="1" style={field} value={editing.procedure_days} onChange={e=>setEditing({...editing,procedure_days:e.target.value})}/></label></div><label style={{display:'block',marginTop:12}}>{tr("Description")}<textarea required rows={3} style={field} value={editing.description} onChange={e=>setEditing({...editing,description:e.target.value})}/></label><div style={{display:'flex',gap:8,marginTop:12}}><button className="primary-button" disabled={busy}>{tr("Save job")}</button><button type="button" className="refresh-button" disabled={busy} onClick={()=>setEditing(null)}>{tr("Cancel")}</button></div></form>}
    <section className="panel" style={{marginTop:20}}><div className="panel-heading" style={{flexWrap:'wrap'}}><div><p className="eyebrow">{tr("JOB REGISTER")}</p><h2>{tab==='pending'?tr("Pending duties"):tr("Completed duties")}</h2></div><div style={{display:'flex',gap:8}}>{['pending','completed'].map(t=><button key={t} className={tab===t?'primary-button':'refresh-button'} aria-pressed={tab===t} onClick={()=>setTab(t)}>{t==='pending'?`Pending (${pending.length})`:`Completed (${completed.length})`}</button>)}</div></div><div className="search-box" style={{maxWidth:360,marginBottom:16}}><Search size={17}/><input aria-label={tr("Search jobs")} placeholder={tr("Search customer, villa or job...")} value={search} onChange={e=>setSearch(e.target.value)}/></div>
    {loading && <p className="muted">{tr("Loading reminders…")}</p>}{!loading && !error && !visible.length && <div className="empty-state">{tr("No matching jobs.")}</div>}
    <div style={{display:'grid',gap:14}}>{visible.map(j=>{const l=j.completed?{label:'Completed',color:'#64748b'}:levelFor(j); const remaining=Number(j.days_remaining); const duration=Number(j.procedure_days); const pct=Math.max(0,Math.min(100,remaining/(duration*1.5)*100)); return <article key={j.id} style={{border:'1px solid #e4e7df',borderLeft:`5px solid ${l.color}`,borderRadius:12,padding:18,background:'rgba(255,255,255,.65)'}}><div style={{display:'flex',justifyContent:'space-between',gap:12,flexWrap:'wrap'}}><strong style={{fontSize:17,color:'#3f493f'}}>{j.customer_name}</strong><strong style={{color:l.color,fontSize:13}}>{tr(l.label).toLocaleUpperCase(uiLanguage === "el" ? "el-GR" : "en-GB")}</strong></div><p style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere',margin:'10px 0 16px'}}>{j.description}</p><div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(130px,1fr))',gap:12}}>{[['Deadline',dateLabel(j.deadline)],['Procedure',`${duration} ${tr("days")}`],['Recommended start',dateLabel(j.recommended_start_date)],['Latest start',dateLabel(j.latest_start_date)],...(j.completed?[['Completed',dateLabel(j.completed_at)]]:[['Time remaining',remaining<0?`${-remaining} ${tr("days overdue")}`:`${remaining} ${tr("days")}`],['Spare days',j.spare_days]])].map(([label,value])=><div key={label}><div className="muted" style={{fontSize:12}}>{tr(label)}</div><strong>{value}</strong></div>)}</div>{!j.completed && <div style={{marginTop:16}}><div className="muted" style={{fontSize:12,marginBottom:6}}>{tr("Time remaining relative to notification window (")}{duration*1.5} {tr("days)")}</div><div role="progressbar" aria-label={tr("Remaining notification window")} aria-valuenow={Math.round(pct)} style={{height:8,background:'#e6e9e2',borderRadius:8,overflow:'hidden'}}><div style={{width:`${pct}%`,height:'100%',background:l.color}}/></div><p className="muted" style={{fontSize:12}}>{j.last_notification_at?`Last email: ${dateLabel(j.last_notification_at)} (${j.last_notification_level})`:j.email_required?'Email threshold reached — awaiting scheduled check':'Email threshold not reached'}</p></div>}<div style={{display:'flex',gap:8,flexWrap:'wrap',marginTop:12}}><button className="refresh-button" disabled={busy} onClick={()=>setEditing({...j})}>{tr("Edit")}</button><button className="primary-button" disabled={busy} onClick={()=>mutate(`${endpoint}${j.id}/${j.completed?'reopen':'complete'}/`)}><ClipboardCheck size={16}/>{j.completed?tr("Reopen job"):tr("Mark completed")}</button></div></article>})}</div></section>
  </>;
}

function CompanyGasPage({ token, employees, apiRequest }) {
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [month, setMonth] = useState('');
  const [employee, setEmployee] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true); setError(''); setRecords([]);
      try {
        let next = `${API_URL}/company-gas/`;
        const all = [], visited = new Set();
        while (next) {
          const url = new URL(next, `${API_URL}/`);
          if (url.origin !== new URL(API_URL).origin || visited.has(url.href)) throw new Error('Invalid pagination link');
          visited.add(url.href);
          const response = await apiFetch(url, {headers:{Authorization:`Bearer ${token}`}, signal:controller.signal});
          if (!response.ok) throw new Error(`Company Gas API request failed (${response.status}). Check /api/company-gas/ and your permissions.`);
          const body = await response.json();
          all.push(...getArray(body)); next = body?.next;
        }
        if (!controller.signal.aborted) setRecords(all);
      } catch (err) { if (!controller.signal.aborted) setError(err.message); }
      finally { if (!controller.signal.aborted) setLoading(false); }
    }
    load(); return () => controller.abort();
  }, [token, revision]);
  const reportMonth=month||getTodayLocalDate().slice(0,7);
  const [reportYear,reportNumber]=reportMonth.split("-").map(Number);
  const prevMonth=reportNumber===1?(reportYear-1)+"-12":reportYear+"-"+String(reportNumber-1).padStart(2,"0");
  const rows = records.map(r => {
    const id = relationId(r.employee);
    const e = employees.find(x => String(x.id) === String(id));
    return {...r, employeeId:String(id), employeeLabel:r.employee_name || (e ? [e.first_name,e.last_name].filter(Boolean).join(' ') || e.name : '') || `Employee #${id}`, amount:number(r.price_total)};
  });
  const filtered = rows.filter(r => (!month || r.date?.startsWith(month)) && (!employee || r.employeeId===employee) && searchMatch([r.employeeLabel,r.date,dateLabel(r.date),r.price_total,money(r.amount)], search.trim().toLowerCase())).sort((a,b)=>String(b.date).localeCompare(String(a.date)) || b.id-a.id);
  const group = (items, key) => {const m = new Map(); items.forEach(r=>m.set(key(r),(m.get(key(r))||0)+r.amount)); return [...m].map(([name,amount])=>({name,amount}));};
  const monthly = group(filtered,r=>r.date?.slice(0,7)||'Unknown').sort((a,b)=>a.name.localeCompare(b.name));
  const byEmployee = group(filtered,r=>`${r.employeeLabel} (#${r.employeeId})`).sort((a,b)=>b.amount-a.amount);
  const total = filtered.reduce((s,r)=>s+r.amount,0);
  const pages = Math.max(1,Math.ceil(filtered.length/pageSize)), safePage=Math.min(page,pages);
  const field={padding:'10px 12px',border:'1px solid #d9e2d9',borderRadius:8,maxWidth:'100%'};
  const chart = (items, horizontal=false) => items.length ? <div className="w-full overflow-x-auto"><div style={{height:horizontal?Math.max(240,items.length*48+64):300,minWidth:horizontal?480:320}}><ResponsiveContainer width="100%" height="100%"><BarChart data={items} layout={horizontal?'vertical':'horizontal'} margin={{top:16,right:24,left:8,bottom:12}} barCategoryGap="28%"><CartesianGrid strokeDasharray="3 5" vertical={horizontal} horizontal={!horizontal}/>{horizontal?<><XAxis type="number" tickFormatter={v=>money(v)} tick={{fontSize:11}} minTickGap={24}/><YAxis type="category" dataKey="name" width={190} tick={{fontSize:12}} interval={0}/></>:<><XAxis dataKey="name" tick={{fontSize:11}} minTickGap={20}/><YAxis tickFormatter={v=>money(v)} width={88} tick={{fontSize:11}}/></>}<Tooltip formatter={v=>money(v)}/><Bar dataKey="amount" name={tr("Fuel expense")} fill={horizontal?'#0f766e':'#c49a49'} maxBarSize={28} radius={horizontal?[0,7,7,0]:[7,7,0,0]}/></BarChart></ResponsiveContainer></div></div>:<div className="empty-state">{tr("No fuel expenses to chart.")}</div>;
  return <>
    <div className="welcome-row"><div><p className="eyebrow">{tr("COMPANY EXPENSES / FUEL")}</p><h1>{tr("Company Gas")}</h1><p className="muted">{tr("Fuel expenses paid by the company for employees.")}</p></div><div className="flex flex-wrap gap-3 items-center"><div className="text-right"><PricingPdfButton apiRequest={apiRequest} disabled={loading}
      path={"/company-gas/report/?month="+reportMonth}
      filename={"Company_Gas_"+reportMonth+".pdf"}/><small>{uiLanguage==="el"?"Όλοι οι εργαζόμενοι":"All employees"} · {prevMonth} / {reportMonth}</small></div><AddRecord page="companyGas"/></div></div>
    {error && <div className="error-message" role="alert">{error}</div>}
    {loading && <p className="muted">{tr("Loading fuel records…")}</p>}
    {!loading && !error && <>
    <section className="panel" style={{marginBottom:20}}><div style={{display:'flex',gap:12,flexWrap:'wrap',alignItems:'end'}}><label>{tr("Month")}<br/><input type="month" style={field} value={month} onChange={e=>{setMonth(e.target.value);setPage(1);}}/></label><label>{tr("Employee")}<br/><SearchableSelect className="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full sm:w-auto sm:min-w-44" value={employee} onChange={e=>{setEmployee(e.target.value);setPage(1);}}><option value="">{tr("All employees")}</option>{[...new Map(rows.map(r=>[r.employeeId,r.employeeLabel]))].sort((a,b)=>a[1].localeCompare(b[1])).map(([id,name])=><option key={id} value={id}>{name}</option>)}</SearchableSelect></label><button className="refresh-button" onClick={()=>{setMonth('');setEmployee('');setSearch('');setPage(1);}}>{tr("Clear filters")}</button></div></section>
    <div className="stats-grid"><StatCard label={tr("Total fuel cost")} value={money(total)} detail={tr("Selected records")} icon={Wallet}/><StatCard label={tr("Fuel purchases")} value={filtered.length} detail={tr("Recorded transactions")} icon={Truck}/><StatCard label={tr("Employees")} value={new Set(filtered.map(r=>r.employeeId)).size} detail={tr("With fuel expenses")} icon={Users}/><StatCard label={tr("Average purchase")} value={money(filtered.length?total/filtered.length:0)} detail={tr("Cost per transaction")} icon={CreditCard}/></div>
    <section className="panel" style={{marginTop:20}}><div className="panel-heading"><div><p className="eyebrow">{tr("MONTHLY TREND")}</p><h2>{tr("Fuel expenses by month")}</h2></div></div>{chart(monthly)}</section>
    <section className="panel mt-5 min-w-0"><div className="panel-heading"><div><p className="eyebrow">{tr("COMPANY EXPENSES / FUEL")}</p><h2>{tr("Cost by employee")}</h2></div></div>{chart(byEmployee,true)}</section>
    <div style={{marginTop:20}}>
      <DataTable title={tr("Fuel expense records")}
        rows={filtered.slice((safePage-1)*pageSize,safePage*pageSize)}
        totalCount={filtered.length}
        searchValue={search}
        onSearchChange={v=>{setSearch(v);setPage(1);}}
        searchPlaceholder={tr("Search employee, amount, date...")}
        emptyMessage={tr("No matching fuel expenses.")}
        headerActions={<label style={{display:'flex',alignItems:'center',gap:8}}>{tr("Rows per page")} <select className="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full sm:w-auto sm:min-w-44" value={pageSize} onChange={e=>{setPageSize(Number(e.target.value));setPage(1);}}>{[10,25,50,100].map(n=><option key={n} value={n}>{n}</option>)}</select></label>}
        columns={[
          {label:'Date',render:r=>dateLabel(r.date)},
          {label:'Employee',key:'employeeLabel'},
          {label:'Amount',render:r=>money(r.amount)},
          {label:'Invoice',render:r=>{
            if (!r.invoice_pdf) return '—';
            let url;
            try { url = new URL(r.invoice_pdf, new URL(API_URL, window.location.origin).origin + '/'); }
            catch { return 'Invalid invoice link'; }
            if (!['http:','https:'].includes(url.protocol)) return 'Invalid invoice link';
            return <a className="refresh-button text-white! hover:text-white! visited:text-white!" style={{display:'inline-flex',alignItems:'center',gap:6,textDecoration:'none',whiteSpace:'nowrap'}} href={url.href} target="_blank" rel="noopener noreferrer">{tr("Open PDF ↗")}</a>;
          }}
        ]}/>
      <div style={{padding:'12px 4px',display:'flex',justifyContent:'space-between',flexWrap:'wrap',gap:8}}>
        <span className="muted">{tr("Showing")} {filtered.length ? (safePage-1)*pageSize+1 : 0}–{Math.min(safePage*pageSize,filtered.length)} {tr("of")} {filtered.length} {tr("records")}</span>
        <strong>{tr("Matching expenses:")} {money(total)}</strong>
      </div>
      <PaginationControls page={safePage} totalPages={pages} totalItems={filtered.length} onPageChange={setPage}/>
    </div>
    </>}
  </>;
}

// One observation per purchased receipt line. The weighted cost uses the same
// totals and received units as average_purchase_cost in material_billing.py.
function stockPricing(receipts,draft,cutoff){
  const products=new Map();
  function add(id,qty,pack,total,opening,incoming){
    const units=Number(qty)*Number(pack);
    if(!id||!(units>0)||!Number.isFinite(total))return;
    const key=String(id);
    const p=products.get(key)||{units:0,value:0,added:0,costs:[]};
    p.units+=units;p.value+=total;
    if(incoming)p.added+=units;
    if(!opening)p.costs.push(total/units);
    products.set(key,p);
  }
  for(const r of receipts)if(r.date<=cutoff)add(r.product,r.quantity,r.units,Number(r.total),r.opening,false);
  for(const r of draft)if(r.price!=='')add(r.product,r.quantity,r.units,stockLineTotal(r),false,true);
  for(const p of products.values()){
    const sorted=p.costs.sort((a,b)=>a-b), n=sorted.length;
    p.median=n?(sorted[Math.floor((n-1)/2)]+sorted[Math.floor(n/2)])/2:null;
    p.average=p.value/p.units;
  }
  return products;
}

function stockLineTotal(row){
  // StorageReceipt.net_total rounds the package cost times quantity half-even.
  const a=Math.round(Number(row.quantity)*1000), b=Math.round(Number(row.price)*10000);
  if(!Number.isSafeInteger(a)||!Number.isSafeInteger(b))return NaN;
  const raw=BigInt(a)*BigInt(b), cents=raw/100000n, rest=raw%100000n;
  return Number(cents+((rest>50000n||(rest===50000n&&cents%2n===1n))?1n:0n))/100;
}
function stockEuro(value){
  return value==null||!Number.isFinite(value)?'—':value.toLocaleString(uiLanguage==='el'?'el-GR':'en-IE',{style:'currency',currency:'EUR',minimumFractionDigits:2,maximumFractionDigits:4});
}

function StockScanReview({info,setInfo,rows,setRows,products,categories,unitOptions,receipts,supplier,date,today,save,disabled,t,blank}){
  const [markup,setMarkup]=useState('');
  const [zoom,setZoom]=useState(100);
  const [trimmedPreview,setTrimmedPreview]=useState('');
  useEffect(()=>{
    setTrimmedPreview('');
    setZoom(100);
    if(!info.preview)return;
    let cancelled=false;
    const image=new Image();
    image.onload=()=>{
      if(cancelled)return;
      try {
        const w=image.naturalWidth,h=image.naturalHeight;
        const canvas=document.createElement('canvas');
        canvas.width=w;canvas.height=h;
        const ctx=canvas.getContext('2d',{willReadFrequently:true});
        ctx.drawImage(image,0,0);
        const pixels=ctx.getImageData(0,0,w,h).data;
        let left=w,right=-1,top=h,bottom=-1;
        const cols=new Uint32Array(w), rows=new Uint32Array(h);
        for(let y=0;y<h;y++)for(let x=0;x<w;x++){
          const i=(y*w+x)*4;
          if(pixels[i+3]>128 && Math.min(pixels[i],pixels[i+1],pixels[i+2])<180){cols[x]++;rows[y]++;}
        }
        for(let x=0;x<w;x++)if(cols[x]>=Math.max(2,Math.floor(h*0.001))){left=Math.min(left,x);right=x;}
        for(let y=0;y<h;y++)if(rows[y]>=Math.max(2,Math.floor(w*0.001))){top=Math.min(top,y);bottom=y;}
        if(right<=left||bottom<=top)return;
        const pad=Math.max(8,Math.round(Math.min(w,h)*0.018));
        left=Math.max(0,left-pad);top=Math.max(0,top-pad);right=Math.min(w-1,right+pad);bottom=Math.min(h-1,bottom+pad);
        const crop=document.createElement('canvas');crop.width=right-left+1;crop.height=bottom-top+1;
        crop.getContext('2d').drawImage(image,left,top,crop.width,crop.height,0,0,crop.width,crop.height);
        if(!cancelled)setTrimmedPreview(crop.toDataURL('image/png'));
      } catch { /* Keep original preview if trimming is unavailable. */ }
    };
    image.src='data:image/jpeg;base64,'+info.preview;
    return ()=>{cancelled=true;};
  },[info.preview]);
  const [accepted,setAccepted]=useState(false);
  const [override,setOverride]=useState(false);
  useEffect(()=>{setAccepted(false);setOverride(false)},[rows,info,supplier,date]);
  const available=products.filter(p=>p.active);
  const draftKey=r=>r.product==="new"?"new-"+r.code:r.product;
  const before=stockPricing(receipts,[],today),after=stockPricing(receipts,rows.map(r=>({...r,product:draftKey(r)})),today);
  const total=rows.reduce((s,r)=>s+stockLineTotal(r),0);
  const different=Math.round(total*100)!==Math.round(Number(info.total)*100);
  const reviewLabels={
    code:t("Product code","Κωδικός είδους"),quantity:t("Quantity","Ποσότητα"),price:t("Price","Τιμή"),
    vat:t("VAT","ΦΠΑ"),net:t("Line total","Αξία γραμμής"),mismatch:t("Quantity × price differs from the line total","Η ποσότητα × τιμή διαφέρει από την αξία γραμμής")
  };
  const keyOf=name=>String(name||"").normalize("NFKD").toLowerCase().replace(/ς/g,"σ").replace(/[^\p{L}\p{N}]/gu,"");
  const duplicate=r=>r.product==="new"&&r.name&&products.find(p=>keyOf(p.name)===keyOf(r.name));
  const [attempted,setAttempted]=useState(false);
  const validNumber=(v,min=0)=>v!==''&&v!=null&&Number.isFinite(Number(v))&&Number(v)>=min;
  const rowErrors=r=>{
    const e={};
    if(!r.product||(r.product!=="new"&&!available.some(p=>String(p.id)===String(r.product))))e.product=t("Select a product","Επιλέξτε προϊόν");
    if(r.source&&!/^\d{8}$/.test(r.code))e.code=t("Supplier code must have 8 digits","Ο κωδικός πρέπει να έχει 8 ψηφία");
    if(r.source&&r.vat==="")e.vat=t("Select VAT","Επιλέξτε ΦΠΑ");
    if(!validNumber(r.quantity)||Number(r.quantity)<=0)e.quantity=t("Enter a positive quantity","Συμπληρώστε θετική ποσότητα");
    if(!validNumber(r.units)||Number(r.units)<=0)e.units=t("Enter units per package","Συμπληρώστε τεμάχια ανά συσκευασία");
    if(!validNumber(r.price))e.price=t("Enter a valid purchase price","Συμπληρώστε έγκυρη τιμή αγοράς");
    if(r.product==="new"){
      if(!keyOf(r.name))e.name=t("Enter product name","Συμπληρώστε ονομασία");
      else if(duplicate(r))e.name=t("Existing product: select ","Υπάρχον προϊόν: επιλέξτε ")+duplicate(r).name;
      if(!r.category)e.category=t("Select category","Επιλέξτε κατηγορία");
      if(!r.unit)e.unit=t("Select unit","Επιλέξτε μονάδα");
    }
    return e;
  };
  const errors=rows.map(rowErrors);
  const invalid=errors.filter(e=>Object.keys(e).length).length;
  const generalErrors=[];
  if(!validNumber(info.total))generalErrors.push(t("Enter the invoice total","Συμπληρώστε το σύνολο τιμολογίου"));
  if(!supplier)generalErrors.push(t("Select supplier","Επιλέξτε προμηθευτή"));
  if(!date||date>today)generalErrors.push(t("Enter a valid invoice date (not in the future)","Συμπληρώστε έγκυρη ημερομηνία (όχι μελλοντική)"));
  if(!/^\d{4,8}$/.test(info.number))generalErrors.push(t("Invoice number must contain 4–8 digits","Ο αριθμός τιμολογίου πρέπει να έχει 4–8 ψηφία"));
  if(!rows.length||!Number.isFinite(total))generalErrors.push(t("Check delivery total and products","Ελέγξτε το σύνολο και τα προϊόντα"));
  if(different&&!override)generalErrors.push(t("Confirm the difference from the invoice total","Επιβεβαιώστε τη διαφορά από το σύνολο τιμολογίου"));
  if(!accepted)generalErrors.push(t("Confirm that you checked products, quantities and prices","Επιβεβαιώστε τον έλεγχο προϊόντων, ποσοτήτων και τιμών"));
  const ready=!disabled&&!invalid&&!generalErrors.length;
  const red=" !border-red-500 !bg-red-50";
  const flag=(i,k)=>attempted&&errors[i]?.[k]?red:"";
  const reviewPanel=useRef(null);
  function confirmStock(){
    setAttempted(true);
    if(!ready){
      const first=errors.findIndex(e=>Object.keys(e).length);
      const panel=reviewPanel.current;
      const target=first>=0?panel?.querySelector(`[data-stock-row="${first}"]`):panel?.querySelector('[data-stock-errors]');
      if(panel&&target)panel.scrollTo({top:panel.scrollTop+target.getBoundingClientRect().top-panel.getBoundingClientRect().top-8,behavior:'smooth'});
      return;
    }
    save({action:'receive',supplier,date,scan_number:info.number,scan_tax:info.supplierTax,scan_supplier_name:info.scannedSupplierName,update_supplier_tax:info.updateSupplierTax===true&&String(supplier)===String(info.matchedSupplier),rows:rows.map(({product,quantity,units,price,code,name,category,unit})=>({product,quantity,units,price,code,...(product==="new"?{new_product:true,name,category,unit}:{})}))});
  }
  const control="mt-1 w-full min-w-0 rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm font-medium text-slate-900 focus:ring-2 focus:ring-teal-500";
  function change(index,patch){
    setRows(old=>old.map((r,j)=>{
      if(j!==index)return r;
      const next={...r,...patch};
      if('code' in patch&&patch.code!==r.code)next.product='';
      if('product' in patch)next.units=String(available.find(p=>String(p.id)===next.product)?.package_size||1);
      if ('line_net' in patch) {
        const q=Number(next.quantity);
        next.net=q>0&&next.line_net!==''&&Number(next.line_net)>=0?String(Number(next.line_net)/q):'';
      }
      if ('net' in patch || 'quantity' in patch) next.line_net=next.net!==''&&Number(next.quantity)>0?(Number(next.net)*Number(next.quantity)).toFixed(2):'';
      if('line_net' in patch||'net' in patch||'vat' in patch||('quantity' in patch&&next.net!=='')){
        const q=Number(next.quantity);
        next.price=q>0&&next.net!==''&&next.vat!==''&&Number(next.net)>=0?
          (Math.round(q*Number(next.net)*100+1e-7)*(100+Number(next.vat))/10000/q).toFixed(4):'';
      }
      if('price' in patch){next.net='';next.line_net='';}
      return next;
    }));
  }
  function num(i,r,key,label,step){
    return <label className="min-w-0 text-xs font-semibold text-slate-600">{label}
      <input className={control+flag(i,key)+((r[key]===''||r[key]==null||!Number.isFinite(Number(r[key]))||((key==='quantity'||key==='units')&&Number(r[key])<=0))?' !border-red-500 !bg-red-50':'')} type="number" step={step} min="0" value={r[key]??''} onChange={e=>change(i,{[key]:e.target.value})}/>
    </label>;
  }
  return <div className={info.preview?"stock-review-workspace":"grid min-w-0 gap-4"}>
    <style>{` .stock-review-workspace {display:grid;grid-template-columns:minmax(0,1fr);gap:12px;min-width:0;} .stock-review-invoice {min-width:0;min-height:0;display:flex;flex-direction:column;} .stock-review-image {height:65vh;min-height:0;overflow:auto;} .stock-review-products {min-width:0;min-height:0;display:flex;flex-direction:column;gap:12px;} .stock-review-products > * {flex-shrink:0;} @media (min-width: 900px) { .stock-review-workspace {grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);grid-template-rows:minmax(0,1fr);height:82vh;height:82dvh;max-height:82dvh;overflow:hidden;align-items:stretch;} .stock-review-invoice {height:100%;overflow:hidden;box-sizing:border-box;} .stock-review-image {height:0;flex:1 1 0;overflow:auto;} .stock-review-products {height:100%;max-height:100%;overflow-y:scroll;overflow-x:hidden;overscroll-behavior:contain;scrollbar-gutter:stable;padding-right:10px;box-sizing:border-box;} } `}</style>
    {info.preview&&<aside className="stock-review-invoice rounded-xl border bg-slate-50 p-1">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2"><strong>{t("Original invoice","Αρχικό τιμολόγιο")}</strong><div className="flex items-center gap-3"><button type="button" onClick={()=>setZoom(z=>Math.max(60,z-10))}>−</button><button type="button" onClick={()=>setZoom(100)}>{zoom===100?t("Fit width","Πλάτος σελίδας"):zoom+"%"}</button><button type="button" onClick={()=>setZoom(z=>Math.min(250,z+10))}>+</button></div></div>
      <div className="stock-review-image bg-white"><img alt={t("Original invoice","Αρχικό τιμολόγιο")} src={trimmedPreview||("data:image/jpeg;base64,"+info.preview)} style={{display:"block",width:zoom+"%",maxWidth:"none",height:"auto",margin:zoom<100?"0 auto":"0"}}/></div>
    </aside>}
    <section ref={reviewPanel} className={info.preview?"stock-review-products":"grid min-w-0 content-start gap-4"} tabIndex={info.preview?0:undefined} aria-label={t("Scrollable product review","Κυλιόμενη λίστα προϊόντων")}>
    <div className="grid items-end gap-3 rounded-xl bg-slate-100 p-4 text-sm sm:grid-cols-2">
      <label>{t("Invoice number","Αριθμός τιμολογίου")}<input className={control} value={info.number} onChange={e=>setInfo({...info,number:e.target.value})}/></label>
      {info.manualTotal?<label>{t("Enter invoice total","Συμπληρώστε το σύνολο τιμολογίου")}<input type="number" step="0.01" min="0" className={control} value={info.total} onChange={e=>setInfo({...info,total:e.target.value})}/></label>:<div>{t("Scanned total","Σύνολο τιμολογίου")}<strong className="block text-lg">{info.total===""?"—":stockEuro(Number(info.total))}</strong></div>}
      <div>{t("Delivery total","Αξία παραλαβής")}<strong className="block text-lg text-teal-900">{stockEuro(total)}</strong></div>
      <label>{t("Try markup on cost (%)","Προσαύξηση κόστους (%)")}<input className={control} type="number" min="0" placeholder="%" value={markup} onChange={e=>setMarkup(e.target.value)}/></label>
    </div>
    <p className="text-sm text-slate-600">{t("Compare unit costs including VAT. The median uses one price per purchase line. The sale estimate uses the weighted average and your markup. It is not saved.","Τιμές ανά μονάδα με ΦΠΑ. Η διάμεσος υπολογίζεται ανά γραμμή αγοράς. Η ενδεικτική τιμή πώλησης βασίζεται στο μέσο σταθμικό κόστος και την προσαύξηση. Δεν αποθηκεύεται.")}</p>
    {info.review&&<p role="status" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">{t("OCR needs review. Compare the rows and total with the invoice. Nothing has been saved.","Χρειάζεται έλεγχος. Συγκρίνετε τις γραμμές και το σύνολο με το τιμολόγιο. Δεν έχει αποθηκευτεί τίποτα.")}</p>}
    {rows.map((r,i)=>{
      const p=r.product==="new"?{stock:0}:available.find(x=>String(x.id)===r.product);
      const old=before.get(r.product),next=after.get(draftKey(r));
      return <article key={i} data-stock-row={i} className={'grid min-w-0 gap-3 rounded-xl border p-4 '+(attempted&&Object.keys(errors[i]).length?'border-red-500 bg-red-50':p?'border-teal-200 bg-white':'border-amber-300 bg-amber-50')}>
        <div className="flex items-center justify-between gap-2 text-sm font-semibold">
          <span>{i+1} · {r.source?.code||t("Manual row","Νέα γραμμή")} · {stockEuro(stockLineTotal(r))}</span>
          <button type="button" className="text-rose-700" disabled={rows.length===1} onClick={()=>setRows(old=>old.filter((_,j)=>j!==i))}>{t("Remove","Αφαίρεση")}</button>
        </div>
        {attempted&&Object.keys(errors[i]).length>0&&<div role="alert" className="rounded-lg border border-red-400 bg-red-50 p-3 text-sm font-semibold text-red-800">{Object.entries(errors[i]).map(([key,message])=><div key={key}>{message}</div>)}</div>}
        {!!r.source?.issues?.length&&<div className="min-w-0 rounded-lg border border-red-300 bg-red-50 p-3">
          <strong className="text-sm text-red-800">{t("Check row","Έλεγχος γραμμής")} {i+1} · {r.source.issues.map(key=>reviewLabels[key]).join(" · ")}</strong>
          <div className="mt-2 overflow-auto rounded bg-white"><img src={"data:image/png;base64,"+r.source.line_preview} className="w-full min-w-[980px] max-w-none" alt={t("Original invoice row","Αρχική γραμμή τιμολογίου")}/></div>
        </div>}
        <div className="grid min-w-0 items-center gap-3 md:grid-cols-2">
          <div>{r.source&&<><img className="w-full max-w-md rounded border bg-white" src={"data:image/png;base64,"+r.source.preview} alt={r.source.code}/>
          <div className="mt-1 text-xs text-slate-500">OCR · {r.source.quantity} × €{r.source.net_price} + {r.source.vat}%</div></>}</div>
          <label className="min-w-0 text-sm font-semibold">{p?t("Product","Προϊόν"):t("Select the matching product","Επιλέξτε το αντίστοιχο προϊόν")}
            <SearchableSelect className={control+flag(i,"product")} value={r.product} onChange={e=>change(i,{product:e.target.value})}><option value="">—</option>{r.source&&<option value="new">{t("+ Create new product","+ Δημιουργία προϊόντος")}</option>}{available.map(x=><option key={x.id} value={String(x.id)}>{x.name}</option>)}</SearchableSelect>
          </label>
        </div>
        <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
          {r.source&&<label className="text-xs font-semibold text-slate-600">{t("Supplier code","Κωδικός είδους")}<input className={control+(!/^\d{8}$/.test(r.code)?" !border-red-500 !bg-red-50":"")} inputMode="numeric" maxLength={8} value={r.code} onChange={e=>change(i,{code:e.target.value.replace(/\D/g,"")})}/></label>}
          {r.product==="new"&&<div className="col-span-full grid gap-3 rounded-lg bg-amber-50 p-3 sm:grid-cols-2">
            <label className="col-span-full text-sm font-bold text-amber-900">{t("New product · verify the name or select an existing product above","Νέο είδος · ελέγξτε την ονομασία ή επιλέξτε υπάρχον προϊόν παραπάνω")}
              <input className={control+flag(i,"name")} maxLength={200} value={r.name} onChange={e=>change(i,{name:e.target.value})}/>
            </label>
            {duplicate(r)&&<span className="col-span-full text-sm font-semibold text-rose-800">{t("Already in stock. Select","Υπάρχει ήδη. Επιλέξτε")} {duplicate(r).name}</span>}
            <label>{t("Category","Κατηγορία")}<select className={control+flag(i,"category")} value={r.category} onChange={e=>change(i,{category:e.target.value})}>{categories.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
            <label>{t("Unit","Μονάδα")}<select className={control+flag(i,"unit")} value={r.unit} onChange={e=>change(i,{unit:e.target.value})}>{unitOptions.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
          </div>}
          {num(i,r,'quantity',t("Packages","Συσκευασίες"),'.001')}
          {num(i,r,'units',t("Units / pack","Τεμάχια / συσκ."),'.001')}
          {num(i,r,'net',t("Net / pack","Καθαρή τιμή / συσκ."),'.0001')}
          {num(i,r,'line_net',t("Net line total (after discount)","Καθαρή αξία γραμμής μετά έκπτωση"),'.01')}
          <label className="text-xs font-semibold text-slate-600">{t("VAT","ΦΠΑ")}<select className={control+(r.vat===""?" !border-red-500 !bg-red-50":"")} value={r.vat} onChange={e=>change(i,{vat:e.target.value})}>{r.vat===""&&<option value="">—</option>}{[0,6,13,24].map(v=><option key={v} value={v}>{v}%</option>)}</select></label>
          {num(i,r,'price',t("With VAT / pack","Με ΦΠΑ / συσκ."),'.0001')}
        </div>
        {p&&next&&<div className="grid grid-cols-2 gap-3 rounded-lg bg-teal-50 p-3 text-xs text-teal-900 lg:grid-cols-4">
          {[[t("Stock","Απόθεμα"),Number(p.stock)+' → '+Number((Number(p.stock)+next.added).toFixed(6))],
            [t("Median / unit","Διάμεσος / μον."),stockEuro(old?.median)+' → '+stockEuro(next.median)],
            [t("Weighted cost / unit","Μέσο σταθμικό / μον."),stockEuro(old?.average)+' → '+stockEuro(next.average)],
            [t("Estimated sale / unit","Ενδεικτική πώληση / μον."),markup!==''&&Number(markup)>=0?stockEuro(Math.round(next.average*(100+Number(markup)))/100):'—']
          ].map(([label,value])=><div key={label}>{label}<strong className="mt-1 block text-sm tabular-nums">{value}</strong></div>)}
        </div>}
      </article>
    })}
    <button type="button" className="rounded-xl border border-dashed border-teal-500 p-3 font-semibold text-teal-800" onClick={()=>setRows(old=>[...old,{...blank(),net:''}])}>+ {t("Add product row","Προσθήκη γραμμής")}</button>
    <div className="grid gap-3 rounded-xl bg-slate-900 p-5 text-sm text-white">
      {attempted&&(invalid>0||generalErrors.length>0)&&<div data-stock-errors role="alert" className="rounded-lg border border-red-400 bg-red-50 p-3 text-red-900"><strong>{t("Cannot save yet. Please correct:","Δεν είναι δυνατή η αποθήκευση. Διορθώστε:")}</strong>{generalErrors.map((message,i)=><div key={i}>{message}</div>)}{errors.map((e,i)=>Object.keys(e).length>0&&<button key={i} type="button" className="block text-left underline" onClick={()=>{const panel=reviewPanel.current;const target=panel?.querySelector(`[data-stock-row="${i}"]`);if(panel&&target)panel.scrollTo({top:panel.scrollTop+target.getBoundingClientRect().top-panel.getBoundingClientRect().top-8,behavior:'smooth'});}}>{t("Row","Γραμμή")} {i+1}: {Object.values(e).join(" · ")}</button>)}</div>}
      {!!invalid&&<strong className="text-amber-300">{t("Rows requiring review","Γραμμές για έλεγχο")} · {invalid}</strong>}
      {different&&<label className="text-amber-300"><input type="checkbox" checked={override} onChange={e=>setOverride(e.target.checked)}/> {t("I checked the difference from the invoice","Έλεγξα τη διαφορά από το τιμολόγιο")} ({stockEuro(total-Number(info.total))})</label>}
      <label><input type="checkbox" checked={accepted} onChange={e=>setAccepted(e.target.checked)}/> {t("I checked products, quantities and prices.","Έλεγξα τα προϊόντα, τις ποσότητες και τις τιμές.")}</label>
      <button type="button" className="rounded-lg bg-teal-600 p-3 font-bold text-white disabled:opacity-40" disabled={disabled} onClick={confirmStock}>
        {t("Confirm and update stock","Επιβεβαίωση και ενημέρωση αποθήκης")} · {stockEuro(total)}
      </button>
    </div>
  </section></div>;
}

function StorageManager({data, apiRequest, onRefresh}) {
  const [db,setDb]=useState(null), [error,setError]=useState(''), [busy,setBusy]=useState(false);
  const [tab,setTab]=useState('Storage Overview'), [cat,setCat]=useState(''), [search,setSearch]=useState('');
  const [scanInfo,setScanInfo]=useState(null);
  const [stockFile,setStockFile]=useState(null);
  const [pageCount,setPageCount]=useState(1);
  const [stockPage,setStockPage]=useState(1);
  async function readStock(file=null){
    if(busy)return;
    if(rows.some(r=>r.product||r.price!==""||r.category)&&!window.confirm(t("Replace the current delivery draft?","Αντικατάσταση της τρέχουσας παραλαβής;")))return;
    setBusy(true);setError("");
    try{
      let page=1;
      if(!file){
        const pairing=localStorage.getItem("pk.scanner.pairing")||window.prompt(t("Scanner pairing token","Κωδικός σαρωτή"));
        if(!pairing?.trim())return;
        const batch=await scanSheets(pairing,false,()=>{},()=>{},()=>{});
        if(batch.files.length!==1)throw Error(t("Scan one invoice at a time.","Σαρώστε ένα τιμολόγιο κάθε φορά."));
        file=await batch.read(batch.files[0]);
      }else if(file===stockFile){
        page=stockPage;
      }else if(file.type==="application/pdf"||/\.pdf$/i.test(file.name||"")){
        if(file.size>20*1024*1024)throw Error("PDF > 20 MB");
        const task=getDocument({data:await file.arrayBuffer()});
        try{
          const pdf=await task.promise;
          if(pdf.numPages>1){
            setStockFile(file);setPageCount(pdf.numPages);setStockPage(1);return;
          }
        }finally{await task.destroy();}
      }
      const body=new FormData();
      body.append("action","scan_delivery");body.append("file",file,file.name||"stock.jpg");body.append("page",String(page));
      const info=await apiRequest("/storage/",{method:"POST",body});
      const draft=info.items.map(item=>{
        const match=product(item.product);
        return {...blank(),category:match?.category||(item.new_product?"other":""),product:match?String(match.id):item.new_product&&item.code?"new":"",
          code:item.code,name:item.name||"",unit:"piece",
          units:String(match?.package_size||1),quantity:item.quantity,price:item.price,net:item.net_price,line_net:item.line_net??"",vat:item.vat,source:item};
      });
      setRows(draft);setSupplier(info.supplier?String(info.supplier):"");setDate(info.date);
      setScanInfo({supplierName:info.supplier_name||"",scannedSupplierName:info.scanned_supplier_name||info.supplier_name||"",matchedSupplier:info.supplier,supplierTaxMissing:info.supplier_tax_missing,supplierTaxConflict:info.supplier_tax_conflict,updateSupplierTax:false,supplierTax:info.tax||"",supplierMatches:info.supplier_match_count,preview:info.invoice_preview,number:info.number,total:info.total,manualTotal:info.total==="",review:info.verified===false||info.items.some(item=>item.issues?.length)});setStockFile(null);
    }catch(err){setError(err.message);}finally{setBusy(false);}
  }
  const [inventoryPage,setInventoryPage]=useState(1);
  const [historyFilters,setHistoryFilters]=useState({give:{search:'',from:'',to:'',page:1},receive:{search:'',from:'',to:'',page:1},other:{search:'',from:'',to:'',page:1}});
  const [name,setName]=useState(''), [unit,setUnit]=useState('piece'), [supplier,setSupplier]=useState('');
  const [date,setDate]=useState(new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,10)), [employee,setEmployee]=useState(''), [house,setHouse]=useState(''), [notes,setNotes]=useState('');
  const blank=()=>({category:'',product:'',quantity:'1',selling_price:'',price:'',units:'1',vat:'0',discount:'0'});
  const [rows,setRows]=useState([blank()]);
  const [prices,setPrices]=useState({});
  const t=(en,el)=>uiLanguage==='el'?el:en;
  const labels={'Add Product':'Νέο προϊόν','Receive Stock':'Παραλαβή','Give Stock':'Χορήγηση','History':'Ιστορικό','Storage Overview':'Επισκόπηση αποθήκης'};
  const cats={paper:'Paper products',cleaning:'Cleaning products',disinfectant:'Disinfectants',laundry:'Laundry',hygiene:'Personal hygiene',bags:'Garbage bags',accessories:'Cleaning accessories',equipment:'Cleaning equipment',pool:'Pool chemicals',pool_equipment:'Pool equipment',garden:'Garden supplies',maintenance:'Maintenance',other:'Other'};
  const units={piece:'Piece',roll:'Roll',pack:'Pack',box:'Box',bottle:'Bottle',kg:'kg',litre:'Litre',pair:'Pair',set:'Set'};
  const load=async()=>{try{setDb(await apiRequest('/storage/'));setError('')}catch(e){setError(e.message)}};
  useEffect(()=>{load()},[]);
  const control='w-full min-w-0 rounded-xl border border-slate-300 bg-white px-3 py-3 text-sm text-slate-800 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-600/20';
  const btn='rounded-xl bg-teal-800 px-5 py-3 text-white font-semibold shadow-sm transition hover:bg-teal-900 disabled:opacity-50';
  const select=(value,change,options,placeholder,exactKind)=> <SearchableSelect exactKind={exactKind} className={control} value={value} onChange={e=>change(e.target.value)}><option value="">{placeholder}</option>{options.map(([v,l])=><option key={v} value={v}>{l}</option>)}</SearchableSelect>;
  const field=(label,child)=><label className="grid min-w-0 gap-2 text-sm font-semibold text-slate-700">{label}{child}</label>;
  const input=(value,change,type='text')=><input className={control} lang="en-GB" type={type} step={type==='number'?'any':undefined} value={value} onChange={e=>change(e.target.value)}/>;
  const today=()=>new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,10);
  const changeTab=v=>{setScanInfo(null);setStockFile(null);setDate(today());setTab(v);setCat('');setSearch('');setInventoryPage(1);setRows([blank()]);setError('')};
  const save=async payload=>{if(busy)return;setBusy(true);setError('');const feedback=saveFeedbackStart();try{await apiRequest('/storage/',{method:'POST',body:JSON.stringify(payload)});if(payload.action!=='selling_price')changeTab('Storage Overview');setName('');setNotes('');await load();await onRefresh();saveFeedbackSuccess(feedback)}catch(e){setError(e.message);saveFeedbackError(feedback,e)}finally{setBusy(false)}};
  if(!db)return <div className="panel p-5">{error||t('Loading storage...','Φόρτωση αποθήκης...')} <button className={btn} onClick={load}>{t('Retry','Επανάληψη')}</button></div>;
  async function exportStorageReport(share=false){
    if(busy)return;
    setBusy(true);setError('');
    try{
      const fresh=await apiRequest('/storage/?report=daily');
      if(!['products','categories','units','receipts','movements'].every(k=>Array.isArray(fresh?.[k])))throw Error('Incomplete storage data');
      const file=saveOperationsPdf({storage:fresh});
      const reportDate=file.name.match(/(\d{4}-\d{2}-\d{2})\.pdf$/)?.[1]?.split('-').reverse().join('/')||'';
      const greeting=`Καλησπέρα σας, κ. Κουμούτση. Σας αποστέλλω την ημερήσια αναφορά αποθήκης (${reportDate}), με τις διαθέσιμες ποσότητες ανά είδος και τις κινήσεις αποθεμάτων της ημέρας, για την ενημέρωσή σας και τον έγκαιρο προγραμματισμό των προμηθειών μας.`;
      if(share){
        const payload={files:[file],text:greeting};
        if(navigator.share&&navigator.canShare?.(payload)){
          try{await navigator.share(payload);return;}catch(e){if(e.name==='AbortError')return;}
        }
      }
      const url=URL.createObjectURL(file), a=document.createElement('a');
      a.href=url;a.download=file.name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
      if(share){
        const whatsapp='https://wa.me/?text='+encodeURIComponent(greeting);
        toast.info(t('PDF downloaded. Open WhatsApp and attach the PDF.','Το PDF αποθηκεύτηκε. Ανοίξτε το WhatsApp και επισυνάψτε το PDF.'),{duration:20000,action:{label:'WhatsApp',onClick:()=>window.open(whatsapp,'_blank','noopener,noreferrer')}});
      }
    }catch(e){setError(t('Storage PDF failed: ','Αποτυχία αναφοράς αποθήκης: ')+e.message);}
    finally{setBusy(false);}
  }
  const categories=db.categories.map(([v,l])=>[v,t(cats[v]||v,l)]), unitOptions=db.units.map(([v,l])=>[v,t(units[v]||v,l)]);
  const product=id=>db.products.find(p=>String(p.id)===String(id));
  const customerSale=house!==''&&house!=='company'&&(!data.villas.some(v=>String(v.id)===String(house))||data.villas.some(v=>String(v.id)===String(house)&&!v.is_company_property&&v.customer));
  const effectivePrice=r=>r.selling_price!==''?Number(r.selling_price):customerSale&&date===today()&&product(r.product)?.purchase_unit_cost!=null?Math.round(Number(product(r.product).purchase_unit_cost)*10000)/10000:null;
  const displayName=p=>p?.full_name||p?.name||[p?.first_name,p?.last_name].filter(Boolean).join(' ')||'—';
  const lookup=(list,id)=>displayName(list.find(p=>String(p.id)===String(id)));
  const active=db.products.filter(p=>p.active);
  const tabIcons={'Add Product':CheckCircle2,'Receive Stock':Download,'Give Stock':Truck,History:FileText,'Storage Overview':ChartNoAxesCombined};
  const normalize=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  const filtered=db.products.filter(p=>(!cat||p.category===cat)&&searchMatch([p.name,p.category,cats[p.category],db.categories.find(c=>c[0]===p.category)?.[1]],search)).sort((a,b)=>Number(b.stock)-Number(a.stock)||a.name.localeCompare(b.name));
  const pages=Math.max(1,Math.ceil(filtered.length/20)), page=Math.min(inventoryPage,pages), start=(page-1)*20;
  const inventoryRows=filtered.slice(start,start+20);
  const update=(i,patch)=>setRows(old=>old.map((r,j)=>i===j?{...r,...patch}:r));
  const history=[...db.receipts.map(r=>({...r,type:r.opening?'Opening stock':'Incoming',qty:Number(r.quantity)*Number(r.units)})),...db.movements.map(r=>({...r,type:r.kind,qty:r.quantity}))].filter(r=>(!cat||product(r.product)?.category===cat)&&searchMatch(product(r.product)?.name,search)).sort((a,b)=>String(b.date).localeCompare(String(a.date)));
  const customerName=r=>{const villa=data.villas.find(v=>String(v.id)===String(r.house));return villa?.customer_name||lookup(data.customers,villa?.customer);};
  const destination=r=>r.house?lookup(data.villas,r.house):t('Company / Office','Εταιρεία / Γραφείο');
  const changeHistory=(kind,patch)=>setHistoryFilters(old=>({...old,[kind]:{...old[kind],page:1,...patch}}));
  const historyTable=(kind)=>{
    const give=kind!=='receive', f=historyFilters[kind];
    const records=(give?db.movements.filter(r=>kind==='give'?r.kind==='issue':r.kind!=='issue').map(r=>({...r,type:r.kind,qty:r.quantity})):db.receipts.map(r=>({...r,qty:Number(r.quantity)*Number(r.units)})))
      .filter(r=>(!f.from||r.date>=f.from)&&(!f.to||r.date<=f.to)&&searchMatch([product(r.product)?.name,r.date,...(give?[customerName(r),destination(r),lookup(data.employees,r.employee)]:[lookup(data.suppliers,r.supplier)])],f.search))
      .sort((a,b)=>String(b.date).localeCompare(String(a.date))||Number(b.id)-Number(a.id));
    const count=Math.max(1,Math.ceil(records.length/15)), current=Math.min(f.page,count), offset=(current-1)*15;
    const headers=give?[t('Date','Ημερομηνία'),t('Product','Προϊόν'),t('Type','Τύπος'),t('Quantity','Ποσότητα'),t('Customer','Πελάτης'),t('Villa','Κατοικία'),t('Employee','Εργαζόμενος'),t('Purchase cost / unit','Κόστος αγοράς / μονάδα'),t('Selling price / unit','Τιμή πώλησης / μονάδα')]:[t('Date','Ημερομηνία'),t('Product','Προϊόν'),t('Supplier','Προμηθευτής'),t('Quantity received','Ποσότητα παραλαβής'),t('Net cost / unit','Καθαρό κόστος / μονάδα'),t('Net total','Καθαρή αξία')];
    return <section className="rounded-xl border border-teal-100 bg-white p-4 grid gap-4">
      <h2 className="text-xl font-bold text-teal-900">{kind==='other'?t('Other stock movements','Λοιπές κινήσεις αποθήκης'):give?t('Give Stock History','Ιστορικό χορηγήσεων'):t('Receive Stock History','Ιστορικό παραλαβών')}</h2>
      <div className="grid gap-3 md:grid-cols-[2fr_1fr_1fr_auto] items-end">
        {field(t('Search','Αναζήτηση'),<input type="search" className={control} value={f.search} placeholder={give?t('Customer, villa, employee, product or date','Πελάτης, κατοικία, εργαζόμενος, προϊόν ή ημερομηνία'):t('Product, supplier or date','Προϊόν, προμηθευτής ή ημερομηνία')} onChange={e=>changeHistory(kind,{search:e.target.value})}/>)}
        {field(t('From date','Από ημερομηνία'),input(f.from,v=>changeHistory(kind,{from:v}),'date'))}
        {field(t('To date','Έως ημερομηνία'),input(f.to,v=>changeHistory(kind,{to:v}),'date'))}
        <button type="button" className="refresh-button" onClick={()=>changeHistory(kind,{search:'',from:'',to:''})}>{t('Clear filters','Καθαρισμός φίλτρων')}</button>
      </div>
      <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr>{headers.map(x=><th key={x} className="p-3">{x}</th>)}</tr></thead><tbody>
      {!records.length&&<tr><td colSpan={headers.length} className="p-6 text-center text-slate-500">{t('No matching records','Δεν βρέθηκαν εγγραφές')}</td></tr>}
      {records.slice(offset,offset+15).map(r=><tr key={r.id} className="border-t border-slate-200"><td className="p-3 whitespace-nowrap">{dateLabel(r.date)}</td><td className="p-3">{product(r.product)?.name||'—'}</td>{give?<><td className="p-3">{({issue:t('Give stock','Χορήγηση'),return:t('Return','Επιστροφή'),add:t('Adjustment +','Διόρθωση +'),remove:t('Adjustment −','Διόρθωση −')})[r.type]||r.type}</td><td className="p-3">{Number(r.qty)}</td><td className="p-3">{customerName(r)}</td><td className="p-3">{destination(r)}</td><td className="p-3">{lookup(data.employees,r.employee)}</td><td className="p-3">{r.purchase_unit_cost==null?'—':`€${Number(r.purchase_unit_cost).toFixed(4)}`}</td><td className="p-3">{r.type==='issue'?<div className="flex gap-2 min-w-[180px]"><input aria-label={t('Selling price','Τιμή πώλησης')} className={control} type="number" min="0" step="0.0001" value={prices[r.id]??r.selling_price??''} onChange={e=>setPrices(old=>({...old,[r.id]:e.target.value}))}/><button type="button" className={btn} onClick={()=>save({action:'selling_price',id:r.id,selling_price:prices[r.id]??r.selling_price??null})}>{t('Save','Αποθήκευση')}</button></div>:'—'}</td></>:<><td className="p-3">{r.opening?t('Opening stock','Αρχικό απόθεμα'):lookup(data.suppliers,r.supplier)}</td><td className="p-3">{r.qty}</td><td className="p-3">{r.qty>0?`€${(Number(r.total)/r.qty).toFixed(4)}`:'—'}</td><td className="p-3">€{Number(r.total).toFixed(2)}</td></>}</tr>)}
      </tbody></table></div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-3"><span className="text-sm text-slate-600">{t('Showing','Εμφάνιση')} {records.length?offset+1:0}–{Math.min(offset+15,records.length)} {t('of','από')} {records.length}</span><div className="flex flex-wrap items-center gap-2"><button type="button" className="refresh-button" disabled={current===1} onClick={()=>changeHistory(kind,{page:current-1})}>{t('Previous','Προηγούμενη')}</button><span className="text-sm">{t('Page','Σελίδα')} {current} / {count}</span><button type="button" className="refresh-button" disabled={current===count} onClick={()=>changeHistory(kind,{page:current+1})}>{t('Next','Επόμενη')}</button></div></div>
    </section>;
  };
  const sales = db.movements.filter(m=>m.kind==='issue' && m.sale_total!=null && data.villas.some(v=>String(v.id)===String(m.house)&&!v.is_company_property&&v.customer));
  const knownSales = sales.filter(m=>m.purchase_total!=null);
  const saleValue = sales.reduce((a,m)=>a+Number(m.sale_total),0);
  const purchaseValue = knownSales.reduce((a,m)=>a+Number(m.purchase_total),0);
  const profitValue = knownSales.reduce((a,m)=>a+Number(m.sale_total)-Number(m.purchase_total),0);
  const entry = ['Add Product','Receive Stock','Give Stock'].includes(tab);
  const EntryIcon = tabIcons[tab];
  const stockStats=stockPricing(db.receipts,[],today());
  const deliveryTotal = rows.reduce((sum,r)=>sum+Number(r.quantity||0)*Number(r.price||0),0);
  return <div className="grid gap-5"><div className="rounded-2xl bg-linear-to-r from-teal-950 to-teal-700 p-7 text-white shadow-lg"><div className="flex items-center gap-4"><div className="rounded-xl bg-white/15 p-3"><ClipboardList size={32}/></div><div><h1 className="text-3xl font-bold" style={{color:"#fff"}}>{t('Storage Manager','Διαχείριση αποθήκης')}</h1><p className="mt-1 text-teal-100">{t('Manage supplies, deliveries and villa consumption in one place.','Διαχείριση υλικών, παραλαβών και κατανάλωσης κατοικιών.')}</p></div></div></div>
  {tab==='Storage Overview'&&<div className="flex flex-wrap justify-end gap-2"><button type="button" className={btn+' flex items-center gap-2'} disabled={busy} onClick={()=>exportStorageReport(false)}><Download size={20}/>{busy?t('Please wait…','Παρακαλώ περιμένετε…'):t('Daily Storage Report (PDF)','Ημερήσια Αναφορά Αποθήκης (PDF)')}</button><button type="button" className={btn+' flex items-center gap-2'} style={{background:'#16834b'}} disabled={busy} onClick={()=>exportStorageReport(true)}>{t('Share PDF via WhatsApp','Αποστολή PDF μέσω WhatsApp')}</button></div>}
  {tab==='Storage Overview'&&<div className="grid grid-cols-2 md:grid-cols-4 gap-3">{[[t('Products','Προϊόντα'),active.length],[t('In stock','Σε απόθεμα'),active.filter(p=>Number(p.stock)>0).length],[t('Out of stock','Χωρίς απόθεμα'),active.filter(p=>Number(p.stock)<=0).length],[t('Stock movements','Κινήσεις'),db.movements.length]].map(([label,value])=><div key={label} className="panel p-4"><div className="text-sm text-slate-500">{label}</div><div className="text-3xl font-bold text-teal-800 mt-2">{value}</div></div>)}</div>}
  <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3">{Object.keys(labels).map(v=>{const Icon=tabIcons[v];return <button key={v} disabled={busy} onClick={()=>changeTab(v)} className={'rounded-xl border p-4 flex flex-col items-center gap-2 font-semibold transition '+(tab===v?'bg-teal-800 text-white border-teal-800 shadow-md':'bg-white text-teal-900 border-teal-200 hover:bg-teal-50')}><Icon size={24}/>{t(v,labels[v])}</button>})}</div>{error&&<div role="alert" className="rounded-lg bg-red-50 p-4 text-red-800">{error}</div>}
  <div className={entry?(scanInfo?"w-full min-w-0 rounded-2xl border border-teal-100 bg-white shadow-lg":"mx-auto w-full lg:w-[86%] max-w-none overflow-hidden rounded-2xl border border-teal-100 bg-white shadow-lg"):"panel p-5 grid gap-4"}>{entry?<div className="bg-linear-to-r from-teal-950 to-teal-700 p-5 sm:p-6 flex items-center gap-4"><div className="rounded-xl bg-white/15 p-3 text-white"><EntryIcon size={28}/></div><div className="flex-1"><div className="text-xs tracking-widest text-amber-200">{tr("PAROS KATOIKIA / STORAGE")}</div><h2 className="mt-1 text-2xl font-bold" style={{color:'#fff'}}>{t(tab,labels[tab])}</h2></div><button type="button" disabled={busy} onClick={()=>changeTab('Storage Overview')} className="rounded-lg border border-white/30 px-3 py-2 text-white">×</button></div>:<h2 className="text-xl font-bold text-teal-900">{t(tab,labels[tab])}</h2>}<fieldset disabled={busy} className={entry?"grid gap-4 min-w-0 border-0 p-5 sm:p-7":"grid gap-4 min-w-0 border-0 p-0"}>
  {['Storage Overview'].includes(tab)&&<><div className="grid grid-cols-2 md:grid-cols-4 gap-2">{[['',t('All categories','Όλες οι κατηγορίες')],...categories].map(([v,l])=><button key={v} className={cat===v?btn:'rounded-lg border border-teal-200 p-3 bg-white text-teal-900'} onClick={()=>{setCat(v);setInventoryPage(1)}}>{l} ({db.products.filter(p=>!v||p.category===v).length})</button>)}</div>{field(t('Search products','Αναζήτηση προϊόντων'),<div className="relative"><Search size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none"/><input type="search" className={control+' pl-10'} placeholder={t('Search product or category...','Αναζήτηση προϊόντος ή κατηγορίας...')} value={search} onChange={e=>{setSearch(e.target.value);setInventoryPage(1)}}/></div>)}</>}
  {tab==='Storage Overview'&&<><div className="text-sm font-semibold text-teal-900">{t('Material sales — all time','Πωλήσεις υλικών — συνολικά')}</div><div className="grid sm:grid-cols-3 gap-3">{[[t('Selling value','Αξία πώλησης'),saleValue],[t('Purchase value','Αξία αγοράς'),purchaseValue],[t('Material profit','Κέρδος υλικών'),profitValue]].map(([label,value])=><div key={label} className="rounded-xl border border-teal-100 bg-teal-50 p-4"><div className="text-sm text-teal-900">{label}</div><div className="text-2xl font-bold text-teal-950">€{value.toFixed(2)}</div></div>)}</div>{sales.length!==knownSales.length&&<p className="text-amber-800 text-sm">{t('Some historical sales have no recorded purchase cost; excluded from purchase value and profit.','Ορισμένες παλαιές πωλήσεις δεν έχουν κόστος αγοράς και εξαιρούνται από την αξία αγοράς και το κέρδος.')}</p>}</>}
  {tab==='Storage Overview'&&<div className="overflow-x-auto"><table className="w-full text-left"><thead><tr>{[t('Product','Προϊόν'),t('Category','Κατηγορία'),t('Available','Διαθέσιμα'),t('Unit','Μονάδα'),t('Median / unit','Διάμεσος / μον.'),t('Weighted cost / unit','Μέσο σταθμικό / μον.')].map(x=><th key={x} className="p-3">{x}</th>)}</tr></thead><tbody>{!inventoryRows.length&&<tr><td colSpan={6} className="p-6 text-center">{t('No matching products','Δεν βρέθηκαν προϊόντα')}</td></tr>}{inventoryRows.map(p=><tr key={p.id} className="border-t border-slate-200"><td className="p-3">{p.name}</td><td>{categories.find(c=>c[0]===p.category)?.[1]}</td><td><span className={"rounded-full px-3 py-1 font-semibold "+(Number(p.stock)>0?"bg-emerald-50 text-emerald-800":"bg-amber-50 text-amber-800")}>{Number(p.stock)}</span></td><td>{unitOptions.find(c=>c[0]===p.unit)?.[1]}</td><td className="p-3 text-right tabular-nums">{stockEuro(stockStats.get(String(p.id))?.median)}</td><td className="p-3 text-right font-bold text-teal-900 tabular-nums">{stockEuro(p.purchase_unit_cost==null?null:Number(p.purchase_unit_cost))}</td></tr>)}</tbody></table><div className="flex flex-wrap justify-between items-center gap-3 border-t border-slate-200 pt-4"><span className="text-sm text-slate-600">{t('Showing','Εμφάνιση')} {filtered.length?start+1:0}–{Math.min(start+20,filtered.length)} {t('of','από')} {filtered.length} {t('products','προϊόντα')}</span><div className="flex flex-wrap gap-2"><button type="button" className="refresh-button" disabled={page===1} onClick={()=>setInventoryPage(page-1)}>{t('Previous','Προηγούμενη')}</button>{Array.from({length:pages},(_,i)=>i+1).map(n=><button type="button" key={n} aria-current={n===page?'page':undefined} className={'rounded-lg px-3 py-2 '+(n===page?'bg-teal-800 text-white':'border border-teal-200 text-teal-900')} onClick={()=>setInventoryPage(n)}>{n}</button>)}<button type="button" className="refresh-button" disabled={page===pages} onClick={()=>setInventoryPage(page+1)}>{t('Next','Επόμενη')}</button></div></div></div>}
  {tab==='Add Product'&&<form className="grid gap-3" onSubmit={e=>{e.preventDefault();save({action:'product',name,category:cat,unit})}}>{field(t('Product name','Όνομα προϊόντος'),input(name,setName))}{field(t('Category','Κατηγορία'),select(cat,setCat,categories,'—'))}{field(t('Unit','Μονάδα'),select(unit,setUnit,unitOptions,'—'))}<button disabled={busy||!name.trim()||!cat||!unit} className={btn}>{t('Save product','Αποθήκευση')}</button></form>}
  {tab==='Receive Stock'&&<>
    <div className="grid gap-3 rounded-xl border border-teal-200 bg-teal-50 p-4">
      <strong className="text-teal-950">ΠΑΡΟΣ ΕΝ ΛΕΥΚΩ · {t("Invoice scan","Σάρωση τιμολογίου")}</strong>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className={btn} disabled={busy} onClick={()=>readStock()}>{t("Scan invoice","Σάρωση τιμολογίου")}</button>
        <label className="cursor-pointer rounded-xl border border-teal-300 bg-white px-4 py-3 font-semibold text-teal-900 focus-within:ring-2">
          {t("Choose PDF or image","Επιλογή PDF ή εικόνας")}
          <input type="file" className="sr-only" disabled={busy} accept=".pdf,.jpg,.jpeg,.png" onChange={e=>{const f=e.target.files?.[0];e.target.value="";if(f)readStock(f);}}/>
        </label>
        {busy&&<span role="status">{t("Processing…","Επεξεργασία…")}</span>}
      </div>
      {stockFile&&<div className="flex flex-wrap items-center gap-3">{stockFile.name}
        <select className="rounded-lg border bg-white p-2" value={stockPage} disabled={busy} onChange={e=>setStockPage(Number(e.target.value))}>
          {Array.from({length:pageCount},(_,i)=><option key={i} value={i+1}>{t("Page","Σελίδα")} {i+1}</option>)}
        </select>
        <button type="button" className={btn} disabled={busy} onClick={()=>readStock(stockFile)}>{t("Read selected page","Ανάγνωση σελίδας")}</button>
        <button type="button" disabled={busy} onClick={()=>setStockFile(null)}>{t("Cancel","Ακύρωση")}</button>
      </div>}
      {scanInfo&&<div className="grid gap-2 text-sm text-teal-950">
        <strong>#{scanInfo.number} · {rows.length} {t("rows","γραμμές")} · {t("Invoice total","Σύνολο τιμολογίου")} {scanInfo.total===""?"—":"€"+scanInfo.total}</strong>
        <span>{t("Check the products and package sizes before saving. Prices include VAT.","Ελέγξτε τα είδη και τις συσκευασίες πριν την αποθήκευση. Οι τιμές περιλαμβάνουν ΦΠΑ.")}</span>
        <button type="button" className="justify-self-start underline" disabled={busy} onClick={()=>{if(window.confirm(t("Discard scan?","Ακύρωση σάρωσης;"))){changeTab("Receive Stock");setSupplier("");}}}>{t("Discard scan","Ακύρωση σάρωσης")}</button>
      </div>}
    </div>
    <div className="text-xs font-bold tracking-widest text-teal-800">{t('01 — DELIVERY INFORMATION','01 — ΣΤΟΙΧΕΙΑ ΠΑΡΑΛΑΒΗΣ')}</div><div className="grid gap-4 sm:grid-cols-2">{<div className={scanInfo&&!supplier?'rounded-xl border border-red-500 bg-red-50 p-2':'min-w-0'}>{field(t('Supplier','Προμηθευτής'),select(supplier,setSupplier,data.suppliers.map(p=>[p.id,p.name]),'—'))}{scanInfo&&<div className={'mt-2 text-sm '+(supplier?'text-teal-800':'text-red-700')}><strong>{scanInfo.supplierName}</strong> · {t('VAT number','ΑΦΜ')}: {scanInfo.supplierTax||'—'}{scanInfo.supplierTaxMissing&&String(supplier)===String(scanInfo.matchedSupplier)&&<label className="mt-2 flex items-center gap-2 rounded-lg bg-amber-50 p-2 text-amber-900"><input type="checkbox" checked={scanInfo.updateSupplierTax===true} onChange={e=>setScanInfo(old=>({...old,updateSupplierTax:e.target.checked}))}/>{t('Save the scanned VAT number to this supplier when receiving stock','Αποθήκευση του ΑΦΜ στον προμηθευτή κατά την παραλαβή')}</label>}{scanInfo.supplierTaxConflict&&<p className="text-red-700">{t('Stored VAT number conflicts with invoice. Check supplier details.','Το ΑΦΜ του προμηθευτή διαφέρει από το τιμολόγιο.')}</p>}{!supplier&&<p>{scanInfo.supplierMatches>1?t('Multiple suppliers share this VAT number. Select the correct one.','Πολλαπλοί προμηθευτές με το ίδιο ΑΦΜ. Επιλέξτε τον σωστό.'):t('No matching supplier found. Check the supplier VAT number in Suppliers.','Δεν βρέθηκε προμηθευτής. Ελέγξτε το ΑΦΜ στην καρτέλα προμηθευτών.')}</p>}</div>}</div>}{field(t('Date','Ημερομηνία'),input(date,setDate,'date'))}</div></>}
  {tab==='Give Stock'&&<><div className="text-xs font-bold tracking-widest text-teal-800">{t('01 — DESTINATION','01 — ΠΡΟΟΡΙΣΜΟΣ')}</div><div className="grid gap-4 sm:grid-cols-2">{field(t('Employee','Εργαζόμενος'),select(employee,setEmployee,data.employees.map(p=>[p.id,displayName(p)]),'—'))}{field(t('Destination','Προορισμός'),select(house,setHouse,[['company',t('Company / Office','Εταιρεία / Γραφείο')],...data.villas.map(p=>[p.id,p.name])],'—','villas'))}{field(t('Date','Ημερομηνία'),<input className={control} lang="en-GB" type="date" max={today()} value={date} onChange={e=>setDate(e.target.value)}/>)}{field(t('Notes','Σημειώσεις'),input(notes,setNotes))}</div></>}
  {tab==='Receive Stock'&&scanInfo&&<StockScanReview info={scanInfo} setInfo={setScanInfo} rows={rows} setRows={setRows} products={db.products} categories={categories} unitOptions={unitOptions} receipts={db.receipts} supplier={supplier} date={date} today={today()} save={save} disabled={busy||!!stockFile} t={t} blank={blank}/>}
  {!scanInfo&&['Receive Stock','Give Stock'].includes(tab)&&<><div className="border-t border-slate-200 pt-4 text-xs font-bold tracking-widest text-teal-800">{t('02 — PRODUCTS','02 — ΠΡΟΪΟΝΤΑ')}</div>{rows.map((r,i)=><div key={i} className="grid gap-4 rounded-xl border border-teal-100 bg-slate-50/60 p-4"><div className="text-xs font-semibold tracking-wider text-slate-500">{t('PRODUCT','ΠΡΟΪΟΝ')} {String(i+1).padStart(2,'0')}</div>
    <div className="grid sm:grid-cols-2 gap-4">{field(t('Category','Κατηγορία'),select(r.category,v=>update(i,{category:v,product:''}),categories,'—'))}{field(t('Product','Προϊόν'),select(r.product,v=>update(i,{product:v,units:String(product(v)?.package_size||1)}),db.products.filter(p=>p.active&&p.category===r.category).map(p=>[p.id,p.name]),'—'))}{field(t('Quantity','Ποσότητα'),input(r.quantity,v=>update(i,{quantity:v}),'number'))}{r.product&&<div className="rounded-lg bg-teal-50 p-3 text-sm text-teal-900">{t('Available stock','Διαθέσιμο απόθεμα')}: {Number(product(r.product)?.stock)} {unitOptions.find(c=>c[0]===product(r.product)?.unit)?.[1]}{tab==='Receive Stock'&&<div>{t('Units entering storage','Μονάδες παραλαβής')}: {Number(r.quantity)*Number(r.units)}</div>}</div>}{tab==='Give Stock'&&<>{field(t('Selling price per unit (blank = purchase cost)','Τιμή πώλησης ανά μονάδα (κενό = κόστος αγοράς)'),input(r.selling_price,v=>update(i,{selling_price:v}),'number'))}{date===today()&&product(r.product)?.purchase_unit_cost!=null&&<div className="text-sm text-teal-900"><div>{t("Median / unit","Διάμεσος / μον.")} · {stockEuro(stockStats.get(String(r.product))?.median)}</div>{t('Purchase cost per unit','Κόστος αγοράς ανά μονάδα')}: €{Number(product(r.product).purchase_unit_cost).toFixed(4)}{effectivePrice(r)!=null&&<div>{t('Material profit','Κέρδος υλικών')}: €{(Number(r.quantity)*(effectivePrice(r)-Number(product(r.product).purchase_unit_cost))).toFixed(2)}</div>}</div>}{date!==today()&&<div className="text-sm text-slate-600">{t('Historical purchase cost calculated when saved.','Το ιστορικό κόστος αγοράς υπολογίζεται κατά την αποθήκευση.')}</div>}{effectivePrice(r)!=null&&<div>{r.selling_price===''&&<span>{t('Automatic price','Αυτόματη τιμή')}: €{effectivePrice(r).toFixed(4)} · </span>}{t('Total sale','Σύνολο πώλησης')}: €{(Number(r.quantity)*effectivePrice(r)).toFixed(2)}</div>}</>}{tab==='Receive Stock'&&<>{field(t('Final purchase price per package (VAT included)','Τελική τιμή αγοράς ανά συσκευασία (με ΦΠΑ)'),input(r.price,v=>update(i,{price:v}),'number'))}{field(t('Units per package','Τεμάχια ανά συσκευασία'),input(r.units,v=>update(i,{units:v}),'number'))}</>}</div>{rows.length>1&&<button type="button" onClick={()=>setRows(old=>old.filter((_,j)=>j!==i))}>{t('Remove row','Αφαίρεση')}</button>}</div>)}{tab==='Receive Stock'?<><button className="rounded-xl border border-dashed border-teal-400 p-3 font-semibold text-teal-800 hover:bg-teal-50" onClick={()=>setRows(old=>[...old,blank()])}>+ {t('Add another product','Προσθήκη προϊόντος')}</button><div className="rounded-xl bg-teal-50 text-teal-950 p-5 flex items-center justify-between gap-3"><div><div className="text-sm opacity-80">{t('Final delivery value (VAT included)','Τελική αξία παραλαβής (με ΦΠΑ)')}</div><div className="text-2xl font-bold tabular-nums">€{deliveryTotal.toFixed(2)}</div></div><ClipboardList size={28}/></div><button className={btn} disabled={busy||!!stockFile||!supplier||!date||rows.some(r=>!r.product||Number(r.quantity)<=0||r.price==='' ||Number(r.units)<=0||Number(r.price)<0)} onClick={()=>save({action:'receive',supplier,date,rows})}>{busy?t('Saving...','Αποθήκευση...'):t('Save entire delivery','Αποθήκευση παραλαβής')}</button></>:<><button type="button" className="rounded-xl border border-dashed border-teal-400 p-3 font-semibold text-teal-800 hover:bg-teal-50" onClick={()=>setRows(old=>[...old,blank()])}>+ {t('Add another product','Προσθήκη προϊόντος')}</button><div className="rounded-xl bg-teal-50 text-teal-950 p-5"><div className="text-sm">{t('Estimated sales total','Εκτιμώμενο σύνολο πωλήσεων')}</div><div className="text-2xl font-bold">€{(rows.reduce((sum,r)=>sum+Math.round(Number(r.quantity||0)*(effectivePrice(r)??0)*100),0)/100).toFixed(2)}</div>{customerSale&&rows.some(r=>r.selling_price==='')&&<p className="text-sm">{t('Blank prices use purchase cost on the distribution date. Historical automatic prices are included after saving. If no cost is recorded, enter a price.','Οι κενές τιμές χρησιμοποιούν το κόστος αγοράς κατά την ημερομηνία χορήγησης. Οι ιστορικές αυτόματες τιμές προστίθενται μετά την αποθήκευση. Αν δεν υπάρχει κόστος, εισαγάγετε τιμή.')}</p>}</div><button className={btn} disabled={busy||!date||date>today()||!employee||!house||rows.some(r=>!r.product||!Number.isFinite(Number(r.quantity))||Number(r.quantity)<=0||(r.selling_price!==''&&(!Number.isFinite(Number(r.selling_price))||Number(r.selling_price)<0))||rows.filter(x=>x.product===r.product).reduce((sum,x)=>sum+Math.round(Number(x.quantity)*1000),0)>Math.round(Number(product(r.product)?.stock||0)*1000))} onClick={()=>save({action:'movement',date,employee,house:house==='company'?null:house,notes,rows:rows.map(r=>({product:r.product,quantity:r.quantity,selling_price:r.selling_price===''?null:r.selling_price}))})}>{busy?t('Saving...','Αποθήκευση...'):t('Save all stock distributions','Αποθήκευση όλων των χορηγήσεων')}</button></>}</>}
  {tab==='History'&&<>{historyTable('give')}{historyTable('receive')}{db.movements.some(r=>r.kind!=='issue')&&historyTable('other')}</>}
  {tab==='Storage Overview'&&<><h2 className="font-bold">{t('Net issued quantities by villa and product','Καθαρή χορήγηση ανά κατοικία και προϊόν')}</h2>{Object.entries(history.filter(r=>['issue','return'].includes(r.type)).reduce((acc,r)=>{const k=(r.house?lookup(data.villas,r.house):t('Company','Εταιρεία'))+' — '+product(r.product)?.name;acc[k]=(acc[k]||0)+(r.type==='issue'?1:-1)*Number(r.qty);return acc},{})).map(([k,v])=><div key={k} className="flex justify-between border-b p-2"><span>{k}</span><strong>{v}</strong></div>)}</>}
  {entry&&<button type="button" disabled={busy} onClick={()=>changeTab('Storage Overview')} className="text-sm font-medium text-slate-600 hover:text-teal-800 py-2">{t('Cancel and return to overview','Ακύρωση και επιστροφή στην επισκόπηση')}</button>}</fieldset></div></div>;
}

// Local PDF export: no external service, dependency or font download.
function saveOperationsPdf({problems,urgent,technician,language,level,daily,storage}) {
 const t=(a,b)=>b;
 const parts=Object.fromEntries(new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Athens',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(p=>[p.type,p.value]));
 const today=`${parts.year}-${parts.month}-${parts.day}`;
 const gd=v=>v?String(v).slice(0,10).split('-').reverse().join('/'):'—';
 const gt=v=>v&&Number.isFinite(new Date(v).getTime())?new Intl.DateTimeFormat('el-GR',{timeZone:'Europe/Athens',dateStyle:'short',timeStyle:'short'}).format(new Date(v)):'—';
 const pages=[]; let canvas,ctx,y;
 const W=1092,H=1544,M=72;
 const ink='#183c40', muted='#52686c', red='#a82e39', amber='#936018', teal='#17685f';
 function text(s,x,yy,size=22,color=ink,bold=false){ctx.font=`${bold?'700':'400'} ${size}px Arial, sans-serif`;ctx.fillStyle=color;ctx.fillText(String(s),x,yy);}
 function rect(x,yy,w,h,color){ctx.fillStyle=color;ctx.fillRect(x,yy,w,h);}
 function lines(s,width,size=22,bold=false){ctx.font=`${bold?'700':'400'} ${size}px Arial, sans-serif`;const out=[];for(const p of String(s??'').split('\n')){let line='';for(const word of p.split(/\s+/)){const chars=Array.from(word);if(ctx.measureText(word).width>width){if(line){out.push(line);line='';}for(const ch of chars){if(ctx.measureText(line+ch).width>width){out.push(line);line='';}line+=ch;}continue;}const candidate=line?line+' '+word:word;if(ctx.measureText(candidate).width>width&&line){out.push(line);line=word;}else line=candidate;}out.push(line);}return out;}
 function page(){canvas=document.createElement('canvas');canvas.width=W;canvas.height=H;ctx=canvas.getContext('2d');rect(0,0,W,H,'#fff');rect(M,44,5,62,teal);text('PAROS KATOIKIA',M+18,66,21,teal,true);text(storage?'Ημερήσια Αναφορά Αποθήκης':'Ημερήσια Αναφορά Διοίκησης',M+18,101,29,ink,true);text(gd(daily?.day||today),W-M-135,66,20,muted);rect(M,121,W-2*M,2,'#b99b63');rect(M,H-65,W-2*M,1,'#dce7e5');text('Εσωτερική ενημέρωση διοίκησης',M,H-35,16,muted);text(String(pages.length+1),W-M-24,H-35,17,muted);pages.push(canvas);y=145;}
 function space(h){if(y+h>H-85)page();}
 function paragraph(s,size=19,color=muted,bold=false,x=M){for(const l of lines(s,W-M-x,size,bold)){space(size+6);text(l,x,y+size,size,color,bold);y+=size+6;}y+=6;}
 function heading(s,intro=''){space(100);y+=12;rect(M,y,5,30,teal);text(s,M+14,y+23,24,ink,true);y+=35;if(intro)paragraph(intro,18);}
 function band(s){space(45);rect(M,y,W-2*M,36,'#183c40');text(s,M+12,y+25,20,'#fff',true);y+=43;}
 function table(headers,widths,rows,totals=[],boxed=false){const size=18,lh=24;let stripe=0;function grid(top,height){if(!boxed)return;const color='#9ca9a6',weight=1.5;let x=M;rect(M,top,W-2*M,weight,color);rect(M,top+height-weight,W-2*M,weight,color);rect(x,top,weight,height,color);for(const width of widths){x+=width;rect(x-weight,top,weight,height,color);}}function head(){rect(M,y,W-2*M,32,'#e4eeec');let x=M;headers.forEach((v,i)=>{text(v,x+8,y+22,16,ink,true);x+=widths[i];});grid(y,32);y+=32;}space(80);head();for(const [idx,cells] of [...rows,...totals].entries()){const isTotal=idx>=rows.length;const wrapped=cells.map((v,i)=>(Array.isArray(v)?v:[{value:v??'—',bold:isTotal}]).flatMap(part=>lines(part.value,widths[i]-16,size,isTotal||part.bold).map(value=>({value,bold:isTotal||part.bold}))));let offset=0;const count=Math.max(...wrapped.map(v=>v.length));if(isTotal&&y+count*lh+12>H-85){page();head();}while(offset<count){let capacity=Math.floor((H-85-y-12)/lh);if(capacity<1){page();head();capacity=Math.floor((H-85-y-12)/lh);}const take=Math.min(count-offset,capacity),height=take*lh+12;rect(M,y,W-2*M,height,isTotal?'#e4eeec':stripe%2?'#f5f8f7':'#ffffff');let x=M;wrapped.forEach((v,i)=>{v.slice(offset,offset+take).forEach((l,j)=>text(l.value,x+8,y+22+j*lh,size,isTotal?teal:ink,l.bold));x+=widths[i];});grid(y,height);y+=height;if(!boxed)rect(M,y,W-2*M,1,'#dce7e5');offset+=take;if(offset<count){page();head();}}stripe++;}y+=9;}
 const gdash=v=>v||'—';
 if(storage){
  page();
  const n=v=>new Intl.NumberFormat('el-GR',{maximumFractionDigits:3}).format(v);
  const products=[...storage.products].sort((a,b)=>String(a.category).localeCompare(String(b.category))||Number(Number(b.stock)>0)-Number(Number(a.stock)>0)||a.name.localeCompare(b.name,'el'));
  const categories=new Map(storage.categories), units=new Map(storage.units);
  const moves=new Map();
  const add=(id,key,q)=>{if(!Number.isFinite(q)||q<0)throw Error('Invalid stock movement');const r=moves.get(String(id))||{in:0,out:0};r[key]+=q;moves.set(String(id),r);};
  for(const r of storage.receipts)if(r.date===today)add(r.product,'in',Number(r.quantity)*Number(r.units));
  for(const r of storage.movements)if(r.date===today){if(['return','add'].includes(r.kind))add(r.product,'in',Number(r.quantity));else if(['issue','remove'].includes(r.kind))add(r.product,'out',Number(r.quantity));else throw Error('Unknown stock movement');}
  if(!products.length)paragraph('Δεν υπάρχουν καταχωρημένα προϊόντα.');
  for(const category of new Set(products.map(p=>p.category))){
   space(150);heading(categories.get(category)||category||'Λοιπά');
   table(['Περιγραφή είδους','Μονάδα μέτρησης','Ημερήσιες εισροές','Ημερήσιες εκροές','Διαθέσιμο απόθεμα'],[288,160,160,160,180],products.filter(p=>p.category===category).map(p=>{const m=moves.get(String(p.id))||{in:0,out:0};if(p.stock==null||p.stock===''||!Number.isFinite(Number(p.stock)))throw Error('Invalid stock balance');return [p.name+(p.active===false?' (ανενεργό)':''),units.get(p.unit)||p.unit,n(m.in),n(m.out),[{value:n(Number(p.stock)),bold:true}]];}),[],true);
  }
 }else{
 page();band('ΜΕΡΟΣ Α  /  ΠΡΟΤΕΡΑΙΟΤΗΤΕΣ & ΕΚΚΡΕΜΟΤΗΤΕΣ');
 paragraph((technician?'':`Εργασίες: ${urgent.length}  •  Εκπρόθεσμες: ${urgent.filter(j=>Number(j.days_remaining)<0).length}  •  `)+`Ευρήματα: ${problems.length}`,20,teal,true);
 if(!technician){heading('1. Προγραμματισμένες εργασίες προς εκτέλεση','Έως 10 εργασίες κατά προτεραιότητα και προθεσμία.');const labels={overdue:'Εκπρόθεσμη',critical:'Άμεση έναρξη',urgent:'Επείγουσα',important:'Υψηλή',normal:'Κανονική'};if(urgent.length)table(['Προτεραιότητα','Πελάτης / εργασία','Προθεσμία','Διάρκεια / έναρξη'],[160,430,135,223],urgent.map(j=>[labels[level(j).key]||labels.normal,`${gdash(j.customer_name)}\n${gdash(j.description)}`,gd(j.deadline),`${j.procedure_days??'—'} ημέρες\nΈναρξη: ${gd(j.recommended_start_date)}\n${Number(j.days_remaining)<0?'Καθυστέρηση: '+(-Number(j.days_remaining)):'Απομένουν: '+(j.days_remaining??'—')} ημ.`]));else paragraph('Δεν υπάρχουν εκκρεμείς εργασίες.');}
 heading((technician?'1.':'2.')+' Προβλήματα κατοικιών προς αξιολόγηση','Εκκρεμεί αξιολόγηση και, όπου απαιτείται, προγραμματισμός νέας εργασίας με προθεσμία και χρόνο εκτέλεσης.');
 if(problems.length)table(['Κατοικία / έλεγχος','Κατάσταση','Πλήρεις παρατηρήσεις'],[280,170,498],problems.map(p=>[`${p.house_name||'Κατοικία #'+p.house}\n${p.customer_name||'—'}\n${gt(p.inspection_date)}\n${p.checked_by||'—'}`,p.condition==='urgent'?'Επείγον πρόβλημα':'Χρειάζεται προσοχή',gdash(p.notes)]));else paragraph('Δεν υπάρχουν προβλήματα προς αξιολόγηση.');
 if(!technician&&daily){const d=daily,n=v=>new Intl.NumberFormat('el-GR',{maximumFractionDigits:3}).format(Number(v));
 const sum=(rows,key)=>rows.reduce((a,r)=>a+Number(r[key]??0),0);
 band('ΜΕΡΟΣ Β  /  ΗΜΕΡΗΣΙΟΣ ΑΠΟΛΟΓΙΣΜΟΣ');paragraph(`Δραστηριότητα: ${gd(d.day)} • Οι προτεραιότητες αφορούν την τρέχουσα κατάσταση (${gd(today)}).`,18);
 heading('3. Εργασίες προσωπικού');
 const isOccasionalCustomer=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().replace(/\s+/g,' ').toLocaleUpperCase('el-GR')==='ΛΟΙΠΟΙ ΠΕΛΑΤΕΣ';
 function dailyWorkDisplay(w){
  if(!isOccasionalCustomer(w.customer)&&!isOccasionalCustomer(w.villa))return w;
  const field=w.extra_check_id!=null?'extra_check_description':w.special_project_id!=null?'project_description':'description';
  const lines=String(w[field]??'').split(/\r\n|\n|\r/);
  const name=lines.shift().trim();
  if(!name)return w;
  const remaining=lines.join('\n').trim();
  const workDetails=field==='description'?'':String(w.description??'').trim();
  const details=[remaining,workDetails===name||workDetails===String(w[field]??'').trim()?'':workDetails].filter(Boolean);
  return {...w,reportCustomerName:name,description:[...new Set(details)].join('\n')};
 }
 function dailyCustomerCell(w){return w.reportCustomerName?[{value:w.reportCustomerName,bold:true}]:[{value:w.customer||'—',bold:false},{value:'Κατοικία: '+(w.villa||'—'),bold:true}];}
 const employees=new Map();for(const original of d.work){const w=dailyWorkDisplay(original);const name=w.employee||'—';const key=w.employee_id!=null?'id:'+w.employee_id:'name:'+name;if(!employees.has(key))employees.set(key,{name,work:[]});employees.get(key).work.push(w);}
 function reportServiceDetails(w,customer,includeVilla=true){
  const clean=v=>String(v??'').trim().replace(/\s+/g,' ');
  const key=v=>clean(v).toLowerCase();
  const department=clean(w.department);
  function stripDepartment(v){
   let value=clean(v);
   while(department&&key(value).startsWith(key(department))){
    const rest=value.slice(department.length);
    if(!rest||!/^\s|^[-–—:/]/.test(rest))break;
    const next=rest.replace(/^[\s\-–—:/]+/,'');
    if(!next)break;
    value=next;
   }
   return value;
  }
  // Daily report labels are returned as "Department - Service".
  const rawService=clean(w.service);
  const separator=rawService.match(/\s+[-–—]\s+/);
  const service=w.extra_check_id!=null?'Έκτακτος Έλεγχος':w.special_project_id!=null?'Κατασκευαστικές Εργασίες':((separator ? rawService.slice(separator.index+separator[0].length).trim() : stripDepartment(rawService))||'—');
  const description=clean(w.description);
  const parts=[{value:service,bold:false}];
  if(w.extra_check_id!=null)parts.push({value:'Έλεγχος: '+(clean(w.extra_check_title)||'—'),bold:true});
  if(w.special_project_id!=null)parts.push({value:'Έργο: '+(clean(w.project_title)||'—'),bold:true});
  if(includeVilla&&w.villa&&w.villa!==customer)parts.push({value:'Κατοικία: '+w.villa,bold:true});
  if(description&&description!=='—'&&![key(service),key(department),key(w.service)].includes(key(description))&&key(stripDepartment(description))!==key(service))parts.push({value:String(w.description).trim(),bold:false});
  if(w.additional_notes)parts.push({value:String(w.additional_notes).trim(),bold:false});
  return parts;
 }
 let firstEmployee=true;for(const {name,work} of Array.from(employees.values()).sort((a,b)=>a.name.localeCompare(b.name,'el'))){const gap=firstEmployee?0:40;space(130+gap);if(y>145)y+=gap;firstEmployee=false;paragraph(name,22,teal,true);table(['Πελάτης / Κατοικία','Υπηρεσία','Ώρες'],[280,548,120],work.map(w=>[dailyCustomerCell(w),reportServiceDetails(w,w.customer,false),n(w.hours)]),[['ΣΥΝΟΛΟ','',n(sum(work,'hours'))]],true);}
 if(!d.work.length)paragraph('Δεν υπάρχουν καταχωρημένες εργασίες.');
 const serviceTotals=new Map();
 for(const w of d.work){
  const name=reportServiceDetails(w,w.customer)[0].value;
  const key=name.toLowerCase();
  const entry=serviceTotals.get(key)||{name,hours:0};
  entry.hours+=Number(w.hours??0);
  serviceTotals.set(key,entry);
 }
 space(155);if(y>145)y+=24;
 heading('4. Ημερήσιοι Έλεγχοι Κατοικιών');
 const checks=Array.isArray(d.house_checks)?d.house_checks:[];
 if(checks.length){table(['Πελάτης / Κατοικία','Ελεγκτής','Κατάσταση / Παρατηρήσεις'],[280,200,468],checks.map(c=>[[{value:c.customer||'—',bold:false},{value:'Κατοικία: '+(c.villa||'—'),bold:true}],c.checked_by||'—',[{value:({good:'Καλή κατάσταση',attention:'Χρειάζεται προσοχή',urgent:'Επείγον'})[c.condition]||c.condition_display||'—',bold:true},{value:c.notes||'—',bold:false}]]),[],true);paragraph('Σύνολο ελέγχων: '+checks.length);for(const [condition,label] of [['good','Καλή κατάσταση'],['attention','Χρειάζεται προσοχή'],['urgent','Επείγον']])paragraph(label+': '+checks.filter(c=>c.condition===condition).length);}else paragraph('Δεν υπάρχουν καταχωρημένοι έλεγχοι κατοικιών.');
 space(155);if(y>145)y+=24;
 heading('5. Συνολικές ώρες ανά υπηρεσία');
 table(['Υπηρεσία','Σύνολο ωρών'],[708,240],Array.from(serviceTotals.values()).sort((a,b)=>a.name.localeCompare(b.name,'el')).map(r=>[r.name,n(r.hours)]),[['ΓΕΝΙΚΟ ΣΥΝΟΛΟ',n(sum(d.work,'hours'))]],true);

 }
 }
 // Encode each canvas as a JPEG image on an A4 PDF page; offsets are byte-accurate.
 return canvasPdf(pages,W,H,`PAROS-KATOIKIA-${storage?"Storage":"Operations"}-${today}.pdf`);
}
function canvasPdf(pages,W,H,filename){
 const enc=new TextEncoder(), chunks=[], offsets=[0];let pos=0;function add(v){const b=typeof v==='string'?enc.encode(v):v;chunks.push(b);pos+=b.length;}function obj(n,v){offsets[n]=pos;add(`${n} 0 obj\n`);add(v);add('\nendobj\n');}add('%PDF-1.4\n');obj(1,'<< /Type /Catalog /Pages 2 0 R >>');obj(2,`<< /Type /Pages /Count ${pages.length} /Kids [${pages.map((_,i)=>`${3+i*3} 0 R`).join(' ')}] >>`);for(let i=0;i<pages.length;i++){const n=3+i*3;const jpeg=Uint8Array.from(atob(pages[i].toDataURL('image/jpeg',.92).split(',')[1]),c=>c.charCodeAt(0));obj(n,`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Resources << /XObject << /Im0 ${n+1} 0 R >> >> /Contents ${n+2} 0 R >>`);offsets[n+1]=pos;add(`${n+1} 0 obj\n<< /Type /XObject /Subtype /Image /Width ${W} /Height ${H} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\nstream\n`);add(jpeg);add('\nendstream\nendobj\n');const stream='q 595.28 0 0 841.89 0 0 cm /Im0 Do Q\n';obj(n+2,`<< /Length ${stream.length} >>\nstream\n${stream}endstream`);}const start=pos;add(`xref\n0 ${offsets.length}\n0000000000 65535 f \n`);for(const off of offsets.slice(1))add(`${String(off).padStart(10,'0')} 00000 n \n`);add(`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`);return new File(chunks,filename,{type:'application/pdf'});
}

function NotificationCentre({token, technician, language, navigate}) {
 const t=(a,b)=>language==='el'?b:a;
 const [open,setOpen]=useState(true), [checks,setChecks]=useState([]), [jobs,setJobs]=useState([]), [busy,setBusy]=useState(true), [error,setError]=useState(false), [rev,setRev]=useState(0), [read,setRead]=useState([]);
 useEffect(()=>{const c=new AbortController(); async function all(path){let next=API_URL+path;const rows=[],seen=new Set();while(next){const u=new URL(next,API_URL+'/');if(u.origin!==new URL(API_URL).origin||seen.has(u.href))throw Error('Pagination');seen.add(u.href);const r=await apiFetch(u,{headers:{Authorization:`Bearer ${token}`},signal:c.signal});if(!r.ok)throw Error('HTTP '+r.status);const b=await r.json();if(!Array.isArray(b)&&!Array.isArray(b?.results))throw Error('Invalid response');rows.push(...getArray(b));next=b.next;}return rows;}setBusy(true);Promise.allSettled([all('/house-inspections/'),technician?Promise.resolve([]):all('/important-job-reminders/?completed=all')]).then(r=>{if(c.signal.aborted)return;if(r[0].status==='fulfilled')setChecks(r[0].value);if(r[1].status==='fulfilled')setJobs(r[1].value);setError(r.some(x=>x.status==='rejected'));setBusy(false);});return()=>c.abort();},[token,technician,rev]);
 useEffect(()=>{const refresh=()=>setRev(v=>v+1);const timer=setInterval(refresh,120000);window.addEventListener('pk-record-saved',refresh);return()=>{clearInterval(timer);window.removeEventListener('pk-record-saved',refresh);};},[]);
 const [reviewTab,setReviewTab]=useState(false),[reviewBusy,setReviewBusy]=useState(false);
 const reviewed=checks.filter(r=>r.reviewed_at&&r.condition!=='good');
 async function reviewCheck(r,undo=false){setReviewBusy(true);try{const response=await apiFetch(`${API_URL}/house-inspections/${r.id}/${undo?'undo-review':'review'}/`,{method:'POST',headers:{Authorization:`Bearer ${token}`}});if(!response.ok)throw Error(`HTTP ${response.status}`);const updated=await response.json();setChecks(old=>old.map(x=>x.id===updated.id?updated:x));setRev(v=>v+1);toast.success(t(undo?'Review undone':'Check reviewed',undo?'Η αξιολόγηση αναιρέθηκε':'Ο έλεγχος αξιολογήθηκε'));}catch(e){toast.error(t('Review update failed','Η ενημέρωση αξιολόγησης απέτυχε'));}finally{setReviewBusy(false);}}
 const problems=checks.filter(r=>['attention','urgent'].includes(r.condition)&&!r.reviewed_at).sort((a,b)=>Number(b.condition==='urgent')-Number(a.condition==='urgent')||new Date(b.inspection_date)-new Date(a.inspection_date));
 const level=j=>JOB_LEVELS.find(l=>l.key===j.importance)||JOB_LEVELS[4];const urgent=jobs.filter(j=>!j.completed).sort((a,b)=>level(b).score-level(a).score||String(a.deadline).localeCompare(String(b.deadline))||a.id-b.id).slice(0,10);
 const items=[...problems.map(r=>({id:'c'+r.id,title:`${r.house_name||tr('Villa')+' #'+r.house} — ${tr(r.condition==='urgent'?'Urgent issue':'Needs attention')}`,detail:`${dateTimeLabel(new Date(r.inspection_date))}\n${tr('Checked by')}: ${r.checked_by||'—'}\n${tr('Notes')}: ${r.notes||'—'}`,record:r,page:'houseChecks'})),...urgent.map(j=>({id:`j${j.id}:${j.importance}:${j.deadline}`,title:`${j.customer_name} — ${tr(level(j).label)}`,detail:`${j.description}\n${tr('Deadline')}: ${dateLabel(j.deadline)}\n${tr('Recommended start')}: ${dateLabel(j.recommended_start_date)}\n${tr('Time remaining')}: ${j.days_remaining} ${tr('days')}`,page:'importantJobs'}))];
 const unread=items.filter(i=>i.record||!read.includes(i.id)).length;const report=()=>['PAROS KATOIKIA','Ημερήσια αναφορά — '+getTodayLocalDate(),...(!technician?['01. Προγραμματισμένες εργασίες ('+urgent.length+')',...urgent.map(j=>`${j.customer_name||'—'} — ${j.description||'—'}\nΠροθεσμία: ${j.deadline||'—'} | Διάρκεια: ${j.procedure_days??'—'} ημέρες | Έναρξη: ${j.recommended_start_date||'—'}`)]:[]),(technician?'01':'02')+'. Ευρήματα ελέγχων ('+problems.length+')',...problems.map(p=>`${p.house_name||'Κατοικία #'+p.house} — ${p.condition==='urgent'?'Επείγον πρόβλημα':'Χρειάζεται προσοχή'}\n${new Date(p.inspection_date).toLocaleString('el-GR',{timeZone:'Europe/Athens'})} | Ελεγκτής: ${p.checked_by||'—'}\n${p.notes||'—'}`)].join('\n\n');
 async function copy(){try{await navigator.clipboard.writeText(report());toast.success(t('Report copied','Η αναφορά αντιγράφηκε'));}catch{toast.error(t('Copy failed. Export instead.','Η αντιγραφή απέτυχε. Χρησιμοποιήστε την εξαγωγή.'));}}
 const [sharing,setSharing]=useState(false);
 const athensDay=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Athens',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
 const [reportDay,setReportDay]=useState(athensDay),[daily,setDaily]=useState(null),[dailyError,setDailyError]=useState(false);
 useEffect(()=>{if(technician||!open)return;const c=new AbortController();setDaily(null);setDailyError(false);apiFetch(`${API_URL}/work-entries/daily-report/?date=${encodeURIComponent(reportDay)}`,{headers:{Authorization:`Bearer ${token}`},signal:c.signal}).then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json();}).then(v=>{if(!c.signal.aborted)setDaily(v);}).catch(e=>{if(!c.signal.aborted)setDailyError(true);});return()=>c.abort();},[token,technician,open,reportDay,rev]);
 const dailyReady=technician||(!dailyError&&daily?.day===reportDay);
 const greeting='Καλησπέρα σας, κ. Κουμούτση. Σας αποστέλλω την ημερήσια αναφορά με τις εργασίες προτεραιότητας, τα προβλήματα κατοικιών προς αξιολόγηση και τις εργασίες του προσωπικού.';
 function makePdf(){if(!dailyReady)throw Error("Daily report not ready");return saveOperationsPdf({problems,urgent,technician,language,level,daily});}
 function downloadFile(file){const url=URL.createObjectURL(file);const a=document.createElement('a');a.href=url;a.download=file.name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);}
 function download(){try{downloadFile(makePdf());}catch(e){console.error(e);toast.error(t('PDF export failed','Η εξαγωγή PDF απέτυχε'));}}
 async function sharePdf(){setSharing(true);try{const file=makePdf();const payload={files:[file],text:greeting};if(navigator.share&&navigator.canShare?.(payload)){try{await navigator.share(payload);return;}catch(e){if(e.name==='AbortError')return;}}
 downloadFile(file);window.open('https://wa.me/?text='+encodeURIComponent(greeting),'_blank','noopener,noreferrer');toast.info(t('PDF downloaded. Attach it in WhatsApp before sending.','Το PDF αποθηκεύτηκε. Επισυνάψτε το στο WhatsApp πριν την αποστολή.'));}catch(e){console.error(e);toast.error(t('Sharing failed. Download the PDF instead.','Η κοινοποίηση απέτυχε. Κατεβάστε το PDF.'));}finally{setSharing(false);}}

 return <div className="pk-notify"><button className="icon-button pk-notify-bell" aria-label={t('Notifications','Ειδοποιήσεις')+' '+unread} aria-expanded={open} onClick={()=>{setOpen(!open);if(!open)setRev(v=>v+1);}}><Bell size={22}/>{unread>0&&<span className="pk-notify-count">{unread}</span>}</button>{open&&<section className="pk-notify-panel"><div className="pk-notify-tools"><h2>{t('Notifications','Ειδοποιήσεις')}</h2><button onClick={()=>setRev(v=>v+1)}>{tr('Refresh')}</button><button onClick={()=>setOpen(false)} aria-label={t('Close','Κλείσιμο')}><X size={20}/></button></div><div className="pk-notify-tools" style={{paddingBottom:8,borderBottom:'1px solid #cddfdb'}}>{!technician&&<div style={{flexBasis:'100%'}}><label>{t('Activity date','Ημερομηνία απολογισμού')} <input type="date" value={reportDay} max={athensDay()} onChange={e=>{if(e.target.value){setDaily(null);setReportDay(e.target.value);}}}/></label>{!dailyReady&&<p>{dailyError?t('Daily report failed. Refresh to retry.','Αποτυχία απολογισμού. Ανανεώστε για επανάληψη.'):t('Loading daily report…','Φόρτωση απολογισμού…')}</p>}</div>}<button style={{background:'#16834b',color:'white',fontWeight:700,flexBasis:'100%'}} disabled={busy||error||sharing||reviewBusy||!dailyReady} onClick={sharePdf}>{sharing?t('Preparing…','Προετοιμασία…'):t('Share PDF via WhatsApp','Αποστολή PDF μέσω WhatsApp')}</button><button disabled={busy||error||sharing||reviewBusy||!dailyReady} onClick={download}>{t('Download PDF report','Λήψη αναφοράς PDF')}</button><button disabled={busy||error||sharing||reviewBusy} onClick={copy}>{t('Copy report','Αντιγραφή αναφοράς')}</button></div><p>{tr('House Checks')}: {problems.length}{!technician&&` · ${tr('Jobs')}: ${urgent.length}`}</p><button onClick={()=>setRead(items.map(i=>i.id))}>{t('Mark all as read','Όλα ως αναγνωσμένα')}</button>{busy&&<p>{t('Refreshing…','Ανανέωση…')}</p>}{error&&<p className="error-banner">{t('Incomplete data. Refresh before exporting.','Ελλιπή δεδομένα. Ανανεώστε πριν την εξαγωγή.')}</p>}{!technician&&<div className="pk-notify-tools"><button aria-pressed={!reviewTab} onClick={()=>setReviewTab(false)}>{t('Active','Ενεργά')} ({items.length})</button><button aria-pressed={reviewTab} onClick={()=>setReviewTab(true)}>{t('Reviewed','Αξιολογημένα')} ({reviewed.length})</button></div>}<div className="pk-notify-list">{reviewTab&&!technician?reviewed.map(r=><article key={r.id} className="pk-notify-item"><strong>{r.house_name} — {tr(r.condition==='urgent'?'Urgent issue':'Needs attention')}</strong><p style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{r.notes||'—'}</p><p>{t('Reviewed by','Αξιολογήθηκε από')}: {r.reviewed_by} · {dateTimeLabel(new Date(r.reviewed_at))}</p><VisitMediaHistory record={r}/><button disabled={reviewBusy||busy} onClick={()=>reviewCheck(r,true)}>{t('Undo review','Αναίρεση αξιολόγησης')}</button></article>):items.map(i=><article key={i.id} className={'pk-notify-item '+(!read.includes(i.id)?'unread':'')}><strong>{i.title}</strong><p style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{i.detail}</p>{i.record&&<VisitMediaHistory record={i.record}/>} {i.record&&!technician&&<button disabled={reviewBusy||busy} onClick={()=>reviewCheck(i.record)}>{t('Mark reviewed','Αξιολογήθηκε')}</button>}<button onClick={()=>{setRead(v=>[...v,i.id]);navigate(i.page);setOpen(false);}}>{tr(i.record?'House Checks':'Important Jobs')} →</button></article>)}{!busy&&!error&&!(reviewTab?reviewed:items).length&&<p>{t('No active notifications','Δεν υπάρχουν ενεργές ειδοποιήσεις')}</p>}</div></section>}</div>;
}

function ProjectionBaselinePage({apiRequest,onPrivateEntrance}) {
  const currentYear = Number(getTodayLocalDate().slice(0,4));
  const [year,setYear] = useState(currentYear);
  const [baseline,setBaseline] = useState(null);
  const [error,setError] = useState('');
  const [refresh,setRefresh] = useState(0);
  const t = (en,el) => uiLanguage === 'el' ? el : en;
  useEffect(()=>{
    let live=true;
    setBaseline(null);setError('');
    if(year===2000) return;
    apiRequest(`/projections/baseline/?year=${year}`).then(v=>{if(live)setBaseline(v);}).catch(e=>{if(live)setError(e.message);});
    return ()=>{live=false;};
  },[year,refresh]);
  const labels = {work_revenue:t('Work charges','Χρεώσεις εργασιών'),program_revenue:t('Monthly contracts','Μηνιαία συμβόλαια'),material_revenue:t('Material sales','Πωλήσεις υλικών'),employee_cost:t('Employee costs','Κόστος προσωπικού'),company_invoice_cost:t('Company invoices','Εταιρικά παραστατικά'),fuel_cost:t('Fuel','Καύσιμα'),ika_cost:'IKA',gift_cost:t('Employee gifts','Δώρα προσωπικού'),department_cost:t('Department expenses','Έξοδα τμημάτων')};
  return <section className="panel" style={{display:'grid',gap:20}}>
    <div><h2>{t('Financial planning & projections','Οικονομικός προγραμματισμός & προβλέψεις')}</h2><p>{t('Stage 1 · Historical financial baseline','Στάδιο 1 · Ιστορικά οικονομικά στοιχεία')}</p></div>
    <div style={{display:'flex',gap:12,alignItems:'center',flexWrap:'wrap'}}><label>{t('Reference year','Έτος αναφοράς')} <select value={year} onChange={e=>setYear(Number(e.target.value))}>{Array.from({length:currentYear-1999},(_,i)=>currentYear-i).map(y=><option key={y}>{y}</option>)}</select></label><button type="button" className="refresh-button" onClick={e=>{e.preventDefault();e.stopPropagation();if(Number(year)===2000){onPrivateEntrance();return;}setRefresh(v=>v+1);}}><RefreshCw size={16}/> {tr('Refresh')}</button></div>
    {year===2000 ? null : error ? <p role="alert" style={{color:'#b91c1c'}}>{error}</p> : !baseline || baseline.year!==year ? <p>{tr('Loading records from Django...')}</p> : <>
      <p>{t('Recorded through','Καταχωρήσεις έως')} {baseline.cutoff}. {!baseline.complete_year && t('Incomplete year: future months are excluded, not estimated.','Μη ολοκληρωμένο έτος: οι μελλοντικοί μήνες εξαιρούνται, δεν εκτιμώνται.')}</p>
      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(150px,1fr))',gap:12}}>{[['revenue',t('Revenue','Έσοδα')],['costs',t('Expenses','Έξοδα')],['profit',t('Operating result','Λειτουργικό αποτέλεσμα')]].map(([k,label])=><div key={k} style={{padding:18,border:'1px solid #dce8e7',borderRadius:12}}><div>{label}</div><strong style={{fontSize:24,color:k==='profit'&&baseline.annual[k]<0?'#b91c1c':'#164e52'}}>{money(baseline.annual[k])}</strong></div>)}</div>
      <div style={{height:300,minWidth:0}}><ResponsiveContainer width="100%" height="100%"><BarChart data={baseline.months.filter(r=>r.status!=='future').map(r=>({...r,month:r.month.slice(5)}))}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="month"/><YAxis/><Tooltip/><Legend/><Bar dataKey="revenue" name={t('Revenue','Έσοδα')} fill="#187c80"/><Bar dataKey="costs" name={t('Expenses','Έξοδα')} fill="#d5a45b"/><Bar dataKey="profit" name={t('Operating result','Λειτουργικό αποτέλεσμα')} fill="#64748b"/></BarChart></ResponsiveContainer></div>
      <div style={{overflowX:'auto'}}><table style={{width:'100%',borderCollapse:'collapse'}}><thead><tr><th style={{textAlign:'left'}}>{t('Financial category','Οικονομική κατηγορία')}</th><th style={{textAlign:'right'}}>{year}</th></tr></thead><tbody>{Object.entries(labels).map(([k,label])=><tr key={k}><td style={{padding:10,borderBottom:'1px solid #e2e8f0'}}>{label}</td><td style={{textAlign:'right'}}>{money(baseline.annual[k])}</td></tr>)}</tbody></table></div>
      <div style={{overflowX:'auto'}}><table style={{width:'100%',borderCollapse:'collapse',whiteSpace:'nowrap'}}><thead><tr>{[t('Month','Μήνας'),t('Status','Κατάσταση'),t('Revenue','Έσοδα'),t('Expenses','Έξοδα'),t('Operating result','Λειτουργικό αποτέλεσμα')].map(h=><th key={h} style={{padding:8,textAlign:'left'}}>{h}</th>)}</tr></thead><tbody>{baseline.months.map(r=><tr key={r.month}><td style={{padding:8}}>{r.month}</td><td>{r.status==='future'?t('Not recorded','Μελλοντικός'):r.status==='partial'?t('Partial','Μερικός'):t('Elapsed','Παρελθών')}</td>{['revenue','costs','profit'].map(k=><td key={k} style={{padding:8,textAlign:'right',borderBottom:'1px solid #e2e8f0'}}>{r.status==='future'?'—':money(r[k])}</td>)}</tr>)}</tbody></table></div>
      <p style={{fontSize:13,color:'#52686c'}}>{t('Read-only. Operating result follows the business overview; it is not statutory after-tax profit. Historical contracts use recorded program prices. Stock purchases are included in company invoices, not deducted again.','Μόνο ανάγνωση. Το λειτουργικό αποτέλεσμα ακολουθεί την επιχειρησιακή επισκόπηση και δεν αποτελεί λογιστικό κέρδος μετά φόρων. Τα συμβόλαια χρησιμοποιούν τις καταχωρημένες τιμές προγραμμάτων. Οι αγορές αποθήκης περιλαμβάνονται στα εταιρικά παραστατικά και δεν αφαιρούνται δεύτερη φορά.')}</p>
    </>}
  </section>;
}

function attendanceWorkedWage(records, employee) {
  const recordedHourly=records.some(r=>r.salary_type==="hourly");
  const recordedDaily=records.some(r=>r.salary_type==="daily");
  const hasHourly=recordedHourly||employee?.salary_type==="hourly";
  const hasDaily=recordedDaily||employee?.salary_type==="daily";
  if(!hasHourly&&!hasDaily)return null;
  const present=records.filter(r=>r.status==="present");
  const hundredthHours=present.filter(r=>r.salary_type==="hourly")
    .reduce((sum,r)=>sum+Math.round(Number(r.hours||0)*100),0);
  // Daily and monthly attendance both use the same present/absent status.
  // For a currently daily-paid employee, include older monthly-status
  // attendance as days worked; hourly entries remain separate.
  const days=present.filter(r=>r.salary_type==="daily"||
    (employee?.salary_type==="daily"&&r.salary_type==="monthly")).length;
  const rate=value=>value==null||value===""||!Number.isFinite(Number(value))||Number(value)<0?null:Math.round(Number(value)*100);
  const hourlyRate=hasHourly?rate(employee?.hourly_rate):null;
  const dailyRate=hasDaily?rate(employee?.daily_rate):null;
  // Older status-only attendance cannot supply missing hourly hours.
  const typeMismatch=records.length>0&&!recordedHourly&&!recordedDaily&&employee?.salary_type!=="daily";
  const hourlyAmount=hasHourly?(typeMismatch||hourlyRate===null?null:Math.round(hundredthHours*hourlyRate/100)):0;
  const dailyAmount=hasDaily?(typeMismatch||dailyRate===null?null:days*dailyRate):0;
  const amount=hourlyAmount===null||dailyAmount===null?null:hourlyAmount+dailyAmount;
  return {hasHourly,hasDaily,hours:hundredthHours/100,days,hourlyRate,dailyRate,hourlyAmount,dailyAmount,amount,typeMismatch,hasRecords:records.length>0};
}

function AttendanceEmployeeDetails({group,employee,month,days,onClose}) {
  const t=(en,el)=>uiLanguage==='el'?el:en;
  const locale=uiLanguage==='el'?'el-GR':'en-GB';
  const dialog=useRef(null);
  useEffect(()=>{
    const node=dialog.current;
    if(node&&!node.open)node.showModal();
    return()=>{if(node?.open)node.close();};
  },[]);
  const records=group.records;
  const statuses=[
    ['present',t('Present','Παρουσίες'),'bg-emerald-50 text-emerald-800'],
    ['absent',t('Absent','Απουσίες'),'bg-rose-50 text-rose-800'],
    ['leave',t('Annual leave','Άδεια'),'bg-amber-50 text-amber-800'],
    ['sick',t('Sick leave','Αναρρωτική άδεια'),'bg-orange-50 text-orange-800'],
    ['off',t('Day off','Ρεπό'),'bg-sky-50 text-sky-800'],
  ];
  const byDate=new Map(records.map(r=>[r.date,r]));
  const wage=attendanceWorkedWage(records,employee);
  const workedHours=records.filter(r=>r.status==='present'&&r.salary_type==='hourly').reduce((sum,r)=>sum+Number(r.hours||0),0);
  const stats=[...statuses.map(([key,label,style])=>[label,records.filter(r=>r.status===key).length,style]),
    [t('Hours worked','Ώρες εργασίας'),workedHours.toFixed(2),'bg-teal-50 text-teal-800']];
  const monthLabel=new Date(month+'-01T12:00:00').toLocaleDateString(locale,{month:'long',year:'numeric'});
  const close=()=>onClose();
  return <dialog ref={dialog} aria-labelledby="attendance-employee-heading" className="fixed inset-0 m-auto max-h-[95vh] w-[95vw] max-w-[1000px] overflow-hidden rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-900/50" onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===e.currentTarget)close();}}>
    <div className="flex max-h-[95vh] flex-col">
      <header className="flex shrink-0 items-center gap-3 border-b border-teal-100 bg-teal-50 px-4 py-4 sm:px-6">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-teal-700 text-lg font-bold text-white">{String(group.name||'?').slice(0,1).toUpperCase()}</span>
        <div className="min-w-0 flex-1"><p className="text-xs font-semibold text-teal-700">{t('Monthly attendance','Μηνιαίο παρουσιολόγιο')} · {monthLabel}</p><h2 id="attendance-employee-heading" className="break-words text-xl font-bold sm:text-2xl">{group.name}</h2></div>
        <button type="button" autoFocus aria-label={t('Close','Κλείσιμο')} onClick={close} className="rounded-lg border border-teal-200 bg-white p-2 text-teal-800 hover:bg-teal-100"><X size={20}/></button>
      </header>
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4 sm:p-6">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {stats.map(([label,value,style])=><div key={label} className={'rounded-xl p-3 '+style}><p className="text-xs font-semibold">{label}</p><p className="mt-1 text-2xl font-bold tabular-nums">{value}</p></div>)}
        </div>
        {wage&&<div className="overflow-hidden rounded-xl border border-teal-200">
          <div className="flex flex-wrap items-center justify-between gap-2 bg-teal-50 px-4 py-3"><h3 className="text-sm font-bold text-teal-900">{t('Amount owed','Ποσό οφειλής')}</h3><span className="text-xl font-bold tabular-nums text-teal-900">{wage.amount===null?'—':money(wage.amount/100)}</span></div>
          <div className="divide-y divide-slate-100 px-4 text-sm">
            {wage.hasHourly&&<div className="flex flex-wrap justify-between gap-2 py-3"><span>{wage.hours.toFixed(2)} {t('hours','ώρες')} × {wage.hourlyRate===null?'—':money(wage.hourlyRate/100)}</span><strong>{wage.hourlyAmount===null?'—':money(wage.hourlyAmount/100)}</strong></div>}
            {wage.hasDaily&&<div className="flex flex-wrap justify-between gap-2 py-3"><span>{wage.days} {t('days','ημέρες')} × {wage.dailyRate===null?'—':money(wage.dailyRate/100)}</span><strong>{wage.dailyAmount===null?'—':money(wage.dailyAmount/100)}</strong></div>}
          </div>
          {wage.amount===null&&<p className="bg-amber-50 px-4 py-3 text-xs text-amber-800">{t('Check wage rates or attendance classifications.','Ελέγξτε τις αμοιβές ή τον τύπο παρουσιολογίου.')}</p>}
        </div>}
        <div>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h3 className="font-bold">{t('Daily attendance details','Αναλυτικές ημερήσιες παρουσίες')}</h3><span className="text-xs font-medium text-slate-500">{records.length} / {days} {t('days recorded','καταχωρημένες ημέρες')}</span></div>
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-sm"><thead className="bg-slate-100 text-xs font-semibold text-slate-600"><tr><th className="px-3 py-3 text-left">{t('Date','Ημερομηνία')}</th><th className="px-3 py-3 text-left">{t('Status','Κατάσταση')}</th><th className="px-3 py-3 text-right">{t('Hours','Ώρες')}</th><th className="px-3 py-3 text-left">{t('Notes','Σημειώσεις')}</th></tr></thead>
              <tbody className="divide-y divide-slate-100">{Array.from({length:days},(_,i)=>{
                const date=month+'-'+String(i+1).padStart(2,'0');
                const r=byDate.get(date);
                const status=statuses.find(([key])=>key===r?.status);
                const dateObject=new Date(date+'T12:00:00');
                return <tr key={date} className="even:bg-slate-50 hover:bg-teal-50/50">
                  <th scope="row" className="whitespace-nowrap px-3 py-3 text-left font-semibold">{dateObject.toLocaleDateString(locale,{day:'2-digit',month:'2-digit'})}<span className="block text-xs font-normal text-slate-500">{dateObject.toLocaleDateString(locale,{weekday:'long'})}</span></th>
                  <td className="px-3 py-3"><span className={'inline-block whitespace-nowrap rounded-lg px-2 py-1 text-xs font-semibold '+(status?.[2]||'bg-slate-100 text-slate-500')}>{status?.[1]||t('Not recorded','Χωρίς καταχώρηση')}</span></td>
                  <td className="px-3 py-3 text-right tabular-nums">{r?.salary_type==='hourly'&&r.status==='present'&&r.hours!=null?Number(r.hours).toFixed(2):'—'}</td>
                  <td className="min-w-[110px] whitespace-pre-wrap break-words px-3 py-3 text-slate-600">{r?.notes||'—'}</td>
                </tr>;
              })}</tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">{t('Days without a record are not counted as absences.','Οι ημέρες χωρίς καταχώρηση δεν υπολογίζονται ως απουσίες.')}</p>
        </div>
      </div>
    </div>
  </dialog>;
}

function AttendanceWorkspace({apiRequest,employees=[]}) {
  const t=(en,el)=>uiLanguage==='el'?el:en;
  const [day,setDay]=useState(getTodayLocalDate());
  const [month,setMonth]=useState(getTodayLocalDate().slice(0,7));
  const [tab,setTab]=useState('daily');
  const [salaryQuery,setSalaryQuery]=useState(''),[hourlyQuery,setHourlyQuery]=useState('');
  const [query,setQuery]=useState(''),[pageSize,setPageSize]=useState(10),[page,setPage]=useState(1),[sort,setSort]=useState('name'),[descending,setDescending]=useState(false);
  useEffect(()=>{setPage(1);},[query,pageSize,month,sort,descending]);
  const [standardHours,setStandardHours]=useState(()=>{try{return localStorage.getItem('pk_attendance_standard_hours')==='8'?'8':'6';}catch{return '6';}});
  useEffect(()=>{try{localStorage.setItem('pk_attendance_standard_hours',standardHours);}catch{}},[standardHours]);
  const fillHourly=()=>{setDirty(true);setNotice('');setRows(old=>old.map(r=>r.salary_type==='hourly'&&!r.status&&!r.attendance?{...r,status:'present',hours:standardHours}:r));};
  const [rows,setRows]=useState([]),[history,setHistory]=useState(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[dirty,setDirty]=useState(false),[ready,setReady]=useState(false);
  const [detailEmployeeId,setDetailEmployeeId]=useState(null);
  useEffect(()=>{setDetailEmployeeId(null);},[tab,month]);
  const statuses=[['present',t('Present','Παρών')],['absent',t('Absent','Απών')],['leave',t('Annual leave','Άδεια')],['sick',t('Sick leave','Αναρρωτική άδεια')],['off',t('Day off','Ρεπό')]];
  const field='mt-1 block w-full min-w-0 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm font-medium text-slate-800 shadow-sm transition focus:border-teal-500 focus:outline-none focus:ring-4 focus:ring-teal-500/10 disabled:bg-slate-100 disabled:text-slate-400';
  const normalize=result=>result.entries.map(r=>({...r,status:r.attendance?.status||'',hours:r.attendance?.hours??(Number(r.suggested_hours)>0?r.suggested_hours:''),notes:r.attendance?.notes||''}));
  useEffect(()=>{let alive=true;setBusy(true);setReady(false);setError('');setNotice('');setDirty(false);setRows([]);setHistory(null);apiRequest(tab==='daily'?`/employees/attendance/?date=${day}`:`/employees/attendance-month/?month=${month}`).then(result=>{if(!alive)return;if(tab==='daily')setRows(normalize(result));else setHistory(result);setReady(true);}).catch(e=>{if(alive)setError(e.message);}).finally(()=>{if(alive)setBusy(false);});return()=>{alive=false;};},[day,month,tab]);
  const change=(id,patch)=>{setDirty(true);setNotice('');setRows(old=>old.map(r=>r.employee===id?{...r,...patch}:r));};
  const navigate=fn=>{if(!dirty||window.confirm(t('Discard unsaved attendance changes?','Απόρριψη μη αποθηκευμένων αλλαγών;')))fn();};
  useEffect(()=>{if(!dirty)return;const warn=e=>{e.preventDefault();e.returnValue='';};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn);},[dirty]);
  async function save(e){e.preventDefault();if(busy||!ready)return;const entries=rows.filter(r=>r.status).map(r=>({employee:r.employee,status:r.status,hours:r.salary_type==='hourly'&&r.status==='present'?r.hours:null,notes:r.notes}));if(!entries.length)return;const invalid=entries.find(r=>r.status==='present'&&rows.find(v=>v.employee===r.employee)?.salary_type==='hourly'&&(!Number.isFinite(Number(r.hours))||Number(r.hours)<0.01||Number(r.hours)>24||Math.abs(Number(r.hours)*100-Math.round(Number(r.hours)*100))>0.000001));if(invalid){setSalaryQuery('');setHourlyQuery('');setError(t('Enter valid hours (0.01–24, up to two decimals) for ','Συμπληρώστε έγκυρες ώρες (0,01–24, έως δύο δεκαδικά) για ')+rows.find(r=>r.employee===invalid.employee)?.employee_name);return;}setBusy(true);setError('');setNotice('');try{const result=await apiRequest('/employees/attendance/',{method:'POST',body:JSON.stringify({date:day,entries})});setRows(normalize(result));setDirty(false);setNotice(t('Attendance saved successfully.','Το παρουσιολόγιο αποθηκεύτηκε επιτυχώς.'));try{const fresh=await apiRequest(`/employees/attendance/?date=${day}`);setRows(normalize(fresh));}catch(refreshError){setError(t('Saved successfully, but refreshing failed.','Η αποθήκευση ολοκληρώθηκε, αλλά η ανανέωση απέτυχε.')+' '+refreshError.message);}}catch(e){setError(e.message);}finally{setBusy(false);}}
  const groups=[...new Set((history?.entries||[]).map(r=>r.employee))].map(id=>{const records=history.entries.filter(r=>r.employee===id);return {id,name:records[0].employee_name,records};});
  const totals=groups.map(g=>({id:g.id,name:g.name,...Object.fromEntries(statuses.map(([key])=>[key,g.records.filter(r=>r.status===key).length])),hours:g.records.filter(r=>r.salary_type==='hourly'&&r.status==='present').reduce((sum,r)=>sum+Number(r.hours||0),0),hourly:g.records.some(r=>r.salary_type==='hourly')}));
  const employeeMap=new Map(employees.map(e=>[String(e.id),e]));
  // Start with everyone who has attendance, then add active hourly/daily
  // employees who have no saved records in the selected month.
  const wageGroups=new Map(groups.map(g=>[String(g.id),g]));
  for(const employee of employees){
    const id=String(employee.id);
    if(employee.is_active!==false&&["hourly","daily"].includes(employee.salary_type)&&
      (!employee.hire_date||employee.hire_date.slice(0,7)<=month)&&!wageGroups.has(id)){
      wageGroups.set(id,{id:employee.id,name:employee.full_name||employee.name||[employee.first_name,employee.last_name].filter(Boolean).join(" "),records:[]});
    }
  }
  const detailGroup=detailEmployeeId===null?null:wageGroups.get(String(detailEmployeeId));
  const openDetails=id=>setDetailEmployeeId(id);
  const wages=[...wageGroups.values()].map(g=>({id:g.id,name:g.name,...attendanceWorkedWage(g.records,employeeMap.get(String(g.id)))}))
    .filter(r=>r.hasHourly||r.hasDaily)
    .sort((a,b)=>a.name.localeCompare(b.name,uiLanguage==="el"?"el":"en",{sensitivity:"base"}));
  const wagesComplete=wages.every(r=>r.amount!==null);
  const wagesTotal=wages.reduce((sum,r)=>sum+(r.amount??0),0);
  const fold=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase().trim();
  const [hourlyWageQuery,setHourlyWageQuery]=useState('');
  const [dailyWageQuery,setDailyWageQuery]=useState('');
  const hourlyWages=wages.filter(r=>r.hasHourly);
  const dailyWages=wages.filter(r=>r.hasDaily);
  const hourlyWagePagination=usePricingPagination(hourlyWages.filter(r=>fold(r.name).includes(fold(hourlyWageQuery))));
  const dailyWagePagination=usePricingPagination(dailyWages.filter(r=>fold(r.name).includes(fold(dailyWageQuery))));
  useEffect(()=>{hourlyWagePagination.resetPage();dailyWagePagination.resetPage();},[month]);
  const groupRows=hourly=>rows.filter(r=>(r.salary_type==='hourly')===hourly);
  const visibleDaily=hourly=>groupRows(hourly).filter(r=>fold(r.employee_name).includes(fold(hourly?hourlyQuery:salaryQuery)));
  const filteredTotals=totals.filter(r=>fold(r.name).includes(fold(query))).sort((a,b)=>{const d=sort==='name'?a.name.localeCompare(b.name,uiLanguage==='el'?'el':'en',{sensitivity:'base'}):Number(a[sort]||0)-Number(b[sort]||0);return (descending?-d:d)||a.name.localeCompare(b.name);});
  const pageCount=Math.max(1,Math.ceil(filteredTotals.length/pageSize)),currentPage=Math.min(page,pageCount);
  const visibleTotals=filteredTotals.slice((currentPage-1)*pageSize,currentPage*pageSize);
  const visibleGroups=visibleTotals.map(r=>groups.find(g=>g.id===r.id));
  const sortBy=key=>{if(sort===key)setDescending(v=>!v);else{setSort(key);setDescending(key!=='name');}};
  const sortHeading=(key,label)=><button type="button" onClick={()=>sortBy(key)} className="inline-flex items-center gap-1 rounded-md py-1 font-semibold hover:text-teal-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-600">{label}<span aria-hidden="true" className={sort===key?'text-teal-700':'text-slate-400'}>{sort===key?(descending?'↓':'↑'):'↕'}</span></button>;
  const pager=()=> <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600"><span>{t('Showing','Εμφάνιση')} {filteredTotals.length?(currentPage-1)*pageSize+1:0}–{Math.min(currentPage*pageSize,filteredTotals.length)} / {filteredTotals.length} {t('employees','εργαζόμενοι')}</span><div className="flex items-center gap-2"><button type="button" disabled={currentPage===1} onClick={()=>setPage(currentPage-1)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 font-semibold hover:bg-teal-50 disabled:opacity-40">‹ {t('Previous','Προηγούμενη')}</button><span className="font-semibold tabular-nums">{currentPage} / {pageCount}</span><button type="button" disabled={currentPage===pageCount} onClick={()=>setPage(currentPage+1)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 font-semibold hover:bg-teal-50 disabled:opacity-40">{t('Next','Επόμενη')} ›</button></div></div>;
  const sumTotal=key=>totals.reduce((sum,r)=>sum+(Number(r[key])||0),0);
  const hours=rows.filter(r=>r.salary_type==='hourly'&&r.status==='present').reduce((s,r)=>s+(Number(r.hours)||0),0);
  return <section className="space-y-5 rounded-3xl bg-slate-50 p-2 sm:p-5"><div className="rounded-2xl border border-teal-100 bg-white p-5 shadow-sm sm:p-7"><div className="flex flex-wrap items-center justify-between gap-4"><div><div className="mb-2 inline-flex items-center gap-2 rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-teal-800"><CheckCircle2 size={14}/>{t("Team management","Διαχείριση προσωπικού")}</div><h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">{t('Employee Attendance','Παρουσιολόγιο')}</h1><p className="mt-1 text-sm text-slate-500">{t('Daily presence and actual working hours','Ημερήσια παρουσία και πραγματικές ώρες εργασίας')}</p></div><div className="flex gap-1 rounded-xl bg-slate-100 p-1">{[['daily',t('Daily','Ημερήσιο')],['monthly',t('Monthly','Μηνιαίο')]].map(([v,l])=><button key={v} disabled={busy} type="button" className={`rounded-lg px-4 py-2 text-sm font-semibold transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-600 ${tab===v?'bg-white text-teal-800 shadow-sm':'text-slate-500 hover:text-slate-900'} disabled:opacity-50`} onClick={()=>navigate(()=>setTab(v))}>{l}</button>)}</div></div></div>
  {error&&<p role="alert" className="rounded-xl bg-red-50 p-4 text-red-800">{error}</p>}{notice&&<div role="status" className="fixed bottom-5 right-4 z-50 flex max-w-[90vw] items-center gap-3 rounded-2xl border border-emerald-200 bg-white p-4 text-emerald-800 shadow-xl"><CheckCircle2 size={26}/><div><strong className="block text-sm">{notice}</strong><span className="text-xs text-slate-500">{day}</span></div><button type="button" className="ml-3 rounded-lg px-2 py-1 text-slate-500 hover:bg-slate-100" onClick={()=>setNotice('')} aria-label={t('Dismiss','Κλείσιμο')}>×</button></div>}
  {tab==='daily'?<form onSubmit={save} className="space-y-4"><fieldset disabled={busy} className="space-y-4"><div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"><label className="block max-w-xs text-sm font-semibold">{t('Date','Ημερομηνία')}<input className={field} type="date" required value={day} onChange={e=>{if(e.target.value)navigate(()=>setDay(e.target.value));}}/></label></div><div className="grid grid-cols-2 gap-3 md:grid-cols-4">{[[t('Present','Παρόντες'),rows.filter(r=>r.status==='present').length],[t('Absent','Απόντες'),rows.filter(r=>r.status==='absent').length],[t('Not recorded','Εκκρεμούν'),rows.filter(r=>!r.status).length],[t('Hourly work','Ώρες εργασίας'),hours.toFixed(2)]].map(([l,v],i)=><div key={l} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"><span className={`mb-3 inline-block h-2 w-8 rounded-full ${["bg-emerald-500","bg-rose-500","bg-amber-400","bg-sky-500"][i]}`}/><p className="text-xs font-semibold text-slate-500">{l}</p><strong className="mt-1 block text-3xl font-bold tabular-nums tracking-tight text-slate-900">{v}</strong></div>)}</div>
  {[false,true].map(hourly=><div key={String(hourly)} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"><div className="mb-3 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4"><h2 className="text-base font-bold tracking-tight text-slate-900">{hourly?t('Hourly employees','Ωρομίσθιοι'):t('Salaried employees','Μισθωτοί / ημερομίσθιοι')}</h2>{hourly&&<div className="flex flex-wrap items-end gap-2"><label className="text-xs font-semibold text-slate-600">{t('Standard working hours','Τυπικές ώρες εργασίας')}<select className={field} value={standardHours} onChange={e=>setStandardHours(e.target.value)}><option value="6">6 h</option><option value="8">8 h</option></select></label><button type="button" disabled={!ready||!rows.some(r=>r.salary_type==='hourly'&&!r.status&&!r.attendance)} className="rounded-xl border border-teal-200 bg-teal-50 px-3 py-2.5 text-xs font-semibold text-teal-800 transition hover:bg-teal-100 disabled:opacity-50" onClick={fillHourly}>{t('Fill remaining hourly employees','Συμπλήρωση υπολοίπων ωρομισθίων')} · {standardHours} h</button></div>}{!hourly&&<button type="button" className="rounded-xl border border-teal-200 bg-teal-50 px-3 py-2 text-xs font-semibold text-teal-800 transition hover:bg-teal-100" onClick={()=>{setDirty(true);setRows(old=>old.map(r=>r.salary_type!=='hourly'&&!r.status?{...r,status:'present'}:r));}}>{t('Mark remaining employees present','Δήλωση παρουσίας υπολοίπων')}</button>}</div><div className="flex flex-wrap items-end gap-3 mb-4 rounded-xl border border-slate-200 bg-slate-50 p-3"><label className="min-w-0 flex-1 text-xs font-semibold text-slate-600">{hourly?t('Search hourly employees','Αναζήτηση ωρομισθίων'):t('Search salaried employees','Αναζήτηση μισθωτών')}<div className="relative"><input type="search" className={field} placeholder={t('Search by employee name…','Αναζήτηση ονόματος εργαζομένου…')} value={(hourly?hourlyQuery:salaryQuery)} onChange={e=>(hourly?setHourlyQuery:setSalaryQuery)(e.target.value)}/></div></label>{(hourly?hourlyQuery:salaryQuery)&&<button type="button" className="rounded-xl border border-slate-200 px-3 py-2.5 text-sm font-semibold text-slate-600 hover:bg-slate-50" onClick={()=>(hourly?setHourlyQuery:setSalaryQuery)('')}>{t('Clear','Καθαρισμός')}</button>}<span className="rounded-full bg-teal-50 px-3 py-2 text-xs font-semibold text-teal-800" aria-live="polite">{visibleDaily(hourly).length} / {groupRows(hourly).length} {t('employees','εργαζόμενοι')}</span>{(hourly?hourlyQuery:salaryQuery)&&<p className="w-full text-xs text-slate-500">{t('Search only filters the display. Save and bulk actions apply to all employees.','Η αναζήτηση φιλτράρει μόνο την εμφάνιση. Η αποθήκευση και οι μαζικές ενέργειες αφορούν όλους τους εργαζομένους.')}</p>}</div>{ready&&!visibleDaily(hourly).length&&<p className="py-5 text-center text-sm text-slate-500">{t('No matching employees.','Δεν βρέθηκαν εργαζόμενοι.')}</p>}{visibleDaily(hourly).map(r=><div key={r.employee} className="mb-2 grid gap-3 rounded-xl border border-slate-100 bg-slate-50/70 p-3 transition hover:border-teal-200 md:grid-cols-4 md:items-center"><div className="flex min-w-0 items-center gap-3"><span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-teal-100 text-sm font-bold text-teal-800">{String(r.employee_name||"?").slice(0,1).toUpperCase()}</span><div className="min-w-0"><strong className="break-words text-sm text-slate-900">{r.employee_name}</strong><p className="text-xs text-slate-500">{r.attendance?t('Saved record','Αποθηκευμένη εγγραφή'):t('Not saved','Μη αποθηκευμένο')}</p></div></div><label className="text-xs text-slate-500">{t('Status','Κατάσταση')}<select className={`${field} ${r.status==='present'?'border-emerald-300 bg-emerald-50 text-emerald-800':r.status==='absent'?'border-rose-300 bg-rose-50 text-rose-800':r.status?'border-amber-300 bg-amber-50 text-amber-800':''}`} value={r.status} onChange={e=>change(r.employee,{status:e.target.value})}><option value="" disabled={!!r.attendance}>{t('Not recorded','Εκκρεμεί')}</option>{statuses.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>{hourly?<label className="text-xs text-slate-500">{t('Actual hours','Πραγματικές ώρες')}<input className={field} type="number" min="0.01" max="24" step="0.01" required={r.status==='present'} disabled={r.status!=='present'} value={r.hours} onChange={e=>change(r.employee,{hours:e.target.value})}/><span>{t('Logged work','Καταχωρημένη εργασία')}: {r.suggested_hours} h</span></label>:<div/>}<label className="text-xs text-slate-500">{t('Notes','Σημειώσεις')}<input className={field} value={r.notes} onChange={e=>change(r.employee,{notes:e.target.value})}/></label></div>)}</div>)}<button type="submit" disabled={!ready||busy||!rows.some(r=>r.status)} className="flex w-full items-center justify-center gap-2 rounded-xl bg-teal-700 px-5 py-3.5 text-sm font-bold text-white shadow-sm transition hover:bg-teal-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-600 disabled:cursor-not-allowed disabled:opacity-50"><CheckCircle2 size={18}/>{t('Save daily attendance','Αποθήκευση παρουσιολογίου')}</button></fieldset></form>:<div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"><label className="block max-w-xs text-sm font-semibold">{t('Month','Μήνας')}<input type="month" className={field} disabled={busy} value={month} onChange={e=>{if(e.target.value)setMonth(e.target.value);}}/></label><div className="mt-5 flex flex-wrap items-end gap-3 rounded-2xl border border-slate-200 bg-slate-50 p-4"><label className="min-w-[180px] flex-1 text-xs font-semibold text-slate-600">{t('Search employees','Αναζήτηση εργαζομένων')}<div className="relative"><input type="search" className={field} placeholder={t('Search by name…','Αναζήτηση ονόματος…')} value={query} onChange={e=>setQuery(e.target.value)}/></div></label><label className="text-xs font-semibold text-slate-600">{t('Rows per page','Γραμμές ανά σελίδα')}<select className={field} value={pageSize} onChange={e=>setPageSize(Number(e.target.value))}>{[5,10,20,50].map(n=><option key={n} value={n}>{n}</option>)}</select></label><span className="rounded-full bg-teal-100 px-3 py-2 text-xs font-semibold text-teal-800">{filteredTotals.length} / {totals.length} {t('employees','εργαζόμενοι')}</span></div><div className="mt-4 overflow-x-auto rounded-t-xl border border-slate-200"><table className="w-full border-separate border-spacing-0 text-sm"><thead className="bg-slate-100 text-xs font-semibold text-slate-600"><tr><th className="sticky left-0 z-10 bg-slate-100 px-4 py-3 text-left">{t('Employee','Εργαζόμενος')}</th>{Array.from({length:history?.days||0},(_,i)=><th key={i} className="p-2">{i+1}</th>)}<th className="p-2">{t('Days','Ημέρες')}</th><th className="p-2">{t('Hours','Ώρες')}</th></tr></thead><tbody>{visibleGroups.map(g=><tr key={g.id} className="border-t border-slate-100 even:bg-slate-50 hover:bg-teal-50/50"><th className="sticky left-0 z-10 whitespace-nowrap bg-white px-4 py-3 text-left text-slate-800">{g.name}</th>{Array.from({length:history.days},(_,i)=>{const r=g.records.find(r=>Number(r.date.slice(-2))===i+1);return <td key={i} className="p-1 text-center"><span title={r?statuses.find(([v])=>v===r.status)?.[1]:t('Not recorded','Εκκρεμεί')} className={`block min-w-[2rem] rounded-lg px-2 py-2 text-xs font-semibold tabular-nums ${!r?'bg-slate-50 text-slate-400':r.status==='present'?'bg-teal-50 text-teal-800':r.status==='absent'?'bg-red-50 text-red-700':'bg-amber-50 text-amber-800'}`}>{!r?'—':r.status==='present'?(r.salary_type==='hourly'?Number(r.hours):'✓'):({absent:'A',leave:'L',sick:'S',off:'O'})[r.status]}</span></td>;})}<td className="p-2 font-semibold">{g.records.filter(r=>r.status==='present').length}</td><td className="p-2 font-semibold">{g.records.reduce((s,r)=>s+Number(r.hours||0),0).toFixed(2)}</td></tr>)}</tbody></table></div>{pager()}{ready&&groups.length>0&&!filteredTotals.length&&<p className="p-5 text-center text-sm text-slate-500">{t("No matching employees.","Δεν βρέθηκαν εργαζόμενοι.")}</p>}<p className="mt-4 rounded-xl bg-slate-50 p-3 text-xs leading-relaxed text-slate-600">✓ {t('Present','Παρών')} · A {t('Absent','Απών')} · L {t('Leave','Άδεια')} · S {t('Sick','Αναρρωτική')} · O {t('Day off','Ρεπό')} · — {t('Not recorded','Εκκρεμεί')}</p>{ready&&groups.length>0&&<div className="mt-8 space-y-4 border-t border-slate-200 pt-6"><div><h2 className="text-xl font-bold tracking-tight text-slate-900">{t('Monthly attendance totals','Μηνιαία σύνολα παρουσιολογίου')}</h2><p className="mt-1 text-sm text-slate-500">{t('Confirmed records only · missing dates are not absences','Μόνο καταχωρημένες εγγραφές · οι κενές ημέρες δεν είναι απουσίες')}</p></div><div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{[[t('Employees recorded','Εργαζόμενοι'),totals.length],[t('Present employee-days','Ημέρες παρουσίας'),sumTotal('present')],[t('Absent employee-days','Ημέρες απουσίας'),sumTotal('absent')],[t('Hourly work','Ώρες ωρομισθίων'),sumTotal('hours').toFixed(2)+' h']].map(([label,value])=><div key={label} className="rounded-2xl border border-slate-200 bg-slate-50 p-4"><p className="text-xs font-semibold text-slate-500">{label}</p><p className="mt-2 text-2xl font-bold tabular-nums text-teal-800">{value}</p></div>)}</div><div className="overflow-x-auto rounded-2xl border border-slate-200"><table className="w-full whitespace-nowrap text-sm"><thead className="bg-slate-100 text-xs text-slate-600"><tr><th className="px-4 py-3 text-left">{sortHeading("name",t('Employee','Εργαζόμενος'))}</th>{statuses.map(([key,label])=><th key={key} className="px-3 py-3 text-right" aria-sort={sort===key?(descending?"descending":"ascending"):"none"}>{sortHeading(key,label)}</th>)}<th className="px-4 py-3 text-right">{sortHeading("hours",t('Hours','Ώρες'))}</th></tr></thead><tbody className="divide-y divide-slate-100">{visibleTotals.map(r=><tr key={r.id} className="hover:bg-teal-50/50"><th className="px-4 py-3 text-left font-semibold text-slate-800">{r.name}</th>{statuses.map(([key])=><td key={key} className="px-3 py-3 text-right tabular-nums"><span className={`inline-flex min-w-8 justify-center rounded-lg px-2 py-1 font-medium ${key==='present'?'bg-emerald-50 text-emerald-800':key==='absent'?'bg-rose-50 text-rose-800':'bg-slate-100 text-slate-600'}`}>{r[key]}</span></td>)}<td className="px-4 py-3 text-right font-semibold tabular-nums text-teal-800">{r.hourly?r.hours.toFixed(2):'—'}</td></tr>)}</tbody><tfoot className="bg-teal-50 font-bold text-teal-900"><tr><th className="px-4 py-3 text-left">{t('All employees total','Σύνολο όλων των εργαζομένων')}</th>{statuses.map(([key])=><td key={key} className="px-3 py-3 text-right tabular-nums">{sumTotal(key)}</td>)}<td className="px-4 py-3 text-right tabular-nums">{sumTotal('hours').toFixed(2)}</td></tr></tfoot></table>{pager()}</div></div>}{ready&&<section className="mt-8 space-y-4 border-t border-slate-200 pt-6">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="text-xl font-bold tracking-tight text-slate-900">{t("Amounts owed to hourly and daily employees","Οφειλόμενες αποδοχές ωρομισθίων και ημερομισθίων")}</h2>
        <p className="mt-1 text-sm text-slate-500">{t("Recorded hours × hourly rate · Days present × daily rate","Καταχωρημένες ώρες × ωρομίσθιο · Ημέρες παρουσίας × ημερομίσθιο")}</p>
      </div>
      <div className="rounded-xl border border-teal-200 bg-teal-50 px-5 py-3 text-teal-900">
        <p className="text-xs font-semibold">{t("Total worked wages","Σύνολο αποδοχών εργασίας")}</p>
        <p className="mt-1 text-2xl font-bold tabular-nums">{wagesComplete?money(wagesTotal/100):"—"}</p>
      </div>
    </div>
    {!wagesComplete&&<p role="status" className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800">{t("Some wage rates or attendance classifications need review. Check employee records before using the total.","Ορισμένες αμοιβές ή τύποι παρουσιολογίου χρειάζονται έλεγχο. Ελέγξτε τις καρτέλες πριν χρησιμοποιήσετε το σύνολο.")}</p>}
    {[
      {hourly:true,title:t("Hourly employees","Ωρομίσθιοι"),rows:hourlyWages,query:hourlyWageQuery,setQuery:setHourlyWageQuery,pagination:hourlyWagePagination,units:t("Hours worked","Ώρες εργασίας"),rateLabel:t("Hourly rate","Ωρομίσθιο"),amountKey:"hourlyAmount"},
      {hourly:false,title:t("Daily employees","Ημερομίσθιοι"),rows:dailyWages,query:dailyWageQuery,setQuery:setDailyWageQuery,pagination:dailyWagePagination,units:t("Days present","Ημέρες παρουσίας"),rateLabel:t("Daily rate","Ημερομίσθιο"),amountKey:"dailyAmount"},
    ].map(({hourly,title,rows:staff,query,setQuery,pagination,units,rateLabel,amountKey})=>{
      const subtotal=staff.every(r=>r[amountKey]!==null)?money(staff.reduce((sum,r)=>sum+r[amountKey],0)/100):"—";
      return <div key={amountKey} className="overflow-hidden rounded-xl border border-teal-200 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-teal-100 px-4 py-4">
          <h3 className="font-bold text-slate-900">{title}</h3>
          <span className="rounded-lg bg-teal-50 px-3 py-1.5 text-sm font-bold tabular-nums text-teal-800">{subtotal}</span>
        </div>
        <div className="flex flex-wrap items-end gap-3 border-b border-slate-200 bg-slate-50 p-4">
          <label className="min-w-[180px] flex-1 text-xs font-semibold text-slate-600">
            {t("Search employees","Αναζήτηση εργαζομένων")}
            <div className="relative">
              <Search size={16} aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"/>
              <input type="search" value={query} onChange={e=>{setQuery(e.target.value);pagination.resetPage();}} className={field+" !pl-10"} placeholder={t("Search by name…","Αναζήτηση ονόματος…")}/>
            </div>
          </label>
          {query&&<button type="button" onClick={()=>{setQuery("");pagination.resetPage();}} className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm font-semibold text-slate-600 hover:bg-teal-50">{t("Clear","Καθαρισμός")}</button>}
          <span className="rounded-full bg-teal-100 px-3 py-2 text-xs font-semibold text-teal-800" aria-live="polite">{pagination.totalItems} / {staff.length} {t("employees","εργαζόμενοι")}</span>
        </div>
        <div className="overflow-x-auto"><table className="w-full whitespace-nowrap text-sm">
          <thead className="bg-teal-50 text-xs font-semibold text-teal-900"><tr>
            <th className="px-4 py-3 text-left">{t("Employee","Εργαζόμενος")}</th>
            <th className="px-4 py-3 text-right">{units}</th>
            <th className="px-4 py-3 text-right">{rateLabel}</th>
            <th className="px-4 py-3 text-right">{t("Amount owed","Ποσό οφειλής")}</th>
            <th className="px-3 py-3 text-center">{t("Details","Λεπτομέρειες")}</th>
          </tr></thead>
          <tbody className="divide-y divide-slate-100">{pagination.visibleRows.map(r=>{
            const rate=hourly?r.hourlyRate:r.dailyRate;
            return <tr key={r.id} onClick={()=>openDetails(r.id)} className="group cursor-pointer even:bg-slate-50 transition-colors hover:bg-teal-50/70">
              <th scope="row" className="px-4 py-3 text-left font-semibold text-slate-800">{r.name}</th>
              <td className="px-4 py-3 text-right tabular-nums">{hourly?r.hours.toFixed(2):r.days}</td>
              <td className="px-4 py-3 text-right tabular-nums">{rate===null?"—":money(rate/100)}</td>
              <td className="px-4 py-3 text-right"><span className="inline-block rounded-lg bg-teal-50 px-3 py-1.5 font-bold tabular-nums text-teal-800">{r[amountKey]===null?"—":money(r[amountKey]/100)}</span></td>
              <td className="px-3 py-2 text-center">
                <button type="button" onClick={e=>{e.stopPropagation();openDetails(r.id);}} aria-label={t("View attendance for ","Προβολή παρουσιολογίου για ")+r.name} title={t("View attendance","Προβολή παρουσιολογίου")} className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition-colors group-hover:border-teal-200 group-hover:text-teal-800 hover:!bg-teal-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-600"><ClipboardList size={17} aria-hidden="true"/></button>
              </td>
            </tr>;
          })}
          {!pagination.totalItems&&<tr><td colSpan={5} className="py-6 text-center text-slate-500">{staff.length?t("No matching employees.","Δεν βρέθηκαν εργαζόμενοι."):t("No employees in this category.","Δεν υπάρχουν εργαζόμενοι σε αυτή την κατηγορία.")}</td></tr>}
          </tbody>
          <tfoot className="bg-teal-50 font-bold text-teal-900"><tr><th colSpan={3} className="px-4 py-3 text-left">{t("Category total (all employees)","Σύνολο κατηγορίας (όλοι οι εργαζόμενοι)")}</th><td className="px-4 py-3 text-right tabular-nums">{subtotal}</td><td className="px-3 py-3"/></tr></tfoot>
        </table></div>
        <div className="px-4 pb-4"><PricingTablePagination pagination={pagination}/></div>
      </div>;
    })}
    <p className="text-xs text-slate-500">{t("Based on saved present records and current employee wage rates. Other attendance statuses, monthly salaries, payments and payroll adjustments are not included.","Βάσει αποθηκευμένων παρουσιών και τρεχουσών αμοιβών. Δεν περιλαμβάνονται άλλες καταστάσεις παρουσίας, μηνιαίοι μισθοί, πληρωμές ή προσαρμογές μισθοδοσίας.")}</p>
  </section>}{ready&&!groups.length&&<p className="p-4 text-slate-500">{t('No attendance records for this month.','Δεν υπάρχουν εγγραφές για αυτόν τον μήνα.')}</p>}</div>}{busy&&<p role="status" className="text-sm text-slate-500">{t('Loading / saving…','Φόρτωση / αποθήκευση…')}</p>}
  {tab==='monthly'&&ready&&history&&detailGroup&&<AttendanceEmployeeDetails key={month+':'+detailGroup.id} group={detailGroup} employee={employeeMap.get(String(detailGroup.id))} month={month} days={history.days} onClose={()=>setDetailEmployeeId(null)}/>}
  </section>;
}

function communalPlotNumber(name) {
  const normalized=searchNormalize(name);
  // Accept Greek names including the mixed Latin/Greek spelling "Oικοπέδο".
  const match=normalized.match(/^(?:plot|[oο]ικοπεδ[οo]υ?)[\s-]*(\d+)(?:\D|$)/u);
  if(match)return Number(match[1]);
  return normalized==="αμμοσ"?1:null;
}

function sortCommunalPlots(groups) {
  return [...groups].sort((a,b)=>(communalPlotNumber(a.name)??Infinity)-(communalPlotNumber(b.name)??Infinity)||a.name.localeCompare(b.name));
}

function PlotPrograms({group,programs,apiRequest,onSaved}) {
  const t=(en,el)=>uiLanguage==="el"?el:en;
  const [form,setForm]=useState(null);
  const rowSequence=useRef(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const types=[["bp",t("Basic management","Βασική διαχείριση")],["gardening",t("Gardening","Κηπουρική")],["pool",t("Pool maintenance","Συντήρηση πισίνας")],["photovoltaic",t("Photovoltaic","Φωτοβολταϊκά")],["desalination",t("Desalination","Αφαλάτωση")]];
  const field="mt-1.5 block min-w-0 w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-900 shadow-sm focus:border-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-500/20 disabled:bg-slate-100";
  const newRow=(type="pool",start=getTodayLocalDate(),end="")=>({key:++rowSequence.current,program_type:type,price:"",start_date:start,end_date:end});
  function edit(p) {
    setError("");
    setForm(p?{id:p.id,rows:[{...p,key:++rowSequence.current,end_date:p.end_date||""}]}:{rows:[newRow()]});
  }
  function changeRow(key,field,value) {
    setForm(f=>({...f,rows:f.rows.map(row=>row.key===key?{...row,[field]:value}:row)}));
  }
  function addRow() {
    setForm(f=>{
      const type=types.find(([key])=>!f.rows.some(row=>row.program_type===key))?.[0]||"pool";
      const last=f.rows.at(-1);
      return {...f,rows:[...f.rows,newRow(type,last.start_date,last.end_date)]};
    });
  }
  function removeRow(key) {
    setForm(f=>({...f,rows:f.rows.filter(row=>row.key!==key)}));
  }
  const draftTotal=(form?.rows||[]).reduce((sum,r)=>sum+Math.round(number(r.price)*100),0)/100;
  const draftFee=(form?.rows||[]).every(r=>r.start_date===form.rows[0].start_date&&r.end_date===form.rows[0].end_date);
  async function save(e) {
    e.preventDefault();
    setBusy(true);setError("");
    try {
      const rows=form.rows.map(row=>({program_type:row.program_type,price:row.price,start_date:row.start_date,end_date:row.end_date||null}));
      await apiRequest(`/grouped-villas/${group.id}/programs/${form.id?form.id+"/":""}`,{
        method:form.id?"PUT":"POST",
        body:JSON.stringify(form.id?rows[0]:rows)
      });
      setForm(null);onSaved();
    } catch(e){setError(e.message);} finally{setBusy(false);}
  }
  async function remove(p) {
    if(!window.confirm(t("Delete this plot program? This removes its fees from all months.","Διαγραφή προγράμματος οικοπέδου; Θα αφαιρεθούν οι χρεώσεις όλων των μηνών.")))return;
    setBusy(true);setError("");
    try {await apiRequest(`/grouped-villas/${group.id}/programs/${p.id}/`,{method:"DELETE"});setForm(null);onSaved();}
    catch(e){setError(e.message);}finally{setBusy(false);}
  }
  return <section className="mb-5 rounded-xl border border-teal-200 bg-slate-50 p-4">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
      <div><h3 className="font-bold text-teal-900">{t("Monthly plot programs","Μηνιαία προγράμματα οικοπέδου")}</h3>
        <p className="text-xs text-slate-600">{t("One fee for the entire plot, without individual villa charges.","Μία χρέωση για ολόκληρο το οικόπεδο, χωρίς χρέωση ανά βίλα.")}</p></div>
      <button type="button" className="rounded-lg bg-teal-700 px-3 py-2 text-sm font-bold text-white disabled:opacity-50" disabled={busy||!!form} onClick={()=>edit(null)}>+ {t("Add program","Προσθήκη προγράμματος")}</button>
    </div>
    {error&&<p role="alert" className="error-banner mb-3">{error}</p>}
    {form&&<form onSubmit={save} className="mb-5 overflow-hidden rounded-2xl border border-teal-200 bg-white shadow-sm">
      <fieldset disabled={busy} className="min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-teal-100 bg-teal-50 px-4 py-4 sm:px-5">
          <div>
            <h4 className="text-base font-bold text-teal-950">{form.id?t("Edit program","Επεξεργασία προγράμματος"):t("Add monthly programs","Προσθήκη μηνιαίων προγραμμάτων")}</h4>
            <p className="mt-0.5 text-sm text-teal-700">{group.name}</p>
          </div>
          <div className="rounded-lg border border-teal-200 bg-white px-3 py-2 text-right">
            <p className="text-xs font-medium text-slate-500">{draftFee?t("Monthly total","Μηνιαίο σύνολο"):t("Sum of entered fees","Άθροισμα χρεώσεων")}</p>
            <p className="text-xl font-bold tabular-nums text-teal-800">{money(draftTotal)}</p>
          </div>
        </div>
        <div className="space-y-3 p-3 sm:p-5">
          {form.rows.map((row,index)=><div key={row.key} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 sm:p-4">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h5 className="text-sm font-bold text-slate-800">{t("Program","Πρόγραμμα")} {index+1}</h5>
              {!form.id&&form.rows.length>1&&<button type="button" className="rounded-lg px-2.5 py-1 text-xs font-semibold text-red-600 hover:bg-red-50" onClick={()=>removeRow(row.key)}>{t("Remove","Αφαίρεση")}</button>}
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <label className="min-w-0 text-xs font-semibold text-slate-600">{t("Program type","Τύπος προγράμματος")}<select className={field} value={row.program_type} onChange={e=>changeRow(row.key,"program_type",e.target.value)}>{types.map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
              <label className="min-w-0 text-xs font-semibold text-slate-600">{t("Monthly fee (€)","Μηνιαία χρέωση (€)")}<input className={field+" tabular-nums"} placeholder="0.00" type="number" step="0.01" min="0" max="99999999.99" required value={row.price} onChange={e=>changeRow(row.key,"price",e.target.value)}/></label>
              <label className="min-w-0 text-xs font-semibold text-slate-600">{t("Start date","Έναρξη")}<input className={field} type="date" required value={row.start_date} onChange={e=>changeRow(row.key,"start_date",e.target.value)}/></label>
              <label className="min-w-0 text-xs font-semibold text-slate-600">{t("End date (optional)","Λήξη (προαιρετική)")}<input className={field} type="date" min={row.start_date} value={row.end_date} onChange={e=>changeRow(row.key,"end_date",e.target.value)}/></label>
            </div>
          </div>)}
          {!form.id&&<button type="button" disabled={form.rows.length>=50} onClick={addRow} className="flex w-full items-center justify-center gap-2 rounded-xl border-2 border-dashed border-teal-200 bg-teal-50/50 px-4 py-3 text-sm font-bold text-teal-800 transition hover:border-teal-500 hover:bg-teal-50 disabled:opacity-50"><span aria-hidden="true" className="text-xl leading-none">+</span>{t("Add more programs","Προσθήκη περισσότερων προγραμμάτων")}</button>}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-4 py-4 sm:px-5">
          <span className="text-sm text-slate-600">{form.rows.length} {t(form.rows.length===1?"program":"programs",form.rows.length===1?"πρόγραμμα":"προγράμματα")}</span>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-100" onClick={()=>setForm(null)}>{t("Cancel","Ακύρωση")}</button>
            <button type="submit" className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-5 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-teal-800 disabled:opacity-50"><CheckCircle2 size={17}/>{busy?t("Saving…","Αποθήκευση…"):form.id?t("Save changes","Αποθήκευση αλλαγών"):t("Save all programs","Αποθήκευση όλων των προγραμμάτων")}</button>
          </div>
        </div>
      </fieldset>
    </form>}
    {!programs.length?<p className="text-sm text-slate-500">{t("No monthly plot programs yet.","Δεν υπάρχουν μηνιαία προγράμματα οικοπέδου.")}</p>:
    <div className="table-scroll rounded-lg border border-teal-200 bg-white">
      <table className="w-full text-sm"><thead><tr className="bg-teal-50"><th>{t("Program","Πρόγραμμα")}</th><th>{t("Monthly fee","Μηνιαία χρέωση")}</th><th>{t("Start date","Έναρξη")}</th><th>{t("End date","Λήξη")}</th><th>{t("Actions","Ενέργειες")}</th></tr></thead>
        <tbody>{programs.map(p=><tr key={p.id}><td className="font-semibold">{types.find(([key])=>key===p.program_type)?.[1]||p.program_type}</td><td className="font-bold tabular-nums text-teal-800">{money(p.price)}</td><td>{dateLabel(p.start_date)}</td><td>{p.end_date?dateLabel(p.end_date):t("Open-ended","Χωρίς λήξη")}</td><td><div className="flex flex-wrap gap-2"><button type="button" className="refresh-button" disabled={busy||!!form} onClick={()=>edit(p)}>{t("Edit","Επεξεργασία")}</button><button type="button" className="refresh-button" disabled={busy||!!form} onClick={()=>remove(p)}>{t("Delete","Διαγραφή")}</button></div></td></tr>)}</tbody>
      </table>
    </div>}
  </section>;
}

async function scanSheets(pairing,resume,setScanProgress,onStart,resetToken){
    const request=async(path,method='GET')=>{const r=await fetch('http://127.0.0.1:8765'+path,{method,headers:{'X-Scanner-Token':pairing.trim()},cache:'no-store',signal:AbortSignal.timeout(30000)});if(!r.ok){const detail=await r.json().catch(()=>({}));if(r.status===403){localStorage.removeItem('pk.scanner.pairing');resetToken();}throw Error(detail.error||`Scanner helper: HTTP ${r.status}`);}return r;};
      let status=await (await request('/status')).json();localStorage.setItem('pk.scanner.pairing',pairing.trim());
      if(!resume){if(status.state==='scanning')throw Error('Scan already running. Use Resume scan.');await request('/scan','POST');onStart();}
      setScanProgress('Scanning sheets to local disk…');
      for(let i=0;i<600;i++){status=await (await request('/status')).json();if(status.state!=='scanning')break;await new Promise(resolve=>setTimeout(resolve,1000));}
      if(status.state!=='ready')throw Error(status.error||'Scan not ready. Use Resume scan or check the helper terminal.');
      const files=status.files||[];
  async function read(f){
        if(!/^\/file\/\d{8}_\d{6}_\d{6}\/invoice_\d{3}\.jpg$/.test(f.path))throw Error('Invalid scanner file path');
    return (await request(f.path)).blob();
  }
  return {files,read};
}
function VillaUtilityPanel({data,apiRequest}){
  const [id,setId]=useState("");
  const [bills,setBills]=useState([]);
  const [revision,refresh]=useState(0);
  const [error,setError]=useState("");
  const t=(en,el)=>uiLanguage==="el"?el:en;
  const villas=data.villas.filter(v=>!v.is_company_property&&v.customer);
  const villa=villas.find(v=>String(v.id)===id);
  useEffect(()=>{
    let current=true;
    setError("");
    if(id)apiRequest(`/villas/${id}/utility-bills/`).then(rows=>{if(current)setBills(rows);}).catch(e=>{if(current)setError(e.message);});
    return ()=>{current=false;};
  },[id,revision]);
  return <section className="my-4 rounded-2xl border border-teal-200 bg-white p-5 shadow-sm">
    <h2 className="mb-3 text-lg font-bold text-teal-950">{t("Villa bills","Λογαριασμοί κατοικίας")} · ΔΕΗ / ΔΕΥΑΠ</h2>
    <SearchableSelect className="w-full rounded-xl border border-teal-200 bg-white p-3" value={id}
      searchText={key=>villaSearchText(villas.find(v=>String(v.id)===String(key)),data)}
      onChange={e=>{setBills([]);setId(String(e.target.value));}}>
      <option value="">{t("Select a villa","Επιλέξτε κατοικία")}</option>
      {villas.map(v=><option key={v.id} value={String(v.id)}>{v.name} · {v.customer_name||resolveName(relationId(v.customer),data.customers)}</option>)}
    </SearchableSelect>
    {error&&<p role="alert">{error}</p>}
    {villa&&<PlotUtilityBills key={id} villa={villa} month={getTodayLocalDate().slice(0,7)} bills={bills} apiRequest={apiRequest}
      onSaved={()=>{refresh(v=>v+1);toast.success(t("Bill saved","Ο λογαριασμός αποθηκεύτηκε"));}}/>}
  </section>;
}

function UtilityReview({url,title,busy,onCancel,children}){
  const dialog=useRef(null);
  const [zoom,setZoom]=useState(100);
  const [rotation,setRotation]=useState(0);
  const t=(en,el)=>uiLanguage==="el"?el:en;
  useEffect(()=>{
    const node=dialog.current;
    const previous=document.body.style.overflow;
    document.body.style.overflow="hidden";
    node.showModal();
    return ()=>{node.close();document.body.style.overflow=previous;};
  },[]);
  return createPortal(<dialog ref={dialog} aria-label={title} onCancel={e=>{e.preventDefault();if(!busy)onCancel();}}
    className="m-auto overflow-hidden rounded-2xl bg-slate-100 p-0 text-slate-900 shadow-xl backdrop:bg-slate-950/60"
    style={{width:"97vw",maxWidth:"97vw",height:"94dvh",maxHeight:"94dvh"}}>
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex shrink-0 items-center justify-between gap-3 bg-teal-950 px-5 py-3 text-white">
        <strong className="truncate">{title}</strong>
        <button type="button" className="rounded-lg border border-white/40 px-3 py-1 text-sm" disabled={busy} onClick={onCancel}>{t("Cancel","Ακύρωση")} ×</button>
      </header>
      <div className="grid min-h-0 flex-1 grid-cols-1 grid-rows-2 gap-3 p-3 lg:grid-cols-2 lg:grid-rows-1">
        <section className="flex min-h-0 min-w-0 flex-col gap-2 rounded-xl border border-slate-200 bg-white p-2">
          <div className="flex shrink-0 flex-wrap items-center justify-center gap-2 text-sm text-teal-900">
            <button type="button" className="rounded-lg bg-teal-50 px-3 py-1" aria-label={t("Zoom out","Σμίκρυνση")} disabled={zoom<=50} onClick={()=>setZoom(z=>z-25)}>−</button>
            <button type="button" className="rounded-lg bg-teal-50 px-3 py-1" onClick={()=>setZoom(100)}>{zoom===100?t("Fit","Προσαρμογή"):zoom+"%"}</button>
            <button type="button" className="rounded-lg bg-teal-50 px-3 py-1" aria-label={t("Zoom in","Μεγέθυνση")} disabled={zoom>=300} onClick={()=>setZoom(z=>z+25)}>+</button>
            <button type="button" className="rounded-lg bg-teal-50 px-3 py-1" onClick={()=>setRotation(r=>(r+90)%360)}>↻ {t("Rotate","Περιστροφή")}</button>
            {url&&<a href={url} target="_blank" rel="noopener noreferrer" className="underline">PDF ↗</a>}
          </div>
          <div className="min-h-0 flex-1 overflow-hidden rounded-lg bg-slate-100 p-1">
            {url&&<InvoicePdfPreview url={url} zoom={zoom} rotation={rotation}/>}
          </div>
        </section>
        <div className="min-h-0 min-w-0 overflow-y-auto overscroll-contain rounded-xl bg-white">{children}</div>
      </div>
    </div>
  </dialog>,document.body);
}

function PlotUtilityBills({group,villa,month,bills,apiRequest,onSaved}) {
  const t=(en,el)=>uiLanguage==="el"?el:en;
  const openEntry=useContext(EntryContext);
  const [form,setForm]=useState(null);
  const [file,setFile]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const input="block w-full min-w-0 rounded-lg border border-teal-200 bg-white px-3 py-2 text-sm text-slate-800";
  const label="grid gap-1 text-sm font-medium text-slate-700";
  const owner=villa?`/villas/${villa.id}`:`/grouped-villas/${group.id}`;
  const base=owner+"/utility-bills/";
  const [progress,setProgress]=useState("");
  const [previewUrl,setPreviewUrl]=useState("");
  useEffect(()=>{
    if(!file){setPreviewUrl("");return;}
    const url=URL.createObjectURL(file);
    setPreviewUrl(url);
    return ()=>URL.revokeObjectURL(url);
  },[file]);
  const [scanOptions,setScanOptions]=useState(!!villa);
  async function scanBill(pdf=null){
    if(busy)return;
    const token=pdf?null:localStorage.getItem("pk.scanner.pairing")||window.prompt(t("Scanner pairing token","Κωδικός σαρωτή"));
    if(!pdf&&!token?.trim())return;
    setScanOptions(false);setBusy(true);setError("");setProgress(t("Scanning…","Σάρωση…"));
    try{
      if(pdf){
        if(pdf.size>20*1024*1024)throw Error(t("PDF exceeds 20 MB.","Το PDF ξεπερνά τα 20 MB."));
        const task=getDocument({data:await pdf.arrayBuffer()});
        try{
          const doc=await task.promise;
          if(doc.numPages>1&&!window.confirm(t("Multiple pages. Confirm this is ONE bill. OCR reads page one and attaches the entire PDF.","Πολλές σελίδες. Επιβεβαιώστε ότι πρόκειται για ΕΝΑΝ λογαριασμό. Θα διαβαστεί η πρώτη σελίδα και θα επισυναφθεί όλο το PDF.")))return;
        }finally{await task.destroy();}
      }
      const {files,read}=pdf?{files:[pdf],read:async f=>f}:await scanSheets(token,false,()=>{},()=>{},()=>{});
      if(!files.length)throw Error(t("No pages found","Δεν βρέθηκαν σελίδες"));
      const pages=[],w=1654,h=2339, found={};
      let failed=false;
      for(const f of files){
        const blob=await read(f);
        if(!pdf){
          const bitmap=await createImageBitmap(blob);
          const canvas=document.createElement("canvas");canvas.width=w;canvas.height=h;
          const ctx=canvas.getContext("2d");ctx.fillStyle="white";ctx.fillRect(0,0,w,h);
          const scale=Math.min(w/bitmap.width,h/bitmap.height);
          ctx.drawImage(bitmap,(w-bitmap.width*scale)/2,(h-bitmap.height*scale)/2,bitmap.width*scale,bitmap.height*scale);
          bitmap.close();pages.push(canvas);
        }
        setProgress(t("Reading page ","Ανάγνωση σελίδας ")+(pdf?1:pages.length)+" / "+files.length);
        const body=new FormData();body.append("page",blob,f.name);
        try{
          const values=await apiRequest(owner+"/utility-scan/",{method:"POST",body});
          for(const [key,items] of Object.entries(values)){
            found[key]??=new Set();
            for(const item of items)found[key].add(item);
          }
        }catch{failed=true;}
      }
      if(found.invoice_number?.size>1||found.bill_type?.size>1||found.billing_from?.size>1||found.billing_to?.size>1||found.total_amount?.size>1){
        throw Error(t("Different bills or conflicting values detected. Scan one bill at a time.","Βρέθηκαν διαφορετικοί λογαριασμοί ή αντικρουόμενα στοιχεία. Σαρώστε έναν λογαριασμό κάθε φορά."));
      }
      const one=key=>found[key]?.size===1?[...found[key]][0]:"";
      const kind=one("bill_type");
      setFile(pdf||canvasPdf(pages,w,h,"bill-"+month+"-"+pages.length+"p.pdf"));
      setForm({bill_type:kind,provider_name:kind==="water"?"ΔΕΥΑΠ":kind==="electricity"?"ΔΕΗ":"",
        invoice_date:one("invoice_date"),billing_from:one("billing_from"),billing_to:one("billing_to"),
        consumption:kind?one("consumption"):"",total_amount:one("total_amount"),
        invoice_number:one("invoice_number"),meter_number:one("meter_number"),supply_number:one("supply_number"),
        due_date:one("due_date"),notes:"",
        startM3:one("meter_start_litres")!==""?String(Number(one("meter_start_litres"))/1000):"",
        endM3:one("meter_end_litres")!==""?String(Number(one("meter_end_litres"))/1000):""});
      if(failed||!kind)setError(t("Check the PDF and fill in missing details.","Ελέγξτε το PDF και συμπληρώστε τα στοιχεία που λείπουν."));
    }catch(err){setError(err.message);}finally{setBusy(false);setProgress("");}
  }
  const kindLabel=kind=>kind==="water"?t("Water bill","Λογαριασμός νερού"):kind==="electricity"?t("Electricity bill","Λογαριασμός ρεύματος"):t("Add utility bill","Προσθήκη λογαριασμού");
  function editBill(bill){
    setError("");setFile(null);
    setScanOptions(false);setForm({...bill,consumption:bill.consumption??""});
  }
  function change(key,value){setForm(old=>({...old,[key]:value,...(key==="bill_type"?{provider_name:value==="water"?"ΔΕΥΑΠ":"ΔΕΗ",consumption:"",startM3:"",endM3:"",supply_number:"",meter_number:""}:{})}));}
  async function save(e){
    e.preventDefault();if(busy||!form.bill_type)return;
    setBusy(true);setError("");
    try{
      const payload=new FormData();
      for(const key of ["bill_type","provider_name","invoice_date","invoice_number","billing_from","billing_to","meter_number","supply_number","consumption","total_amount","notes"])payload.append(key,form[key]??"");
      if(villa&&form.bill_type==="water"){
        for(const [key,value] of [["meter_start_litres",form.startM3],["meter_end_litres",form.endM3]]){
          if(value!==""&&value!=null)payload.append(key,(Number(value)*1000).toFixed(2));
        }
      }
      if(file)payload.append("invoice_pdf",file);
      await apiRequest(base+(form.id?form.id+"/":""),{method:form.id?"PUT":"POST",body:payload});
      setForm(null);setFile(null);onSaved();
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function remove(bill){
    if(busy||!window.confirm(t("Delete this utility bill?","Διαγραφή αυτού του λογαριασμού;")))return;
    setBusy(true);setError("");
    try{await apiRequest(base+bill.id+"/",{method:"DELETE"});setForm(null);onSaved();}
    catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function download(bill){
    setError("");
    try{
      const blob=await apiRequest(base+(villa?bill.bill_type+"/":"")+bill.id+"/attachment/",{responseType:"blob"});
      const url=URL.createObjectURL(blob);
      const link=document.createElement("a");link.href=url;link.download=`utility-bill-${bill.id}.pdf`;link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setError(e.message);}
  }
  function field(key,title,props={}){
    return <label className={label}>{title}<input {...props} className={input} value={form[key]??""} onChange={e=>change(key,e.target.value)}/></label>;
  }
  function cancelReview(){setForm(null);setFile(null);setError("");}
  const reviewForm=form&&(
    <form onSubmit={save} className="space-y-4 rounded-xl border border-teal-100 bg-white p-4">
      {error&&<p role="alert" className="error-banner">{error}</p>}
      <p className="rounded-lg bg-teal-50 p-3 text-sm text-teal-900">{t("Compare the fields with the original. Complete the missing values before saving.","Ελέγξτε τα στοιχεία με βάση τον λογαριασμό και συμπληρώστε όσα λείπουν.")}</p>
      <h4 className="font-bold text-teal-900">{kindLabel(form.bill_type)}</h4>
      <fieldset disabled={busy} className="grid gap-3 sm:grid-cols-2">
        <label className={label}>{t("Bill type","Τύπος λογαριασμού")}<select className={input} required value={form.bill_type} onChange={e=>change("bill_type",e.target.value)}><option value="">{t("Select","Επιλέξτε")}</option><option value="water">{t("Water","Νερό")}</option><option value="electricity">{t("Electricity","Ρεύμα")}</option></select></label>
        {form.bill_type&&<>
        {(!villa||form.bill_type==="electricity")&&field("provider_name",t("Provider","Πάροχος"),{maxLength:200})}
        {field("invoice_number",t("Bill number","Αριθμός λογαριασμού"),{maxLength:100,required:!!villa})}
        {field("invoice_date",t("Invoice date","Ημερομηνία λογαριασμού"),{type:"date",required:true,max:getTodayLocalDate()})}
        {field("billing_from",t("Billing period from","Περίοδος από"),{type:"date",required:true})}
        {field("billing_to",t("Billing period to","Περίοδος έως"),{type:"date",required:true,min:form.billing_from})}
        {field("total_amount",t("Total amount including VAT (€)","Συνολικό ποσό με ΦΠΑ (€)"),{type:"number",required:true,min:0,step:"0.01",max:"9999999999.99"})}
        {field("meter_number",t("Meter number","Αριθμός ρολογιού"),{maxLength:100})}
        {field("supply_number",t("Supply number","Αριθμός παροχής"),{maxLength:100})}
        {form.bill_type==="water"&&villa&&<>
          {field("startM3",t("Previous reading (m³)","Προηγούμενη ένδειξη (m³)"),{type:"number",min:0,step:"0.001"})}
          {field("endM3",t("New reading (m³)","Νέα ένδειξη (m³)"),{type:"number",min:0,step:"0.001"})}
        </>}
        {field("consumption",form.bill_type==="water"?t("Consumption (litres)","Κατανάλωση (λίτρα)"):t("Consumption (kWh)","Κατανάλωση (kWh)"),{type:"number",required:!!villa,min:0,step:"0.01"})}
        <div className="col-span-full grid gap-3 rounded-xl bg-teal-50 p-4 text-sm text-teal-950 sm:grid-cols-2">
          <div>{t("Consumption period","Περίοδος κατανάλωσης")}<strong className="block">{form.billing_from&&form.billing_to?dateLabel(form.billing_from)+" – "+dateLabel(form.billing_to):"—"}</strong></div>
          <div>{t("Consumption","Κατανάλωση")}<strong className="block">{form.consumption===""||form.consumption==null?"—":form.bill_type==="water"?Number(form.consumption)/1000+" m³":form.consumption+" kWh"}</strong></div>
          <div>{t("Payment deadline (preview)","Λήξη πληρωμής (προβολή)")}<strong className="block">{form.due_date?dateLabel(form.due_date):"—"}</strong></div>
          {form.bill_type==="water"&&form.startM3!==""&&form.endM3!==""&&form.startM3!=null&&form.endM3!=null&&<>
            {!villa&&<div className="col-span-full">{t("Meter readings","Ενδείξεις μετρητή")} · {form.startM3} → {form.endM3} m³</div>}
            {Math.abs((Number(form.endM3)-Number(form.startM3))*1000-Number(form.consumption))>0.005&&<strong className="col-span-full text-amber-900">{t("Check consumption against the readings.","Ελέγξτε την κατανάλωση με βάση τις ενδείξεις.")}</strong>}
          </>}
        </div>
        <label className={label+" sm:col-span-2"}>{t("Notes","Σημειώσεις")}<textarea className={input} value={form.notes||""} onChange={e=>change("notes",e.target.value)}/></label>
        </>}
      </fieldset>
      <p className="text-xs text-slate-600">{villa?t("Saved to this villa without adding a separate customer charge.","Αποθήκευση στην κατοικία χωρίς επιπλέον χρέωση πελάτη."):t("The bill is charged once in its invoice month and allocated using the plot shares at registration, without extra VAT.","Ο λογαριασμός χρεώνεται μία φορά στον μήνα έκδοσης και επιμερίζεται βάσει των χιλιοστών κατά την καταχώριση, χωρίς επιπλέον ΦΠΑ.")}</p>
      <div className="sticky bottom-0 flex flex-wrap gap-2 border-t border-slate-100 bg-white py-3"><button type="submit" className="primary-button" disabled={busy||!form.bill_type}>{tr(busy?"Saving...":"Save record")}</button><button type="button" className="refresh-button" disabled={busy} onClick={cancelReview}>{tr("Cancel")}</button></div>
    </form>
  );
  return <section className="my-4 space-y-3 rounded-xl border border-teal-200 bg-slate-50 p-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h3 className="font-bold text-slate-800">{villa?villa.name:t("Communal entries","Κοινόχρηστες εγγραφές")}</h3>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="primary-button" disabled={busy||!!form} aria-expanded={scanOptions} onClick={()=>setScanOptions(v=>!v)}>{progress||t("Scan bill","Σάρωση λογαριασμού")}</button>
        {scanOptions&&<div className="flex items-center gap-2 rounded-lg border border-teal-200 bg-white p-2">
          <button type="button" className="refresh-button" onClick={()=>scanBill()}>{t("Scanner","Σαρωτής")}</button>
          <label className="cursor-pointer rounded-lg bg-teal-50 px-3 py-2 text-sm font-bold text-teal-900 focus-within:ring-2">{t("Select PDF","Επιλογή PDF")}
            <input type="file" className="sr-only" accept="application/pdf,.pdf" onChange={e=>{const f=e.target.files?.[0];e.target.value="";if(f)scanBill(f);}}/>
          </label>
        </div>}
        {!villa&&openEntry&&<>
          <button type="button" className="refresh-button" disabled={busy||!!form} onClick={()=>{setScanOptions(false);openEntry({kind:"communalWork",group:{id:group.id,name:group.name,month}});window.scrollTo(0,0);}}>+ {t("Add communal work","Προσθήκη κοινόχρηστης εργασίας")}</button>
          <button type="button" className="refresh-button" disabled={busy||!!form} onClick={()=>{openEntry({kind:"communalScan",group:{id:group.id,name:group.name,month}});window.scrollTo(0,0);}}>{t("Scan invoices","Σάρωση τιμολογίων")}</button>
        </>}
      </div>
    </div>
    <p className="text-xs text-slate-600">{t("Scan one utility bill at a time, including all its pages.","Σαρώστε έναν λογαριασμό κάθε φορά, με όλες τις σελίδες του.")}</p>
    {error&&<p role="alert" className="error-banner">{error}</p>}
    {form&&(file?<UtilityReview url={previewUrl} title={(villa||group).name+" · "+kindLabel(form.bill_type)} busy={busy} onCancel={cancelReview}>{reviewForm}</UtilityReview>:reviewForm)}

    {villa&&bills.length>0&&<h4 className="font-semibold">{t("Latest bills","Πρόσφατοι λογαριασμοί")}</h4>}
    {bills.map(bill=><div key={bill.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3">
      <div><strong className="text-sm text-slate-800">{kindLabel(bill.bill_type)}{bill.provider_name?" · "+bill.provider_name:""}</strong><p className="text-xs text-slate-500">{dateLabel(bill.invoice_date)}{bill.invoice_number?" · "+bill.invoice_number:""}</p>{villa&&<p className="text-sm text-teal-800">{dateLabel(bill.billing_from)} – {dateLabel(bill.billing_to)} · {bill.bill_type==="water"?Number(bill.consumption)/1000+" m³":Number(bill.consumption)+" kWh"}</p>}</div>
      <div className="flex flex-wrap items-center gap-2"><strong className="tabular-nums text-teal-900">{money(bill.total_amount)}</strong>{bill.has_attachment&&<button type="button" className="refresh-button" disabled={busy} onClick={()=>download(bill)}>PDF</button>}{!villa&&<><button type="button" className="refresh-button" disabled={busy||!!form} onClick={()=>editBill(bill)}>{tr("Edit")}</button><button type="button" className="refresh-button" disabled={busy||!!form} onClick={()=>remove(bill)}>{tr("Delete")}</button></>}</div>
    </div>)}
    {!bills.length&&!form&&<p className="text-sm text-slate-500">{villa?t("No saved bills.","Δεν υπάρχουν λογαριασμοί."):t("No utility bills for this month.","Δεν υπάρχουν λογαριασμοί νερού ή ρεύματος για αυτόν τον μήνα.")}</p>}
  </section>;
}

function communalInvoiceReference(references) {
  const refs = [...new Set(references.filter(Boolean).map(String))];
  function suffix(index) {
    let result = "";
    while (index > 0) {
      index--;
      result = String.fromCharCode(97 + index % 26) + result;
      index = Math.floor(index / 26);
    }
    return result;
  }
  // Remove only the generated sequence of split invoice suffixes.
  for (const ref of refs) {
    if (ref.length > 1 && ref.endsWith("a")) {
      const base = ref.slice(0, -1);
      if (refs.every((_, i) => refs.includes(base + suffix(i + 1)))) return base;
    }
  }
  return refs.join(", ");
}

function CommunalPlotExpenses({group,month,refresh,apiRequest,initiallyOpen,onSaved}) {
  const t=(en,el)=>uiLanguage==="el"?el:en;
  const groupId=group.id;
  const [open,setOpen]=useState(initiallyOpen);
  const [result,setResult]=useState(null);
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(true);
  useEffect(()=>{
    if(!groupId)return;
    const controller=new AbortController();
    let alive=true;
    setLoading(true);setError("");setResult(null);
    apiRequest(`/grouped-villas/${groupId}/communal-expenses/?month=${month}`,{cache:"no-store",signal:controller.signal})
      .then(data=>{if(alive)setResult(data);})
      .catch(e=>{if(alive)setError(e.message);})
      .finally(()=>{if(alive)setLoading(false);});
    return ()=>{alive=false;controller.abort();};
  },[group,groupId,month,refresh]);
  const ready=result?.month===month&&!loading&&!error;
  const items=ready?result.items||[]:[];
  const villas=ready?result.villas||[]:[];
  const pagination=usePricingPagination(items);
  useEffect(()=>pagination.resetPage(),[month,refresh]);
  const sum=key=>villas.reduce((acc,v)=>acc+Math.round(number(v[key])*100),0)/100;

  const plotNumber=communalPlotNumber(group.name);
  const suffix=searchNormalize(group.name)==="αμμοσ"?" — "+group.name:"";
  const legacyName=/^plot\s+\d+$/i.test(group.name.trim())||searchNormalize(group.name)==="αμμοσ";
  const title=legacyName&&plotNumber!==null?t("Communal expenses — Plot "+plotNumber,"Κοινόχρηστα Οικοπέδου "+plotNumber)+suffix:t("Communal expenses — "+group.name,"Κοινόχρηστα — "+group.name);
  return <article className="overflow-hidden rounded-2xl border border-teal-200 bg-white shadow-sm">
    <button type="button" className="flex w-full flex-wrap items-center justify-between gap-3 bg-teal-50/70 px-4 py-4 text-left hover:bg-teal-100 focus-visible:ring-2 focus-visible:ring-teal-500 sm:px-5" aria-expanded={open} aria-controls={"communal-plot-"+groupId} onClick={()=>setOpen(v=>!v)}>
      <div className="flex min-w-0 items-center gap-3">
        <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-teal-100 text-teal-800"><Building2 size={21}/></span>
        <div className="min-w-0">
          <h3 className="break-words text-base font-bold text-teal-950 sm:text-lg">{title}</h3>
          <p className="text-xs text-slate-600">{group.members?.length||0} {t("villas","βίλες")}{ready&&" · "+items.length+" "+t("shared entries","κοινόχρηστες εγγραφές")}{ready&&result.restricted&&" · "+t("Restricted entries","Περιορισμένες εγγραφές")}</p>
        </div>
      </div>
      <div className="ml-auto flex items-center gap-3">
        <div className="text-right">
          <p className="text-xs text-slate-600">{t("Monthly total","Σύνολο μήνα")}</p>
          <strong className="text-xl font-bold tabular-nums text-teal-900">{ready?money(result.total):loading?"…":"—"}</strong>
        </div>
        <span className="rounded-lg border border-teal-200 bg-white px-3 py-2 text-sm font-semibold text-teal-800">{open?"−":"+"}</span>
      </div>
    </button>
    {error&&<p role="alert" className="error-banner m-4">{error}</p>}
    <div id={"communal-plot-"+groupId} hidden={!open} className="p-4 sm:p-5">
      {loading?<p className="muted">{tr("Loading records from Django...")}</p>:ready&&<>
        {Array.isArray(result.programs)?<PlotPrograms group={group} programs={result.programs} apiRequest={apiRequest} onSaved={onSaved}/>:<p className="muted">{t("Update the backend to manage plot programs.","Ενημερώστε τον διακομιστή για τα προγράμματα οικοπέδου.")}</p>}
        {Array.isArray(result.utility_bills)&&<PlotUtilityBills key={group.id+"-"+month} group={group} month={month} bills={result.utility_bills} apiRequest={apiRequest} onSaved={onSaved}/>}
        {result.restricted&&<p role="alert" className="warning-banner">{t("Some linked charges are hidden by the confidentiality rules. The totals only include accessible entries.","Ορισμένες συνδεδεμένες χρεώσεις αποκρύπτονται λόγω εμπιστευτικότητας. Τα σύνολα αφορούν μόνο τις προσβάσιμες εγγραφές.")}</p>}
        <div className="my-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {[
            [t("Shared work (incl. applicable VAT)","Κοινόχρηστες εργασίες (με ΦΠΑ)"),sum("work_gross")+sum("extras")],
            [t("Shared invoices","Κοινόχρηστα τιμολόγια"),sum("invoices")],
            [t("Water and electricity","Νερό και ρεύμα"),sum("utilities")],
            [t("Plot programs (incl. applicable VAT)","Προγράμματα οικοπέδου (με ΦΠΑ)"),result.program_gross||0],
            [t("Total communal charges","Σύνολο κοινοχρήστων"),result.total]
          ].map(([label,value],i)=><div key={label} className={"rounded-xl border p-4 "+(i===4?"border-teal-800 bg-teal-800 text-white":"border-teal-200 bg-teal-50 text-teal-900")}>
            <p className="text-sm font-medium">{label}</p>
            <p className="mt-2 text-2xl font-bold tabular-nums">{money(value)}</p>
          </div>)}
        </div>
        <h3 className="mb-2 text-base font-semibold text-slate-800">{t("Communal charges per villa","Κατανομή κοινοχρήστων ανά βίλα")}</h3>
        {number(result.program_unallocated)>0&&<p role="alert" className="error-banner mb-3">{t("Program charges cannot be allocated. Check that the plot shares total 1,000 ‰.","Δεν είναι δυνατός ο επιμερισμός προγραμμάτων. Ελέγξτε ότι τα χιλιοστά του οικοπέδου αθροίζονται σε 1.000 ‰.")}</p>}
        <div className="table-scroll rounded-xl border border-teal-200">
          <table className="w-full text-sm">
            <thead><tr>{[t("Villa","Βίλα"),t("Shares (‰)","Χιλιοστά (‰)"),t("Monthly programs incl. VAT","Μηνιαία προγράμματα με ΦΠΑ"),t("Work incl. VAT","Εργασίες με ΦΠΑ"),t("Additional charges","Επιπλέον χρεώσεις"),t("Invoices","Τιμολόγια"),t("Utilities","Νερό / Ρεύμα"),t("Total communal charge","Σύνολο κοινοχρήστων")].map((label,i)=><th key={i} scope="col" className={i?"text-right":"text-left"}>{label}</th>)}</tr></thead>
            <tbody>{villas.map(v=><tr key={v.id}>
              <td><strong className="text-slate-800">{v.name}</strong></td>
              <td className="text-right tabular-nums text-slate-600">{v.xiliosta==null?"—":number(v.xiliosta).toLocaleString("en-GB",{maximumFractionDigits:3})+" ‰"}</td>
              {["programs","work_gross","extras","invoices","utilities"].map(key=><td key={key} className="text-right tabular-nums">{key==="programs"&&number(result.program_unallocated)>0?"—":money(v[key])}</td>)}
              <td className="bg-teal-50 text-right font-bold tabular-nums text-teal-900">{number(result.program_unallocated)>0?"—":money(v.total)}</td>
            </tr>)}
            <tr className="bg-teal-50 font-bold"><td>{t("Total","Σύνολο")}</td><td className="text-right tabular-nums">{(villas.reduce((acc,v)=>acc+Math.round(number(v.xiliosta)*1000),0)/1000).toLocaleString("en-GB",{maximumFractionDigits:3})} ‰</td>{["programs","work_gross","extras","invoices","utilities"].map(key=><td key={key} className="text-right">{key==="programs"&&number(result.program_unallocated)>0?"—":money(sum(key))}</td>)}<td className="text-right">{number(result.program_unallocated)>0?"—":money(result.villa_total??sum("total"))}</td></tr></tbody>
          </table>
        </div>
        <p className="muted mt-2">{t("Plot programs are split by χιλιοστά for the separate communal bill only. These charges are excluded from normal customer statements.","Τα μηνιαία προγράμματα επιμερίζονται βάσει χιλιοστών μόνο για τον ξεχωριστό λογαριασμό κοινοχρήστων. Οι χρεώσεις αυτές δεν περιλαμβάνονται στην κανονική καρτέλα πελάτη.")}</p>
        <h3 className="mt-6 mb-2 text-base font-semibold text-slate-800">{t("Shared work, invoices and utility bills","Κοινόχρηστες εργασίες, τιμολόγια και λογαριασμοί")}</h3>
        <div className="table-scroll rounded-xl border border-teal-200">
          <table className="w-full text-sm">
            <thead><tr><th scope="col">{t("Date","Ημερομηνία")}</th><th scope="col">{t("Description","Περιγραφή")}</th>{villas.map(v=><th key={v.id} scope="col" className="text-right">{v.name}</th>)}<th scope="col" className="text-right">{t("Recorded total","Καταχωρισμένο σύνολο")}</th></tr></thead>
            <tbody>{pagination.visibleRows.map(item=><tr key={item.id}>
              <td className="align-top">{dateLabel(item.date)}</td>
              <td className="align-top">
                <span className={"inline-block rounded-full px-2 py-1 text-xs font-semibold "+(item.kind==="work"?"bg-teal-100 text-teal-800":"bg-blue-100 text-blue-800")}>{item.kind==="work"?t("Work","Εργασία"):item.kind==="water"?t("Water","Νερό"):item.kind==="electricity"?t("Bill","Λογαριασμός"):t("Invoice","Τιμολόγιο")}</span>
                {item.kind!=="invoice"&&<strong className="mt-1 block whitespace-normal text-slate-800">{item.labels.join(", ")}</strong>}
                {!!item.descriptions.length&&<div className="whitespace-normal text-xs text-slate-600">{item.descriptions.join(" · ")}</div>}
                {!!item.references.length&&<div className="whitespace-normal text-xs text-slate-500">{item.kind==="invoice"?communalInvoiceReference(item.references):item.references.join(", ")}</div>}
              </td>
              {villas.map(v=><td key={v.id} className="text-right align-top tabular-nums">{Object.hasOwn(item.allocations,v.id)?money(item.allocations[v.id]):"—"}</td>)}
              <td className="bg-teal-50 text-right align-top font-bold tabular-nums text-teal-900">{money(item.total)}</td>
            </tr>)}
            {!items.length&&<tr><td colSpan={villas.length+3} className="py-6 text-center text-slate-500">{t("No linked common expenses for this month.","Δεν υπάρχουν συνδεδεμένα κοινόχρηστα για αυτόν τον μήνα.")}</td></tr>}
            {!!items.length&&<tr className="bg-teal-50 font-bold"><td colSpan={2}>{t("Recorded total for month","Καταχωρισμένο σύνολο μήνα")}</td>{villas.map(v=><td key={v.id} className="text-right">{money(number(v.work)+number(v.extras)+number(v.invoices)+number(v.utilities))}</td>)}<td className="text-right">{money(sum("work")+sum("extras")+sum("invoices")+sum("utilities"))}</td></tr>}
            </tbody>
          </table>
        </div>
        <PricingTablePagination pagination={pagination}/>
        <p className="muted mt-3">{t("The details show original split amounts. The villa summary applies any additional VAT. Only entries linked to a villa group are included.","Οι λεπτομέρειες εμφανίζουν τα αρχικά ποσά επιμερισμού. Ο πίνακας ανά βίλα εφαρμόζει τυχόν επιπλέον ΦΠΑ. Περιλαμβάνονται μόνο εγγραφές συνδεδεμένες με την ομάδα.")}</p>
      </>}
    </div>
  </article>;
}

function CommunalExpenses({groups,apiRequest,initialSelection}) {
  const t=(en,el)=>uiLanguage==="el"?el:en;
  const [month,setMonth]=useState(initialSelection?.month||getTodayLocalDate().slice(0,7));
  const selectedGroup=groups.some(g=>g.id===initialSelection?.id)?initialSelection.id:null;
  const [refresh,setRefresh]=useState(0);
  return <section className="panel mb-5 p-5">
    <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h2>{t("Communal expenses by plot","Κοινόχρηστα ανά οικόπεδο")}</h2>
        <p className="muted">{t("Shared work, invoices and utility bills for each group of villas.","Κοινόχρηστες εργασίες, τιμολόγια και λογαριασμοί για κάθε ομάδα βιλών.")}</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm font-medium text-slate-600">{t("Month","Μήνας")}
          <input type="month" value={month} min="1900-01" max={getTodayLocalDate().slice(0,7)} onChange={e=>{if(/^\d{4}-\d{2}$/.test(e.target.value))setMonth(e.target.value);}} className="rounded-lg border border-teal-200 bg-white px-3 py-2 text-slate-800"/>
        </label>
        <button type="button" className="refresh-button" disabled={!groups.length} onClick={()=>setRefresh(n=>n+1)}><RefreshCw size={15}/> {t("Refresh","Ανανέωση")}</button>
      </div>
    </div>
    <div className="space-y-3">
      {sortCommunalPlots(groups).map((group,index)=><CommunalPlotExpenses key={group.id} group={group} month={month} refresh={refresh} apiRequest={apiRequest} initiallyOpen={selectedGroup===null?index===0:group.id===selectedGroup} onSaved={()=>setRefresh(n=>n+1)}/>)}
      {!groups.length&&<p className="muted">{t("Create a villa group to view its common expenses.","Δημιουργήστε ομάδα βιλών για να δείτε τα κοινόχρηστα.")}</p>}
    </div>
  </section>;
}

function GroupedVillasPage({data, apiRequest, loadAll, onGroupsChange,initialSelection}) {
  const [form,setForm]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const t=(en,el)=>uiLanguage==='el'?el:en;
  const groups=sortCommunalPlots(data.groupedVillas||[]);
  const total=(form?.members||[]).reduce((sum,m)=>sum+Math.round(Number(m.xiliosta||0)*1000),0);
  function edit(group){setError('');setNotice('');setForm(group?{id:group.id,name:group.name,members:group.members.map(m=>({house:String(m.house),xiliosta:String(m.xiliosta)}))}:{name:'',members:[{house:'',xiliosta:''}]});}
  function memberChange(i,key,value){setForm(old=>({...old,members:old.members.map((m,j)=>j===i?{...m,[key]:value}:m)}));}
  async function refresh(){onGroupsChange(await loadAll('/grouped-villas/'));}
  async function save(e){e.preventDefault();if(busy)return;setError('');setNotice('');if(total!==1000000||!form.members.length||form.members.some(m=>!m.house||Number(m.xiliosta)<=0)||new Set(form.members.map(m=>m.house)).size!==form.members.length){setError(t('Select distinct villas with positive shares totaling 1000.','Επιλέξτε διαφορετικές βίλες με θετικά χιλιοστά και σύνολο 1000.'));return;}setBusy(true);try{await apiRequest(`/grouped-villas/${form.id?form.id+'/':''}`,{method:form.id?'PUT':'POST',body:JSON.stringify({name:form.name.trim(),members:form.members.map(m=>({house:Number(m.house),xiliosta:m.xiliosta}))})});setForm(null);setNotice(t('Group saved.','Η ομάδα αποθηκεύτηκε.'));try{await refresh();}catch(e){setError(t('Saved, but refresh failed: ','Αποθηκεύτηκε, αλλά η ανανέωση απέτυχε: ')+e.message);}}catch(e){setError(e.message);}finally{setBusy(false);}}
  async function remove(group){if(busy||!window.confirm(t('Delete group? ','Διαγραφή ομάδας; ')+group.name))return;setBusy(true);setError('');setNotice('');try{await apiRequest(`/grouped-villas/${group.id}/`,{method:'DELETE'});setNotice(t('Group deleted.','Η ομάδα διαγράφηκε.'));try{await refresh();}catch(e){setError(e.message);}}catch(e){setError(e.message);}finally{setBusy(false);}}
  return <section className="space-y-4"><div className="welcome-row"><div><h1>{t('Communal expenses','Κοινόχρηστα')}</h1><p className="muted">{t('Manage communal expense shares.','Διαχείριση χιλιοστών κοινοχρήστων.')}</p></div><button className="primary-button" disabled={busy||!!form} onClick={()=>edit(null)}>+ {t('Add group','Προσθήκη ομάδας')}</button></div>
  <CommunalExpenses groups={groups} apiRequest={apiRequest} initialSelection={initialSelection}/>
  {error&&<p role="alert" className="text-red-700">{error}</p>}{notice&&<p role="status">{notice}</p>}
  {form&&<form onSubmit={save} className="rounded-xl border border-teal-200 bg-white p-4 space-y-4"><fieldset disabled={busy} className="space-y-4"><label className="block">{t('Group name','Όνομα ομάδας')}<input className="block w-full rounded-lg border p-2" required maxLength={200} value={form.name} onChange={e=>setForm(old=>({...old,name:e.target.value}))}/></label>{form.members.map((m,i)=><div key={i} className="grid gap-2 sm:grid-cols-3 items-end"><label>{t('Villa','Βίλα')}<SearchableSelect required value={m.house} onChange={e=>memberChange(i,'house',e.target.value)}><option value="">{tr('Select')}</option>{data.villas.filter(v=>String(v.id)===m.house||!form.members.some(other=>other.house===String(v.id))).map(v=><option key={v.id} value={String(v.id)}>{v.name}</option>)}</SearchableSelect></label><label>Χιλιοστά<input className="block w-full rounded-lg border p-2" required type="number" min="0.001" max="1000" step="0.001" value={m.xiliosta} onChange={e=>memberChange(i,'xiliosta',e.target.value)}/></label><button type="button" className="refresh-button" disabled={form.members.length===1} onClick={()=>setForm(old=>({...old,members:old.members.filter((_,j)=>j!==i)}))}>{tr('Remove')}</button></div>)}<button type="button" className="refresh-button" onClick={()=>setForm(old=>({...old,members:[...old.members,{house:'',xiliosta:''}]}))}>+ {t('Add villa','Προσθήκη βίλας')}</button><p className={total===1000000?'text-green-700':'text-red-700'}>{t('Total','Σύνολο')}: {total/1000} / 1000</p><div className="flex gap-2"><button className="primary-button" type="submit" disabled={total!==1000000||busy}>{tr('Save record')}</button><button type="button" className="refresh-button" onClick={()=>setForm(null)}>{tr('Cancel')}</button></div></fieldset></form>}
  {groups.map(g=><div key={g.id} className="rounded-xl border border-teal-200 bg-white p-4"><div className="flex flex-wrap justify-between gap-2"><h2 className="font-semibold">{g.name}</h2><div className="flex gap-2"><button className="refresh-button" disabled={busy||!!form} onClick={()=>edit(g)}>{tr('Edit')}</button><button className="refresh-button" disabled={busy||!!form} onClick={()=>remove(g)}>{tr('Delete')}</button></div></div>{g.members.map(m=><div key={m.id} className="flex justify-between border-b py-2"><span>{m.house_name}</span><span>{m.xiliosta} ‰</span></div>)}</div>)}{!groups.length&&<p>{t('No villa groups yet.','Δεν υπάρχουν ομάδες βιλών.')}</p>}</section>;
}

Object.assign(greek,{"Grouped Villas":"Ομάδες Βιλών","Communal expenses":"Κοινόχρηστα"});

function beginZipProgress(progress, phase = "preparing") {
  progress.current = {phase, started: Date.now(), received: 0, total: 0, lastChunk: 0};
}

// Count the actual response bytes, including ZIPs written directly to disk.
async function receiveZip(response, progress, {file = null, maxBytes = Infinity, limitMessage, emptyMessage} = {}) {
  const state = progress.current;
  const length = Number(response.headers.get("Content-Length"));
  state.total = Number.isSafeInteger(length) && length > 0 && !response.headers.get("Content-Encoding") ? length : 0;
  if (!response.body) {
    if (file || Number.isFinite(maxBytes)) throw new Error(emptyMessage);
    const blob = await response.blob();
    if (!blob.size) throw new Error(emptyMessage);
    if (blob.size > maxBytes) throw new Error(limitMessage);
    return blob;
  }
  const reader = response.body.getReader();
  const chunks = [];
  try {
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      if (!value.byteLength) continue;
      state.received += value.byteLength;
      state.lastChunk = Date.now();
      state.phase = "receiving";
      if (state.received > maxBytes) throw new Error(limitMessage);
      if (file) await file.write(value);
      else chunks.push(value);
    }
    if (!state.received) throw new Error(emptyMessage);
    state.phase = "saving";
    if (file) {
      await file.close();
      return null;
    }
    return new Blob(chunks, {type: "application/zip"});
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally {
    reader.releaseLock();
  }
}

function ZipProgressPanel({progress, language}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);
  const t = (en, el) => language === "el" ? el : en;
  const {phase, started, received, total, lastChunk} = progress.current;
  const elapsed = Math.max(0, Math.floor((now - started) / 1000));
  const idle = Math.max(0, Math.floor((now - lastChunk) / 1000));
  const fmt = new Intl.NumberFormat(language === "el" ? "el-GR" : "en-GB", {maximumFractionDigits: 1});
  const amount = n => n < 1024 ? fmt.format(n) + " B" : n < 1048576 ? fmt.format(n / 1024) + " KiB" : fmt.format(n / 1048576) + " MiB";
  const labels = {
    picker: t("Choose where to save the ZIP", "Επιλέξτε πού θα αποθηκευτεί το ZIP"),
    preparing: t("Preparing your ZIP…", "Προετοιμασία του ZIP…"),
    receiving: t("Receiving ZIP data…", "Λήψη δεδομένων ZIP…"),
    saving: t("Saving your ZIP…", "Αποθήκευση του ZIP…"),
  };
  const percent = total && received && received <= total ? Math.floor(100 * received / total) : null;
  return <section aria-label={t("ZIP export progress","Πρόοδος εξαγωγής ZIP")} className="my-3 rounded-xl border border-teal-200 bg-white p-4 text-slate-800 shadow-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <strong role="status" className="inline-flex items-center gap-2 text-sm text-teal-900">
        <RefreshCw size={17} aria-hidden="true" className="motion-safe:animate-spin"/>{labels[phase]}
      </strong>
      <span className="text-xs tabular-nums text-slate-600">{t("Elapsed", "Χρόνος")} {Math.floor(elapsed/60)}:{String(elapsed%60).padStart(2,"0")}</span>
    </div>
    <progress aria-label={t("ZIP transfer", "Μεταφορά ZIP")} max={100} value={percent ?? undefined} className="mt-3 block h-2 w-full accent-teal-700"/>
    <p className="mt-2 text-sm tabular-nums text-slate-600">
      {phase === "preparing" && t("Waiting for the first ZIP data from the server.", "Αναμονή για τα πρώτα δεδομένα ZIP από τον διακομιστή.")}
      {received > 0 && <>{t("Received", "Ελήφθησαν")} {amount(received)}{percent !== null && ` / ${amount(total)} (${percent}%)`}</>}
      {phase === "receiving" && idle >= 5 && <> · {t("Last data received", "Τελευταία λήψη πριν από")} {idle} {t("seconds ago", "δευτ.")}</>}
    </p>
  </section>;
}

function MonthlyArchivePage({apiRequest, token, language}) {
  const t = (en, el) => language === "el" ? el : en;
  const athensMonth = () => {
    const parts = new Intl.DateTimeFormat("en-CA", {timeZone:"Europe/Athens", year:"numeric", month:"2-digit"}).formatToParts(new Date());
    return parts.find(x=>x.type==="year").value+"-"+parts.find(x=>x.type==="month").value;
  };
  const currentMonth = athensMonth();
  const [month, setMonth] = useState(currentMonth);
  const [refresh, setRefresh] = useState(0);
  const [stats, setStats] = useState({});
  const [pending, setPending] = useState(null);
  const [pendingError, setPendingError] = useState("");
  const [errors, setErrors] = useState({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [archiveChecked, setArchiveChecked] = useState(false);
  const locked = busy || deleting || !!confirmDelete;
  const [notice, setNotice] = useState("");
  const [downloadError, setDownloadError] = useState("");
  const activeDownload = useRef(null);
  const archiveProgress = useRef(null);
  const mounted = useRef(true);
  useEffect(()=>{
    mounted.current=true;
    return ()=>{mounted.current=false;activeDownload.current?.abort();};
  },[]);
  const recent = useMemo(()=>{
    const [y,m] = currentMonth.split("-").map(Number);
    const list = Array.from({length:3},(_,i)=>new Date(Date.UTC(y,m-1-i,1)).toISOString().slice(0,7));
    return [...new Set([month,...list])].sort().reverse();
  },[month,currentMonth]);
  useEffect(()=>{
    const controller = new AbortController();
    let alive = true;
    setLoading(true);setErrors({});setStats({});setPending(null);setPendingError("");
    Promise.all([apiRequest("/monthly-archive/?all=1",{signal:controller.signal,cache:"no-store"})
      .then(data=>{if(alive)setPending(data);})
      .catch(e=>{if(alive&&!controller.signal.aborted)setPendingError(e.message);}), ...recent.map(async key=>{
      try {
        const data = await apiRequest("/monthly-archive/?month="+encodeURIComponent(key),{signal:controller.signal,cache:"no-store"});
        if(alive)setStats(old=>({...old,[key]:data}));
      } catch(e) {
        if(alive&&!controller.signal.aborted)setErrors(old=>({...old,[key]:e.message}));
      }
    })]).finally(()=>{if(alive)setLoading(false);});
    return ()=>{alive=false;controller.abort();};
  },[recent,refresh,token]);

  const selected = stats[month];
  const disk = selected || Object.values(stats)[0];
  const total = Number(disk?.total_bytes || 0);
  const used = Number(disk?.used_bytes || 0);
  const free = Number(disk?.free_bytes ?? Math.max(0,total-used));
  const pct = total ? Math.max(0,Math.min(100,used/total*100)) : 0;
  const color = pct >= 90 ? "bg-rose-500" : pct >= 80 ? "bg-amber-500" : "bg-teal-500";
  const size = value => {
    const n=Number(value);
    if(!Number.isFinite(n))return "—";
    if(n===0)return "0 B";
    const i=Math.min(3,Math.max(0,Math.floor(Math.log(n)/Math.log(1024))));
    return (n/1024**i).toLocaleString(language==="el"?"el-GR":"en-GB",{maximumFractionDigits:2})+" "+["B","KiB","MiB","GiB"][i];
  };
  const num = n=>Number(n||0).toLocaleString(language==="el"?"el-GR":"en-GB");
  const monthLabel = key=>new Intl.DateTimeFormat(language==="el"?"el-GR":"en-GB",{month:"long",year:"numeric",timeZone:"UTC"}).format(new Date(key+"-01T00:00:00Z"));
  const changeMonth = value=>{
    if(locked||!value||value>currentMonth)return;
    setMonth(value);setNotice("");setDownloadError("");
  };

  async function downloadArchive(){
    if(activeDownload.current||locked||loading||!pending?.months?.length)return;
    const filename="Paros_Katoikia_All_Months.zip";
    const query="all=1";
    const controller=new AbortController();
    activeDownload.current=controller;
    beginZipProgress(archiveProgress, typeof window.showSaveFilePicker === "function" ? "picker" : "preparing");
    setBusy(true);setNotice("");setDownloadError("");
    let writable=null;
    try {
      // Chrome/Edge can stream huge ZIPs directly to a user-selected file.
      // Other browsers use the existing Blob download pattern for smaller archives.
      let handle=null;
      if(typeof window.showSaveFilePicker==="function"){
        try{
          handle=await window.showSaveFilePicker({suggestedName:filename,types:[{description:"ZIP archive",accept:{"application/zip":[".zip"]}}]});
        }catch(e){
          if(e.name==="AbortError")return;
          if(e.name!=="SecurityError"&&e.name!=="NotSupportedError")throw e;
        }
      }
      if(!handle && Number(pending.available_bytes)>512*1024*1024){
        throw new Error(t("For archives over 512 MiB, use Chrome or Edge to save the ZIP directly to disk.","Για αρχεία άνω των 512 MiB, χρησιμοποιήστε Chrome ή Edge για απευθείας αποθήκευση του ZIP στον δίσκο."));
      }
      archiveProgress.current.phase = "preparing";
      const response=await apiFetch(API_URL+"/monthly-archive/export/?"+query,{
        headers:{Authorization:"Bearer "+token},cache:"no-store",signal:controller.signal
      });
      if(!response.ok){
        const body=await response.json().catch(()=>({}));
        throw new Error(body.detail||body.message||t("Archive export failed.","Η εξαγωγή απέτυχε."));
      }
      if (handle) writable = await handle.createWritable();
      const blob = await receiveZip(response, archiveProgress, {
        file: writable,
        maxBytes: handle ? Infinity : 512*1024*1024,
        limitMessage: t("This ZIP exceeds 512 MiB. Use Chrome or Edge to save directly to disk.","Το ZIP ξεπερνά τα 512 MiB. Χρησιμοποιήστε Chrome ή Edge για απευθείας αποθήκευση."),
        emptyMessage: t("No ZIP data received.","Δεν ελήφθησαν δεδομένα ZIP."),
      });
      writable = null;
      if (blob) {
        const url=URL.createObjectURL(blob), a=document.createElement("a");
        a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();
        setTimeout(()=>URL.revokeObjectURL(url),60000);
      }
      if(mounted.current){
        setNotice(t("Download completed. Open and verify the ZIP on your computer. No files have been deleted.","Η λήψη ολοκληρώθηκε. Ανοίξτε και ελέγξτε το ZIP στον υπολογιστή σας. Δεν διαγράφηκε κανένα αρχείο."));
        setRefresh(n=>n+1);
      }
    }catch(e){
      if(writable)await writable.abort().catch(()=>{});
      if(mounted.current&&e.name!=="AbortError")setDownloadError(e.message);
    }finally{
      if(activeDownload.current===controller)activeDownload.current=null;
      if(mounted.current)setBusy(false);
    }
  }

  const sameDayMessage = t("You must download the archive for the selected month today before deleting its files.","Πρέπει να κατεβάσετε το αρχείο του επιλεγμένου μήνα σήμερα πριν διαγράψετε τα αρχεία του.");

  function beginDelete(){
    if(!selected||locked||loading)return;
    setNotice("");setDownloadError("");
    if(!selected.downloaded_today){setDownloadError(sameDayMessage);return;}
    if(!Number(selected.deletable_files)){
      setNotice(t("No files are eligible for cleanup in this month.","Δεν υπάρχουν αρχεία προς διαγραφή για αυτόν τον μήνα."));
      return;
    }
    setArchiveChecked(false);
    setConfirmDelete({month,files:selected.deletable_files,bytes:selected.deletable_bytes});
  }

  async function confirmDeletion(){
    if(!confirmDelete||!archiveChecked||deleting||busy||confirmDelete.month!==month)return;
    setDeleting(true);setNotice("");setDownloadError("");
    try{
      const data=await apiRequest("/monthly-archive/delete-files/",{
        method:"POST",body:JSON.stringify({month:confirmDelete.month,confirmed:true})
      });
      if(mounted.current)setNotice(t(
        num(data.deleted_files)+" files removed from the server. All database records were retained.",
        "Διαγράφηκαν "+num(data.deleted_files)+" αρχεία από τον διακομιστή. Όλες οι εγγραφές της βάσης διατηρήθηκαν."
      ));
    }catch(e){
      if(mounted.current)setDownloadError(e.message.includes("You must download the archive for the selected month today")?sameDayMessage:e.message);
    }finally{
      if(mounted.current){setDeleting(false);setConfirmDelete(null);setArchiveChecked(false);setRefresh(n=>n+1);}
    }
  }

  return <section className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="!mb-1">{t("Storage & Archive","Αποθήκευση & Αρχειοθέτηση")}</h1>
        <p className="text-sm text-slate-500">{t("Render persistent disk · monthly offline backups","Μόνιμος δίσκος Render · μηνιαία αντίγραφα ασφαλείας")}</p>
      </div>
      <button type="button" disabled={loading||locked} onClick={()=>setRefresh(v=>v+1)} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-bold text-slate-700 shadow-sm hover:bg-teal-50 disabled:opacity-50"><RefreshCw size={17} className={loading?"animate-spin":""}/>{t("Refresh","Ανανέωση")}</button>
    </div>

    <div className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-teal-950 px-5 py-5 text-white sm:px-7">
        <div className="flex items-center gap-3"><span className="rounded-2xl bg-white/10 p-3"><HardDrive size={25}/></span><div><div className="font-bold">{t("Persistent disk","Μόνιμος δίσκος")}</div><div className="mt-1 text-xs text-teal-200">/var/data/media</div></div></div>
        {disk&&<span className={"rounded-full px-3 py-1.5 text-xs font-bold "+(pct>=90?"bg-rose-100 text-rose-800":pct>=80?"bg-amber-100 text-amber-900":"bg-teal-100 text-teal-900")}>{pct>=90?t("Critical capacity","Κρίσιμη χωρητικότητα"):pct>=80?t("Archive recommended","Συνιστάται αρχειοθέτηση"):t("Normal capacity","Κανονική χωρητικότητα")}</span>}
      </div>
      <div className="p-5 sm:p-7">
        <div className="grid gap-3 sm:grid-cols-3">
          {[[t("Used storage","Χρησιμοποιημένος χώρος"),disk?size(used):"—","text-slate-900"],[t("Available storage","Διαθέσιμος χώρος"),disk?size(free):"—","text-teal-800"],[t("Total capacity","Συνολική χωρητικότητα"),disk?size(total):"—","text-slate-900"]].map(([label,value,cls])=><div key={label} className="min-w-0 rounded-2xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-semibold text-slate-500">{label}</div><div className={"mt-2 text-2xl font-extrabold tabular-nums "+cls}>{value}</div></div>)}
        </div>
        <div className="mt-6 flex items-end justify-between"><div className="text-sm font-bold text-slate-700">{t("Disk usage","Χρήση δίσκου")}</div><div className="text-2xl font-extrabold tabular-nums text-teal-900">{disk?pct.toFixed(1)+"%":"—"}</div></div>
        <div className="relative mt-3 h-4 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label={t("Disk usage","Χρήση δίσκου")} aria-valuenow={disk?Math.round(pct):undefined} aria-valuemin={0} aria-valuemax={100}>
          <div className={"h-full rounded-full transition-all "+color} style={{width:pct+"%"}}/>
          <div className="absolute inset-y-0 border-l-2 border-dashed border-slate-600/70" style={{left:"80%"}}/>
          <div className="absolute inset-y-0 border-l-2 border-dashed border-rose-700/70" style={{left:"90%"}}/>
        </div>
        <div className="mt-2 flex flex-wrap justify-between gap-1 text-xs text-slate-500"><span>0%</span><span>{t("Warning at 80% · critical at 90%","Προειδοποίηση 80% · κρίσιμο 90%")}</span><span>100%</span></div>
        {disk&&pct>=80&&<p role="status" className={"mt-4 rounded-xl p-3 text-sm font-semibold "+(pct>=90?"bg-rose-50 text-rose-800":"bg-amber-50 text-amber-900")}>{t("Download and verify an archive of older files to prepare for cleanup.","Κατεβάστε και ελέγξτε ένα αρχείο παλαιότερων μηνών για εκκαθάριση.")}</p>}
      </div>
    </div>

    <div className="rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-100 p-5">
        <div><h2>{t("Monthly files","Μηνιαία αρχεία")}</h2><p className="mt-1 text-sm text-slate-500">{t("All customers, including confidential customers, company and communal documents.","Όλοι οι πελάτες, συμπεριλαμβανομένων των εμπιστευτικών, εταιρικά και κοινόχρηστα αρχεία.")}</p></div>
        <label className="grid gap-1 text-xs font-semibold text-slate-600">{t("Select month","Επιλογή μήνα")}<input type="month" max={currentMonth} value={month} disabled={locked} onChange={e=>changeMonth(e.target.value)} className="min-h-11 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 disabled:opacity-50"/></label>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm"><thead className="bg-slate-50 text-xs font-bold text-slate-500"><tr><th className="px-5 py-3 text-left">{t("Month","Μήνας")}</th><th className="px-4 py-3 text-right">{t("Files online","Διαθέσιμα αρχεία")}</th><th className="px-4 py-3 text-right">{t("Size","Μέγεθος")}</th><th className="px-4 py-3 text-right">{t("Unavailable","Μη διαθέσιμα")}</th><th className="px-5 py-3 text-left">{t("Export today","Εξαγωγή σήμερα")}</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {recent.map(key=>{const row=stats[key];return <tr key={key} className={key===month?"bg-teal-50/60":"hover:bg-slate-50"}><td className="px-5 py-4"><button type="button" disabled={locked} onClick={()=>changeMonth(key)} className={"flex items-center gap-2 text-left font-bold capitalize "+(key===month?"text-teal-800":"text-slate-700")}><span className={"h-2 w-2 shrink-0 rounded-full "+(key===month?"bg-teal-600":"bg-slate-300")}/>{monthLabel(key)}</button></td><td className="px-4 py-4 text-right tabular-nums font-semibold">{row?num(row.available_files):"—"}</td><td className="px-4 py-4 text-right tabular-nums">{row?size(row.available_bytes):"—"}</td><td className="px-4 py-4 text-right tabular-nums">{row?num(row.missing_files):"—"}</td><td className="px-5 py-4">{row?<span className={"inline-flex rounded-full px-2.5 py-1 text-xs font-semibold "+(row.downloaded_today?"bg-emerald-100 text-emerald-800":"bg-slate-100 text-slate-600")}>{row.downloaded_today?t("Completed","Ολοκληρώθηκε"):t("Not yet","Εκκρεμεί")}</span>:<span className="text-xs text-slate-500">{errors[key]?t("Unavailable","Μη διαθέσιμο"):t("Loading…","Φόρτωση…")}</span>}</td></tr>;})}
          </tbody>
        </table>
      </div>
      {errors[month]&&<p role="alert" className="m-4 rounded-xl bg-rose-50 p-3 text-sm text-rose-800">{errors[month]}</p>}
      <div className="grid gap-3 border-t border-slate-100 p-5 sm:grid-cols-3">
        <div><div className="text-xs text-slate-500">{t("Selected month","Επιλεγμένος μήνας")}</div><div className="mt-1 font-bold capitalize text-slate-800">{monthLabel(month)}</div></div>
        <div><div className="text-xs text-slate-500">{t("Eligible for cleanup","Διαθέσιμα για εκκαθάριση")}</div><div className="mt-1 font-bold text-slate-800">{selected?num(selected.deletable_files):"—"} {t("files","αρχεία")}</div></div>
        <div><div className="text-xs text-slate-500">{t("Potential space recovered","Δυνητική ανάκτηση χώρου")}</div><div className="mt-1 font-bold text-teal-800">{selected?size(selected.deletable_bytes):"—"}</div></div>
      </div>
    </div>

    <div className="grid gap-4 lg:grid-cols-2">
      <div className="flex flex-col gap-3 rounded-2xl border border-teal-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2"><Download size={20} className="text-teal-700"/><h2>{t("Export ZIP","Εξαγωγή ZIP")}</h2></div>
        <p className="text-sm leading-relaxed text-slate-600">{t("Includes monthly and construction statement PDFs, customer attachments, company expenses and communal documents.","Περιλαμβάνει μηνιαίες καταστάσεις και καταστάσεις κατασκευαστικών έργων PDF, αρχεία πελατών, εταιρικές δαπάνες και κοινόχρηστα.")}</p>
        <div className="rounded-xl border border-teal-200 bg-teal-50 p-4">
          <div className="font-bold text-teal-950">{t("All pending months","Όλοι οι εκκρεμείς μήνες")}</div>
          <p className="mt-1 text-xs text-teal-800">{t("Includes months with files still online and months not previously exported, plus the current month. Each month keeps its own folder.","Περιλαμβάνει μήνες με διαθέσιμα αρχεία, μήνες χωρίς προηγούμενη εξαγωγή και τον τρέχοντα μήνα. Κάθε μήνας διατηρεί τον δικό του φάκελο.")}</p>
          {pending&&<div className="my-3 text-sm text-teal-900"><strong>{num(pending.months.length)} {t("months","μήνες")}</strong> · {size(pending.available_bytes)} {t("attachments","συνημμένα")}<div className="mt-2 max-h-24 overflow-y-auto text-xs">{pending.months.map(monthLabel).join(" · ")}</div></div>}
          {pendingError&&<p role="alert" className="my-2 text-xs text-rose-800">{pendingError}</p>}
          {busy && <ZipProgressPanel progress={archiveProgress} language={language}/>}
          <button type="button" disabled={!pending?.months?.length||locked||loading} onClick={downloadArchive} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-teal-800 px-4 py-3 text-sm font-bold text-white hover:bg-teal-950 disabled:opacity-50">{busy?<RefreshCw size={18} className="animate-spin"/>:<Download size={18}/>} {busy?t("Preparing / downloading…","Προετοιμασία / λήψη…"):t("Export All Pending Months","Εξαγωγή όλων των εκκρεμών μηνών")}</button>
        </div>
      </div>
      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2"><LockKeyhole size={20} className="text-slate-500"/><h2>{t("Delete monthly files","Διαγραφή μηνιαίων αρχείων")}</h2></div>
        <p className="text-sm leading-relaxed text-slate-600">{t("Remove only eligible attachments for the selected month. Historical database records and amounts are retained.","Διαγράφονται μόνο τα επιλέξιμα αρχεία του επιλεγμένου μήνα. Οι ιστορικές εγγραφές και τα ποσά παραμένουν στη βάση.")}</p>
        <div className="rounded-xl bg-amber-50 p-3 text-xs font-semibold text-amber-900">{t("Download and verify the ZIP today before deleting the files.","Κατεβάστε και ελέγξτε το ZIP σήμερα πριν από τη διαγραφή των αρχείων.")}</div>
        <button type="button" disabled={!selected||locked||loading} onClick={beginDelete} className="mt-auto inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-bold text-rose-800 hover:bg-rose-100 disabled:opacity-50"><LockKeyhole size={17}/>{deleting?t("Deleting…","Διαγραφή…"):t("Delete Files","Διαγραφή αρχείων")}</button>
      </div>
    </div>
    {notice&&<p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-semibold text-emerald-800">{notice}</p>}
    {downloadError&&<p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm font-semibold text-rose-800">{downloadError}</p>}
    {confirmDelete&&createPortal(<div className="fixed inset-0 z-[10000] flex items-center justify-center bg-slate-950/60 p-4" onKeyDown={e=>{if(e.key==="Escape"&&!deleting){setConfirmDelete(null);setArchiveChecked(false);}}}>
      <div role="dialog" aria-modal="true" aria-labelledby="archive-delete-title" className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl">
        <h2 id="archive-delete-title" className="!mb-2 text-xl font-bold text-rose-800">{t("Confirm file deletion","Επιβεβαίωση διαγραφής αρχείων")}</h2>
        <p className="text-sm text-slate-600">{t("Files will no longer be available online. Keep your downloaded ZIP safely backed up. No database records will be deleted.","Τα αρχεία δεν θα είναι πλέον διαθέσιμα online. Φυλάξτε με ασφάλεια το ZIP. Δεν θα διαγραφούν εγγραφές από τη βάση.")}</p>
        <dl className="my-4 grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-4 text-sm">
          <dt className="text-slate-500">{t("Month","Μήνας")}</dt><dd className="text-right font-bold capitalize">{monthLabel(confirmDelete.month)}</dd>
          <dt className="text-slate-500">{t("Eligible files","Επιλέξιμα αρχεία")}</dt><dd className="text-right font-bold">{num(confirmDelete.files)}</dd>
          <dt className="text-slate-500">{t("Space recovered","Ανάκτηση χώρου")}</dt><dd className="text-right font-bold">{size(confirmDelete.bytes)}</dd>
        </dl>
        <label className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm font-semibold text-amber-950"><input autoFocus type="checkbox" className="mt-1 h-4 w-4 shrink-0" disabled={deleting} checked={archiveChecked} onChange={e=>setArchiveChecked(e.target.checked)}/>{t("I saved and opened today's ZIP for this month and verified its contents.","Αποθήκευσα και άνοιξα το σημερινό ZIP του συγκεκριμένου μήνα και έλεγξα το περιεχόμενό του.")}</label>
        <div className="mt-5 flex flex-wrap justify-end gap-3">
          <button type="button" disabled={deleting} onClick={()=>{setConfirmDelete(null);setArchiveChecked(false);}} className="rounded-xl border border-slate-200 px-4 py-2.5 text-sm font-bold text-slate-700 disabled:opacity-50">{t("Cancel","Ακύρωση")}</button>
          <button type="button" disabled={!archiveChecked||deleting} onClick={confirmDeletion} className="inline-flex items-center gap-2 rounded-xl bg-rose-700 px-4 py-2.5 text-sm font-bold text-white hover:bg-rose-800 disabled:opacity-50">{deleting&&<RefreshCw size={16} className="animate-spin"/>}{deleting?t("Deleting…","Διαγραφή…"):t("Delete files permanently","Οριστική διαγραφή αρχείων")}</button>
        </div>
      </div>
    </div>,document.body)}
  </section>;
}

function statementEmailMoney(value,lang) {
  const clean=String(value??"").trim().replace(",",".");
  if(!/^\d+(?:\.\d{1,2})?$/.test(clean)||!Number.isFinite(Number(clean)))return "";
  return new Intl.NumberFormat(lang==="el"?"el-GR":"en-GB",{style:"currency",currency:"EUR"}).format(Number(clean));
}

function statementEmailDraft({name,title,month,lang,common,wishes,personal,legacy,previous,total}) {
  const period=new Date(month+"-01T12:00:00Z");
  const monthLabel=new Intl.DateTimeFormat(lang==="el"?"el-GR":"en-GB",{month:"long",timeZone:"UTC"}).format(period);
  const greekMonths=["Ιανουαρίου","Φεβρουαρίου","Μαρτίου","Απριλίου","Μαΐου","Ιουνίου","Ιουλίου","Αυγούστου","Σεπτεμβρίου","Οκτωβρίου","Νοεμβρίου","Δεκεμβρίου"];
  const monthBody=lang==="el"?greekMonths[period.getUTCMonth()]:monthLabel;
  const subject=(name+" "+monthLabel+" "+month.slice(0,4)).toLocaleUpperCase(lang);
  const greeting=lang==="el"?(title==="mr"?"Αγαπητέ κ. "+name:title==="mrs"?"Αγαπητή κα "+name:"Αγαπητέ/ή "+name)+", καλησπέρα σας,":"Dear "+(title==="mr"?"Mr.":title==="mrs"?"Mrs ":"")+name+", Good afternoon,";
  const opening=legacy?(lang==="el"?"Σας αποστέλλουμε συνημμένα την καρτέλα του μήνα "+monthBody+".":"Below you will find attached the file for your monthly account of "+monthBody+"."):(lang==="el"?"Σας αποστέλλουμε συνημμένα τις καταστάσεις του μήνα "+monthBody+".":"Please find attached your account statements for "+monthBody+".");
  const prev=statementEmailMoney(previous,lang),balance=statementEmailMoney(total,lang);
  const amountsReady=!!prev&&!!balance&&Number(String(previous).replace(",","."))>0&&Number(String(total).replace(",","."))>=Number(String(previous).replace(",","."));
  const reminder=!(legacy&&amountsReady)?"":lang==="el"
    ?"Θα θέλαμε να σας ενημερώσουμε ότι έχουμε προχωρήσει σε αλλαγή του συστήματος τιμολόγησής μας. Καθώς εκκρεμεί υπόλοιπο ύψους "+prev+" από τιμολόγιο που εκδόθηκε μέσω του προηγούμενου συστήματος, σας παρακαλούμε να το τακτοποιήσετε, ώστε να κλείσουμε την εκκρεμότητα στο προηγούμενο σύστημα.\n\nΤο συνολικό οφειλόμενο ποσό, συμπεριλαμβανομένου του τιμολογίου του μήνα "+monthBody+", ανέρχεται σε "+balance+".\n\nΠαρακαλούμε ενημερώστε μας σχετικά με την ημερομηνία εξόφλησης."
    :"We would like to inform you that, as you may notice, we have switched to a new invoicing system. As there is an outstanding balance of "+prev+" from an invoice issued through our previous system, we kindly ask you to settle this amount so that we can close the outstanding balance in our previous system.\n\nThe total outstanding amount, including the "+monthBody+" invoice, is "+balance+".\n\nPlease let us know when the payments will be made.";
  return {subject,body:[greeting,opening+(common&&!legacy?" "+common.trim():""),reminder,personal,legacy?common:"",wishes].filter(x=>String(x||"").trim()).map(x=>String(x).trim()).join("\n\n"),amountsReady};
}

function StatementEmailComposer({customers, language, apiRequest}) {
  const t=(en,el)=>language==="el"?el:en;
  const [month,setMonth]=useState(getTodayLocalDate().slice(0,7));
  const [editorLanguage,setEditorLanguage]=useState(language==="el"?"el":"en");
  const [occasion,setOccasion]=useState("normal");
  const [common,setCommon]=useState({en:"If you have any questions, please feel free to get in touch.",el:"Παραμένουμε στη διάθεσή σας για οποιαδήποτε διευκρίνιση."});
  const [holidayText,setHolidayText]=useState("");
  const [holidaySubject,setHolidaySubject]=useState("Happy holidays");
  const [holidayFiles,setHolidayFiles]=useState([]);
  const [balanceState,setBalanceState]=useState({month:"",status:"loading",data:null});
  const [refreshBalances,setRefreshBalances]=useState(0);
  const [epsilonFiles,setEpsilonFiles]=useState({});
  const [pdfError,setPdfError]=useState("");
  const apiRef=useRef(apiRequest);
  apiRef.current=apiRequest;
  useEffect(()=>{
    const controller=new AbortController();
    let alive=true;
    setBalanceState({month,status:"loading",data:null});
    apiRef.current("/customers/statement-balances/?month="+encodeURIComponent(month),{signal:controller.signal,cache:"no-store"}).then(data=>{
      if(alive)setBalanceState({month,status:"ready",data});
    }).catch(error=>{if(alive)setBalanceState({month,status:"error",data:null,error:String(error.message||error)});});
    return()=>{alive=false;controller.abort();};
  },[month,refreshBalances]);
  const [customerNames,setCustomerNames]=useState({});
  const [customerTitles,setCustomerTitles]=useState({});
  const [selected,setSelected]=useState({});
  const [extras,setExtras]=useState({});
  const [previewId,setPreviewId]=useState("");
  const [query,setQuery]=useState("");
  const [filter,setFilter]=useState("all");
  const [attachments,setAttachments]=useState({statement:true,invoices:true,communal:true,construction:true});
  const [copyStatus,setCopyStatus]=useState("");
  const previewRef=useRef(null);
  const balanceData=balanceState.month===month&&balanceState.status==="ready"?balanceState.data:null;
  const recipientSource=balanceData?.customers||customers;
  const balanceMap=useMemo(()=>Object.fromEntries((balanceData?.balances||[]).map(r=>[String(r.customer_id),r])),[balanceData]);
  const hasEmail=r=>/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(r.email);
  const billedOnly=occasion==="normal"&&filter!=="everyone";
  const rows=useMemo(()=>recipientSource.filter(c=>c.id!=null&&(!billedOnly||Number(balanceMap[c.id]?.amount_due)>0)).map(c=>({
    id:String(c.id), name:String(c.name||c.company_name||"").trim()||"—",
    email:String(c.email||"").trim(), confidential:!!c.is_confidential,
    language:/\p{Script=Greek}/u.test(String(c.name||c.company_name||""))?"el":"en",
  })).sort((a,b)=>a.name.localeCompare(b.name,language,{numeric:true,sensitivity:"base"})),[recipientSource,language,billedOnly,balanceMap]);
  useEffect(()=>{
    if(occasion!=="normal"||!balanceData)return;
    const due=balanceData.customers.filter(c=>Number(balanceMap[c.id]?.amount_due)>0&&hasEmail({email:String(c.email||"").trim()}));
    setSelected(Object.fromEntries(due.map(c=>[c.id,true])));
    setPreviewId(String(due[0]?.id??""));
  },[balanceData,occasion,balanceMap]);

  const eligible=rows.filter(hasEmail);
  const needsReminder=r=>balanceData?.reminders_available===true&&Number(balanceMap[r.id]?.previous_remaining)>0&&Number(balanceMap[r.id]?.amount_due)>0;
  const reminderRows=eligible.filter(needsReminder);
  const chosen=eligible.filter(r=>selected[r.id]&&(occasion!=="reminder"||needsReminder(r)));
  const preview=rows.find(r=>r.id===previewId)||chosen[0]||eligible[0]||rows[0];
  const previewLanguage=preview?.language||editorLanguage;
  const personalKey=r=>month+":"+r.id;
  const pdfsFor=r=>r&&!r.confidential?(epsilonFiles[personalKey(r)]||[]):[];
  const addPdfs=(r,files)=>{
    if(!r||r.confidential)return;
    const valid=Array.from(files||[]).filter(f=>/\.pdf$/i.test(f.name)&&(!f.type||f.type==="application/pdf"));
    setPdfError(valid.length!==files.length?t("Only PDF files are accepted.","Επιτρέπονται μόνο αρχεία PDF."):"");
    if(!valid.length)return;
    setEpsilonFiles(old=>{
      const key=personalKey(r), list=[...(old[key]||[])];
      valid.forEach(file=>{if(!list.some(f=>f.name===file.name&&f.size===file.size&&f.lastModified===file.lastModified))list.push(file);});
      return {...old,[key]:list};
    });
  };
  const removePdf=(r,index)=>setEpsilonFiles(old=>({...old,[personalKey(r)]:pdfsFor(r).filter((_,i)=>i!==index)}));
  const missingPdfs=chosen.filter(r=>!r.confidential&&!pdfsFor(r).length);

  const personal=preview?extras[personalKey(preview)]||"":"";
  const customerName=preview?(customerNames[preview.id]??preview.name.split(/\s+/)[0]):t("Customer","Πελάτης");
  const customerTitle=preview?customerTitles[preview.id]||"":"";
  const balance=preview?balanceMap[preview.id]:null;
  const canRemind=preview&&needsReminder(preview);
  const draft=statementEmailDraft({
    name:customerName||preview?.name||"Customer",title:customerTitle,month,lang:previewLanguage,
    common:common[previewLanguage],wishes:"",personal:occasion==="holiday"?"":personal,
    legacy:false,previous:"",total:""
  });
  const holidayGreeting=draft.body.split("\n\n")[0];
  const reminderText=canRemind?(previewLanguage==="el"
    ?"Θα θέλαμε να σας υπενθυμίσουμε ευγενικά ότι το υπόλοιπο προηγούμενων μηνών που παραμένει ανεξόφλητο ανέρχεται σε "+statementEmailMoney(balance.previous_remaining,"el")+".\n\nΗ συνολική οφειλή σας, συμπεριλαμβανομένων των χρεώσεων του επιλεγμένου μήνα και των καταχωρημένων πληρωμών, ανέρχεται σε "+statementEmailMoney(balance.amount_due,"el")+".\n\nΠαρακαλούμε ενημερώστε μας σχετικά με την ημερομηνία εξόφλησης."
    :"We would like to kindly remind you that the outstanding balance from previous months is "+statementEmailMoney(balance.previous_remaining,"en")+".\n\nYour total outstanding balance, including this month's charges and recorded payments, is "+statementEmailMoney(balance.amount_due,"en")+".\n\nPlease let us know when payment will be made. Thank you."):null;
  const renderedSubject=occasion==="holiday"?[customerName.toLocaleUpperCase(previewLanguage),holidaySubject.trim()].filter(Boolean).join(" - "):occasion==="reminder"?draft.subject+(previewLanguage==="el"?" - ΥΠΕΝΘΥΜΙΣΗ":" - PAYMENT REMINDER"):draft.subject;
  const renderedBody=occasion==="holiday"?[holidayGreeting,holidayText.trim()].filter(Boolean).join("\n\n"):occasion==="reminder"?canRemind?[holidayGreeting,reminderText,personal].filter(Boolean).join("\n\n"):t("No unpaid previous balance available for this customer.","Δεν υπάρχει διαθέσιμη ανεξόφλητη παλαιότερη οφειλή για αυτόν τον πελάτη."):draft.body;
  const setPersonal=value=>{if(preview)setExtras(old=>({...old,[personalKey(preview)]:value}));};
  const selectReminders=()=>{
    setOccasion("reminder");setFilter("reminder");setQuery("");
    setSelected(Object.fromEntries(reminderRows.map(r=>[r.id,true])));
    if(reminderRows.length)setPreviewId(reminderRows[0].id);
  };
  const changeOccasion=value=>{
    if(value==="reminder"){selectReminders();return;}
    setOccasion(value);setFilter("all");setQuery("");setSelected({});pagination.resetPage();
  };
  const copyPreview=async()=>{try{await navigator.clipboard.writeText(renderedSubject+"\n\n"+renderedBody);setCopyStatus(t("Copied","Αντιγράφηκε"));}catch{setCopyStatus(t("Copy unavailable","Η αντιγραφή δεν είναι διαθέσιμη"));}};
  useEffect(()=>{setCopyStatus("");},[renderedSubject,renderedBody]);
  const filtered=rows.filter(r=>searchMatch([r.name,r.email],query)&&(filter==="all"||filter==="everyone"||filter==="selected"&&selected[r.id]&&hasEmail(r)||filter==="missing"&&!hasEmail(r)||filter==="personal"&&extras[personalKey(r)]?.trim()||filter==="reminder"&&needsReminder(r)||filter==="confidential"&&r.confidential||filter==="epsilon"&&!r.confidential&&!pdfsFor(r).length));
  const pagination=usePricingPagination(filtered);
  const visibleEligible=filtered.filter(r=>hasEmail(r)&&(occasion!=="reminder"||needsReminder(r)));
  const allVisible=visibleEligible.length>0&&visibleEligible.every(r=>selected[r.id]);
  const toggleFiltered=()=>setSelected(old=>{const next={...old};visibleEligible.forEach(r=>{next[r.id]=!allVisible;});return next;});
  const attachmentOptions=[
    ["statement",t("Monthly statement (PDF)","Μηνιαία καρτέλα (PDF)")],
    ["invoices",t("Invoices and bills (ZIP)","Τιμολόγια και λογαριασμοί (ZIP)")],
    ["communal",t("Communal statement, if applicable","Κοινόχρηστα, όπου υπάρχουν")],
    ["construction",t("Construction statement, if applicable","Κατασκευαστικά έργα, όπου υπάρχουν")]
  ];
  const showStatementAttachments=occasion==="normal";
  const field="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 focus:border-teal-500 focus:outline-none";
  const secondary="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40";
  const card="min-w-0 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm";
  return <section className="space-y-5" aria-label={t("Statement email composer","Αποστολή μηνιαίων καταστάσεων")}>
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-3"><div className="flex h-12 w-12 items-center justify-center rounded-xl bg-teal-700 text-white"><Mail size={24}/></div><div><h1 className="!mb-1">{t("Monthly statement emails","Αποστολή μηνιαίων καταστάσεων")}</h1><p className="text-sm text-slate-500">{t("Prepare personalized statements and messages.","Προετοιμασία εξατομικευμένων email και καταστάσεων.")}</p></div></div>
      <label className="text-sm font-semibold text-slate-700">{t("Billing month","Μήνας χρέωσης")}<input type="month" value={month} onChange={e=>{if(e.target.value){setMonth(e.target.value);setSelected({});setFilter(occasion==="reminder"?"reminder":"all");setQuery("");pagination.resetPage();}}} className={field+" mt-1"} /></label>
    </div>
    <div role="status" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"><strong>{t("Preview mode","Λειτουργία προεπισκόπησης")}</strong> · {t("Balances come from Django. Email sending is not connected; drafts and attached files are temporary.","Τα υπόλοιπα προέρχονται από το Django. Η αποστολή email δεν έχει συνδεθεί· τα πρόχειρα και τα συνημμένα είναι προσωρινά.")}</div>
    <div className="grid gap-3 sm:grid-cols-3">
      {[[t("Available customers","Διαθέσιμοι πελάτες"),rows.length],[t("Selected recipients","Επιλεγμένοι παραλήπτες"),chosen.length],[t("Missing or invalid email","Χωρίς έγκυρο email"),rows.length-eligible.length]].map(([label,count],i)=><div key={label} className={card}><div className="text-sm text-slate-500">{label}</div><div className={"mt-2 text-3xl font-semibold tabular-nums "+(i===1?"text-teal-700":i===2?"text-amber-700":"text-slate-900")}>{count}</div></div>)}
    </div>
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <div className={card+" space-y-4"}>
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="!mb-0 text-lg font-semibold">{t("Email template","Πρότυπο email")}</h2><div className="inline-flex rounded-lg bg-slate-100 p-1">{[["en","English"],["el","Ελληνικά"]].map(([value,label])=><button type="button" key={value} aria-pressed={editorLanguage===value} onClick={()=>setEditorLanguage(value)} className={"rounded-md px-3 py-2 text-sm font-semibold "+(editorLanguage===value?"bg-white text-teal-800 shadow-sm":"text-slate-500")}>{label}</button>)}</div></div>
        <div><label className="block text-sm font-semibold">{t("Message template","Πρότυπο μηνύματος")}</label><div className="mt-2 grid grid-cols-3 gap-2">{[["normal",t("Normal statement","Μηνιαία κατάσταση")],["holiday",t("Holidays","Γιορτές")],["reminder",t("Payment reminder","Υπενθύμιση οφειλής")]].map(([key,label])=><button type="button" key={key} aria-pressed={occasion===key} onClick={()=>changeOccasion(key)} className={"rounded-lg border px-3 py-3 text-left text-sm font-semibold "+(occasion===key?"border-teal-500 bg-teal-50 text-teal-800":"border-slate-200 bg-white text-slate-600")}>{label}</button>)}</div></div>
        <div className="rounded-xl border border-slate-200 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2"><strong className="text-sm">{t("Statement balances","Υπόλοιπα καρτελών")}</strong><button className={secondary} type="button" onClick={()=>setRefreshBalances(v=>v+1)}>{t("Refresh","Ανανέωση")}</button></div>
          <p className="mt-2 text-sm text-slate-600">{balanceState.month!==month||balanceState.status==="loading"?t("Loading balances…","Φόρτωση υπολοίπων…"):balanceState.status==="error"?t("Balances unavailable. Please refresh after backend deployment.","Μη διαθέσιμα υπόλοιπα. Ανανεώστε μετά την ενημέρωση του backend."):!balanceData?.reminders_available?t("Historical month: balances are shown, but reminders are only enabled for the current month.","Ιστορικός μήνας: εμφανίζονται τα υπόλοιπα, αλλά οι υπενθυμίσεις ενεργοποιούνται μόνο για τον τρέχοντα μήνα."):reminderRows.length+" "+t("customers with unpaid previous amounts and valid email","πελάτες με ανεξόφλητο προηγούμενο υπόλοιπο και έγκυρο email")}</p>
          <button type="button" disabled={!reminderRows.length} onClick={selectReminders} className={secondary+" mt-2 w-full"}>{t("Select all for payment reminders","Επιλογή όλων για υπενθύμιση")} ({reminderRows.length})</button>
        </div>
        <div className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-sm text-slate-600"><strong>{t("Automatic subject & greeting","Αυτόματο θέμα και χαιρετισμός")}</strong><p className="mt-1">{t("The customer name, month and year are inserted automatically. Set the name and salutation in the preview when needed.","Το όνομα, ο μήνας και το έτος συμπληρώνονται αυτόματα. Διορθώστε το όνομα και την προσφώνηση στην προεπισκόπηση αν χρειάζεται.")}</p></div>
        {occasion==="normal"&&<label className="block text-sm font-medium">{t("General message","Γενικό μήνυμα")}<textarea rows={4} className={field+" mt-1 resize-y"} value={common[editorLanguage]} onChange={e=>setCommon(old=>({...old,[editorLanguage]:e.target.value}))}/></label>}
        {occasion==="holiday"&&<div className="space-y-3"><label className="block text-sm font-medium">{t("Holiday subject","Θέμα ευχών")}<input className={field+" mt-1"} value={holidaySubject} onChange={e=>setHolidaySubject(e.target.value)}/></label><label className="block text-sm font-medium">{t("Holiday message for everyone","Μήνυμα ευχών για όλους")}<textarea rows={6} className={field+" mt-1 resize-y"} value={holidayText} onChange={e=>setHolidayText(e.target.value)} placeholder={t("Write your wishes here…","Γράψτε τις ευχές σας εδώ…")}/></label><label className="block text-sm font-medium">{t("Attach holiday card (PDF or image)","Επισύναψη ευχετήριας κάρτας (PDF ή εικόνα)")}<input type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp" className={field+" mt-1"} onChange={e=>{const files=Array.from(e.target.files||[]).filter(f=>/\.(pdf|png|jpe?g|webp)$/i.test(f.name));setHolidayFiles(files);}}/></label>{holidayFiles.map((file,i)=><div key={i} className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 p-2 text-sm"><span className="break-all">{file.name} · {(file.size/1048576).toFixed(2)} MB</span><button type="button" className={secondary} onClick={()=>setHolidayFiles(old=>old.filter((_,idx)=>idx!==i))}>{t("Remove","Αφαίρεση")}</button></div>)}<p className="text-xs text-slate-500">{t("The same message and selected holiday cards will be used in separate emails. No files are uploaded yet.","Το ίδιο μήνυμα και οι επιλεγμένες κάρτες θα χρησιμοποιούνται σε ξεχωριστά email. Δεν μεταφορτώνονται αρχεία ακόμη.")}</p></div>}
        {occasion==="reminder"&&<div className="rounded-lg bg-teal-50 p-4 text-sm text-teal-900">{t("The reminder is personalized using the remaining previous balance and total outstanding amount. Current-month receipts are applied first to older balances. Review the customer preview before sending.","Η υπενθύμιση χρησιμοποιεί το ανεξόφλητο προηγούμενο υπόλοιπο και τη συνολική οφειλή. Οι πληρωμές του τρέχοντος μήνα αφαιρούνται πρώτα από τις παλαιότερες οφειλές. Ελέγξτε την προεπισκόπηση.")}</div>}
        {showStatementAttachments&&<div className="border-t border-slate-100 pt-4"><h3 className="mb-2 text-sm font-semibold">{t("Attachments to include later","Συνημμένα προς αποστολή (μελλοντικά)")}</h3><div className="space-y-2">{attachmentOptions.map(([key,label])=><label key={key} className="flex items-center gap-2 rounded-lg border border-slate-100 px-3 py-2 text-sm"><input type="checkbox" checked={attachments[key]} onChange={e=>setAttachments(old=>({...old,[key]:e.target.checked}))} className="accent-teal-700"/><FileText size={16} className="text-teal-700"/>{label}</label>)}</div></div>}
      </div>
      <div ref={previewRef} className={card+" space-y-4"}>
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="!mb-0 text-lg font-semibold">{t("Live preview","Ζωντανή προεπισκόπηση")}</h2><span className="rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-teal-800">{previewLanguage==="el"?"Ελληνικά":"English"}</span></div>
        <label className="block text-sm font-medium">{t("Preview customer","Προεπισκόπηση πελάτη")}<select className={field+" mt-1"} value={preview?.id||""} onChange={e=>setPreviewId(e.target.value)}>{!rows.length&&<option value="">{t("No customers available","Δεν υπάρχουν διαθέσιμοι πελάτες")}</option>}{rows.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label>
        <div className="grid gap-2 sm:grid-cols-2"><label className="block text-sm font-medium">{t("Name in email","Όνομα στο email")}<input className={field+" mt-1"} value={customerName} disabled={!preview} onChange={e=>setCustomerNames(old=>({...old,[preview.id]:e.target.value}))}/></label><label className="block text-sm font-medium">{t("Salutation","Προσφώνηση")}<select className={field+" mt-1"} value={customerTitle} disabled={!preview} onChange={e=>setCustomerTitles(old=>({...old,[preview.id]:e.target.value}))}><option value="">{t("No title","Χωρίς τίτλο")}</option><option value="mr">{t("Mr.","κ.")}</option><option value="mrs">{t("Mrs","κα")}</option></select></label></div>
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
          <div className="text-xs text-slate-500">{t("From","Από")}: Paros Katoikia</div>
          <div className="mt-1 break-all text-xs text-slate-500">{t("To","Προς")}: {preview?.email||"—"}</div>
          <div className="my-3 border-b border-slate-200 pb-3 font-semibold text-slate-900 break-words">{renderedSubject||"—"}</div>
          <div className="min-h-32 whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-700">{renderedBody}</div>
          <div className="mt-4 flex flex-wrap gap-1">{(showStatementAttachments?[...attachmentOptions.filter(([key])=>attachments[key]),...pdfsFor(preview).map((f,i)=>["epsilon-"+i,f.name])]:occasion==="holiday"?holidayFiles.map((f,i)=>[i,f.name]):[]).map(([key,label])=><span key={key} className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-600"><FileText size={13}/>{label}</span>)}</div>
        </div>
        {showStatementAttachments&&preview&&<div className="rounded-xl border border-slate-200 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-semibold">{t("Epsilon Smart invoice PDF","Τιμολόγιο Epsilon Smart (PDF)")}</h3>{preview.confidential?<span className="rounded-full bg-slate-100 px-2 py-1 text-xs">{t("Not required","Δεν απαιτείται")}</span>:<span className={"rounded-full px-2 py-1 text-xs font-semibold "+(pdfsFor(preview).length?"bg-teal-100 text-teal-800":"bg-amber-100 text-amber-800")}>{pdfsFor(preview).length?t("Attached","Επισυνάφθηκε"):t("Missing PDF","Λείπει PDF")}</span>}</div>
          {!preview.confidential&&<><p className="text-xs text-slate-500">{t("Select the issued invoice(s) for this customer and billing month. Check the recipient before attaching.","Επιλέξτε τα εκδοθέντα τιμολόγια του συγκεκριμένου πελάτη και μήνα. Ελέγξτε τον παραλήπτη πριν την επισύναψη.")}</p><input type="file" accept=".pdf,application/pdf" multiple className={field} aria-label={t("Attach Epsilon invoice PDF","Επισύναψη τιμολογίου Epsilon PDF")} onChange={e=>{addPdfs(preview,e.target.files);e.target.value="";}}/>{pdfsFor(preview).map((file,i)=><div key={i} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 p-2 text-sm"><span className="break-all">{file.name}</span><button type="button" className={secondary} onClick={()=>removePdf(preview,i)}>{t("Remove","Αφαίρεση")}</button></div>)}{pdfError&&<p role="alert" className="text-xs text-rose-700">{pdfError}</p>}</>}
        </div>}
        <div className="rounded-xl border border-teal-200 bg-teal-50 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-semibold text-teal-900">{t("Individual message","Προσωπικό μήνυμα")}</h3><span className="text-xs text-teal-800">{preview?.name||"—"}</span></div>
          <p className="my-2 text-xs text-slate-600">{t("Only this customer receives the text below. Add a reminder after verifying their balance, or a personal wish.","Μόνο ο συγκεκριμένος πελάτης λαμβάνει το παρακάτω κείμενο. Προσθέστε υπενθύμιση αφού ελέγξετε την οφειλή ή προσωπικές ευχές.")}</p>
          <textarea aria-label={t("Individual message","Προσωπικό μήνυμα")} rows={4} disabled={!preview||occasion==="holiday"} value={personal} onChange={e=>setPersonal(e.target.value)} className={field} placeholder={t("Write a personal message…","Γράψτε ένα προσωπικό μήνυμα…")}/>
          <div className="mt-3 border-t border-teal-200 pt-3"><div className="grid gap-2 sm:grid-cols-2">{[[t("Previous amount","Προηγούμενο υπόλοιπο"),balance?.previous_amount],[t("Amount due","Σύνολο οφειλής"),balance?.amount_due],[t("Unpaid previous amount","Ανεξόφλητο προηγούμενο"),balance?.previous_remaining],[t("Payments this month","Πληρωμές μήνα"),balance?.payments_this_month]].map(([label,value])=><div key={label} className="rounded-md bg-white p-2"><div className="text-xs text-slate-500">{label}</div><div className="font-semibold tabular-nums">{value==null?"—":money(value)}</div></div>)}</div></div>
          <div className="mt-2 flex justify-end"><button type="button" disabled={!personal} onClick={()=>setPersonal("")} className={secondary}>{t("Clear personal text","Καθαρισμός προσωπικού μηνύματος")}</button></div>
        </div>
        <div className="flex justify-end"><button type="button" onClick={copyPreview} disabled={occasion==="reminder"&&!canRemind} className={secondary}>{copyStatus||t("Copy preview","Αντιγραφή προεπισκόπησης")}</button></div>
      </div>
    </div>
    <div className={card}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><div><h2 className="!mb-1 text-lg font-semibold">{t("Recipients","Παραλήπτες")}</h2><p className="text-xs text-slate-500">{t("Review recipients before sending.","Ελέγξτε τους παραλήπτες πριν από την αποστολή.")}</p></div><button type="button" onClick={()=>setSelected(Object.fromEntries(eligible.filter(r=>occasion!=="reminder"||needsReminder(r)).map(r=>[r.id,true])))} disabled={!eligible.length} className={secondary}>{t("Select all with email","Επιλογή όλων με email")}</button></div>
      <div className="mb-3 flex flex-wrap gap-2"><input aria-label={t("Search customers","Αναζήτηση πελατών")} className={field+" flex-1"} placeholder={t("Search name or email…","Αναζήτηση ονόματος ή email…")} value={query} onChange={e=>{setQuery(e.target.value);pagination.resetPage();}}/><select aria-label={t("Recipient filter","Φίλτρο παραληπτών")} className={field+" !w-auto"} value={filter} onChange={e=>{setFilter(e.target.value);pagination.resetPage();}}>{[["all",occasion==="normal"?t("Positive balance","Θετικό υπόλοιπο"):t("All customers","Όλοι οι πελάτες")],...(occasion==="normal"?[["everyone",t("All customers","Όλοι οι πελάτες")]]:[]),["selected",t("Selected","Επιλεγμένοι")],["missing",t("Missing email","Χωρίς email")],["personal",t("Personal message","Προσωπικό μήνυμα")],["reminder",t("Unpaid previous balance","Ανεξόφλητο προηγούμενο")],["confidential",t("Confidential","Εμπιστευτικοί")],["epsilon",t("Missing Epsilon PDF","Λείπει τιμολόγιο Epsilon")]].map(([v,label])=><option key={v} value={v}>{label}</option>)}</select><button type="button" onClick={()=>setSelected({})} className={secondary}>{t("Clear selection","Αποεπιλογή")}</button></div>
      <div className="table-scroll rounded-xl border border-slate-200"><table className="w-full text-sm"><thead><tr><th><input type="checkbox" aria-label={t("Select filtered recipients","Επιλογή φιλτραρισμένων παραληπτών")} checked={allVisible} onChange={toggleFiltered} disabled={!visibleEligible.length} className="accent-teal-700"/></th><th>{t("Customer","Πελάτης")}</th><th>Email</th><th>{t("Language","Γλώσσα")}</th><th className="text-right">{t("Previous amount","Προηγούμενο υπόλοιπο")}</th><th className="text-right">{t("Amount due","Σύνολο οφειλής")}</th><th>{t("Personal message","Προσωπικό μήνυμα")}</th><th>{t("Epsilon invoice PDF","Τιμολόγιο Epsilon PDF")}</th><th></th></tr></thead><tbody>{pagination.visibleRows.map(r=><tr key={r.id} className={preview?.id===r.id?"bg-teal-50":""}><td><input type="checkbox" aria-label={r.name} checked={!!selected[r.id]&&hasEmail(r)&&(occasion!=="reminder"||needsReminder(r))} disabled={!hasEmail(r)||occasion==="reminder"&&!needsReminder(r)} className="accent-teal-700" onChange={e=>setSelected(old=>({...old,[r.id]:e.target.checked}))}/></td><td className="font-semibold">{r.name}{r.confidential&&<span className="ml-2 rounded-full bg-slate-100 px-2 py-1 text-xs font-normal text-slate-600">{t("Confidential","Εμπιστευτικός")}</span>}</td><td className="break-all">{r.email||<span className="text-amber-700">{t("Missing email","Χωρίς email")}</span>}{r.email&&!hasEmail(r)&&<span className="ml-1 text-amber-700">{t("Invalid","Μη έγκυρο")}</span>}</td><td>{r.language==="el"?"GR":"EN"}</td><td className="text-right tabular-nums">{balanceMap[r.id]?money(balanceMap[r.id].previous_amount):"—"}</td><td className="text-right tabular-nums font-semibold">{balanceMap[r.id]?money(balanceMap[r.id].amount_due):"—"}</td><td>{extras[personalKey(r)]?.trim()?<span className="rounded-full bg-teal-100 px-2 py-1 text-xs text-teal-800">{t("Added","Προστέθηκε")}</span>:"—"}</td><td>{r.confidential?<span className="text-xs text-slate-500">{t("Not required","Δεν απαιτείται")}</span>:<div className="space-y-1"><span className={"text-xs font-semibold "+(pdfsFor(r).length?"text-teal-700":"text-amber-700")}>{pdfsFor(r).length?pdfsFor(r).length+" PDF":t("Missing","Λείπει")}</span>{showStatementAttachments&&<label className="block cursor-pointer text-xs font-semibold text-teal-700 underline">{t("Add PDF","Προσθήκη PDF")}<input type="file" multiple accept=".pdf,application/pdf" className="sr-only" aria-label={t("Attach invoice for ","Επισύναψη τιμολογίου για ")+r.name} onChange={e=>{addPdfs(r,e.target.files);setPreviewId(r.id);e.target.value="";}}/></label>}</div>}</td><td><button type="button" className={secondary} onClick={()=>{setPreviewId(r.id);previewRef.current?.scrollIntoView({behavior:"smooth",block:"start"});}}>{t("Preview / edit","Προεπισκόπηση / επεξεργασία")}</button></td></tr>)}{!filtered.length&&<tr><td colSpan={9} className="py-6 text-center text-slate-500">{t("No matching customers","Δεν βρέθηκαν πελάτες")}</td></tr>}</tbody></table></div>
      <PricingTablePagination pagination={pagination}/>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-slate-500">{chosen.length} {t("selected recipients","επιλεγμένοι παραλήπτες")}{showStatementAttachments&&missingPdfs.length>0&&<span className="ml-2 font-semibold text-amber-700">· {missingPdfs.length} {t("missing Epsilon PDF","χωρίς τιμολόγιο Epsilon")}</span>}</p><div className="flex flex-wrap gap-2"><button type="button" disabled className={secondary}>{t("Send test email","Αποστολή δοκιμαστικού")}</button><button type="button" disabled className="rounded-lg bg-teal-700 px-5 py-3 text-sm font-semibold text-white opacity-50">{occasion==="reminder"?t("Send reminders","Αποστολή υπενθυμίσεων"):occasion==="holiday"?t("Send holiday emails","Αποστολή ευχών"):t("Send statements","Αποστολή καταστάσεων")} ({chosen.length})</button></div></div>
    </div>
  </section>;
}

export default function App() {
  const [language, setLanguage] = useState(() => localStorage.getItem("pk_language") === "el" ? "el" : "en");
  const [mobileTableMode, setMobileTableMode] = useState(() => localStorage.getItem("pk_mobile_tables") === "compact" ? "compact" : "cards");
  useEffect(() => { localStorage.setItem("pk_mobile_tables", mobileTableMode); }, [mobileTableMode]);
  useEffect(() => {
    const root = document.querySelector(".app-shell");
    if (!root) return;
    const labelTables = () => {
      root.querySelectorAll("table").forEach(table => {
        const headers = Array.from(table.tHead?.rows[table.tHead.rows.length - 1]?.cells || []).map(cell => cell.textContent.trim());
        if (!headers.length) return;
        Array.from(table.tBodies).forEach(body => Array.from(body.rows).forEach(row => {
          let index = 0;
          Array.from(row.cells).forEach(cell => {
            const label = cell.colSpan === 1 ? headers[index] || "" : "";
            if (cell.dataset.mobileLabel !== label) cell.dataset.mobileLabel = label;
            index += cell.colSpan;
          });
        }));
      });
    };
    labelTables();
    const observer = new MutationObserver(labelTables);
    observer.observe(root, {childList:true, subtree:true, characterData:true});
    return () => observer.disconnect();
  });
  uiLanguage = language;
  useEffect(() => { document.documentElement.lang = language; localStorage.setItem("pk_language", language); }, [language]);
  const [token, setToken] = useState(
    () => localStorage.getItem("pk_access_token")
  );

  const [privatePrompt,setPrivatePrompt] = useState(false);
  const [privatePassword,setPrivatePassword] = useState('');
  const [privateError,setPrivateError] = useState('');
  const [privateBusy,setPrivateBusy] = useState(false);
  const [privateSession,setPrivateSession] = useState(null);
  useEffect(()=>{setPrivateSession(null);setPrivatePrompt(false);setPrivatePassword('');},[token]);
  useEffect(()=>{
    if(!privateSession) return;
    const timer=setTimeout(()=>setPrivateSession(null),Math.max(0,privateSession.expires-Date.now()));
    return ()=>clearTimeout(timer);
  },[privateSession]);
  async function unlockPrivate(e){
    e.preventDefault(); if(privateBusy) return;
    setPrivateBusy(true);setPrivateError('');
    try {
      const result=await apiRequest('/confidential/unlock/',{method:'POST',body:JSON.stringify({password:privatePassword})});
      if(!result.token || !(result.expires_in>0)) throw new Error('Invalid authorization response.');
      setPrivateSession({token:result.token,expires:Date.now()+result.expires_in*1000,owner:token});
      setPrivatePrompt(false);
    } catch(err){setPrivateError(err.message);}
    finally {setPrivatePassword('');setPrivateBusy(false);}
  }
  async function lockPrivate(){
    const session=privateSession;setPrivateSession(null);
    if(session) try {await apiRequest('/confidential/lock/',{method:'POST',headers:{'X-Confidential-Token':session.token}});} catch(err){setError('Private workspace closed locally; server lock could not be confirmed.');}
  }
  const [identity, setIdentity] = useState(null);
  const [identityError, setIdentityError] = useState("");
  const [identityRetry, setIdentityRetry] = useState(0);
  const verified = identity?.token === token && Boolean(token);
  const technician = verified && identity.role === "technician";
  const canArchive = verified && !technician && identity.can_archive === true;
  const [requestedPage, setActivePage] = useState("overview");
  const activePage = technician && !["houseChecks", "waterMeasurements", "customerProfile"].includes(requestedPage) ? "houseChecks" : requestedPage === "monthlyArchive" && !canArchive ? "overview" : requestedPage;
  const [weeklyRefresh, setWeeklyRefresh] = useState(0);
  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    setIdentityError("");
    apiRequest("/auth/me/", {}, token).then(user => {
      if (cancelled) return;
      if (!["technician", "business"].includes(user?.role) || !user.username) throw new Error("Invalid account role response.");
      setData(emptyData); setEndpointErrors([]); setEntryPage(null); setCommunalReturn(null);
      setActivePage(user.role === "technician" ? "houseChecks" : "overview");
      setIdentity({ ...user, token });
    }).catch(err => { if (!cancelled) setIdentityError(err.message || "Unable to verify account."); });
    return () => { cancelled = true; };
  }, [token, identityRetry]);
  const [storageVisit, setStorageVisit] = useState(0);
  const [entryPage,setEntryPage]=useState(null);
  const [communalReturn,setCommunalReturn]=useState(null);
  const [data, setData] = useState(emptyData);
  const [loading, setLoading] = useState(false);
  const [loginLoading, setLoginLoading] = useState(false);
  const [error, setError] = useState("");
  const [endpointErrors, setEndpointErrors] = useState([]);
  const [search, setSearch] = useState("");
  const [recentWorkSearch, setRecentWorkSearch] = useState("");
  const [recentWorkPage, setRecentWorkPage] = useState(1);
  const [recentWorkSort, setRecentWorkSort] = useState("created_at");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCompact,setSidebarCompact] = useState(false);
  const [overviewExporting, setOverviewExporting] = useState(false);
  const overviewProgress = useRef(null);

  // Controls which chart is displayed.
  const [chartView, setChartView] = useState("monthly");
  const [overviewPeriod, setOverviewPeriod] = useState("month");
  const overviewToday = getTodayLocalDate();
  const overviewStart = overviewPeriod === "month" ? `${overviewToday.slice(0, 7)}-01` : `${overviewToday.slice(0, 4)}-01`;
  const overviewData = useMemo(() => {
    const within = d => Boolean(d && d >= overviewStart && d <= overviewToday);
    return { ...data, workEntries: data.workEntries.filter(r => within(r.work_date)), invoices: data.invoices.filter(r => within(r.invoice_date)), companyGas: data.companyGas.filter(r => within(r.date)), departmentCosts: data.departmentCosts.filter(r => within(r.cost_date)) };
  }, [data, overviewStart, overviewToday]);

  // Independent search and pagination for the Villas page.
  const [villaTableSearch, setVillaTableSearch] = useState("");
  const [villaTablePage, setVillaTablePage] = useState(1);
  const [villaChartSearch, setVillaChartSearch] = useState("");
  const [villaChartPage, setVillaChartPage] = useState(1);

  // Independent search and pagination for the Departments page.
  const [departmentTableSearch, setDepartmentTableSearch] = useState("");
  const [departmentTablePage, setDepartmentTablePage] = useState(1);
  const [departmentChartSearch, setDepartmentChartSearch] = useState("");
  const [departmentChartPage, setDepartmentChartPage] = useState(1);
  const [villaChartDisplay, setVillaChartDisplay] = useState("bar");
  const [departmentChartDisplay, setDepartmentChartDisplay] = useState("bar");

  const VILLA_TABLE_PAGE_SIZE = 10;
  const VILLA_CHART_PAGE_SIZE = 9;
  const DEPARTMENT_TABLE_PAGE_SIZE = 10;
  const DEPARTMENT_CHART_PAGE_SIZE = 9;
  const RECENT_WORK_PAGE_SIZE = 10;

  async function apiRequest(path, options = {}, accessToken = token) {
    const requestUrl = /^https?:\/\//i.test(path) ? path : `${API_URL}${path}`;
    const response = await apiFetch(requestUrl, {
      ...options,
      headers: {
        ...(options.body && !(options.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
        ...(accessToken
          ? { Authorization: `Bearer ${accessToken}` }
          : {}),
        ...options.headers,
      },
    });

    if (!response.ok) {
      const body = await response.json().catch(() => ({}));

      const detail = body.detail || body.message ||
        Object.values(body).flat().filter(Boolean).join(" ") ||
        `Request failed (${response.status})`;

      throw new Error(detail);
    }

    if (response.status === 204) return null;
    if (options.responseType === "blob") return response.blob();

    return response.json();
  }

  // Django REST Framework may return only 25 work entries per page.
  // Follow every `next` link so dashboard totals and tables use all records.
  async function apiRequestAllPages(path) {
    let payload = await apiRequest(path);

    if (Array.isArray(payload)) return payload;

    const allRecords = [...getArray(payload)];
    let nextPage = payload?.next;

    while (nextPage) {
      payload = await apiRequest(nextPage);
      allRecords.push(...getArray(payload));
      nextPage = payload?.next;
    }

    return allRecords;
  }

  async function login(username, password) {
    setLoginLoading(true);
    setError("");

    try {
      const result = await apiRequest(
        "/auth/login/",
        {
          method: "POST",
          body: JSON.stringify({ username, password }),
        },
        null
      );

      const access = result.access || result.access_token;

      if (!access) {
        throw new Error(
          "Login succeeded, but the API did not return an access token. Check your JWT login response."
        );
      }

      sessionKey = Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
      loginAccess = access;
      localStorage.setItem("pk_session_id", sessionKey);
      localStorage.setItem("pk_access_token", access);
      if (result.refresh) localStorage.setItem("pk_refresh_token", result.refresh);
      else localStorage.removeItem("pk_refresh_token");

      setToken(access);
    } catch (err) {
      setError(
        err.message || "Could not sign in. Check your Django login endpoint."
      );
    } finally {
      setLoginLoading(false);
    }
  }

  function logout() {
    sessionKey = null;
    loginAccess = null;
    localStorage.removeItem("pk_session_id");
    localStorage.removeItem("pk_access_token");
    localStorage.removeItem("pk_refresh_token");

    setToken(null);
    setIdentity(null);
    setIdentityError("");
    setEntryPage(null);
    setActivePage("overview");
    setData(emptyData);
    setEndpointErrors([]);
  }

  async function exportBusinessOverview() {
    if (!verified || technician || overviewExporting) return;
    beginZipProgress(overviewProgress);
    setOverviewExporting(true);
    setError("");
    try {
      const response = await apiFetch(`${API_URL}/business-export/`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || body.message || `Export failed (${response.status})`);
      }
      const blob = await receiveZip(response, overviewProgress, {
        emptyMessage: language === "el" ? "Δεν ελήφθησαν δεδομένα ZIP." : "No ZIP data received.",
      });
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = `Business_Overview_${getTodayLocalDate()}.zip`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 30000);
    } catch (err) {
      setError(err.message || "Unable to export business overview.");
    } finally {
      setOverviewExporting(false);
    }
  }

  async function loadDashboard() {
    if (!verified || technician) return;

    setLoading(true);
    setError("");

    const keys = Object.keys(ENDPOINTS);

    const results = await Promise.allSettled(
      keys.map((key) =>
        apiRequestAllPages(ENDPOINTS[key])
      )
    );

    const nextData = { ...emptyData };
    const failures = [];

    results.forEach((result, index) => {
      const key = keys[index];

      if (result.status === "fulfilled") {
        nextData[key] = getArray(result.value);
      } else {
        failures.push({
          key,
          message: result.reason?.message || "Could not load this section",
        });
      }
    });

    const unauthorized = failures.some((item) =>
      !(["companyGas", "ika", "ikaGifts"].includes(item.key) && /403/.test(item.message)) &&
      /401|403|token|authentication|credentials/i.test(item.message)
    );

    if (unauthorized) {
      setLoading(false);
      setError("Your session may have expired. Please sign in again.");
      logout();
      return;
    }

    try { nextData.materialMovements = (await apiRequest("/storage/")).movements || []; } catch(e) { failures.push({key:"storage",message:e.message}); }
    setData(nextData);
    setEndpointErrors(failures);
    setLoading(false);
  }

  useEffect(() => {
    if (verified && !technician) loadDashboard();

    // loadDashboard is intentionally triggered when the login token changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, verified, technician]);

  // Financial calculations.
  const totals = useMemo(() => {
    const workRevenue = overviewData.workEntries.reduce(
      (sum, item) => sum + number(item.customer_charge),
      0
    );

    const today = getTodayLocalDate();
    const villaMap = new Map(overviewData.villas.map(v => [String(v.id), v]));
    const programRevenue = overviewData.programs.reduce((sum, item) =>
      sum + accruedProgramRevenue(item, villaMap.get(String(relationId(item.house))), today, overviewStart), 0);

    const materialRevenue = (overviewData.materialMovements || []).reduce((sum, m) => {
      const villa = villaMap.get(String(relationId(m.house)));
      return sum + (villa && !villa.is_company_property && villa.customer && m.kind === "issue" && m.sale_total != null && m.date >= overviewStart && m.date <= today ? number(m.sale_total) : 0);
    }, 0);
    const employeeCosts = overviewData.workEntries.reduce(
      (sum, item) => sum + number(item.employee_cost),
      0
    );

    const invoiceCosts = overviewData.invoices.filter((invoice) => isCompanyInvoice(invoice, overviewData.villas)).reduce(
      (sum, item) => sum + number(item.amount),
      0
    );

    const fuelCosts = overviewData.companyGas.reduce(
      (sum, item) => sum + number(item.price_total),
      0
    );
    const ikaCosts = [...overviewData.ika, ...overviewData.ikaGifts].filter(item => item.period >= overviewStart && item.period <= today).reduce((sum, item) => sum + number(item.amount), 0);
    const otherCosts = overviewData.departmentCosts.reduce((sum, item) => sum + number(item.amount), 0);
    const companyCosts = employeeCosts + invoiceCosts + fuelCosts + ikaCosts + otherCosts;

    return {
      workRevenue,
      programRevenue,
      revenue: workRevenue + programRevenue + materialRevenue,
      employeeCosts,
      fuelCosts,
      ikaCosts,
      grossProfit: workRevenue + programRevenue + materialRevenue - companyCosts,
      costs: companyCosts,
      margin: workRevenue + programRevenue + materialRevenue - companyCosts,
    };
  }, [overviewData, overviewStart]);

  // Use the backend monthly summaries as the single source of recorded operating profit.
  const villaPerformanceData = useMemo(() => endpointErrors.some(e=>e.key==="villaSummaries") ? [] : summaryVillas(data), [data, endpointErrors]);
  const villaChartData = useMemo(() => villaPerformanceData.filter(v => !data.villas.find(h => String(h.id) === String(v.id))?.is_company_property), [villaPerformanceData, data.villas]);
  const overviewVillaChartData = useMemo(() => endpointErrors.some(e=>e.key==="villaSummaries") ? [] : summaryVillas(data, overviewStart).filter(v => !data.villas.find(h => String(h.id) === String(v.id))?.is_company_property), [data, overviewStart, endpointErrors]);
  const departmentPerformanceData = useMemo(() => endpointErrors.some(e=>e.key==="departmentSummaries") ? [] : summaryDepartments(data), [data, endpointErrors]);
  const departmentChartData = useMemo(() => endpointErrors.some(e=>e.key==="departmentSummaries") ? [] : summaryDepartments(data, overviewStart).map(d => ({...d, grossMargin: d.grossProfit})), [data, overviewStart, endpointErrors]);

  const filteredVillaTable = useMemo(() => {
    const term = villaTableSearch.trim().toLowerCase();
    if (!term) return villaPerformanceData;

    return villaPerformanceData.filter((villa) =>
      searchMatch([villa.villa, villa.area,villa.customerSearch], term)
    );
  }, [villaPerformanceData, villaTableSearch]);

  const filteredVillaCharts = useMemo(() => {
    const term = villaChartSearch.trim().toLowerCase();
    if (!term) return villaChartData;

    return villaChartData.filter((villa) =>
      searchMatch([villa.villa,villa.area,villa.customerSearch],term)
    );
  }, [villaChartData, villaChartSearch]);

  const villaTableTotalPages = Math.max(
    1,
    Math.ceil(filteredVillaTable.length / VILLA_TABLE_PAGE_SIZE)
  );
  const villaChartTotalPages = Math.max(
    1,
    Math.ceil(filteredVillaCharts.length / VILLA_CHART_PAGE_SIZE)
  );

  const paginatedVillaTable = filteredVillaTable.slice(
    (villaTablePage - 1) * VILLA_TABLE_PAGE_SIZE,
    villaTablePage * VILLA_TABLE_PAGE_SIZE
  );

  const paginatedVillaCharts = filteredVillaCharts.slice(
    (villaChartPage - 1) * VILLA_CHART_PAGE_SIZE,
    villaChartPage * VILLA_CHART_PAGE_SIZE
  );

  const filteredDepartmentTable = useMemo(() => {
    const term = departmentTableSearch.trim().toLowerCase();
    if (!term) return departmentPerformanceData;

    return departmentPerformanceData.filter((department) =>
      searchMatch([department.department, department.description], term)
    );
  }, [departmentPerformanceData, departmentTableSearch]);

  const filteredDepartmentCharts = useMemo(() => {
    const term = departmentChartSearch.trim().toLowerCase();
    if (!term) return departmentPerformanceData;

    return departmentPerformanceData.filter((department) =>
      searchMatch(department.department,term)
    );
  }, [departmentPerformanceData, departmentChartSearch]);

  const departmentTableTotalPages = Math.max(
    1,
    Math.ceil(filteredDepartmentTable.length / DEPARTMENT_TABLE_PAGE_SIZE)
  );
  const departmentChartTotalPages = Math.max(
    1,
    Math.ceil(filteredDepartmentCharts.length / DEPARTMENT_CHART_PAGE_SIZE)
  );

  const paginatedDepartmentTable = filteredDepartmentTable.slice(
    (departmentTablePage - 1) * DEPARTMENT_TABLE_PAGE_SIZE,
    departmentTablePage * DEPARTMENT_TABLE_PAGE_SIZE
  );
  const paginatedDepartmentCharts = filteredDepartmentCharts.slice(
    (departmentChartPage - 1) * DEPARTMENT_CHART_PAGE_SIZE,
    departmentChartPage * DEPARTMENT_CHART_PAGE_SIZE
  );


  const servicePerformanceData = useMemo(
    () => buildServicePerformance(data.services, data.workEntries, data.departments),
    [data.services, data.workEntries, data.departments]
  );

  const employeePerformanceData = useMemo(
    () => buildEmployeePerformance(data.employees, data.workEntries, data.departments, [...data.ika, ...data.ikaGifts], data.programs, data.services, data.villas, data.companyGas),
    [data.employees, data.workEntries, data.departments, data.ika, data.ikaGifts, data.programs, data.services, data.villas, data.companyGas]
  );

  const filteredWork = useMemo(() => {
    const term = search.trim().toLowerCase();

    if (!term) return data.workEntries;

    return data.workEntries.filter((entry) =>
      searchMatch([
        getVillaName(entry, data.villas),
        villaSearchText(data.villas.find(v=>String(v.id)===String(relationId(entry.house))),data),
        getEmployeeName(entry),
        entry.department_name,
        dateLabel(entry.work_date),
        entry.work_date,
      ], term)
    );
  }, [data.workEntries, data.villas, data.services, search]);

  const filteredRecentWork = useMemo(() => {
    const term = recentWorkSearch.trim().toLowerCase();
    const matching = data.workEntries.filter((entry) => {
      if (!term) return true;
      return searchMatch([
        getVillaName(entry, data.villas),
        villaSearchText(data.villas.find(v=>String(v.id)===String(relationId(entry.house))),data),
        getEmployeeName(entry),
        getServiceName(entry, data.services),
        entry.description,
        entry.work_date,
        entry.created_at,
      ], term);
    });

    return matching.sort((a, b) => {
      if (recentWorkSort === "work_date") {
        const workDateDifference =
          new Date(b.work_date || 0).getTime() - new Date(a.work_date || 0).getTime();
        if (workDateDifference !== 0) return workDateDifference;
      }
      return new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime();
    });
  }, [data.workEntries, data.villas, data.customers, data.services, recentWorkSearch, recentWorkSort]);

  const recentWorkTotalPages = Math.max(
    1,
    Math.ceil(filteredRecentWork.length / RECENT_WORK_PAGE_SIZE)
  );
  const safeRecentWorkPage = Math.min(recentWorkPage, recentWorkTotalPages);
  const paginatedRecentWork = filteredRecentWork.slice(
    (safeRecentWorkPage - 1) * RECENT_WORK_PAGE_SIZE,
    safeRecentWorkPage * RECENT_WORK_PAGE_SIZE
  );

  const pageInfo = {
    villas: {
      title: "Villas",
      subtitle: "Properties registered in your database",
      rows: data.villas,
      columns: [
        { label: "Villa", key: "name" },
        { label: "Customer", render: (r) => getRelatedName(r.customer) },
        { label: "Area", key: "area" },
        { label: "Created", render: (r) => dateLabel(r.created_at) },
      ],
    },

    customers: {
      title: "Customers",
      subtitle: "Customer details from Django",
      rows: data.customers,
      columns: [
        { label: "Name", key: "name" },
        { label: "Company", key: "company_name" },
        { label: "Email", key: "email" },
        { label: "Phone", key: "phone" },
      ],
    },

    customerPayments: {
      title: "Customer Payments & Invoices",
      subtitle: "Read-only payments recorded in Django Admin",
      rows: data.customerPayments,
      columns: [
        { label: "Date", render: (r) => dateLabel(r.payment_date) },
        { label: "Customer", render: (r) => resolveName(r.customer, data.customers, r.customer_name) },
        { label: "Amount", render: (r) => money(r.amount) },
        { label: "Reference", key: "reference" },
        { label: "Notes", key: "notes" },
      ],
    },
    suppliers: {
      title: "Suppliers",
      subtitle: "Supplier invoice costs, payments and outstanding balances",
      rows: data.suppliers,
      columns: [
        { label: "Supplier", key: "name" },
        { label: "Tax number", key: "tax_number" },
        { label: "Phone", key: "phone" },
        { label: "Email", key: "email" },
      ],
    },
    supplierPayments: {
      title: "Company Invoice Payments",
      subtitle: "Read-only supplier payments recorded in Django Admin",
      rows: data.supplierPayments,
      columns: [
        { label: "Date", render: (r) => dateLabel(r.payment_date) },
        { label: "Supplier", render: (r) => resolveName(r.supplier, data.suppliers, r.supplier_name) },
        { label: "Amount", render: (r) => money(r.amount) },
        { label: "Reference", key: "reference" },
        { label: "Notes", key: "notes" },
      ],
    },
    employees: {
      title: "Employees",
      subtitle: "Your employee records",
      rows: data.employees,
      columns: [
        {
          label: "Employee",
          render: (r) =>
            [r.first_name, r.last_name].filter(Boolean).join(" ") ||
            r.name || "—"
        },
        { label: "Department", render: (r) => getRelatedName(r.department) },
        { label: "Salary type", key: "salary_type" },
        {
          label: "Status",
          render: (r) => r.is_active ? "Active" : "Inactive"
        },
      ],
    },

    departments: {
      title: "Departments",
      subtitle: "Departments registered in your database",
      rows: data.departments,
      columns: [
        { label: "Department", key: "name" },
        { label: "Description", key: "description" },
      ],
    },

    services: {
      title: "Services",
      subtitle: "Services registered in your database",
      rows: data.services,
      columns: [
        { label: "Service", key: "name" },
        { label: "Department", render: (r) => getRelatedName(r.department) },
        { label: "Description", key: "description" },
      ],
    },

    workEntries: {
      title: "Work Entries",
      subtitle: "Recorded work and charges from Django",
      rows: filteredWork,
      columns: [
        { label: "Date", render: (r) => dateLabel(r.work_date) },
        { label: "Customer", render: (r) => workCustomerName(r, data) },
        { label: "Villa", render: (r) => getVillaName(r, data.villas) },
        { label: "Employee", render: (r) => getEmployeeName(r) },
        { label: "Department", render: (r) => r.department_name || "—" },
        { label: "Service", render: (r) => getServiceName(r, data.services) },
        { label: "Hours", key: "hours" },
        {
          label: "Customer charge",
          render: (r) => money(r.customer_charge)
        },
      ],
    },

    programs: {
      title: "Programs",
      subtitle: "Villa programs and their monthly prices",
      rows: data.programs,
      columns: [
        { label: "Villa", render: (r) => getVillaName(r, data.villas) },
        { label: "Program", render: r => tr(({bp:"Basic Property Management",gardening:"Gardening Maintenance",pool:"Pool Maintenance",photovoltaic:"Photovoltaic Park Management",desalination:"Desalination Services"})[r.program_type] || r.program_type) },
        { label: "Monthly price", render: (r) => money(r.price) },
        { label: "Start date", render: (r) => dateLabel(r.start_date) },
        { label: "End date", render: (r) => dateLabel(r.end_date) },
      ],
    },

    invoices: {
      title: "All Invoices",
      subtitle: "Supplier invoices from your database",
      rows: data.invoices,
      columns: [
        { label: "Invoice", key: "invoice_number" },
        { label: "Supplier", key: "supplier" },
        { label: "Department", render: (r) => getRelatedName(r.department) },
        { label: "Date", render: (r) => dateLabel(r.invoice_date) },
        { label: "Amount", render: (r) => money(r.amount) },
      ],
    },
  };

  if (!token) {
    return (
      <LoginScreen
        onLogin={login}
        loading={loginLoading}
        error={error}
      />
    );
  }

  if (!verified) {
    return <main className="main-area" style={{padding:24}}><section className="panel" style={{padding:24}}>
      <h2>{identityError || "Verifying account..."}</h2>
      {identityError && <button className="refresh-button" onClick={() => setIdentityRetry(v => v + 1)}>{tr("Refresh")}</button>}
      <button className="refresh-button" onClick={logout}>{tr("Sign out")}</button>
    </section></main>;
  }
  if(privateSession && privateSession.owner===token && privateSession.expires>Date.now()) return <ConfidentialWorkspace apiRequest={apiRequest} session={privateSession} onLock={lockPrivate} DataTable={DataTable} StatCard={StatCard}/>;
  const currentPage = activePage === "customerProfile" ? { title: "Customer Profile" } : activePage === "projections" ? { title: "Financial Projections" } : activePage === "storage" ? { title: "Storage Manager" } : activePage === "companyGas" ? { title: "Company Gas" } : activePage === "houseChecks"
    ? { title: "House Checks" }
    : activePage === "waterMeasurements"
      ? { title: "Water Measurements" }
      : activePage === "poolMaintenance" ? { title: "Pool Maintenance" } : pageInfo[activePage];

  return (
    <div className={`app-shell mobile-tables-${mobileTableMode} ${sidebarCompact ? "compact" : ""}`} >
      <Toaster position="top-center" richColors closeButton />
      {privatePrompt && createPortal(<div className="pk-vault-overlay" onKeyDown={e=>{if(e.key==='Escape'&&!privateBusy){setPrivatePrompt(false);setPrivatePassword('');setPrivateError('');}}}>
        <style>{` .pk-vault-overlay{position:fixed;inset:0;z-index:99999;background:rgba(8,12,15,.85);backdrop-filter:blur(12px);display:grid;place-items:center;padding:20px;overflow:auto;color:#e9dfcb} .pk-vault-card{box-sizing:border-box;width:min(100%,390px);padding:32px 26px;background:linear-gradient(145deg,#22282c,#111619);border:1px solid #78633e;border-radius:20px;box-shadow:0 24px 90px #000a;display:grid;gap:16px;text-align:center;animation:pkVaultEnter .25s ease-out} .pk-vault-card h2{color:#e2c48a;margin:0;font-size:26px} .pk-vault-card p{margin:0;color:#aab0b3;font-size:13px} .pk-vault-card label{text-align:left;color:#d4b77d;font-size:11px;letter-spacing:2px} .pk-vault-card input{box-sizing:border-box;width:100%;padding:14px;background:#0e1316;color:#fff;border:1px solid #78633e;border-radius:9px;font-size:16px;outline:none} .pk-vault-card input:focus{border-color:#e2c48a;box-shadow:0 0 0 3px #c9aa7022} .pk-vault-card button{padding:13px;border-radius:9px;font-weight:600;cursor:pointer} .pk-vault-card button:disabled{opacity:.6;cursor:wait} .pk-vault-unlock{background:linear-gradient(110deg,#b99a60,#e2c48a);color:#171a1c;border:0} .pk-vault-cancel{background:transparent;color:#aab0b3;border:1px solid #42484b} .pk-vault-icon{margin:auto;animation:pkVaultGlow 3s ease-in-out infinite} @keyframes pkVaultEnter{from{opacity:0;transform:translateY(8px) scale(.98)}to{opacity:1;transform:none}} @keyframes pkVaultGlow{50%{filter:drop-shadow(0 0 9px #c9aa7066)}} @media(prefers-reduced-motion:reduce){.pk-vault-card,.pk-vault-icon{animation:none}} `}</style>
        <form className="pk-vault-card" role="dialog" aria-modal="true" aria-labelledby="pk-vault-title" onSubmit={unlockPrivate}>
          <div style={{color:'#c9aa70',fontSize:11,letterSpacing:4}}>PAROS KATOIKIA</div>
          <svg className="pk-vault-icon" width="88" height="88" viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="46" fill="#22272a" stroke="#675638"/><circle cx="50" cy="50" r="37" fill="none" stroke="#c9aa70" strokeDasharray="2 6"/><rect x="34" y="45" width="32" height="26" rx="5" fill="#c9aa70"/><path d="M40 45 V35 A10 10 0 0 1 60 35 V45" fill="none" stroke="#c9aa70" strokeWidth="4"/><circle cx="50" cy="55" r="3.5" fill="#191e22"/><path d="M50 56 V63" stroke="#191e22" strokeWidth="3"/></svg>
          <h2 id="pk-vault-title">Private Access</h2><p>Authorized personnel only</p>
          <label htmlFor="private-password">ACCESS CODE</label><input id="private-password" type="password" autoFocus autoComplete="off" required placeholder="Enter your access code" value={privatePassword} onChange={e=>setPrivatePassword(e.target.value)}/>
          {privateError && <p role="alert" style={{color:'#ffaaaa'}}>{privateError}</p>}
          <button className="pk-vault-unlock" type="submit" disabled={privateBusy}>{privateBusy?'Verifying…':'Unlock Workspace'}</button>
          <button className="pk-vault-cancel" type="button" disabled={privateBusy} onClick={()=>{setPrivatePrompt(false);setPrivatePassword('');setPrivateError('');}}>Return to application</button>
          <p style={{borderTop:'1px solid #424039',paddingTop:14,fontSize:11}}>Restricted · Protected · Private</p>
        </form></div>, document.body)}
      {sidebarOpen && (
        <button
          className="mobile-overlay"
          aria-label={tr("Close menu")}
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}>
        <div className="brand">
          <button type="button" className="brand-home" title={tr("Overview")} aria-label={`PAROS KATOIKIA — ${tr("Overview")}`} aria-current={activePage === "overview" && !entryPage ? "page" : undefined} onClick={() => {
            setEntryPage(null); setActivePage(technician ? "houseChecks" : "overview"); setSidebarOpen(false);
          }}>
            <span className="brand-mark">PK</span>
            <span className="brand-home-text">
              <span className="brand-name">PAROS KATOIKIA</span>
              <span className="brand-caption">{tr("VILLA MANAGEMENT")}</span>
            </span>
          </button>

          <button
            className="close-sidebar"
            onClick={() => setSidebarOpen(false)}
            aria-label={tr("Close menu")}
          >
            <X size={20} />
          </button>
        </div>


        <nav className="side-nav">
          {(technician ? navigation.filter(item => ["houseChecks", "waterMeasurements", "customerProfile"].includes(item.id)) : navigation.filter(item => item.id !== "monthlyArchive" || canArchive)).map(({ id, label, icon: Icon, group }) => (
            <div key={id}>{group && <div className="nav-caption">{tr(group)}</div>}<button
              key={id}
              title={tr(label)} aria-label={tr(label)} aria-current={activePage === id ? "page" : undefined} className={`nav-item ${activePage === id ? "active" : ""}`}
              onClick={() => {
                setEntryPage(null); setActivePage(id);
                if (id === "storage") setStorageVisit(v => v + 1);
                setSidebarOpen(false);
              }}
            >
              <Icon size={18} strokeWidth={1.7} />
              <span>{tr(label)}</span>
            </button></div>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="connection-status">
            <span className="status-dot" />
            {tr("Django API connected")}
          </div>

          <button className="nav-item" onClick={logout}>
            <LogOut size={18} />
            <span>{tr("Sign out")}</span>
          </button>
        </div>
      </aside>

      <main className="main-area">
        <div className="mobile-table-switch" role="group" aria-label={tr("Table display")}>
          <button type="button" aria-pressed={mobileTableMode === "compact"} onClick={() => setMobileTableMode("compact")}>{tr("Compact table")}</button>
          <button type="button" aria-pressed={mobileTableMode === "cards"} onClick={() => setMobileTableMode("cards")}>{tr("Vertical cards")}</button>
        </div>
        <header className="topbar">
          <button
            className="mobile-menu"
            onClick={() => setSidebarOpen(true)}
            aria-label={tr("Open menu")}
          >
            <Menu />
          </button>

          <button type="button" className="desktop-collapse icon-button" aria-label={tr("Toggle sidebar")} aria-expanded={!sidebarCompact} onClick={()=>setSidebarCompact(v=>!v)}><Menu size={20}/></button>
          <div className="topbar-title">
            Paros <span>/</span>{" "}
            {tr(navigation.find(item => item.id === activePage)?.label || "Overview")}
          </div>

          <div className="topbar-actions">
            {!technician && <NotificationCentre key={identity.username} token={token} technician={technician} language={language} navigate={page=>{setEntryPage(null);setActivePage(page);}}/>}
            <button type="button" className="icon-button" title={language === "el" ? "English" : "Ελληνικά"} aria-label={language === "el" ? "English" : "Ελληνικά"} onClick={() => setLanguage(v => v === "el" ? "en" : "el")}><svg width="30" height="20" viewBox="0 0 30 20" aria-hidden="true" style={{display:"block",borderRadius:3,boxShadow:"0 1px 5px #123b4633"}}>{language === "el" ? <><rect width="30" height="20" fill="#012169"/><path d="M0 0L30 20M30 0L0 20" stroke="#fff" strokeWidth="5"/><path d="M0 0L30 20M30 0L0 20" stroke="#C8102E" strokeWidth="2"/><path d="M15 0V20M0 10H30" stroke="#fff" strokeWidth="7"/><path d="M15 0V20M0 10H30" stroke="#C8102E" strokeWidth="4"/></> : <><rect width="30" height="20" fill="#fff"/>{[0,2,4,6,8].map(i => <rect key={i} x="0" y={i*20/9} width="30" height={20/9} fill="#0D5EAF"/>)}<rect width={100/9} height={100/9} fill="#0D5EAF"/><path d="M0 5.5556H11.1111M5.5556 0V11.1111" stroke="#fff" strokeWidth={20/9}/></>}</svg></button>

            <button
              className="icon-button"
              onClick={technician ? () => setWeeklyRefresh(v => v + 1) : loadDashboard}
              title={tr("Refresh data")}
            >
              <RefreshCw size={18} />
            </button>

            <div className="date-label">
              {dateLabel(new Date())}
            </div>
          </div>
        </header>

        <EntryContext.Provider value={technician ? null : setEntryPage}><div className="page-content">
          {error && (
            <div className="error-banner">
              <CircleAlert size={18} />
              {error}
            </div>
          )}

          {endpointErrors.length > 0 && (
            <div className="warning-banner">
              <CircleAlert size={18} />

              <div>
                <strong>{tr("Some API sections could not be loaded.")}</strong>

                {endpointErrors.map((item) => (
                  <div key={item.key}>
                    {ENDPOINTS[item.key]} — {item.message}
                  </div>
                ))}
              </div>
            </div>
          )}

          {loading && (
            <div className="loading-line">
              <RefreshCw size={16} className="spin" />
              {tr("Loading records from Django...")}
            </div>
          )}

          {!technician && (entryPage === "invoiceWorkspace"||entryPage?.kind==="communalScan") ? <PendingInvoiceWorkspace communalGroup={entryPage?.group} data={data} apiRequest={apiRequest} loadAll={apiRequestAllPages} token={token} onRefresh={loadDashboard} onClose={()=>{if(entryPage?.group)setCommunalReturn(entryPage.group);setEntryPage(null);}}/> : !technician && ["constructionNew","constructionList"].includes(entryPage) ? <ConstructionProjects key={entryPage} initialNew={entryPage==="constructionNew"} villas={data.villas} apiRequest={apiRequest} loadProjects={apiRequestAllPages} onClose={()=>setEntryPage(null)}/> : !technician && ["communalWork","communalInvoice"].includes(entryPage?.kind) ? <RecordEntry key={entryPage.kind+"-"+entryPage.group.id} page={entryPage.kind==="communalInvoice"?"invoices":"workEntries"} communalGroup={entryPage.group} data={data} apiRequest={apiRequest} loadProjects={apiRequestAllPages} onClose={()=>{setCommunalReturn(entryPage.group);setEntryPage(null);}} onSaved={loadDashboard}/> : !technician && entryPage ? <RecordEntry key={entryPage} page={entryPage} data={data} apiRequest={apiRequest} loadProjects={apiRequestAllPages} onClose={()=>setEntryPage(null)} onSaved={loadDashboard}/> : activePage === "attendance" && !technician ? <AttendanceWorkspace key={token} apiRequest={apiRequest} employees={data.employees}/> : activePage === "projections" ? (
            <ProjectionBaselinePage key={token} apiRequest={apiRequest} onPrivateEntrance={()=>{setPrivateError('');setPrivatePrompt(true);}}/>
          ) : activePage === "monthlyArchive" && canArchive ? (
            <MonthlyArchivePage key={token} apiRequest={apiRequest} token={token} language={language}/>
          ) : activePage === "storage" ? (
            <StorageManager key={storageVisit} data={data} apiRequest={apiRequest} onRefresh={loadDashboard}/>
          ) : activePage === "companyGas" ? (
            <CompanyGasPage apiRequest={apiRequest} token={token} employees={data.employees} />
          ) : activePage === "importantJobs" ? (
            <ImportantJobsPage token={token} customers={data.customers} villas={data.villas} />
          ) : activePage === "poolMaintenance" && !technician ? (
            <PoolMaintenancePage key={token} apiRequest={apiRequest} />
          ) : activePage === "statementEmails" && !technician ? (
            <StatementEmailComposer key={token} customers={data.customers} language={language} apiRequest={apiRequest}/>
          ) : activePage === "customerProfile" ? (
            <CustomerProfile key={token} apiRequest={apiRequest} language={uiLanguage} canEdit={!technician}/>
          ) : activePage === "houseChecks" || activePage === "waterMeasurements" ? (
            <WeeklyOperationsPage
              key={`${token}-${activePage}-${weeklyRefresh}`}
              technicianUsername={technician ? identity.username : ""}
              kind={activePage === "waterMeasurements" ? "water" : "house"}
              token={token}
              villas={data.villas}
            />
          ) : ["invoices","companyInvoices","customerInvoices"].includes(activePage) ? (
            endpointErrors.some(e=>["ledgerInvoices","ledgerPayments","suppliers"].includes(e.key)) ? <p role="alert">{tr("Supplier ledger unavailable. Refresh before relying on totals.")}</p> : <InvoiceAnalytics apiRequest={apiRequest} loadAll={apiRequestAllPages} token={token} key={activePage} ownership={undefined} data={{...data,invoices:data.ledgerInvoices,supplierPayments:data.ledgerPayments}} onRefresh={loadDashboard} paymentsReady={!loading && !endpointErrors.some(e => ["ledgerInvoices", "ledgerPayments", "suppliers"].includes(e.key))} />
          ) : activePage === "customerPayments" || activePage === "supplierPayments" ? (
            activePage === "supplierPayments" && endpointErrors.some(e=>["ledgerInvoices","ledgerPayments","suppliers"].includes(e.key)) ? <p role="alert">{tr("Supplier ledger unavailable. Refresh before relying on totals.")}</p> : <PaymentsAnalytics
              key={activePage}
              apiRequest={apiRequest}
              paymentsReady={!loading && !endpointErrors.some(e => (activePage === "supplierPayments" ? ["ledgerPayments", "ledgerInvoices", "suppliers"] : ["customerPayments", "invoices", "customers", "villas"]).includes(e.key))}
              kind={activePage === "supplierPayments" ? "supplier" : "customer"}
              data={activePage === "supplierPayments" ? {...data,invoices:data.ledgerInvoices,supplierPayments:data.ledgerPayments} : data}
              onRefresh={loadDashboard}
            />
          ) : activePage === "suppliers" || activePage === "customers" ? (
            activePage === "suppliers" && endpointErrors.some(e=>["ledgerInvoices","ledgerPayments","suppliers"].includes(e.key)) ? <p role="alert">{tr("Supplier ledger unavailable. Refresh before relying on totals.")}</p> : <AccountAnalytics
              token={token}
              kind={activePage === "suppliers" ? "supplier" : "customer"}
              data={activePage === "suppliers" ? {...data,invoices:data.ledgerInvoices,supplierPayments:data.ledgerPayments} : data}
              onRefresh={loadDashboard}
            />
          ) : activePage === "overview" ? (
            <>
              <div className="welcome-row">
                <div>
                  <p className="eyebrow">{tr("PROPERTY OPERATIONS")}</p>
                  <h1>{tr("Data Analytics")} </h1>
                  <p className="muted">
                    {tr("Your villa management overview, bringing together operations, services and financial performance — all powered by your business data.")}
                  </p>
                </div>

                <button className="refresh-button" type="button" onClick={exportBusinessOverview} disabled={overviewExporting}>
                  <Download size={16} />
                  {overviewExporting ? tr("Preparing business ZIP…") : tr("Export data ZIP")}
                </button>
              </div>

              {overviewExporting && <ZipProgressPanel progress={overviewProgress} language={language}/>}
              <div className="stats-grid">
                <StatCard
                  label={tr("Registered Villas")}
                  value={data.villas.length}
                  detail={tr("Villas in your database")}
                  icon={Building2}
                />

                <StatCard
                  label={tr("Customers")}
                  value={data.customers.length}
                  detail={tr("Registered customers")}
                  icon={Users}
                />

                <StatCard
                  label={tr("Employees")}
                  value={data.employees.length}
                  detail={tr("Employee records")}
                  icon={UserRound}
                />

                <StatCard
                  label={tr("Work Entries")}
                  value={data.workEntries.length}
                  detail={tr("Recorded work entries")}
                  icon={ClipboardList}
                />
              </div>

              <div style={{display:"flex", alignItems:"center", gap:8, flexWrap:"wrap", marginBottom:12}}>
                {[["month", "This Month"], ["year", "This Year"]].map(([value,label]) => (
                  <button key={value} type="button" className="refresh-button" aria-pressed={overviewPeriod === value} onClick={() => setOverviewPeriod(value)} style={overviewPeriod === value ? {background:"#718477", color:"#fff"} : {}}>{tr(label)}</button>
                ))}
                <span className="muted">{dateLabel(overviewStart)} – {dateLabel(overviewToday)}</span>
              </div>
              <div className="stats-grid financial-stats">
                <StatCard
                  label={tr("Work Revenue")}
                  value={money(totals.workRevenue)}
                  detail={tr("Sum of recorded customer charges")}
                  icon={ChartNoAxesCombined}
                />

                <StatCard
                  label={tr("Program Revenue")}
                  value={money(totals.programRevenue)}
                  detail={tr("Program fees for selected period")}
                  icon={Sprout}
                />

                <StatCard
                  label={tr("Recorded Costs")}
                  value={money(totals.costs)}
                  detail={endpointErrors.some(item => ["companyGas", "ika", "ikaGifts"].includes(item.key))
                    ? tr("Fuel or IKA/gift costs unavailable — total incomplete")
                    : tr("Employee work costs + company invoices + fuel + IKA + gifts + department costs")}
                  icon={FileText}
                />

                <StatCard
                  label={tr("Net profit")}
                  value={money(totals.margin)}
                  detail={endpointErrors.some(item => item.key === "storage") ? tr("Storage data unavailable — total incomplete") : tr("Revenue minus recorded costs")}
                  icon={BriefcaseBusiness}
                />
              </div>

              <div className="content-grid">
                <section className="panel chart-panel">
                  <div className="panel-heading">
                    <div>
                      <p className="eyebrow">
                        {chartView === "monthly"
                          ? tr("TOTAL FINANCIAL PERFORMANCE")
                          : chartView === "department"
                            ? "DEPARTMENT PERFORMANCE"
                            : "VILLA FINANCIAL PERFORMANCE"}
                      </p>

                      <h2>
                        {chartView === "monthly"
                          ? tr("Total revenue & net profit")
                          : chartView === "department"
                            ? "Revenue & gross margin by department"
                            : "Income, expenses & recorded profit by villa"}
                      </h2>
                    </div>

                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: "8px",
                        flexWrap: "wrap",
                      }}
                    >
<button
                        type="button"
                        onClick={() => setChartView("monthly")}
                        style={{
                          padding: "7px 10px",
                          borderRadius: "7px",
                          border: chartView === "monthly"
                            ? "1px solid #718477"
                            : "1px solid #e5dfd4",
                          background: chartView === "monthly"
                            ? "#718477"
                            : "transparent",
                          color: chartView === "monthly"
                            ? "#ffffff"
                            : "inherit",
                          cursor: "pointer",
                          fontSize: "11px",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {tr("Totals")}
                      </button>

                      <button
                        type="button"
                        onClick={() => setChartView("department")}
                        style={{
                          padding: "7px 10px",
                          borderRadius: "7px",
                          border: chartView === "department"
                            ? "1px solid #718477"
                            : "1px solid #e5dfd4",
                          background: chartView === "department"
                            ? "#718477"
                            : "transparent",
                          color: chartView === "department"
                            ? "#ffffff"
                            : "inherit",
                          cursor: "pointer",
                          fontSize: "11px",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {tr("By department")}
                      </button>

                      <button
                        type="button"
                        onClick={() => setChartView("villa")}
                        style={{
                          padding: "7px 10px",
                          borderRadius: "7px",
                          border: chartView === "villa"
                            ? "1px solid #718477"
                            : "1px solid #e5dfd4",
                          background: chartView === "villa"
                            ? "#718477"
                            : "transparent",
                          color: chartView === "villa"
                            ? "#ffffff"
                            : "inherit",
                          cursor: "pointer",
                          fontSize: "11px",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {tr("By villas")}
                      </button>
                    </div>
                  </div>

                  {chartView === "monthly" ? (
                    <div className="chart-wrap" style={{ position: "relative" }}>
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie cornerRadius={5}
                            data={[
                              { name: tr("Net profit"), value: Math.max(0, totals.grossProfit) },
                              { name: tr("Company costs"), value: Math.max(0, totals.costs) },
                            ]}
                            dataKey="value"
                            nameKey="name"
                            cx="50%"
                            cy="50%"
                            innerRadius="58%"
                            outerRadius="82%"
                            paddingAngle={3}
                            stroke="none"
                          >
                            <Cell fill="#187e91" />
                            <Cell fill="#c65e61" />
                          </Pie>
                          <Tooltip formatter={(value) => money(value)} />
                          <Legend
                            verticalAlign="bottom"
                            height={30}
                            formatter={(value) => (
                              <span style={{ color: "#77736b", fontSize: 12 }}>{value}</span>
                            )}
                          />
                        </PieChart>
                      </ResponsiveContainer>
                      <div
                        style={{
                          position: "absolute",
                          top: "43%",
                          left: "50%",
                          transform: "translate(-50%, -50%)",
                          textAlign: "center",
                          pointerEvents: "none",
                          width: "42%",
                        }}
                      >
                        <div style={{ color: "#8b887f", fontSize: 11, marginBottom: 4 }}>
                          {tr("Total revenue")}
                        </div>
                        <div style={{ color: "#343b35", fontSize: 19, fontWeight: 600 }}>
                          {money(totals.revenue)}
                        </div>
                      </div>
                    </div>
                  ) : chartView === "department" ? (
                    departmentChartData.length === 0 ? (
                      <div className="empty-state chart-empty">
                        {tr("No department work entries are available to chart yet.")}
                      </div>
                    ) : (
                      <div className="chart-wrap">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart
                            data={departmentChartData}
                            margin={{ top: 12, right: 12, left: 0, bottom: 0 }}
                            barGap={6}
                          >
                            <CartesianGrid
                              strokeDasharray="3 3"
                              vertical={false}
                              stroke="#eee9df"
                            />

                            <XAxis
                              dataKey="department"
                              tick={{ fill: "#8b887f", fontSize: 11 }}
                              axisLine={false}
                              tickLine={false}
                            />

                            <YAxis
                              tick={{ fill: "#8b887f", fontSize: 11 }}
                              axisLine={false}
                              tickLine={false}
                            />

                            <Tooltip formatter={(value) => money(value)} />
                            <Legend />

                            <Bar
                              dataKey="revenue"
                              name={tr("Total revenue")}
                              fill="#c49a49"
                              radius={[8, 8, 2, 2]}
                              maxBarSize={36}
                            />

                            <Bar
                              dataKey="grossMargin"
                              name={tr("Net operating profit")}
                              fill="#238878"
                              radius={[8, 8, 2, 2]}
                              maxBarSize={36}
                            />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    )
                  ) : overviewVillaChartData.length === 0 ? (
                    <div className="empty-state chart-empty">
                      {tr("No villas are available to chart yet.")}
                    </div>
                  ) : (
                    <div className="chart-wrap">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={overviewVillaChartData}
                          margin={{ top: 12, right: 12, left: 0, bottom: 0 }}
                          barGap={5}
                        >
                          <CartesianGrid
                            strokeDasharray="3 3"
                            vertical={false}
                            stroke="#eee9df"
                          />

                          <XAxis
                            dataKey="villa"
                            tick={{ fill: "#8b887f", fontSize: 11 }}
                            axisLine={false}
                            tickLine={false}
                          />

                          <YAxis
                            tick={{ fill: "#8b887f", fontSize: 11 }}
                            axisLine={false}
                            tickLine={false}
                          />

                          <Tooltip formatter={(value) => money(value)} />
                          <Legend />

                          <Bar
                            dataKey="income"
                            name={tr("Revenue")}
                            fill="#c49a49"
                            radius={[8, 8, 2, 2]}
                            maxBarSize={36}
                          />

                          <Bar
                            dataKey="outcome"
                            name={tr("Expenses")}
                            fill="#238878"
                            radius={[8, 8, 2, 2]}
                            maxBarSize={36}
                          />

                          <Bar
                            dataKey="reimbursableInvoices"
                            name={tr("Reimbursable invoices")}
                            fill="#8b83b9"
                            radius={[8, 8, 2, 2]}
                            maxBarSize={36}
                          />

                          <Bar
                            dataKey="netResult"
                            name={tr("Net operating profit")}
                            fill="#426b91"
                            radius={[8, 8, 2, 2]}
                            maxBarSize={36}
                          />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </section>

                <section className="panel breakdown-panel">
                  <div className="panel-heading">
                    <div>
                      <p className="eyebrow">{tr("DATABASE SUMMARY")}</p>
                      <h2>{tr("Business records")}</h2>
                    </div>
                  </div>

                  {[
                    ["Departments", data.departments.length],
                    ["Services", data.services.length],
                    ["Villa programs", data.programs.length],
                    ["Invoices", data.invoices.length],
                  ].map(([label, value]) => (
                    <div className="breakdown-row" key={label}>
                      <span>{tr(label)}</span>
                      <strong>{value}</strong>
                    </div>
                  ))}

                  <div className="breakdown-note">
                    {tr("Figures above are loaded from your Django API.")}
                  </div>
                </section>
              </div>

              <DataTable
                title={tr("Recent work entries")}
                rows={paginatedRecentWork}
                totalCount={filteredRecentWork.length}
                searchValue={recentWorkSearch}
                searchPlaceholder={tr("Search work entries...")}
                onSearchChange={(value) => {
                  setRecentWorkSearch(value);
                  setRecentWorkPage(1);
                }}
                headerActions={(
                  <>
                  <AddRecord page="workEntries" />
                  <button
                    type="button"
                    className="refresh-button"
                    onClick={() => {
                      setRecentWorkSort((current) =>
                        current === "created_at" ? "work_date" : "created_at"
                      );
                      setRecentWorkPage(1);
                    }}
                    title={tr("Switch the date used to sort work entries")}
                    style={{ padding: "8px 11px", fontSize: "12px" }}
                  >
                    {tr("Sort:")} {recentWorkSort === "created_at" ? tr("Created time") : tr("Work date")}
                  </button>
                  </>
                )}
                columns={[
                  { label: "Date", render: (r) => dateLabel(r.work_date) },
        { label: "Customer", render: (r) => workCustomerName(r, data) },
                  { label: "Villa", render: (r) => getVillaName(r, data.villas) },
                  { label: "Employee", render: getEmployeeName },
                  { label: "Service", render: (r) => getServiceName(r, data.services) },
                  {
                    label: "Customer charge",
                    render: (r) => money(r.customer_charge)
                  },
                ]}
              />
              <PaginationControls
                page={safeRecentWorkPage}
                totalPages={recentWorkTotalPages}
                totalItems={filteredRecentWork.length}
                onPageChange={setRecentWorkPage}
              />
            </>
          ) : activePage === "groupedVillas" ? (
            <GroupedVillasPage initialSelection={communalReturn} data={data} apiRequest={apiRequest} loadAll={apiRequestAllPages} onGroupsChange={groups=>setData(old=>({...old,groupedVillas:groups}))}/>
          ) : activePage === "villas" ? (
            <>
              <div className="welcome-row">
                <div>
                  <p className="eyebrow">{tr("PROPERTY PERFORMANCE")}</p>
                  <h1>{tr("Villas")}</h1>
                  <p className="muted">
                    {tr("Compare villa revenue and recorded profit, with the highest-revenue properties first.")}
                  </p>
                </div>

                <AddRecord page={activePage}/>{activePage==="departments"&&<AddRecord page="departmentCosts"/>}{activePage==="employees"&&<><AddRecord page="ika"/><AddRecord page="ikaGifts"/></>}
              </div>

              <section className="panel table-panel">
                <div className="panel-heading">
                  <div>
                    <p className="eyebrow">{tr("VILLA FINANCIAL SUMMARY")}</p>
                    <h2>{tr("Villa revenue & recorded profit")}</h2>
                  </div>
                  <span className="record-count">
                    {filteredVillaTable.length} {tr("villas")}
                  </span>
                </div>

                <div
                  className="search-box"
                  style={{ maxWidth: "360px", marginBottom: "16px" }}
                >
                  <Search size={17} />
                  <input
                    value={villaTableSearch}
                    onChange={(event) => {
                      setVillaTableSearch(event.target.value);
                      setVillaTablePage(1);
                    }}
                    placeholder={tr("Search villas by name or area...")}
                    aria-label={tr("Search villas table")}
                  />
                </div>

                {paginatedVillaTable.length === 0 ? (
                  <div className="empty-state">
                    {tr("No villas match your search.")}
                  </div>
                ) : (
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>{tr("Villa name")}</th>
                          <th>{tr("Area")}</th>
                          <th>{tr("Revenue")}</th>
                          <th>{tr("Net operating profit")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {paginatedVillaTable.map((villa) => (
                          <tr key={villa.id}>
                            <td>{villa.villa}</td>
                            <td>{villa.area ? villa.area : "—"}</td>
                            <td>{money(villa.income)}</td>
                            <td>{money(villa.netResult)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <PaginationControls
                  page={villaTablePage}
                  totalPages={villaTableTotalPages}
                  totalItems={filteredVillaTable.length}
                  onPageChange={setVillaTablePage}
                />
              </section>

              <section className="panel" style={{ marginTop: "22px" }}>
                <div className="panel-heading">
                  <div>
                    <p className="eyebrow">{tr("INDIVIDUAL VILLA CHARTS")}</p>
                    <h2>{tr("Villa performance by revenue")}</h2>
                    <p className="muted" style={{ marginTop: "6px" }}>
                      {tr("Ordered from highest revenue to lowest revenue.")}
                    </p>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="refresh-button"
                      onClick={() => setVillaChartDisplay(villaChartDisplay === "bar" ? "pie" : "bar")}
                      style={{ padding: "7px 10px", fontSize: "11px" }}
                    >
                      {villaChartDisplay === "bar" ? tr("Switch to pie charts") : tr("Switch to bar charts")}
                    </button>
                    <span className="record-count">{filteredVillaCharts.length} {tr("villas")}</span>
                  </div>
                </div>

                <div
                  className="search-box"
                  style={{ maxWidth: "360px", marginBottom: "18px" }}
                >
                  <Search size={17} />
                  <input
                    value={villaChartSearch}
                    onChange={(event) => {
                      setVillaChartSearch(event.target.value);
                      setVillaChartPage(1);
                    }}
                    placeholder={tr("Search villa charts by name...")}
                    aria-label={tr("Search villa charts")}
                  />
                </div>

                {paginatedVillaCharts.length === 0 ? (
                  <div className="empty-state">
                    {tr("No villa charts match your search.")}
                  </div>
                ) : (
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
                      gap: "18px",
                    }}
                  >
                    {paginatedVillaCharts.map((villa) => (
                      <div
                        key={villa.id}
                        style={{
                          minWidth: 0,
                          border: "1px solid #eee9df",
                          borderRadius: "12px",
                          padding: "14px 10px 8px",
                          background: "rgba(255,255,255,0.55)",
                        }}
                      >
                        <h3
                          style={{
                            margin: "0 0 4px",
                            fontSize: "14px",
                            fontWeight: 600,
                            color: "#3f493f",
                          }}
                        >
                          {villa.villa}
                        </h3>
                        <p
                          className="muted"
                          style={{ margin: "0 0 8px", fontSize: "11px" }}
                        >
                          {tr("Revenue:")} {money(villa.income)}
                        </p>
                        <div style={{ width: "100%", height: villaChartDisplay === "pie" ? "270px" : "190px" }}>
                          <FinancialBreakdownChart
                            displayType={villaChartDisplay}
                            revenue={villa.income}
                            expenses={villa.outcome}
                            grossProfit={villa.netResult}
                            profitLabel="Net operating profit"
                          />
                        </div>
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            gap: "6px",
                            flexWrap: "wrap",
                            fontSize: "10px",
                            color: "#718477",
                            padding: "2px 4px 4px",
                          }}
                        >
                          <span>{tr("Expenses:")} {money(villa.outcome)}</span>
                          <strong>{tr("Net operating profit")}: {money(villa.netResult)}</strong>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <PaginationControls
                  page={villaChartPage}
                  totalPages={villaChartTotalPages}
                  totalItems={filteredVillaCharts.length}
                  onPageChange={setVillaChartPage}
                />
              </section>
            </>
          ) : activePage === "departments" ? (
            <>
              <div className="welcome-row">
                <div>
                  <p className="eyebrow">{tr("DEPARTMENT PERFORMANCE")}</p>
                  <h1>{tr("Departments")}</h1>
                  <p className="muted">
                    {tr("Compare department revenue and net operating profit, with the highest-revenue departments first.")}
                  </p>
                </div>

                <AddRecord page={activePage}/>{activePage==="departments"&&<AddRecord page="departmentCosts"/>}{activePage==="employees"&&<><AddRecord page="ika"/><AddRecord page="ikaGifts"/></>}
              </div>

              <DepartmentCustomerPricing key={token} apiRequest={apiRequest} dashboardLoading={loading}/>

              <section className="panel table-panel">
                <div className="panel-heading">
                  <div>
                    <p className="eyebrow">{tr("DEPARTMENT FINANCIAL SUMMARY")}</p>
                    <h2>{tr("Department revenue & net operating profit")}</h2>
                  </div>
                  <span className="record-count">
                    {filteredDepartmentTable.length} {tr("departments")}
                  </span>
                </div>

                <div
                  className="search-box"
                  style={{ maxWidth: "360px", marginBottom: "16px" }}
                >
                  <Search size={17} />
                  <input
                    value={departmentTableSearch}
                    onChange={(event) => {
                      setDepartmentTableSearch(event.target.value);
                      setDepartmentTablePage(1);
                    }}
                    placeholder={tr("Search departments...")}
                    aria-label={tr("Search departments table")}
                  />
                </div>

                {paginatedDepartmentTable.length === 0 ? (
                  <div className="empty-state">
                    {tr("No departments match your search.")}
                  </div>
                ) : (
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>{tr("Department")}</th>
                          <th>{tr("Revenue")}</th>
                          <th>{tr("Net operating profit")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {paginatedDepartmentTable.map((department) => (
                          <tr key={department.id}>
                            <td>{department.department}</td>
                            <td>{money(department.revenue)}</td>
                            <td>{money(department.grossProfit)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <PaginationControls
                  page={departmentTablePage}
                  totalPages={departmentTableTotalPages}
                  totalItems={filteredDepartmentTable.length}
                  onPageChange={setDepartmentTablePage}
                />
              </section>

              <section className="panel" style={{ marginTop: "22px" }}>
                <div className="panel-heading">
                  <div>
                    <p className="eyebrow">{tr("INDIVIDUAL DEPARTMENT CHARTS")}</p>
                    <h2>{tr("Department performance by revenue")}</h2>
                    <p className="muted" style={{ marginTop: "6px" }}>
                      {tr("Ordered from highest revenue to lowest revenue.")}
                    </p>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="refresh-button"
                      onClick={() => setDepartmentChartDisplay(departmentChartDisplay === "bar" ? "pie" : "bar")}
                      style={{ padding: "7px 10px", fontSize: "11px" }}
                    >
                      {departmentChartDisplay === "bar" ? tr("Switch to pie charts") : tr("Switch to bar charts")}
                    </button>
                    <span className="record-count">{filteredDepartmentCharts.length} {tr("departments")}</span>
                  </div>
                </div>

                <div
                  className="search-box"
                  style={{ maxWidth: "360px", marginBottom: "18px" }}
                >
                  <Search size={17} />
                  <input
                    value={departmentChartSearch}
                    onChange={(event) => {
                      setDepartmentChartSearch(event.target.value);
                      setDepartmentChartPage(1);
                    }}
                    placeholder={tr("Search department charts...")}
                    aria-label={tr("Search department charts")}
                  />
                </div>

                {paginatedDepartmentCharts.length === 0 ? (
                  <div className="empty-state">
                    {tr("No department charts match your search.")}
                  </div>
                ) : (
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "repeat(auto-fit, minmax(250px, 1fr))",
                      gap: "18px",
                    }}
                  >
                    {paginatedDepartmentCharts.map((department) => (
                      <div
                        key={department.id}
                        style={{
                          minWidth: 0,
                          border: "1px solid #eee9df",
                          borderRadius: "12px",
                          padding: "14px 10px 8px",
                          background: "rgba(255,255,255,0.55)",
                        }}
                      >
                        <h3
                          style={{
                            margin: "0 0 4px",
                            fontSize: "14px",
                            fontWeight: 600,
                            color: "#3f493f",
                          }}
                        >
                          {department.department}
                        </h3>
                        <p
                          className="muted"
                          style={{ margin: "0 0 8px", fontSize: "11px" }}
                        >
                          {tr("Revenue:")} {money(department.revenue)}
                        </p>
                        <div style={{ width: "100%", height: departmentChartDisplay === "pie" ? "270px" : "190px" }}>
                          <FinancialBreakdownChart
                            displayType={departmentChartDisplay}
                            revenue={department.revenue}
                            expenses={department.expenses}
                            grossProfit={department.grossProfit}
                            profitLabel="Net operating profit"
                          />
                        </div>
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            gap: "6px",
                            flexWrap: "wrap",
                            fontSize: "10px",
                            color: "#718477",
                            padding: "2px 4px 4px",
                          }}
                        >
                          <span>{tr("Expenses:")} {money(department.expenses)}</span>
                          <strong>{tr("Net operating profit")}: {money(department.grossProfit)}</strong>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <PaginationControls
                  page={departmentChartPage}
                  totalPages={departmentChartTotalPages}
                  totalItems={filteredDepartmentCharts.length}
                  onPageChange={setDepartmentChartPage}
                />
              </section>
            </>
          ) : activePage === "services" ? (
            <PerformancePage
              eyebrow={tr("SERVICE PERFORMANCE")}
              title={tr("Services")}
              subtitle={tr("Compare revenue and gross profit generated by each service, with the highest-revenue services first.")}
              tableEyebrow={tr("SERVICE FINANCIAL SUMMARY")}
              tableTitle={tr("Service revenue & gross profit")}
              items={servicePerformanceData.map((item) => ({ ...item, name: item.name }))}
              tableColumns={[
                { label: "Service type", key: "name" },
                { label: "Department", key: "department" },
                { label: "Revenue", render: (item) => money(item.revenue) },
                { label: "Gross profit", render: (item) => money(item.grossProfit) },
              ]}
              searchPlaceholder={tr("Search services or departments...")}
              chartSearchPlaceholder={tr("Search service charts...")}
              revenueLabel={tr("Revenue")}
              expenseLabel={tr("Employee cost")}
              grossLabel={tr("Gross profit")}
              onRefresh={loadDashboard}
            />
          ) : activePage === "employees" ? (
            <PerformancePage
              eyebrow={tr("EMPLOYEE PERFORMANCE")}
              title={tr("Employees")}
              subtitle={endpointErrors.some((error) => ["ika", "ikaGifts", "companyGas", "programs", "services", "departments", "villas", "workEntries"].includes(error.key)) ? tr("Employee financial data incomplete") : tr("Review each employee's salary arrangement, customer revenue generated and net profit after recorded employee costs.")}
              tableEyebrow={tr("EMPLOYEE EARNINGS SUMMARY")}
              tableTitle={tr("Salary, revenue earned & net profit")}
              items={employeePerformanceData.map((item) => ({ ...item, name: item.name }))}
              tableColumns={[
                { label: "Employee", key: "name" },
                { label: "Hourly Wage", render: item => item.hourlyWage == null ? "—" : money(item.hourlyWage) },
                { label: "Social Security Contributions / month", render: item => endpointErrors.some(error => ["ika", "ikaGifts"].includes(error.key)) ? "—" : money(["ika", "ikaGifts"].reduce((total, key) => total + data[key].filter(record => String(relationId(record.employee)) === String(item.id) && record.period?.slice(0,7) === getTodayLocalDate().slice(0,7)).reduce((sum, record) => sum + number(record.amount), 0), 0)) },
                { label: "Total Revenue", render: (item) => endpointErrors.some(error => ["programs", "services", "departments", "villas", "workEntries"].includes(error.key)) ? "—" : money(item.revenue) },
                { label: "Net profit", render: (item) => endpointErrors.some((error) => ["ika", "ikaGifts", "companyGas", "programs", "services", "departments", "villas", "workEntries"].includes(error.key)) ? "—" : money(item.grossProfit) },
              ]}
              searchPlaceholder={tr("Search employees, departments or salary type...")}
              chartSearchPlaceholder={tr("Search employee charts...")}
              revenueLabel={tr("Total Revenue")}
              expenseLabel={tr("Salary cost + IKA + gifts + fuel")}
              grossLabel={tr("Net profit")}
              onRefresh={loadDashboard}
            />
          ) : currentPage ? (
            <>
              <div className="welcome-row">
                <div>
                  <p className="eyebrow">{tr("PAROS KATOIKIA DATABASE")}</p>
                  <h1>{tr(currentPage.title)}</h1>
                  <p className="muted">{tr(currentPage.subtitle)}</p>
                </div>

                <AddRecord page={activePage}/>{activePage==="departments"&&<AddRecord page="departmentCosts"/>}{activePage==="employees"&&<><AddRecord page="ika"/><AddRecord page="ikaGifts"/></>}
              </div>

              {activePage === "workEntries" ? (
                <WorkEntryTable rows={currentPage.rows} columns={currentPage.columns} search={search} onSearchChange={setSearch} data={data}/>
              ) : (
                <DataTable title={currentPage.title} rows={currentPage.rows.filter(r=>searchMatch([Object.values(r).filter(v=>typeof v!=="object"),activePage==="customers"?customerSearchText(r,data):activePage==="villas"?villaSearchText(r,data):""],search))} columns={currentPage.columns} searchValue={search} onSearchChange={setSearch}/>
              )}
            </>
          ) : (
            <section className="panel">
              <h2>{tr("Settings")}</h2>
              <p className="muted">
                {tr("Your dashboard is connected to the Django API.")}
              </p>
            </section>
          )}
        </div></EntryContext.Provider>
      </main>
    </div>
  );
}

Object.assign(greek, {"Add Construction Work":"Προσθήκη Κατασκευαστικού Έργου","Construction Work":"Κατασκευαστικά Έργα","Project title":"Τίτλος έργου","Billing method":"Τρόπος χρέωσης","Actual hours and materials":"Πραγματικές ώρες και υλικά","Fixed-price offer":"Συμφωνημένη τιμή","Customer hourly charge (€)":"Χρέωση πελάτη ανά ώρα (€)","Fixed offer amount (€)":"Ποσό προσφοράς (€)","Expected completion":"Προβλεπόμενη ολοκλήρωση","Actual completion":"Πραγματική ολοκλήρωση","Draft":"Πρόχειρο","Offer sent":"Απεστάλη προσφορά","Accepted":"Αποδεκτό","In progress":"Σε εξέλιξη","Completed":"Ολοκληρώθηκε","Rejected":"Απορρίφθηκε","Cancelled":"Ακυρώθηκε","No construction projects":"Δεν υπάρχουν κατασκευαστικά έργα","Edit project":"Επεξεργασία έργου","Project saved":"Το έργο αποθηκεύτηκε","Project billing integration pending":"Εκκρεμεί η σύνδεση με τις οικονομικές καταχωρίσεις"});
function ConstructionProjects({initialNew,villas,apiRequest,loadProjects,onClose}) {
 const blank=()=>({house:"",title:"",description:"",billing_method:"actual",hourly_charge:"",offer_amount:"",completed:false,start_date:"",expected_completion_date:"",notes:""});
 const [form,setForm]=useState(initialNew?blank():null),[records,setRecords]=useState([]),[error,setError]=useState(""),[busy,setBusy]=useState(false),[loading,setLoading]=useState(!initialNew);

 async function refresh(){setLoading(true);try{setRecords(await loadProjects("/special-projects/"));}catch(e){setError(e.message);}finally{setLoading(false);}}
 useEffect(()=>{if(!initialNew)refresh();},[]);
 const locked=!!form?.id;
 const change=(k,v)=>setForm(f=>({...f,[k]:v}));
 const control={width:"100%",boxSizing:"border-box",padding:"11px 12px",border:"1px solid #d0d5dd",borderRadius:7,background:"white",color:"#172b3a",font:"inherit",minHeight:44};
 const selectClass="h-11 min-w-0 cursor-pointer rounded-lg border border-teal-200 bg-white px-4 pr-8 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:border-teal-500 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/30 disabled:cursor-not-allowed disabled:opacity-60 w-full";
 const field=(label,child)=><label style={{display:"grid",gap:7,fontSize:13,fontWeight:600,color:"#344054",minWidth:0,...(["Description","Notes"].includes(label)?{gridColumn:"1 / -1"}:{})}}>{tr(label)}{child}</label>;
 async function save(e){e.preventDefault();if(busy)return;setBusy(true);setError("");try{const payload={};for(const k of Object.keys(blank()))payload[k]=form[k];for(const k of ["start_date","expected_completion_date"])payload[k]=payload[k]||null;payload.offer_amount=form.billing_method==="fixed"?form.offer_amount:null;payload.hourly_charge=form.billing_method==="actual"?form.hourly_charge:null;await apiRequest(`/special-projects/${form.id?form.id+"/":""}`,{method:form.id?"PATCH":"POST",body:JSON.stringify(payload)});toast.success(tr("Project saved"));setForm(null);await refresh();}catch(e){setError(e.message);}finally{setBusy(false);}}
 if(form) return <section style={{maxWidth:1080,margin:"0 auto",display:"grid",gap:16}}><div><button className="refresh-button" disabled={busy} onClick={onClose}><ArrowLeft size={17}/> {tr("Back")}</button></div><div style={{border:"1px solid #dbe5e7",borderRadius:16,overflow:"hidden",background:"#f8fafb",boxShadow:"0 12px 36px #123b4612"}}><EntryHeader title={form.id?"Edit project":"Add Construction Work"}/><form onSubmit={save} style={{padding:"clamp(16px,3vw,30px)"}}><fieldset disabled={busy} style={{border:0,padding:0,margin:0,minWidth:0}}><section style={{padding:24,background:"white",border:"1px solid #dfe7ea",borderRadius:12,marginBottom:16}}><div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(100%,260px),1fr))",gap:20}}>{field("Villa",<SearchableSelect exactKind="villas" className={selectClass} required disabled={locked} value={form.house} onChange={e=>change("house",e.target.value)}><option value="">{tr("Select")}</option>{(villas||[]).filter(v=>!v.is_company_property&&v.customer).map(v=><option key={v.id} value={v.id}>{v.name} — {v.customer_name}</option>)}</SearchableSelect>)}{field("Project title",<input style={control} required maxLength={200} value={form.title} onChange={e=>change("title",e.target.value)}/>)}{field("Description",<textarea style={{...control,minHeight:90}} value={form.description} onChange={e=>change("description",e.target.value)}/>)}{field("Billing method",<select className={selectClass} disabled={locked} value={form.billing_method} onChange={e=>change("billing_method",e.target.value)}><option value="actual">{tr("Actual hours and materials")}</option><option value="fixed">{tr("Fixed-price offer")}</option></select>)}{form.billing_method==="actual"?field("Customer hourly charge (€)",<input style={control} disabled={locked} required type="number" min="0" step="0.01" value={form.hourly_charge??""} onChange={e=>change("hourly_charge",e.target.value)}/>):field("Fixed offer amount (€)",<input style={control} disabled={locked} required type="number" min="0" step="0.01" value={form.offer_amount??""} onChange={e=>change("offer_amount",e.target.value)}/>)}<label style={{display:"flex",alignItems:"center",gap:10,fontWeight:600,gridColumn:"1 / -1"}}><input type="checkbox" checked={!!form.completed} onChange={e=>change("completed",e.target.checked)}/>{tr("Completed")}</label>{[["start_date","Start date"],["expected_completion_date","Expected completion"]].map(([k,l])=><div key={k}>{field(l,<input style={control} type="date" value={form[k]||""} onChange={e=>change(k,e.target.value)}/>)}</div>)}{form.completed&&form.completion_date&&<p>{tr("Actual completion")}: {form.completion_date}</p>}{field("Notes",<textarea style={{...control,minHeight:90}} value={form.notes||""} onChange={e=>change("notes",e.target.value)}/>)}</div></section>{error&&<p role="alert" style={{padding:16,background:"#fee2e2",color:"#991b1b",borderRadius:10}}>{error}</p>}<div style={{display:"flex",justifyContent:"flex-end",gap:12,marginTop:24,paddingTop:20,borderTop:"1px solid #dfe7ea"}}><button type="button" className="refresh-button" onClick={()=>{setForm(null);refresh();}}>{tr("Cancel")}</button><button type="submit" className="primary-button" disabled={busy} style={{background:"#24564e",color:"white",padding:"11px 22px",borderRadius:7}}><CheckCircle2 size={18}/> {tr(busy?"Saving...":"Save record")}</button></div></fieldset></form></div></section>;
 return <section className="panel" style={{maxWidth:1080,margin:"0 auto"}}><button className="refresh-button" onClick={onClose} disabled={busy}>{tr("Back")}</button><h2>{tr("Construction Work")}</h2><p className="muted">{tr("Project billing integration pending")}</p>{error&&<p role="alert" style={{color:"#991b1b"}}>{error}</p>}<button className="refresh-button" onClick={()=>setForm(blank())}>+ {tr("Add Construction Work")}</button>{loading?<p>{tr("Loading records from Django...")}</p>:records.length?records.map(r=><div key={r.id} style={{border:"1px solid #dbe5e7",borderRadius:8,padding:16,marginTop:12}}><strong>{r.project_number} — {r.title}</strong><p>{r.house_name} — {r.customer_name}</p><p>{tr(r.completed?"Completed":"Active")} · {r.billing_method==="fixed"?`€${r.offer_amount}`:`€${r.hourly_charge}/h`}</p><button className="refresh-button" onClick={()=>setForm({...blank(),...r})}>{tr("Edit project")}</button></div>):<p>{tr("No construction projects")}</p>}</section>;
}

Object.assign(greek,{"Work type":"Τύπος εργασίας","Regular Work":"Κανονική εργασία","Construction Work":"Κατασκευαστικές εργασίες","Construction project":"Κατασκευαστικό έργο","Select an active project":"Επιλέξτε ενεργό έργο","No active construction projects for this villa.":"Δεν υπάρχουν ενεργά κατασκευαστικά έργα για αυτή την κατοικία."});

Object.assign(greek,{"Extra Check":"Έκτακτος Έλεγχος","Extra Check title":"Τίτλος έκτακτου ελέγχου","Flat customer charge (€)":"Σταθερή χρέωση πελάτη (€)","One fee for the entire check, including group work.":"Μία χρέωση για ολόκληρο τον έλεγχο, ακόμη και για ομαδική εργασία.","Enter a title and valid flat fee":"Εισαγάγετε τίτλο και έγκυρη σταθερή χρέωση"});

Object.assign(greek,{"Normal invoice (no project)":"Κανονικό τιμολόγιο (χωρίς έργο)","Purchase type":"Είδος δαπάνης","Materials":"Υλικά","Subcontractor":"Υπεργολάβος","Other direct cost":"Άλλο άμεσο κόστος","Select a valid construction project":"Επιλέξτε έγκυρο κατασκευαστικό έργο"});

function InvoiceWorkspaceButton(){ const open=useContext(EntryContext); return <button type="button" className="refresh-button" onClick={()=>open("invoiceWorkspace")}>{uiLanguage==="el"?"Χώρος τιμολογίων":"Invoice Workspace"}</button>; }
function InvoicePdfPreview({url, zoom, rotation}) {
  const [doc,setDoc]=useState(null), [page,setPage]=useState(1), [image,setImage]=useState(''), [error,setError]=useState('');
  useEffect(()=>{let active=true;setDoc(null);setPage(1);setImage('');setError('');if(!url)return;const task=getDocument({url: String(url)});task.promise.then(d=>{if(active)setDoc(d);}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;task.destroy().catch(()=>{});};},[url]);
  useEffect(()=>{if(!doc)return;let active=true, render;setImage('');doc.getPage(page).then(p=>{if(!active)return;const base=p.getViewport({scale:1,rotation:(p.rotate+rotation)%360});const viewport=p.getViewport({scale:Math.min(3,2400/Math.max(base.width,base.height)),rotation:(p.rotate+rotation)%360});const canvas=document.createElement('canvas');canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);render=p.render({canvas,canvasContext:canvas.getContext('2d'),viewport});return render.promise.then(()=>{if(active)setImage(canvas.toDataURL('image/png'));});}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;render?.cancel();};},[doc,page,rotation]);
  return <div className="pk-pdf-view"><div className="pk-pdf-pages"><button disabled={page<=1} onClick={()=>setPage(p=>p-1)}>‹</button><span>{page} / {doc?.numPages||'—'}</span><button disabled={!doc||page>=doc.numPages} onClick={()=>setPage(p=>p+1)}>›</button></div><div className="pk-pdf-stage">{error?<p role="alert">{error}</p>:image?<img alt="Invoice PDF page" src={image} style={zoom===100?{}:{width:`${zoom}%`,height:'auto',maxWidth:'none',maxHeight:'none'}}/>:<p>{tr('Loading records from Django...')}</p>}</div></div>;
}
function PendingInvoiceWorkspace({data, apiRequest, loadAll, token, onRefresh, onClose, communalGroup}) {
  const [rows,setRows]=useState([]), [open,setOpen]=useState(true), [selected,setSelected]=useState(null), [form,setForm]=useState({}), [busy,setBusy]=useState(false), [error,setError]=useState(''), [preview,setPreview]=useState(''), [projects,setProjects]=useState([]), [zoom,setZoom]=useState(75), [rotation,setRotation]=useState(0);
  const [scanToken,setScanToken]=useState(()=>localStorage.getItem('pk.scanner.pairing')||''), [scanProgress,setScanProgress]=useState('');
  const [recognizing,setRecognizing]=useState(false), [ocrRetry,setOcrRetry]=useState(0);
  const [deleteIds,setDeleteIds]=useState([]), [manageInbox,setManageInbox]=useState(false);
  const checkedIds=rows.filter(r=>deleteIds.includes(r.id)).map(r=>r.id);
  async function deletePending(){
    if(busy||recognizing||!checkedIds.length)return;
    if(!window.confirm(t(`Permanently remove ${checkedIds.length} pending invoice(s) from the inbox?`,`Οριστική διαγραφή ${checkedIds.length} εκκρεμών τιμολογίων;`)))return;
    setBusy(true);setError('');
    try{
      const result=await apiRequest('/pending-invoices/bulk-delete/',{method:'POST',body:JSON.stringify({ids:checkedIds})});
      const remaining=rows.filter(r=>!checkedIds.includes(r.id));
      setRows(remaining);setDeleteIds([]);
      if(checkedIds.includes(selected?.id))choose(remaining[0]||null);
      toast.success(t(`${result.deleted} pending invoices deleted`, `Διαγράφηκαν ${result.deleted} εκκρεμή τιμολόγια`));
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const previewId=useRef(null);
  const scanLock=useRef(false), uploadedPaths=useRef(new Set());
  async function scanInvoices(resume=false){
    if(busy||scanLock.current)return;
    const pairing=scanToken||window.prompt('Enter the scanner pairing token from your local helper terminal');
    if(!pairing)return;
    scanLock.current=true;setBusy(true);setError('');setScanToken(pairing.trim());
    let first=null;
    try{
      const {files,read}=await scanSheets(pairing,resume,setScanProgress,()=>uploadedPaths.current.clear(),()=>setScanToken(''));
      for(let i=0;i<files.length;i++){
        const f=files[i];if(uploadedPaths.current.has(f.path))continue;
        setScanProgress(`Saving scanned invoice: ${i+1} / ${files.length}`);
        const blob=await read(f);const body=new FormData();body.append('source','scan');body.append('attachment',blob,f.name);
        const row=await apiRequest('/pending-invoices/',{method:'POST',body});uploadedPaths.current.add(f.path);first=first||row;
      }
      setScanProgress(`${files.length} scanned sheets saved.`);
    }catch(e){setError(e.message+' — Scanned files remain on local disk. Check the inbox before retrying an interrupted upload.');setScanProgress('Scan interrupted.');}
    finally{try{const list=await reload();if(first||!selected)choose(first||(communalGroup?null:list[0])||null);}catch(e){setError(old=>old+' '+e.message);}scanLock.current=false;setBusy(false);}
  }
  const t=(en,el)=>uiLanguage==='el'?el:en;
  async function reload(){const list=await loadAll('/pending-invoices/');setRows(list);return list;}
  const autoStarted=useRef(false);
  useEffect(()=>{
    if(communalGroup){
      if(!autoStarted.current){autoStarted.current=true;scanInvoices();}
      return;
    }
    reload().then(list=>choose(list[0]||null)).catch(e=>setError(e.message));
    loadAll('/special-projects/').then(setProjects).catch(e=>setError(e.message));
  },[]);
  function choose(row){if(row?.id!==selected?.id){previewId.current=null;setPreview('');}setOcrRetry(0);setSelected(row);setZoom(75);setRotation(0);setForm(row?{update_supplier_tax:false,supplier:row.suggested_supplier||'',invoice_number:row.suggested_invoice_number||'',invoice_date:row.suggested_invoice_date||'',amount:row.suggested_amount??'',department:'',ownership:communalGroup?'customer':'',company_fuel:false,fuel_employee:'',gas_type:'',house:'',grouped_villa:communalGroup?String(communalGroup.id):'',grouped_as_normal:false,special_project:'',project_cost_type:'materials',description:''}:{});}
  useEffect(()=>{setPreview('');if(!selected)return;let cancelled=false,url='';const controller=new AbortController();apiFetch(`${API_URL}/pending-invoices/${selected.id}/preview/`,{headers:{Authorization:`Bearer ${token}`},signal:controller.signal}).then(r=>{if(!r.ok)throw Error(`Preview failed (${r.status})`);return r.blob();}).then(blob=>{if(!cancelled){url=URL.createObjectURL(blob);previewId.current=selected.id;setPreview(url);}}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;controller.abort();if(url)URL.revokeObjectURL(url);};},[selected?.id,token]);
  useEffect(()=>{
    if(busy||!preview||!selected||previewId.current!==selected.id||selected.ocr_status==='ready'||(selected.ocr_status==='failed'&&ocrRetry===0))return;
    let active=true; const id=selected.id;
    setRecognizing(true);
    (async()=>{
      return apiRequest(`/pending-invoices/${id}/recognize/`,{method:'POST',body:JSON.stringify({})});
    })().then(row=>{
      if(!active||!row)return;
      setRows(old=>old.map(r=>r.id===id?row:r));
      setSelected(row);
      setForm(old=>({...old,supplier:old.supplier||row.suggested_supplier||'',invoice_number:old.invoice_number||row.suggested_invoice_number||'',invoice_date:old.invoice_date||row.suggested_invoice_date||'',amount:old.amount!==''?old.amount:row.suggested_amount??''}));
    }).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setRecognizing(false);});
    return()=>{active=false;setRecognizing(false);};
  },[selected?.id,preview,busy,ocrRetry]);
  async function upload(files){if(!files.length||busy)return;setBusy(true);setError('');setOpen(true);const failures=[];let first=null;try{for(const file of files){try{const body=new FormData();body.append('attachment',file);const row=await apiRequest('/pending-invoices/',{method:'POST',body});first=first||row;}catch(e){failures.push(`${file.name}: ${e.message}`);}}const list=await reload();if(!selected||communalGroup)choose(first||(communalGroup?null:list[0])||null);}catch(e){failures.push(e.message);}finally{setBusy(false);setError(failures.join('\n'));}}
  function change(key,value){setForm(old=>({...old,[key]:value,...(key==='supplier'?{update_supplier_tax:false}:{}),...(key==='ownership'?{house:'',grouped_villa:'',company_fuel:false,fuel_employee:'',gas_type:''}:key==='grouped_villa'?{house:'',grouped_as_normal:false}:{})}));}
  function projectChange(value){const p=projects.find(x=>String(x.id)===value);setForm(old=>({...old,special_project:value,grouped_villa:'',company_fuel:false,fuel_employee:'',gas_type:'',...(p?{ownership:p.billing_method==='fixed'?'company':'customer',house:p.billing_method==='fixed'?'':String(p.house)}:{})}));}
  async function confirm(e){e.preventDefault();if(busy||recognizing||!selected)return;if(!window.confirm((communalGroup?communalGroup.name+' · '+form.invoice_number+' · '+form.amount+' €\n':'')+t('Have you verified all invoice details?','Ελέγξατε όλα τα στοιχεία του τιμολογίου;')))return;setBusy(true);setError('');try{await apiRequest(`/pending-invoices/${selected.id}/confirm/`,{method:'POST',body:JSON.stringify({...form,grouped_villa:communalGroup?.id||"",grouped_as_normal:false,house:form.house||null,special_project:form.special_project||null,project_cost_type:form.special_project?form.project_cost_type:'',update_supplier_tax:!!form.update_supplier_tax&&!form.company_fuel,confirmed:true})});const remaining=rows.filter(r=>r.id!==selected.id);setRows(remaining);choose(remaining[0]||null);toast.success(t('Invoice registered','Το τιμολόγιο καταχωρίστηκε'));await onRefresh();}catch(e){setError(e.message);}finally{setBusy(false);}}
  const field=(key,label,type='text')=><label className={key==='description'?'col-span-full':''}>{label}<input className="rounded-lg border border-teal-200 bg-white px-3 text-sm text-slate-700 shadow-sm focus:outline-none focus:ring-2 focus:ring-teal-500/30" required={key!=='description'&&!(form.company_fuel&&key==='invoice_number')} type={type} step={type==='number'?'0.01':undefined} min={type==='number'?'0':undefined} value={form[key]??''} onChange={e=>change(key,e.target.value)}/></label>;
  const select=(key,label,options,required=true,disabled=false)=><label className={key==='supplier'?'col-span-full':''}>{label}<SearchableSelect exactKind={key==='house'?'villas':undefined} className="rounded-lg border border-teal-200 bg-white px-3 text-sm font-medium text-slate-700 shadow-sm focus:outline-none focus:ring-2 focus:ring-teal-500/30" required={required} disabled={disabled} value={form[key]??''} onChange={e=>key==='special_project'?projectChange(e.target.value):change(key,e.target.value)}><option value="">{tr('Select')}</option>{options.map(([id,name])=><option key={id} value={id}>{name}</option>)}</SearchableSelect></label>;
  const picker=(multiple,label)=><label className="primary-button pk-invoice-picker">{label}<input type="file" accept=".pdf,.jpg,.jpeg,.png" multiple={multiple} disabled={busy||recognizing} onChange={e=>{const files=Array.from(e.target.files);e.target.value='';upload(files);}}/></label>;
  return <div className="pk-invoice-workspace"><header><button className="refresh-button" disabled={busy||recognizing} onClick={onClose}><ArrowLeft size={16}/>{tr('Back')}</button><h2>{t('Invoice Workspace','Χώρος τιμολογίων')} {communalGroup?.name}</h2></header><div className="pk-invoice-actions"><button className="primary-button" disabled={busy||recognizing} onClick={()=>scanInvoices()}>{t('Scan Invoices','Σάρωση τιμολογίων')}</button><button className="refresh-button" disabled={busy||recognizing} onClick={()=>scanInvoices(true)}>{t('Resume scan','Συνέχιση σάρωσης')}</button><button className="refresh-button" disabled={busy||recognizing} onClick={()=>{localStorage.removeItem('pk.scanner.pairing');setScanToken('');setScanProgress('Scanner pairing cleared.');}}>Reset pairing</button>{picker(false,t('Upload Invoice','Μεταφόρτωση τιμολογίου'))}{picker(true,t('Bulk Upload','Μαζική μεταφόρτωση'))}<button className="refresh-button" disabled={busy||recognizing} onClick={()=>reload().then(list=>choose(list[0]||null)).catch(e=>setError(e.message))}>{t('Pending Invoice Inbox','Εκκρεμή τιμολόγια')} ({rows.length})</button></div><p className="muted">{scanProgress||t('Start the local scanner helper before scanning.','Εκκινήστε την τοπική σύνδεση σαρωτή.')}</p><div className="pk-invoice-actions"><SearchableSelect disabled={busy||recognizing} value={selected?.id||''} onChange={e=>choose(rows.find(r=>String(r.id)===e.target.value)||null)}><option value="">{tr('Select invoice')}</option>{rows.map(r=><option key={r.id} value={r.id}>{r.id} · {r.original_filename}</option>)}</SearchableSelect><button type="button" className="refresh-button" disabled={busy||recognizing} onClick={()=>setManageInbox(v=>!v)}>{t('Manage pending invoices','Διαχείριση εκκρεμών τιμολογίων')}</button></div>{manageInbox&&<section className="rounded-xl border border-slate-200 bg-white p-3"><div className="pk-invoice-actions"><label><input type="checkbox" disabled={busy||recognizing||!rows.length} checked={rows.length>0&&checkedIds.length===rows.length} onChange={e=>setDeleteIds(e.target.checked?rows.map(r=>r.id):[])}/> {t('Select all','Επιλογή όλων')} ({rows.length})</label><button type="button" className="refresh-button" style={{color:'#b91c1c',borderColor:'#fecaca'}} disabled={busy||recognizing||!checkedIds.length} onClick={deletePending}>{t('Delete selected','Διαγραφή επιλεγμένων')} ({checkedIds.length})</button></div><div style={{maxHeight:280,overflowY:'auto'}}>{rows.map(r=><label key={r.id} className="flex items-center gap-2 border-b border-slate-100 py-2"><input type="checkbox" disabled={busy||recognizing} checked={checkedIds.includes(r.id)} onChange={e=>setDeleteIds(old=>e.target.checked?[...old,r.id]:old.filter(id=>id!==r.id))}/><span>#{r.id} · {r.original_filename} · {r.ocr_status}</span></label>)}</div></section>}{selected&&selected.ocr_status!=='ready'&&!recognizing&&<button className="refresh-button" disabled={busy||!preview} onClick={()=>{setError('');setOcrRetry(n=>n+1);}}>Retry OCR</button>}{recognizing&&<p className="muted">Reading current invoice on server…</p>}{busy&&<p className="muted">{t('Processing… please wait','Επεξεργασία… παρακαλώ περιμένετε')}</p>}{error&&<p className="error-banner" style={{whiteSpace:'pre-wrap'}}>{error}</p>}{selected?<div className="pk-invoice-split"><section className="pk-invoice-preview"><div className="pk-invoice-actions"><strong>{tr('Preview')}</strong>{<><button onClick={()=>setZoom(z=>Math.max(50,z-25))}>−</button><button onClick={()=>{setZoom(100);setRotation(0);}}>{t("Fit page","Πλήρης σελίδα")} · {zoom}%</button><button onClick={()=>setZoom(z=>Math.min(300,z+25))}>+</button><button onClick={()=>setRotation(r=>r+90)}>↻</button></>}{preview&&<a href={preview} target="_blank" rel="noreferrer">{t('Open original','Άνοιγμα πρωτοτύπου')}</a>}</div><div className="pk-invoice-document">{preview?(selected.original_filename.toLowerCase().endsWith('.pdf')?<InvoicePdfPreview key={preview} url={preview} zoom={zoom} rotation={rotation}/>:<img alt="Invoice" src={preview} style={{width:zoom===100?'100%':`${zoom}%`,height:zoom===100?'100%':'auto',objectFit:'contain',maxWidth:'none',transform:`rotate(${rotation}deg)`}}/>):<p>{t('Loading preview…','Φόρτωση προεπισκόπησης…')}</p>}</div></section><form className="pk-invoice-form rounded-2xl border border-teal-100 bg-white shadow-sm" onSubmit={confirm}><div className="col-span-full overflow-hidden rounded-xl"><EntryHeader title={t('Invoice details','Στοιχεία τιμολογίου')}/></div><p className="muted">{t('Verify OCR suggestions against the original.','Ελέγξτε τις προτάσεις OCR με το πρωτότυπο.')}</p>{communalGroup?<strong className="col-span-full">{t("Communal invoice","Κοινόχρηστο τιμολόγιο")} · {communalGroup.name}</strong>:select('ownership',tr('Ownership'),[['company',tr('Company')],['customer',tr('Customer')]],true,!!form.special_project)}
{form.ownership==='company'&&!form.special_project&&<div className="col-span-full" style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap'}}>
  <button type="button" className={!form.company_fuel?'primary-button':'refresh-button'} aria-pressed={!form.company_fuel} onClick={()=>change('company_fuel',false)}>{t('Supplier invoice','Τιμολόγιο προμηθευτή')}</button>
  <button type="button" className={form.company_fuel?'primary-button':'refresh-button'} aria-pressed={!!form.company_fuel} onClick={()=>change('company_fuel',true)}>{t('Company Fuel','Εταιρικά καύσιμα')}</button>
</div>}
{form.company_fuel?<>
  {select('fuel_employee',tr('Employee'),data.employees.map(e=>[e.id,`${e.first_name} ${e.last_name}`]))}
  {select('gas_type',tr('Fuel type'),[['petrol',tr('Petrol')],['diesel',tr('Diesel')],['lpg','LPG'],['other',tr('Other')]])}
  {field('invoice_date',tr('Invoice date'),'date')}
  {field('amount',tr('Amount')+' (€)','number')}
  {field('description',t('Notes (optional)','Σημειώσεις (προαιρετικά)'))}
</>:<>
  {(selected.suggested_supplier_name||selected.suggested_tax_number)&&<p className="muted">{selected.suggested_supplier_name} · {selected.suggested_tax_number}</p>}
  {select('supplier',tr('Supplier'),data.suppliers.map(s=>[s.id,s.name]))}
  {selected.suggested_tax_number&&String(form.supplier)===String(selected.suggested_supplier)&&data.suppliers.some(s=>String(s.id)===String(form.supplier)&&!String(s.tax_number||'').trim())&&<label className="col-span-full rounded-lg border border-amber-300 bg-amber-50 p-3"><span>{t('Supplier VAT missing. Scanned VAT:','Λείπει το ΑΦΜ προμηθευτή. ΑΦΜ σάρωσης:')} {selected.suggested_tax_number}</span><span className="flex items-center gap-2"><input type="checkbox" checked={!!form.update_supplier_tax} onChange={e=>change('update_supplier_tax',e.target.checked)}/>{t('Save VAT number to supplier when registering invoice','Αποθήκευση ΑΦΜ στον προμηθευτή κατά την καταχώριση')}</span></label>}
  {field('invoice_number',tr('Invoice number'))}
  {field('invoice_date',tr('Invoice date'),'date')}
  {field('amount',tr('Amount')+' (€)','number')}
  {select('department',tr('Department'),data.departments.map(d=>[d.id,d.name]))}
  {!communalGroup&&select('special_project',t('Construction work','Κατασκευαστική εργασία'),projects.map(p=>[p.id,`${p.title} · ${p.house_name}`]),false)}
  {form.grouped_villa&&<p className="muted">{t('The invoice amount will be split by xiliosta with letter suffixes.','Το ποσό θα επιμεριστεί βάσει χιλιοστών με γράμματα στον αριθμό τιμολογίου.')}</p>}
  {form.ownership==='customer'&&!form.grouped_villa&&select('house',tr('Villa'),data.villas.filter(v=>!v.is_company_property&&v.customer).map(v=>[v.id,v.name]),true,!!form.special_project)}
  {form.special_project&&select('project_cost_type',t('Cost type','Τύπος κόστους'),[['materials',t('Materials','Υλικά')],['subcontractor',t('Subcontractor','Υπεργολάβος')],['other',tr('Other')]])}
  {field('description',tr('Description'))}
  {selected.review_notes&&<p className="muted">{selected.review_notes}</p>}
</>}
<div className="col-span-full" style={{display:'flex',flexWrap:'wrap',gap:10,marginTop:8,paddingTop:12,borderTop:'1px solid #cddfdb'}}>
  <button className="primary-button" disabled={busy||recognizing} type="submit">{form.company_fuel?t('Save fuel & next','Καταχώριση καυσίμων και επόμενο'):t('Confirm & Next','Επιβεβαίωση και επόμενο')}</button>
  <button className="refresh-button" disabled={busy||recognizing} type="button" onClick={onClose}>{t('Leave pending','Παραμονή σε εκκρεμότητα')}</button>
</div></form></div>:<p className="empty-state">{t('No invoice selected. Upload a document to begin.','Δεν έχει επιλεγεί τιμολόγιο. Μεταφορτώστε ένα αρχείο.')}</p>}</div>;
}
  