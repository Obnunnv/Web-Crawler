
const $=id=>document.getElementById(id);
let csrf='', user=null, epoch=0;
let selected=null, offset=0, searching=false, currentStatus='';
function el(tag,txt,cls){const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n}
function clear(id){$(id).replaceChildren()}
function error(e){$('error').textContent=e?String(e.message||e):''}
async function request(path,body){
 const generation=epoch;
 const opt=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Bassoon-Request':'1','X-Bassoon-CSRF':csrf},body:JSON.stringify(body)};
 const r=await fetch(path,opt);const data=await r.json().catch(()=>({error:r.statusText}));
 if(generation!==epoch)throw Error('Session changed');
 if(r.status===401&&path!=='/api/login'){showLogin();throw Error('Session expired. Sign in again.')}
 if(!r.ok)throw Error(data.error||r.statusText);return data
}
async function api(path,body){return request('/api/crawls'+path,body)}
async function jobs(){
 const list=await api('');clear('jobs');
 for(const j of list){const b=el('button',j.config.seeds[0]+' · '+j.status,'job'+(j.id===selected?' selected':''));
 b.onclick=()=>select(j.id).catch(error);$('jobs').append(b)}
}
async function select(id){selected=id;offset=0;searching=false;$('query').value='';$('detail').textContent='Select a page.';error();await refresh();await pages()}
function graph(edges){
 clear('graph');const svg=$('graph'), ns='http://www.w3.org/2000/svg', nodes=new Map();
 for(const e of edges){for(const u of [e.source,e.target])if(nodes.size<80&&!nodes.has(u))nodes.set(u,nodes.size)}
 const point=i=>{const a=2*Math.PI*i/Math.max(nodes.size,1);return [300+245*Math.cos(a),160+125*Math.sin(a)]};
 for(const e of edges){if(!nodes.has(e.source)||!nodes.has(e.target))continue;
 const [x,y]=point(nodes.get(e.source)),[a,b]=point(nodes.get(e.target));const l=document.createElementNS(ns,'line');
 for(const [k,v] of Object.entries({x1:x,y1:y,x2:a,y2:b,stroke:e.internal?'#7489ce':'#999', 'stroke-opacity':'.35'}))l.setAttribute(k,v);svg.append(l)}
 for(const [u,i] of nodes){const [x,y]=point(i),c=document.createElementNS(ns,'circle');c.setAttribute('cx',x);c.setAttribute('cy',y);c.setAttribute('r',4);c.setAttribute('fill','#526dcc');
 const t=document.createElementNS(ns,'title');t.textContent=u;c.append(t);svg.append(c)}
}
async function refresh(){
 await jobs();if(!selected)return;
 const id=selected;const [j,s]=await Promise.all([api('/'+id),api('/'+id+'/stats')]);if(id!==selected)return;
 currentStatus=j.status;$('delete-job').hidden=!(j.owner_id===user.id&&user.permissions.includes('crawl.delete'));$('delete-job').disabled=j.status==='running';$('heading').textContent=j.config.seeds[0]+' · '+j.status;
 $('actions').hidden=false;$('actions').style.display='flex';$('start').disabled=j.status!=='paused';$('pause').disabled=j.status!=='running';
 clear('exports');for(const f of ['json','jsonl','csv']){const a=el('a','Export '+f.toUpperCase());a.href='/api/crawls/'+id+'/export?format='+f;a.style.marginRight='12px';$('exports').append(a)}
 clear('cards');for(const [k,v] of Object.entries({...s.states,...s.changes})){const c=el('div',undefined,'card');c.append(el('strong',v),el('span',k));$('cards').append(c)}
 clear('domains');const entries=Object.entries(s.domains).sort((a,b)=>b[1]-a[1]), max=entries[0]?.[1]||1;
 if(!entries.length)$('domains').append(el('span','No pages yet.'));
 for(const [host,n] of entries.slice(0,30)){const r=el('div',undefined,'bar'), bar=el('div',undefined,'fill');bar.style.width=(100*n/max)+'%';r.append(el('span',host),bar,el('small',n));$('domains').append(r)}
 await sharing(j);graph(s.edges);clear('errors');for(const e of s.errors)$('errors').append(el('div',e.url+' · '+e.message,'entry'));
}
async function pages(){
 if(!selected)return;const id=selected;
 const rows=await api('/'+id+(searching?'/search?q='+encodeURIComponent($('query').value):'/pages?limit=25&offset='+offset));
 if(id!==selected)return;clear('results');
 for(const p of rows){const b=el('button',(p.title||p.url)+' · '+p.change,'entry');b.onclick=()=>{$('detail').textContent=JSON.stringify({url:p.url,change:p.change,fingerprint:p.fingerprint,...p.data},null,2)};$('results').append(b)}
 $('prev').disabled=searching||offset===0;$('next').disabled=searching||rows.length<25;
}
$('create').onsubmit=async e=>{e.preventDefault();try{error();const options={
 seeds:$('seeds').value.split(/\n/).map(s=>s.trim()).filter(Boolean),max_depth:+$('depth').value,max_pages:+$('pages').value,
 concurrency:+$('workers').value,delay:+$('delay').value,subdomains:$('subdomains').checked,sitemaps:$('sitemaps').checked,
 render_js:$('render').checked,user_agent:$('agent').value,per_origin:+$('origin').value,retries:+$('retries').value,
 timeout:+$('timeout').value,headers:JSON.parse($('headers').value),allow_private:$('private').checked};
 const j=await api('',options);await api('/'+j.id+'/start',{});await select(j.id)
 }catch(e){error(e)}};
