(() => {
const dialog=document.getElementById("input-absence-dialog");
document.querySelectorAll("[data-open-meeting]").forEach(link=>link.addEventListener("click",event=>{
 event.preventDefault();const target=document.querySelector(link.getAttribute("href"));if(!target)return;
 document.querySelector('[data-month-tab="meetings"]')?.click();
 if(target.matches("dialog")){target.showModal();return;}
 if(target.matches("details"))target.open=true;else target.querySelector("details")?.setAttribute("open","");
 target.scrollIntoView({block:"center",behavior:"smooth"});
}));
document.querySelectorAll("[data-meeting-day]").forEach(button=>button.addEventListener("click",()=>{
 const date=document.getElementById("meeting_date");date.value=button.dataset.meetingDay;
 document.getElementById("meeting-add-dialog").showModal();document.getElementById("title").focus();
}));
document.querySelectorAll("[data-meeting-edit]").forEach(button=>button.addEventListener("click",()=>{
 document.getElementById("meeting-"+button.dataset.meetingEdit)?.showModal();
}));
document.querySelectorAll("[data-close-meeting]").forEach(button=>button.addEventListener("click",()=>button.closest("dialog").close()));
document.querySelectorAll(".meeting-editor-dialog[data-reopen]").forEach(dialog=>dialog.showModal());
const meetingDialog=document.getElementById("meeting-add-dialog");
document.getElementById("meeting-open-add")?.addEventListener("click",()=>meetingDialog.showModal());
document.getElementById("meeting-add-close")?.addEventListener("click",()=>meetingDialog.close());
if(meetingDialog?.hasAttribute("data-reopen"))meetingDialog.showModal();
document.querySelectorAll("[data-absence-view]").forEach(button=>button.addEventListener("click",()=>{
 const list=button.dataset.absenceView==="sheet";
 document.getElementById("absence-sheet-view").hidden=!list;document.getElementById("absence-person-view").hidden=list;
 document.querySelectorAll("[data-absence-view]").forEach(b=>b.setAttribute("aria-pressed",String(b===button)));
 if(dialog?.open)dialog.close();
}));

const attendanceDialog=document.getElementById("meeting-attendance-dialog");
if(attendanceDialog){
 const days=JSON.parse(document.getElementById("attendance-data").textContent);
 const pending=JSON.parse(document.getElementById("attendance-pending").textContent);
 const staff=document.getElementById("attendance-staff"),dayField=document.getElementById("attendance-day");
 let attendanceTrigger=null;
 const batch=document.getElementById("attendance-batch-form"),field=document.getElementById("attendance-changes");
 let changes={};try{changes=JSON.parse(field.value)||{};}catch{}
 const selection=(pid,day)=>Object.hasOwn(changes,pid+"_"+day)?changes[pid+"_"+day]:(days[day]||[]).filter(item=>item.participants.map(String).includes(pid)).map(item=>item.key);
 function renderBatch(){
  document.querySelectorAll("[data-attendance-person]").forEach(button=>{
   const pid=button.dataset.attendancePerson,day=button.dataset.attendanceDay;
   const picked=selection(pid,day);button.replaceChildren();
   for(const key of picked){const item=(days[day]||[]).find(item=>item.key===key);if(item){const span=document.createElement("span");span.className="input-participating";span.title=item.title;span.textContent=item.period==="noon"?"昼":"会";button.append(span);}}
   button.classList.toggle("is-dirty",Object.hasOwn(changes,pid+"_"+day));
  });
  const count=Object.keys(changes).length;
  field.value=JSON.stringify(changes);
  document.getElementById("attendance-batch-save").disabled=!count;
  document.getElementById("attendance-batch-status").textContent=count?"未保存："+count+"件。最後にまとめて保存してください。":"参加する人のマスを押して入力してください。";
  document.dispatchEvent(new Event("monthly-input-state"));
 }
 attendanceDialog.querySelector("form").addEventListener("submit",event=>{
  event.preventDefault();
  const selected=[...attendanceDialog.querySelectorAll('[name="attendance"]:checked')].map(input=>input.value);
  const key=staff.value+"_"+dayField.value;
  const original=(days[dayField.value]||[]).filter(item=>item.participants.map(String).includes(staff.value)).map(item=>item.key);
  if(JSON.stringify([...selected].sort())===JSON.stringify([...original].sort()))delete changes[key];else changes[key]=selected;
  renderBatch();attendanceDialog.close();
 });
 renderBatch();
 function renderAttendance(selected){
  const choices=days[dayField.value]||[],list=document.getElementById("attendance-choices");list.replaceChildren();
  for(const item of choices){
   const label=document.createElement("label");label.className="checkbox";
   const input=document.createElement("input");input.type="checkbox";input.name="attendance";input.value=item.key;input.dataset.uiOnly="true";
   input.checked=(selected||selection(staff.value,dayField.value)).includes(item.key);
   label.append(input,document.createTextNode(item.title+(item.candidate?"（Excelから登録）":"")));list.append(label);
  }
  document.getElementById("attendance-empty").hidden=Boolean(choices.length);
  document.getElementById("attendance-save").disabled=!choices.length;
  document.getElementById("meeting-attendance-title").textContent=dayField.value+" の会議参加";
 }
 document.querySelectorAll("[data-attendance-day]").forEach(button=>button.addEventListener("click",()=>{
  attendanceTrigger=button;
  document.querySelector('[data-month-tab="meetings"]')?.click();
  dayField.value=button.dataset.attendanceDay;
  if(button.dataset.attendancePerson)staff.value=button.dataset.attendancePerson;
  renderAttendance();attendanceDialog.showModal();
 }));
 staff.addEventListener("change",()=>renderAttendance());
 document.getElementById("attendance-close").addEventListener("click",()=>attendanceDialog.close());
 attendanceDialog.addEventListener("close",()=>attendanceTrigger?.focus());
 if(attendanceDialog.hasAttribute("data-reopen")){
  dayField.value=pending.day;staff.value=pending.staff;renderAttendance(pending.selected);attendanceDialog.showModal();
 }
}


/* Keep the selected staff and date easy to follow, including keyboard editing. */
document.querySelectorAll(".input-sheet").forEach((table,index)=>{
 const wrapper=table.parentElement,key="meeting-scroll:"+location.pathname+":"+(new URLSearchParams(location.search).get("month")||"")+":"+index;
 try{const saved=JSON.parse(sessionStorage.getItem(key)||"null");if(saved)requestAnimationFrame(()=>{wrapper.scrollLeft=saved.left;});}catch{}
 wrapper.addEventListener("scroll",()=>{try{sessionStorage.setItem(key,JSON.stringify({left:wrapper.scrollLeft}));}catch{}},{passive:true});

 let highlighted=[];
 function clear(){for(const el of highlighted)el.classList.remove("input-active-date","input-active-row");highlighted=[];}
 function highlight(cell){
  clear();if(!cell)return;
  for(const row of table.rows){const col=row.cells[cell.cellIndex];if(col){col.classList.add("input-active-date");highlighted.push(col);}}
  cell.parentElement.classList.add("input-active-row");highlighted.push(cell.parentElement);
 }
 table.addEventListener("pointerover",e=>highlight(e.target.closest("td,th")));
 table.addEventListener("focusin",e=>highlight(e.target.closest("td,th")));
 table.addEventListener("pointerleave",()=>highlight(table.contains(document.activeElement)?document.activeElement.closest("td,th"):null));
 table.addEventListener("keydown",e=>{
  if(!e.target.matches(".input-absence-cell,.input-attendance-cell"))return;
  const rows=[...table.querySelectorAll("tbody tr")].map(row=>[...row.querySelectorAll(".input-absence-cell,.input-attendance-cell")]).filter(row=>row.length);
  const r=rows.findIndex(row=>row.includes(e.target)),c=rows[r]?.indexOf(e.target);
  let next;
  if(e.key==="ArrowLeft")next=rows[r]?.slice(0,c).reverse().find(cell=>!cell.disabled);
  if(e.key==="ArrowRight")next=rows[r]?.slice(c+1).find(cell=>!cell.disabled);
  if(e.key==="ArrowUp")next=rows[r-1]?.[c];
  if(e.key==="ArrowDown")next=rows[r+1]?.[c];
  if(e.key==="Home")next=rows[r]?.find(cell=>!cell.disabled);
  if(e.key==="End")next=rows[r]?.slice().reverse().find(cell=>!cell.disabled);
  if(next&&!next.disabled){e.preventDefault();next.focus();}
 });
});

})();