for(const action of ['start','pause','revisit'])$(action).onclick=async()=>{try{error();const r=await api('/'+selected+'/'+action,{});if(action==='revisit')await select(r.id);else await refresh()}catch(e){error(e)}};
$('search').onsubmit=e=>{e.preventDefault();searching=true;offset=0;pages().catch(error)};
$('all').onclick=()=>{searching=false;offset=0;pages().catch(error)};
$('prev').onclick=()=>{offset=Math.max(0,offset-25);pages().catch(error)};
$('next').onclick=()=>{offset+=25;pages().catch(error)};



let shareJob=null;
function showLogin(){
 epoch++;user=null;csrf='';roles=[];accounts=[];selected=null;shareJob=null;
 $('app').hidden=true;$('account-actions').hidden=true;$('login-panel').hidden=false;
 for(const id of ['jobs','results','detail','cards','domains','graph','errors','exports','share-list','share-user','user-list','role-list','permissions','limits-fields','health','operations','audit','user-role','edit-role','edit-user','adopt-user','edit-role-id'])clear(id);
 for(const id of ['create','profile-form','user-form','user-update','role-form','limits-form','share-form','adopt-form'])$(id).reset();
 $('profile-panel').hidden=true;$('admin-panel').hidden=true;$('heading').textContent='Select a crawl';
 $('identity').textContent='Local-first crawl management';
}
function signedIn(session){
 epoch++;user=session.user;csrf=session.csrf;
 $('login-panel').hidden=true;$('app').hidden=false;$('account-actions').hidden=false;
 $('identity').textContent=user.display_name+' · '+user.username;
 $('display-name').value=user.display_name;
 const perms=new Set(user.permissions);
 $('admin-panel').hidden=![...perms].some(p=>p.startsWith('admin.'));
 for(const n of document.querySelectorAll('[data-perm]'))n.hidden=!perms.has(n.dataset.perm);
 $('create').hidden=!perms.has('crawl.create');
 if(!perms.has('crawl.read')){$('jobs').textContent='Crawl access is unavailable.'}
 else refresh().catch(error);
 if([...perms].some(p=>p.startsWith('admin.')))adminInit().catch(error);
}
$('login-form').onsubmit=async e=>{
 e.preventDefault();try{
  const session=await request('/api/login',{username:$('login-name').value,password:$('login-password').value});
  $('login-password').value='';$('login-error').textContent='';signedIn(session)
 }catch(err){$('login-error').textContent=err.message}
};
$('logout').onclick=async()=>{try{await request('/api/logout',{});showLogin()}catch(err){error(err)}};
$('profile-button').onclick=()=>{$('profile-panel').hidden=!$('profile-panel').hidden};
$('profile-form').onsubmit=async e=>{e.preventDefault();try{
 const payload={display_name:$('display-name').value};
 if($('new-password').value){payload.old_password=$('old-password').value;payload.new_password=$('new-password').value}
 await request('/api/profile',payload);$('old-password').value='';$('new-password').value='';
 if(payload.new_password){showLogin();return}
 const s=await request('/api/session');signedIn(s)
 }catch(err){error(err)}};
async function sharing(job){
 const allowed=user&&job.owner_id===user.id&&user.permissions.includes('crawl.share');
 $('sharing').hidden=!allowed;
 if(!allowed){shareJob=null;return}
 if(shareJob===job.id)return;
 shareJob=job.id;
 try{
  const [contacts,grants]=await Promise.all([request('/api/contacts'),api('/'+job.id+'/shares')]);
  options('share-user',contacts,x=>x.id,x=>x.username);
  $('share-list').textContent=grants.map(g=>g.username+' · '+g.permission).join('\n')||'No shared access.';
 }catch(err){shareJob=null;throw err}
}
function options(id,items,value,label){
 const n=$(id);n.replaceChildren();for(const item of items){const o=el('option',label(item));o.value=value(item);n.append(o)}
}
$('share-form').onsubmit=async e=>{e.preventDefault();try{
 if(!$('share-user').value)throw Error('Select an operator');
 await api('/'+selected+'/shares',{user_id:$('share-user').value,permission:$('share-permission').value||null});
 shareJob=null;await refresh()
 }catch(err){error(err)}};
let roles=[],accounts=[];
async function adminInit(){
 const p=new Set(user.permissions);
 for(const n of document.querySelectorAll('[data-perm]'))n.hidden=!p.has(n.dataset.perm);
 if(p.has('admin.users')){
  [accounts,roles]=await Promise.all([request('/api/admin/users'),request('/api/admin/role-options')]);
  clear('user-list');for(const a of accounts)$('user-list').append(el('div',a.username+' · '+a.role_id+(a.active?'':' · disabled'),'entry'));
  options('user-role',roles,r=>r.id,r=>r.name);options('edit-role',roles,r=>r.id,r=>r.name);
  options('edit-user',accounts,a=>a.id,a=>a.username);options('adopt-user',accounts,a=>a.id,a=>a.username);
 }
 if(p.has('admin.roles')){
  const [all,permissions]=await Promise.all([request('/api/admin/roles'),request('/api/admin/permissions')]);
  clear('role-list');for(const r of all)$('role-list').append(el('div',r.name+' · '+r.permissions.join(', '),'entry'));
  options('edit-role-id',[{id:'',name:'Create new role'},...all.filter(r=>!r.builtin)],r=>r.id,r=>r.name);
  clear('permissions');for(const perm of permissions){const label=el('label'),box=el('input');box.type='checkbox';box.value=perm;box.name='permission';label.append(box,document.createTextNode(' '+perm));$('permissions').append(label)}
  $('edit-role-id').onchange=()=>{const r=all.find(x=>x.id===$('edit-role-id').value);
   $('role-name').value=r?.name||'';for(const b of document.querySelectorAll('[name=permission]'))b.checked=!!r?.permissions.includes(b.value)};
 }
 if(p.has('admin.settings')){
  const integrations=await request('/api/admin/integrations');clear('integration-fields');
  for(const key of ['private','browser']){const l=el('label'),i=el('input');i.type='checkbox';i.dataset.key=key;i.checked=integrations.enabled[key];i.disabled=!integrations.allowed[key];l.append(i,document.createTextNode(' Enable '+key));$('integration-fields').append(l)}
  const limits=await request('/api/admin/settings');clear('limits-fields');
  for(const [key,value] of Object.entries(limits)){const l=el('label',key),i=el('input');i.type='number';i.min=1;i.value=value;i.dataset.key=key;l.append(i);$('limits-fields').append(l)}
 }
 if(p.has('admin.health')){
  $('health').textContent=JSON.stringify(await request('/api/admin/health'),null,2);await operationsRefresh()
 }
 if(p.has('admin.audit'))await auditRefresh();
}
async function auditRefresh(){$('audit').textContent=JSON.stringify(await request('/api/admin/audit'),null,2)}
$('audit-refresh').onclick=()=>auditRefresh().catch(error);
function submit(id,fn){$(id).onsubmit=async e=>{e.preventDefault();try{error();await fn();await adminInit()}catch(err){error(err)}}}
submit('user-form',async()=>{await request('/api/admin/users',{username:$('new-user').value,password:$('user-password').value,role:$('user-role').value});$('user-password').value='';$('new-user').value=''});
submit('user-update',async()=>{const b={active:$('user-active').checked,role:$('edit-role').value};
 if($('reset-password').value)b.password=$('reset-password').value;
 await request('/api/admin/users/'+$('edit-user').value,b);$('reset-password').value=''});
$('edit-user').onchange=()=>{const a=accounts.find(x=>x.id===$('edit-user').value);if(a){$('edit-role').value=a.role_id;$('user-active').checked=a.active}};
submit('adopt-form',async()=>{if(confirm('Assign all unowned legacy crawls to this account?'))await request('/api/admin/adopt-legacy',{user_id:$('adopt-user').value})});
submit('role-form',async()=>{const id=$('edit-role-id').value,permissions=[...document.querySelectorAll('[name=permission]:checked')].map(b=>b.value);
 await request('/api/admin/roles'+(id?'/'+id:''),{name:$('role-name').value,permissions})});
submit('limits-form',async()=>{const limits={};for(const i of $('limits-fields').querySelectorAll('input'))limits[i.dataset.key]=+i.value;
 await request('/api/admin/settings',limits)});
request('/api/session').then(s=>s.user?signedIn(s):showLogin()).catch(showLogin);
setInterval(()=>{if(user&&user.permissions.includes('crawl.read')){refresh().catch(error);if(selected&&currentStatus==='running'&&!searching&&offset===0)pages().catch(error)}},3000);




let lastActivity=0;
function activity(){
 if(!user||Date.now()-lastActivity<60000)return;
 lastActivity=Date.now();request('/api/session/touch',{}).catch(()=>{});
}
for(const event of ['pointerdown','keydown','touchstart'])document.addEventListener(event,activity,{passive:true});


$('delete-job').onclick=async()=>{if(!selected||!confirm('Permanently delete this crawl and its results?'))return;
 try{await api('/'+selected+'/delete',{});selected=null;shareJob=null;$('detail').textContent='Select a page.';
 for(const id of ['results','cards','domains','graph','errors','exports'])clear(id);
 $('heading').textContent='Select a crawl';$('actions').hidden=true;$('actions').style.display='none';await refresh()
 }catch(err){error(err)}};
submit('integrations-form',async()=>{const value={};for(const i of $('integration-fields').querySelectorAll('input'))value[i.dataset.key]=i.checked;
 await request('/api/admin/integrations',value)});


async function operationsRefresh(){$('operations').textContent=JSON.stringify(await request('/api/admin/operations'),null,2)}
$('operations-refresh').onclick=()=>operationsRefresh().catch(error);

